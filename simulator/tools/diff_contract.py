"""Diff checks that replace standing style and layout rules.

Added viewer lines stay within 120 characters and one statement. New modules
start with a comment. app.js stays a wire-up. Showcase output is not edited
by hand. New blobs over 2 MB are rejected. Viewer lines do not add vendor or
model trademarks.
"""
from __future__ import annotations

import re
from pathlib import Path

LINE_LIMIT = 120
BLOB_LIMIT = 2 * 1024 * 1024
BRAND = re.compile(
    r'qysea|fifish|blue\s*robotics|bluerov|saab|seaeye|deep\s*trekker|\bchasing\b',
    re.IGNORECASE,
)
MULTI_STATEMENT = re.compile(r';\s*\S')
HEADER_SUFFIXES = ('.js', '.mjs', '.cjs', '.py')
DATA_URL_MODULES = (
    'simulator/viewer/camera_rig.js',
    'simulator/viewer/state_buffer.js',
)
RELATIVE_IMPORT = re.compile(
    r'''(?:import|export)\b[^;\n]*\bfrom\s*['"]\.\.?/|import\s*\(\s*['"]\.\.?/'''
)


def app_js_allowed(line):
    """True when an added app.js line is an import, a comment, or a call."""
    text = line.strip()
    if text == '' or text.startswith('//') or text.startswith('/*') or text.startswith('*'):
        return True
    if text.startswith('import ') or text.startswith('export '):
        return True
    if 'function ' in text or 'class ' in text or '=>' in text:
        return False
    return True


def _viewer_script(path):
    if not path.startswith('simulator/viewer/'):
        return False
    if path.startswith('simulator/viewer/vendor/'):
        return False
    return path.endswith('.js') or path.endswith('.mjs')


def review_diff(diff_text):
    """Return errors for added lines in a unified diff."""
    errors = []
    path = ''
    number = 0
    for raw in diff_text.splitlines():
        if raw.startswith('+++ b/'):
            path = raw[6:]
            continue
        if raw.startswith('@@'):
            match = re.search(r'\+(\d+)', raw)
            number = int(match.group(1)) if match else 0
            continue
        if raw.startswith('+'):
            line = raw[1:]
            errors.extend(_added_line(path, number, line))
            number += 1
            continue
        if raw.startswith('-') or raw.startswith('\\'):
            continue
        number += 1
    return errors


def _added_line(path, number, line):
    errors = []
    if _viewer_script(path):
        if len(line) > LINE_LIMIT:
            errors.append(f'{path}:{number}: added line exceeds {LINE_LIMIT} characters')
        if MULTI_STATEMENT.search(line) and not re.match(r'\s*for\s*\(', line):
            errors.append(f'{path}:{number}: more than one statement')
        if BRAND.search(line):
            errors.append(f'{path}:{number}: new vendor or model trademark')
    if path == 'simulator/viewer/app.js' and not app_js_allowed(line):
        errors.append(f'{path}:{number}: app.js only accepts an import or a call')
    if path in DATA_URL_MODULES and RELATIVE_IMPORT.search(line):
        errors.append(f'{path}:{number}: data-URL module cannot use a relative import')
    return errors


def header_error(path, text):
    """New simulator source starts with a comment that states the module's job."""
    if not path.startswith('simulator/'):
        return None
    if path.startswith('simulator/viewer/vendor/'):
        return None
    if not path.endswith(HEADER_SUFFIXES):
        return None
    stripped = text.lstrip('\ufeff').lstrip('\n')
    first = stripped.splitlines()[0] if stripped else ''
    if path.endswith('.py'):
        if first.startswith('#') or first.startswith('"""') or first.startswith("'''"):
            return None
    elif first.startswith('//') or first.startswith('/*') or first.startswith('*'):
        return None
    return f'{path}: new module needs a file-header comment'


def review_tree(changed, added):
    """Return errors that need the worktree, not just the diff text.

    `added` maps a newly added path to `(size_bytes, text_or_none)`.
    """
    errors = []
    showcase = [path for path in changed if path.startswith('docs/showcase/')]
    if showcase and 'simulator/tools/build_showcase.py' not in changed:
        errors.append('docs/showcase changed without simulator/tools/build_showcase.py')
    for path, (size, text) in added.items():
        if size > BLOB_LIMIT:
            errors.append(f'{path}: new file is {size} bytes; the limit is {BLOB_LIMIT}')
        if text is not None:
            header = header_error(path, text)
            if header:
                errors.append(header)
    return errors
