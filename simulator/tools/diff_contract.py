"""Diff checks that replace standing style and layout rules.

Added viewer lines stay within 120 characters and one statement. New modules
start with a comment. app.js stays a wire-up. Showcase output is not edited
by hand. New blobs over 2 MB are rejected. Viewer lines do not add vendor or
model trademarks (the shared list in tools/agent_rules/brand_denylist.txt).

Statement and wire-up checks look at code only: comments, string literals and
template literals (including CSS or shader source inside templates) are blanked
first by tools/agent_rules/jslex.py.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT / 'tools') not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / 'tools'))

from agent_rules.jslex import js_code_lines  # noqa: E402

LINE_LIMIT = 120
BLOB_LIMIT = 2 * 1024 * 1024
BRAND_DENYLIST = REPO_ROOT / 'tools' / 'agent_rules' / 'brand_denylist.txt'
SHOWCASE_PREFIX = 'docs/showcase/'
SHOWCASE_GENERATOR = 'simulator/tools/build_showcase.py'
SHOWCASE_STAMP = 'docs/showcase/.build-stamp'
FOR_HEADER = re.compile(r'\bfor\s*(?:await\s*)?\(')
STATEMENT_BREAK = re.compile(r';\s*[^\s;})\]]')
HEADER_SUFFIXES = ('.js', '.mjs', '.cjs', '.py')
DATA_URL_MODULES = (
    'simulator/viewer/camera_rig.js',
    'simulator/viewer/state_buffer.js',
)
RELATIVE_IMPORT = re.compile(
    r'''(?:import|export)\b[^;\n]*\bfrom\s*['"]\.\.?/|import\s*\(\s*['"]\.\.?/'''
)
DEFINITION = re.compile(r'(?:^|[^\w$.])(?:function\b|class\s+[\w$])')
ARROW_HEAD = r'(?:async\s+)?(?:\([^)]*\)|[\w$]+)\s*=>'
NAMED_ARROW = re.compile(r'^\s*(?:export\s+)?(?:const|let|var)\s+[\w$]+\s*=\s*' + ARROW_HEAD)
ASSIGNED_ARROW = re.compile(r'^\s*[\w$.]+\s*=\s*' + ARROW_HEAD)
MODEL_ID_TOKEN = re.compile(r'^[a-z0-9_]+$')
CONSOLE_CALL = re.compile(r'\bconsole\.\w+\s*\(')
COMMENT_LINE = re.compile(r'^\s*(?://|/\*|\*)')
TOKEN_CHAR = re.compile(r'[A-Za-z0-9_]')


def load_brand_patterns(path=BRAND_DENYLIST):
    """Case-insensitive patterns from the shared denylist, as in simulator/tests/test_brand_*.mjs."""
    lines = path.read_text(encoding='utf-8').splitlines()
    return [re.compile(line.strip(), re.IGNORECASE) for line in lines if line.strip() and not line.startswith('#')]


BRAND_PATTERNS = load_brand_patterns()


def code_of(line):
    """Code on a single line with comments and literal contents blanked."""
    return js_code_lines(line)[0]


def _without_for_headers(code):
    """Drop the parenthesised header of every for loop so its semicolons do not count."""
    while True:
        match = FOR_HEADER.search(code)
        if not match:
            return code
        depth = 0
        end = len(code)
        for index in range(match.end() - 1, len(code)):
            if code[index] == '(':
                depth += 1
            elif code[index] == ')':
                depth -= 1
                if depth == 0:
                    end = index + 1
                    break
        code = code[:match.start()] + code[end:]


def multiple_statements(code):
    """True when code (literals already blanked) holds two statements separated by a semicolon."""
    return bool(STATEMENT_BREAK.search(_without_for_headers(code)))


def app_js_allowed(code):
    """True when an added app.js line (code only) is an import, a call or a callback argument.

    Arrow functions passed to install or hook calls (`onPhoto: () => results.photo(S?.t)`) are allowed;
    named function, class and arrow definitions belong in a module.
    """
    text = code.strip()
    if text == '':
        return True
    if text.startswith('import ') or text.startswith('export '):
        return True
    if DEFINITION.search(text):
        return False
    if NAMED_ARROW.match(text) or ASSIGNED_ARROW.match(text):
        return False
    return True


def _token_around(line, start, end):
    """The identifier-like token that contains line[start:end]."""
    while start > 0 and TOKEN_CHAR.match(line[start - 1]):
        start -= 1
    while end < len(line) and TOKEN_CHAR.match(line[end]):
        end += 1
    return line[start:end]


def strip_comments(line):
    """The line without // and /* */ comments; string and template text is kept."""
    output = []
    quote = None
    index = 0
    while index < len(line):
        char = line[index]
        if quote:
            output.append(char)
            if char == '\\':
                output.append(line[index + 1:index + 2])
                index += 2
                continue
            if char == quote:
                quote = None
            index += 1
            continue
        if line.startswith('//', index):
            break
        if line.startswith('/*', index):
            end = line.find('*/', index + 2)
            index = len(line) if end < 0 else end + 2
            continue
        if char in '\'"`':
            quote = char
        output.append(char)
        index += 1
    return ''.join(output)


def brand_hit(line):
    """The first denylisted brand in code or literal text on a line.

    Comments and console messages are developer notes and are skipped. Lower-case tokens such as `x1`, `falcon` or
    `bluerov2_heavy` are internal model ids (fleet, save and preference code), not display text.
    """
    if COMMENT_LINE.match(line) or CONSOLE_CALL.search(line):
        return None
    text = strip_comments(line)
    for pattern in BRAND_PATTERNS:
        for match in pattern.finditer(text):
            if MODEL_ID_TOKEN.match(_token_around(text, match.start(), match.end())):
                continue
            return match.group(0)
    return None


def viewer_script(path):
    """True for first-party viewer JavaScript."""
    if not path.startswith('simulator/viewer/'):
        return False
    if path.startswith('simulator/viewer/vendor/'):
        return False
    return path.endswith('.js') or path.endswith('.mjs')


def _code_lines(sources, path):
    """Lexed lines of the post-change file, or None when the caller gave no source."""
    if not sources or path not in sources:
        return None
    return js_code_lines(sources[path])


def review_diff(diff_text, sources=None):
    """Return errors for added lines in a unified diff.

    `sources` maps a path to its full post-change text. With it, multi-line comments and
    template literals are recognised; without it, each added line is lexed on its own.
    """
    errors = []
    path = ''
    lexed = None
    number = 0
    for raw in diff_text.splitlines():
        if raw.startswith('+++ '):
            path = raw[6:] if raw.startswith('+++ b/') else ''
            lexed = _code_lines(sources, path) if viewer_script(path) else None
            continue
        if raw.startswith('@@'):
            match = re.search(r'\+(\d+)', raw)
            number = int(match.group(1)) if match else 0
            continue
        if raw.startswith('+'):
            errors.extend(_added_line(path, number, raw[1:], lexed))
            number += 1
            continue
        if raw.startswith('-') or raw.startswith('\\'):
            continue
        number += 1
    return errors


def _added_line(path, number, line, lexed):
    errors = []
    if viewer_script(path):
        code = lexed[number - 1] if lexed and 0 < number <= len(lexed) else code_of(line)
        if len(line) > LINE_LIMIT:
            errors.append(f'{path}:{number}: added line exceeds {LINE_LIMIT} characters')
        if multiple_statements(code):
            errors.append(f'{path}:{number}: more than one statement')
        hit = brand_hit(line)
        if hit:
            errors.append(f'{path}:{number}: new vendor or model trademark {hit!r}')
        if path == 'simulator/viewer/app.js' and not app_js_allowed(code):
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
    stripped = text.lstrip('﻿').lstrip('\n')
    first = stripped.splitlines()[0] if stripped else ''
    if path.endswith('.py'):
        if first.startswith('#') or first.startswith('"""') or first.startswith("'''"):
            return None
    elif first.startswith('//') or first.startswith('/*') or first.startswith('*'):
        return None
    return f'{path}: new module needs a file-header comment'


def showcase_error(changed):
    """Hand edits under docs/showcase/ are rejected; a rebuild by build_showcase.py is allowed.

    Every build rewrites SHOWCASE_STAMP, so a change that touches the generator or the stamp is a rebuild.
    """
    showcase = [path for path in changed if path.startswith(SHOWCASE_PREFIX)]
    if not showcase:
        return None
    if SHOWCASE_GENERATOR in changed or SHOWCASE_STAMP in changed:
        return None
    return 'docs/showcase changed by hand: rebuild it with simulator/tools/build_showcase.py'


def review_tree(changed, added):
    """Return errors that need the worktree, not just the diff text.

    `added` maps a newly added path to `(size_bytes, text_or_none)`.
    """
    errors = []
    showcase = showcase_error(changed)
    if showcase:
        errors.append(showcase)
    for path, (size, text) in added.items():
        if size > BLOB_LIMIT:
            errors.append(f'{path}: new file is {size} bytes; the limit is {BLOB_LIMIT}')
        if text is not None:
            header = header_error(path, text)
            if header:
                errors.append(header)
    return errors
