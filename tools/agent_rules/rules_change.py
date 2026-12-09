"""Rules on the change against main: app.js growth, brand text outside viewer JS, licences, assets, kept tests.

Complements simulator/tools/diff_contract.py (#173), which already checks added viewer JS lines, app.js line
kinds, headers, 2 MB blobs and showcase edits.
"""
import json
import re

from agent_rules.core import JS_SUFFIXES, RULES_DIR, Violation

APP_JS = 'simulator/viewer/app.js'
TEST_PREFIXES = ('simulator/tests/', 'tools/', 'simulator/desktop/test_')
PY_TEST = re.compile(r'^\s*(?:async\s+)?def\s+(test\w*)\s*\(')
JS_TEST = re.compile(r'\b(?:test|it)\(\s*([\'"`])(.+?)\1')
SKIP_MARKERS = re.compile(
    r'@unittest\.skip\(|@skip\b|\.skipTest\(|raise\s+unittest\.SkipTest|pytest\.mark\.skip'
    r'|\b(?:test|it|describe)\.(?:skip|todo)\(|[{,]\s*(?:skip|todo)\s*:\s*(?:true|[\'"`])')
LITERAL = re.compile(r'\'((?:\\.|[^\'\\])*)\'|"((?:\\.|[^"\\])*)"|`((?:\\.|[^`\\])*)`')


def app_js_budget(context):
    """app.js only gains a minimal import and call; logic moves into modules and nothing is reformatted."""
    change = context.changes.get(APP_JS)
    if not change:
        return []
    found = []
    budget = context.config['app_js_net_added_max']
    net = len(change.added) - len(change.removed)
    if net > budget:
        found.append(Violation(
            'app-js-budget', APP_JS, change.added[0][0] if change.added else 0,
            f'app.js grows by {net} lines on this branch (budget {budget})',
            'move the new logic into its own module under simulator/viewer/ and keep only an import and a call'))
    removed = {}
    for text in change.removed:
        key = re.sub(r'\s+', '', text)
        if key:
            removed[key] = removed.get(key, 0) + 1
    reformatted = []
    for number, text in change.added:
        key = re.sub(r'\s+', '', text)
        if key and removed.get(key):
            removed[key] -= 1
            reformatted.append(number)
    limit = context.config['app_js_whitespace_only_max']
    if len(reformatted) > limit:
        found.append(Violation(
            'app-js-reformat', APP_JS, reformatted[0],
            f'{len(reformatted)} app.js lines changed only in whitespace (limit {limit})',
            'revert formatting-only edits of unrelated lines in app.js'))
    return found


def brand_patterns(context):
    """Compiled denylist patterns (case-sensitive) from brand_denylist.txt."""
    path = context.root / 'tools/agent_rules/brand_denylist.txt'
    if not path.exists():
        path = RULES_DIR / 'brand_denylist.txt'
    lines = path.read_text(encoding='utf-8').splitlines()
    return [re.compile(line.strip()) for line in lines if line.strip() and not line.startswith('#')]


def prose_literals(text):
    """String literals on a JS line that read as prose (contain a space or a non-ASCII character)."""
    for match in LITERAL.finditer(text):
        value = next(group for group in match.groups() if group is not None)
        if ' ' in value or any(ord(char) > 127 for char in value):
            yield value


def brand_strings(context):
    """New locale/HTML text and desktop prose literals name no vendor or model (viewer JS: diff_contract.py)."""
    patterns = brand_patterns(context)
    scopes = context.config['brand_scopes']
    found = []
    for change in context.changed(prefixes=scopes):
        if change.path.startswith(tuple(context.config['style_exclude'])) or '/tests/' in change.path:
            continue
        if change.path.startswith('simulator/viewer/') and change.path.endswith(('.js', '.mjs')):
            continue
        if change.path.endswith(JS_SUFFIXES):
            whole_line = False
        elif change.path.startswith(tuple(context.config['brand_locale_scopes'])) or change.path.endswith('.html'):
            whole_line = True
        else:
            continue
        for number, text in change.added:
            pieces = [text] if whole_line else list(prose_literals(text))
            for piece in pieces:
                hit = next((pattern.pattern for pattern in patterns if pattern.search(piece)), None)
                if hit and not context.allowed('brand-strings', change.path, hit):
                    found.append(Violation(
                        'brand-strings', change.path, number, f'user-visible text matches brand denylist {hit!r}',
                        'use a generic description (e.g. "the vehicle", "the reference wreck") instead'))
    return found


def licence_allowed(expression, allowed):
    """SPDX check: an OR expression needs one allowed term, otherwise every term must be allowed."""
    if not expression:
        return False
    terms = [term for term in re.split(r'[()\s]+|\bOR\b|\bAND\b', expression) if term]
    if ' OR ' in expression:
        return any(term in allowed for term in terms)
    return all(term in allowed for term in terms)


def _lock_packages(text):
    try:
        return json.loads(text or '{}').get('packages', {})
    except json.JSONDecodeError:
        return {}


def npm_licences(context):
    """New npm packages carry an allowed licence, are not bundlers/frameworks, and come with the lockfile."""
    allowed = set(context.config['allowed_licences'])
    banned = set(context.config['banned_packages'])
    found = []
    changed = {change.path for change in context.changed()}
    for path in sorted(changed):
        if path.endswith('package.json') and '/node_modules/' not in path:
            lock = path[:-len('package.json')] + 'package-lock.json'
            if lock not in changed and _dependencies_changed(context, path):
                found.append(Violation('npm-licence', path, 0, 'dependencies changed without updating the lockfile',
                                       f'run npm install so {lock} records the new packages and licences'))
        if not path.endswith('package-lock.json') or '/node_modules/' in path:
            continue
        before = _lock_packages(context.base_text(path))
        after = _lock_packages(context.read(path))
        for name, entry in sorted(after.items()):
            if not name or name in before and before[name].get('version') == entry.get('version'):
                continue
            package = name.rsplit('node_modules/', 1)[-1]
            if package in banned and name not in before:
                found.append(Violation('npm-licence', path, 0, f'{package} is a bundler or UI framework',
                                       'the viewer stays native ES modules without build tools or frameworks'))
            licence = entry.get('license')
            if not licence_allowed(licence, allowed) and not context.allowed('npm-licence', path, name):
                found.append(Violation(
                    'npm-licence', path, 0, f'{name} has licence {licence!r}, not in {sorted(allowed)}',
                    'pick a package under an allowed licence, or justify it in tools/agent_rules/allowlist.json '
                    'and simulator/viewer/models/CREDITS.md'))
    return found


def _dependencies_changed(context, path):
    def deps(text):
        try:
            data = json.loads(text or '{}')
        except json.JSONDecodeError:
            return {}
        return {**data.get('dependencies', {}), **data.get('devDependencies', {})}
    return deps(context.base_text(path)) != deps(context.read(path))


def generated_files(context):
    """Build output, node_modules, logs and recordings are not committed."""
    patterns = [re.compile(pattern) for pattern in context.config['generated_patterns']]
    found = []
    for change in context.changed(statuses='A'):
        hit = next((pattern.pattern for pattern in patterns if pattern.search(change.path)), None)
        if hit and not context.allowed('generated-files', change.path):
            found.append(Violation('generated-files', change.path, 0, f'generated or recorded file ({hit})',
                                   'remove it from the change (git rm --cached) and rebuild it locally instead'))
    return found


def asset_credits(context):
    """New models, textures and audio come with an entry in simulator/viewer/models/CREDITS.md."""
    credits = 'simulator/viewer/models/CREDITS.md'
    if credits in context.changes:
        return []
    suffixes = tuple(context.config['asset_suffixes'])
    return [Violation('asset-credits', change.path, 0, 'new asset without a CREDITS.md entry',
                      f'record source, author and licence (MIT/BSD/Apache/zlib/CC0/PD) in {credits}')
            for change in context.changed(prefixes=context.config['asset_prefixes'], suffixes=suffixes, statuses='A')]


def backend_tests(context):
    """New backend logic in simulator/qysim comes with a test change under simulator/tests."""
    minimum = context.config['backend_min_added_lines']
    if any(path.startswith('simulator/tests/') for path in context.changes):
        return []
    found = []
    for change in context.changed(prefixes=('simulator/qysim/',), suffixes=('.py',)):
        code = [text for _, text in change.added if text.strip() and not text.strip().startswith('#')]
        if len(code) >= minimum and not context.allowed('backend-tests', change.path):
            found.append(Violation('backend-tests', change.path, change.added[0][0],
                                   f'{len(code)} new backend lines and no test change',
                                   'add or extend a unittest in simulator/tests/ covering the new behaviour'))
    return found


def is_test_file(path):
    name = path.rsplit('/', 1)[-1]
    if path.startswith('simulator/tests/') and name.endswith(('.py', '.mjs')):
        return name.startswith('test_') or name.endswith('.mjs')
    return path.startswith(TEST_PREFIXES) and name.startswith('test_') and name.endswith(('.py', '.cjs', '.mjs'))


def test_names(text):
    names = set()
    for line in (text or '').splitlines():
        match = PY_TEST.match(line) or JS_TEST.search(line)
        if match:
            names.add(match.group(1) if match.re is PY_TEST else match.group(2))
    return names


def tests_kept(context):
    """Existing tests are not deleted, renamed away or skipped (override: allowlist.json "tests-kept")."""
    fix = 'restore the test; if removal is intended, add {"path","name","reason"} under "tests-kept" in allowlist.json'
    found = []
    for change in context.changed(statuses='MD'):
        if not is_test_file(change.path) or context.allowed('tests-kept', change.path):
            continue
        if change.status == 'D':
            found.append(Violation('tests-kept', change.path, 0, 'test file deleted', fix))
            continue
        before = test_names(context.base_text(change.path))
        after = test_names(context.read(change.path))
        if len(after) >= len(before):
            continue
        for name in sorted(before - after):
            if not context.allowed('tests-kept', change.path, name):
                found.append(Violation('tests-kept', change.path, 0,
                                       f'test {name!r} removed ({len(before)} -> {len(after)} tests)', fix))
    for change in context.changed(statuses='AM'):
        if not is_test_file(change.path):
            continue
        previous = ''
        for number, text in change.added:
            conditional = 'skipTest(' in text and re.search(r'\bif\b', previous + text)
            previous = text
            if conditional:
                continue
            if SKIP_MARKERS.search(text) and not context.allowed('tests-kept', change.path, 'skip'):
                found.append(Violation('tests-kept', change.path, number, 'added a skip marker to a test', fix))
    return found


RULES = (app_js_budget, brand_strings, npm_licences, generated_files, asset_credits, backend_tests, tests_kept)
