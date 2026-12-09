"""JavaScript lexing helpers: blank out strings, templates, regex literals and comments so rules see only code."""

STRING_OPENERS = ('"', "'", '`')


def strip_js(text):
    """Return text with string/template contents and // comments blanked, keeping code characters."""
    output = []
    quote = None
    index = 0
    while index < len(text):
        char = text[index]
        if quote:
            if char == '\\':
                index += 2
                continue
            if char == quote:
                quote = None
                output.append(char)
            index += 1
            continue
        if char in STRING_OPENERS:
            quote = char
            output.append(char)
        elif text.startswith('//', index):
            break
        elif text.startswith('/*', index):
            end = text.find('*/', index + 2)
            if end < 0:
                break
            index = end + 2
            continue
        else:
            output.append(char)
        index += 1
    return ''.join(output)


REGEX_BEFORE = set('(,=:[!&|?{};+-*%<>~^')


def _skip_string(text, index, quote):
    """Index just past the closing quote of a ' or " string starting at index."""
    index += 1
    while index < len(text) and text[index] not in (quote, '\n'):
        index += 2 if text[index] == '\\' else 1
    return index + 1


def _skip_regex(text, index):
    """Index just past a regex literal starting at index (handles classes and escapes)."""
    index += 1
    in_class = False
    while index < len(text) and text[index] != '\n':
        char = text[index]
        if char == '\\':
            index += 2
            continue
        if char == '[':
            in_class = True
        elif char == ']':
            in_class = False
        elif char == '/' and not in_class:
            return index + 1
        index += 1
    return index


def js_code_lines(text):
    """Per line, the JS code with string, template and regex contents and comments blanked out.

    Template literals may span lines; `${...}` expressions inside them count as code.
    """
    out = []
    index = 0
    stack = []
    last = ''
    while index < len(text):
        char = text[index]
        if stack and stack[-1] == '`':
            if char == '\\':
                index += 2
                continue
            if char == '`':
                stack.pop()
                out.append('`')
                last = '`'
            elif text.startswith('${', index):
                stack.append('{')
                out.append('{')
                index += 2
                continue
            else:
                out.append('\n' if char == '\n' else ' ')
            index += 1
            continue
        if text.startswith('//', index):
            end = text.find('\n', index)
            index = len(text) if end < 0 else end
            continue
        if text.startswith('/*', index):
            end = text.find('*/', index + 2)
            end = len(text) if end < 0 else end + 2
            out.append('\n' * text.count('\n', index, end))
            index = end
            continue
        if char in '\'"':
            end = _skip_string(text, index, char)
            out.append(char + char)
            index = end
            last = char
            continue
        if char == '/' and (not last or last in REGEX_BEFORE):
            index = _skip_regex(text, index)
            out.append('/r/')
            last = 'r'
            continue
        if char == '`':
            stack.append('`')
            out.append('`')
        elif char == '{':
            stack.append('{')
            out.append(char)
        elif char == '}':
            if stack and stack[-1] == '{':
                stack.pop()
            out.append(char)
        else:
            out.append(char)
        if not char.isspace():
            last = char
        index += 1
    return ''.join(out).split('\n')
