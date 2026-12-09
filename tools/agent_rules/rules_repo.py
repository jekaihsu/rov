"""Whole-tree rules: browser-script addresses, fidelity static scan, RC assist gate and protocol field snapshot."""
import ast
import json
import re

from agent_rules.core import RULES_DIR, Violation
from agent_rules.rules_change import LITERAL
from agent_rules.jslex import js_code_lines

HOST_PORT = re.compile(r'(?:127\.0\.0\.1|localhost|0\.0\.0\.0):\d{2,5}')
PROTOCOL = 'simulator/PROTOCOL.md'


def _browser_scripts(context):
    return [path for path in context.tracked()
            if path.startswith('simulator/tools/browser_') and path.endswith('.py')]


def _docstring_nodes(tree):
    nodes = set()
    for node in ast.walk(tree):
        body = getattr(node, 'body', None)
        if isinstance(body, list) and body and isinstance(body[0], ast.Expr):
            if isinstance(body[0].value, ast.Constant) and isinstance(body[0].value.value, str):
                nodes.add(id(body[0].value))
    return nodes


def browser_helpers(context):
    """Browser scripts build server URLs through _browser.py helpers, never hard-coded host:port literals.

    Direct chromium.launch() is already rejected by tools/repo_contract.py (#173).
    """
    found = []
    for path in _browser_scripts(context):
        if context.allowed('browser-helpers', path):
            continue
        try:
            tree = ast.parse(context.read(path) or '')
        except SyntaxError:
            continue
        docstrings = _docstring_nodes(tree)
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in docstrings:
                if HOST_PORT.search(node.value):
                    found.append(Violation(
                        'browser-helpers', path, node.lineno, f'hard-coded address {HOST_PORT.search(node.value)[0]}',
                        'use _browser.http_base()/ws_base()/host() so ROV_HOST and ROV_*_PORT apply'))
    return found


def _viewer_sources(context):
    excluded = tuple(context.config['style_exclude'])
    for path in context.tracked():
        if path.startswith(('simulator/viewer/', 'simulator/desktop/')) and path.endswith(('.js', '.cjs', '.mjs')):
            if not path.startswith(excluded) and '/test_' not in path and '/tests/' not in path:
                yield path


def _calls(text, name):
    """Yield (line, source) for each balanced call `name(...)` in JS text."""
    for match in re.finditer(re.escape(name) + r'\(', text):
        depth = 0
        for index in range(match.end() - 1, len(text)):
            depth += {'(': 1, ')': -1}.get(text[index], 0)
            if depth == 0:
                yield text.count('\n', 0, match.start()) + 1, text[match.start():index + 1]
                break


def fidelity_defaults(context):
    """Toggles marked exceedsReal default to false in the real preset (registration also throws at runtime)."""
    found = []
    for path in _viewer_sources(context):
        text = context.read(path) or ''
        if 'registerFidelityItem(' not in text:
            continue
        for number, call in _calls(text, 'registerFidelityItem'):
            if not re.search(r'exceedsReal:\s*true', call) or re.search(r'\bexceeds:', call):
                continue
            if not re.search(r'type:\s*[\'"]toggle[\'"]', call):
                continue
            real = re.search(r'defaults:\s*\{[^}]*\breal:\s*([^,}\s]+)', call)
            if real and real.group(1) != 'false':
                found.append(Violation('fidelity-defaults', path, number,
                                       f'exceedsReal toggle defaults to {real.group(1)} in the real preset',
                                       'set defaults.real to false; the real preset must match the vehicle'))
    return found


def fidelity_single_source(context):
    """Only fidelity.js (and its save record) own the fidelity storage key and ?fidelity URL parameter."""
    owners = set(context.config['fidelity_owners'])
    found = []
    for path in _viewer_sources(context):
        if path in owners:
            continue
        for number, line in enumerate((context.read(path) or '').splitlines(), start=1):
            if line.lstrip().startswith(('//', '*', '/*')):
                continue
            literals = [value for value in LITERAL.findall(line) for value in value if value]
            if any('rov.fidelity' in value for value in literals):
                found.append(Violation('fidelity-single-source', path, number, 'fidelity storage key used directly',
                                       'read and write settings through getFidelity() from fidelity.js'))
            elif re.search(r'\.get\(\s*[\'"]fidelity[\'"]\s*\)', line):
                found.append(Violation('fidelity-single-source', path, number, '?fidelity read outside fidelity.js',
                                       'use getFidelity().preset / subscribe() instead of parsing the URL'))
            elif re.search(r'Storage\.(?:get|set)Item\(\s*[\'"`][^\'"`]*(?:fidelity|assist)', line, re.I):
                found.append(Violation('fidelity-single-source', path, number, 'ad-hoc storage key for realism',
                                       'register a fidelity item instead of a new localStorage key'))
    return found


def rc_assist_gate(context):
    """RC packets get assist/profile only through input/actions.js assistFields(), which checks state.assist."""
    found = []
    gate = context.config['rc_assist_gate']
    gate_text = context.read(gate['module']) or ''
    if not re.search(r'function assistFields\([^)]*\)\s*\{[^}]*state\?\.assist', gate_text):
        found.append(Violation('rc-assist-gate', gate['module'], 0, 'assistFields() no longer checks state.assist',
                               'keep the guard: send assist/profile only when telemetry has an assist object'))
    for path in _viewer_sources(context):
        text = context.read(path) or ''
        if not re.search(r'type:\s*[\'"]rc[\'"]', text) and 'function rcMessage' not in text:
            continue
        for number, code in enumerate(js_code_lines(text), start=1):
            if re.search(r'(?<![\w.])(?:assist|profile)\s*:|\.(?:assist|profile)\s*=(?!=)', code):
                found.append(Violation('rc-assist-gate', path, number, 'assist/profile set on an RC packet directly',
                                       'add them with Object.assign(m, assistFields(S, rc)) from input/actions.js'))
    if gate['sender'] and 'assistFields(' not in (context.read(gate['sender']) or ''):
        found.append(Violation('rc-assist-gate', gate['sender'], 0, 'RC sender no longer uses assistFields()',
                               'build the RC packet with assistFields(state, controls)'))
    return found


def protocol_fields(context):
    """Every frozen protocol/SDK name is still documented and still emitted by the host (no removals)."""
    frozen = json.loads((RULES_DIR / 'protocol_fields.json').read_text(encoding='utf-8'))
    protocol = context.read(PROTOCOL) or ''
    sources = {}
    found = []
    for group, spec in frozen['groups'].items():
        if spec['source'] not in sources:
            files = [path for path in context.tracked() if path.startswith(spec['source']) and path.endswith('.py')]
            sources[spec['source']] = '\n'.join(context.read(path) or '' for path in files)
        code = sources[spec['source']]
        for name in spec['names']:
            documented = re.search(rf'(?<![\w]){re.escape(name)}(?![\w])', protocol)
            quoted = re.search(rf'[\'"]{re.escape(name)}[\'"]', code) if spec['quoted'] else name in code
            if not documented or not quoted:
                where = 'PROTOCOL.md' if not documented else spec['source']
                found_in = PROTOCOL if not documented else spec['source']
                found.append(Violation('protocol-fields', found_in, 0, f'{group} name {name!r} is missing from {where}',
                                'existing fields may not be removed or renamed; add new optional fields instead. '
                                'If this is a deliberate, approved break, regenerate with '
                                'python tools/agent_rules/protocol_snapshot.py --write'))
    return found


RULES = (browser_helpers, fidelity_defaults, fidelity_single_source, rc_assist_gate, protocol_fields)
