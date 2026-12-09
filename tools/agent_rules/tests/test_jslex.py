"""The JS lexer blanks strings, multi-line templates, regex literals and comments."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from agent_rules.jslex import js_code_lines, strip_js  # noqa: E402


class LexerTests(unittest.TestCase):
    def test_templates_span_lines_and_keep_expressions(self):
        lines = js_code_lines('a = `x;\nassist: ${f(1)}`; b = /;/; // assist: 2\ns = "profile: x";\n')
        self.assertNotIn('x;', lines[0])
        self.assertNotIn('assist', lines[1])
        self.assertIn('{f(1)}', lines[1])
        self.assertNotIn('profile', lines[2])

    def test_single_line_strip(self):
        self.assertEqual(strip_js('m.assist = "a;b"; // c'), 'm.assist = ""; ')


if __name__ == '__main__':
    unittest.main()
