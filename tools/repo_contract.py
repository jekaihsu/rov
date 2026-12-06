"""Static checks for workflow budget and browser-launch boundaries.

These used to be paragraphs in the root instructions. A new workflow that
bills a Windows or macOS runner on pull_request or push, skips its timeout,
or skips cancel-in-progress, fails here. Browser scripts launch Chromium
only through the shared helper, plus the two grandfathered tools.
"""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORKFLOWS = ROOT / '.github' / 'workflows'
PAID_RUNNERS = re.compile(r'runs-on:\s*\[?\s*(windows-latest|macos-latest|windows-|macos-)')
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


def trigger_keys(text):
    """Return the keys directly under a workflow `on:` block."""
    keys = []
    in_on = False
    for line in _strip_comments(text).splitlines():
        inline = re.match(r'^on:\s+(\S+)', line)
        if re.match(r'^on:\s*$', line) or inline:
            in_on = True
            if inline:
                keys.append(inline.group(1).rstrip(':'))
            continue
        if not in_on:
            continue
        if re.match(r'^\S', line):
            break
        match = re.match(r'^  ([A-Za-z0-9_-]+):', line)
        if match:
            keys.append(match.group(1))
    return keys


def workflow_errors(name, text):
    """Return policy errors for one workflow file."""
    errors = []
    body = _strip_comments(text)
    if 'timeout-minutes' not in body:
        errors.append(f'{name}: missing timeout-minutes')
    if not re.search(r'cancel-in-progress:\s*true', body):
        errors.append(f'{name}: missing concurrency cancel-in-progress: true')
    paid = PAID_RUNNERS.search(body)
    triggers = trigger_keys(text)
    billed = [key for key in triggers if key in ('pull_request', 'push')]
    if paid and billed:
        errors.append(f'{name}: {paid.group(1)} runner on {", ".join(billed)}')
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
