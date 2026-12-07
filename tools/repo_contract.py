"""Static checks for workflow budget and browser-launch boundaries.

These used to be paragraphs in the root instructions. A new workflow that
bills a Windows or macOS runner (any `windows-*` or `macos-*` label, also
through `${{ matrix.* }}`) on pull_request or push in block or flow `on:`
syntax (a tags-only push is a release and is allowed), skips its timeout,
or skips cancel-in-progress, fails here. Browser scripts launch Chromium
only through the shared helper, plus the two grandfathered tools.
"""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORKFLOWS = ROOT / '.github' / 'workflows'
PAID_RUNNER = re.compile(r'^(?:windows|macos)-\S+$', re.IGNORECASE)
ON_KEY = re.compile(r'''^['"]?on['"]?:\s*(.*)$''')
SEQUENCE_ITEM = re.compile(r'^\s*-\s+(.+)$')
MATRIX_REF = re.compile(r'\$\{\{\s*matrix\.([A-Za-z0-9_-]+)\s*\}\}')
CHROMIUM_LAUNCH = re.compile(r'chromium\.launch\s*\(')
CHROMIUM_ALLOW = frozenset({
    'simulator/tools/_browser.py',
    'simulator/tools/camera_latency.py',
    'simulator/tools/expedition_photo_fixture.py',
})
DATA_URL_MODULES = (
    ROOT / 'simulator/viewer/camera_rig.js',
    ROOT / 'simulator/viewer/state_buffer.js',
)
RELATIVE_IMPORT = re.compile(
    r'''(?:import|export)\b[^;\n]*\bfrom\s*['"]\.\.?/|import\s*\(\s*['"]\.\.?/'''
)


def _strip_comments(text):
    kept = []
    for line in text.splitlines():
        if line.lstrip().startswith('#'):
            continue
        kept.append(re.sub(r'\s+#.*$', '', line))
    return '\n'.join(kept)


def _scalars(value):
    """Scalar items of an inline YAML value: `a`, `'a'`, `[a, "b"]`."""
    value = value.strip()
    if value.startswith('[') and value.endswith(']'):
        value = value[1:-1]
    items = [item.strip().strip('\'"') for item in value.split(',')]
    return [item for item in items if item]


def _indent(line):
    return len(line) - len(line.lstrip())


def _block_items(lines, index, indent):
    """`- item` scalars of the block sequence right after lines[index] (a key at the given indent)."""
    items = []
    for line in lines[index + 1:]:
        if not line.strip():
            continue
        match = SEQUENCE_ITEM.match(line)
        if not match or _indent(line) < indent:
            break
        items.extend(_scalars(match.group(1)))
    return items


def trigger_keys(text):
    """Return the events of a workflow `on:` key: block mapping, block list, flow list or one event."""
    lines = _strip_comments(text).splitlines()
    for index, line in enumerate(lines):
        match = ON_KEY.match(line)
        if not match:
            continue
        inline = match.group(1).strip()
        if inline:
            return _scalars(inline)
        keys = []
        for body in lines[index + 1:]:
            if not body.strip():
                continue
            if re.match(r'^\S', body):
                break
            item = re.match(r'^\s{2}-\s+(\S+)', body)
            key = re.match(r'^\s{2}([A-Za-z0-9_-]+):', body)
            if item:
                keys.append(item.group(1).strip('\'"'))
            elif key:
                keys.append(key.group(1))
        return keys
    return []


def _push_tags_only(text):
    """True when the push trigger is limited to tags: release builds may use paid runners."""
    lines = _strip_comments(text).splitlines()
    for index, line in enumerate(lines):
        if not re.match(r'^\s{2}push:\s*$', line):
            continue
        keys = []
        for body in lines[index + 1:]:
            if not body.strip():
                continue
            if _indent(body) <= 2:
                break
            match = re.match(r'^\s{4}([A-Za-z0-9_-]+):', body)
            if match:
                keys.append(match.group(1))
        return bool(keys) and all(key in ('tags', 'tags-ignore') for key in keys)
    return False


def _matrix_values(lines, key):
    """Values of a matrix key, from `key: [..]`, a block list under `key:`, or `- key: value` include items."""
    values = []
    pattern = re.compile(r'^(\s*)(?:-\s+)?' + re.escape(key) + r':\s*(.*)$')
    for index, line in enumerate(lines):
        match = pattern.match(line)
        if not match:
            continue
        value = match.group(2).strip()
        if value:
            values.extend(_scalars(value))
        else:
            values.extend(_block_items(lines, index, len(match.group(1))))
    return values


def runner_labels(text):
    """Every runner label a workflow can use, with `${{ matrix.KEY }}` expanded to the matrix values."""
    lines = _strip_comments(text).splitlines()
    labels = []
    matrix_keys = set()
    for index, line in enumerate(lines):
        match = re.match(r'^(\s*)runs-on:\s*(.*)$', line)
        if not match:
            continue
        value = match.group(2).strip()
        values = _scalars(value) if value else _block_items(lines, index, len(match.group(1)))
        for item in values:
            expression = MATRIX_REF.search(item)
            if expression:
                matrix_keys.add(expression.group(1))
            else:
                labels.append(item)
    for key in sorted(matrix_keys):
        labels.extend(_matrix_values(lines, key))
    return labels


def workflow_errors(name, text):
    """Return policy errors for one workflow file."""
    errors = []
    body = _strip_comments(text)
    if 'timeout-minutes' not in body:
        errors.append(f'{name}: missing timeout-minutes')
    if not re.search(r'cancel-in-progress:\s*true', body):
        errors.append(f'{name}: missing concurrency cancel-in-progress: true')
    paid = [label for label in runner_labels(text) if PAID_RUNNER.match(label)]
    triggers = trigger_keys(text)
    billed = [key for key in triggers if key in ('pull_request', 'pull_request_target')]
    if 'push' in triggers and not _push_tags_only(text):
        billed.append('push')
    if paid and billed:
        errors.append(f'{name}: {paid[0]} runner on {", ".join(billed)}')
    if name == 'browser.yml':
        if 'simulator/viewer/**' not in body:
            errors.append('browser.yml: pull_request must path-limit simulator/viewer/**')
        if re.search(r'''['"]\*\*['"]''', body):
            errors.append('browser.yml: path filter ** runs on every file')
    return errors


def workflow_report(directory=WORKFLOWS):
    """Return errors for every workflow in the directory."""
    errors = []
    for path in sorted(directory.glob('*.yml')):
        errors.extend(workflow_errors(path.name, path.read_text(encoding='utf-8')))
    return errors


def chromium_launch_errors(root=ROOT):
    """Return files that launch Chromium outside the allowlist."""
    errors = []
    for path in sorted((root / 'simulator').rglob('*.py')):
        text = path.read_text(encoding='utf-8', errors='replace')
        if not CHROMIUM_LAUNCH.search(text):
            continue
        relative = path.relative_to(root).as_posix()
        if relative not in CHROMIUM_ALLOW:
            errors.append(f'{relative}: launch Chromium through simulator/tools/_browser.py')
    return errors


def bundler_errors(root=ROOT):
    """The viewer is native ES modules. A package.json there means a bundler."""
    package = root / 'simulator' / 'viewer' / 'package.json'
    if package.exists():
        return ['simulator/viewer/package.json: viewer stays bundler-free']
    return []


def data_url_import_errors():
    """camera_rig.js and state_buffer.js are loaded as data URLs in tests."""
    errors = []
    for path in DATA_URL_MODULES:
        text = path.read_text(encoding='utf-8')
        if RELATIVE_IMPORT.search(text):
            errors.append(f'{path.relative_to(ROOT).as_posix()}: relative import')
    return errors
