"""Synthetic diffs for the style contract. No git history required."""
import importlib.util
from pathlib import Path
import unittest

MODULE = Path(__file__).resolve().parents[1] / 'tools' / 'diff_contract.py'
SPEC = importlib.util.spec_from_file_location('diff_contract', MODULE)
diff_contract = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(diff_contract)


def added(path, line):
    return f'+++ b/{path}\n@@ -0,0 +1 @@\n+{line}\n'


class DiffContractTests(unittest.TestCase):
    def test_long_viewer_line_fails(self):
        line = 'const label = ' + ('x' * 120)
        errors = diff_contract.review_diff(added('simulator/viewer/hud/extra.js', line))
        self.assertTrue(any('120' in error for error in errors))

    def test_short_viewer_line_passes(self):
        errors = diff_contract.review_diff(added('simulator/viewer/hud/extra.js', 'const label = 1;'))
        self.assertEqual(errors, [])

    def test_two_statements_fail(self):
        errors = diff_contract.review_diff(added('simulator/viewer/hud/extra.js', 'const a = 1; const b = 2;'))
        self.assertTrue(any('one statement' in error for error in errors))

    def test_for_loop_semicolons_pass(self):
        errors = diff_contract.review_diff(added('simulator/viewer/hud/extra.js', 'for (let i = 0; i < 3; i++) {}'))
        self.assertEqual(errors, [])

    def test_semicolons_in_literals_and_comments_pass(self):
        lines = [
            "const css = 'a{color:red;margin:0;}';",
            "const glsl = `float a = 1.0; float b = 2.0;`;",
            "label.textContent = `${value}; ${unit}`;",
            "const n = 1; // a; b",
            "const m = 2; /* x; y */",
            'for (;;) {',
            'if (ready) { start(); }',
        ]
        for line in lines:
            with self.subTest(line=line):
                self.assertEqual(diff_contract.review_diff(added('simulator/viewer/hud/extra.js', line)), [])

    def test_multiline_template_source_is_blanked(self):
        source = 'export const SHADER = `\nfloat a = 1.0; float b = 2.0;\n`;\n'
        diff = '+++ b/simulator/viewer/fx/shader.js\n@@ -0,0 +2 @@\n+float a = 1.0; float b = 2.0;\n'
        self.assertTrue(diff_contract.review_diff(diff))
        sources = {'simulator/viewer/fx/shader.js': source}
        self.assertEqual(diff_contract.review_diff(diff, sources), [])

    def test_brand_token_fails(self):
        errors = diff_contract.review_diff(added('simulator/viewer/hud/extra.js', "const name = 'QYSEA';"))
        self.assertTrue(any('trademark' in error for error in errors))

    def test_internal_model_ids_and_common_words_pass(self):
        lines = [
            "export const FLEET = ['x1', 'bluerov2_heavy', 'falcon'];",
            "const model = state.model_id || 'x1';",
            '// Training X1 LODs (nearest first).',
            "console.warn(`X1 LOD unavailable (${url})`);",
            "const label = 'chasing the target';",
        ]
        for line in lines:
            with self.subTest(line=line):
                self.assertEqual(diff_contract.review_diff(added('simulator/viewer/fleet.js', line)), [])

    def test_brand_in_display_text_fails(self):
        for line in ["const label = 'X1 配置';", "const name = 'BlueROV2 Heavy';", "const c = 'Deep Trekker';"]:
            with self.subTest(line=line):
                errors = diff_contract.review_diff(added('simulator/viewer/menu/extra.js', line))
                self.assertTrue(any('trademark' in error for error in errors))

    def test_brand_list_is_the_shared_denylist(self):
        shared = diff_contract.load_brand_patterns(diff_contract.BRAND_DENYLIST)
        self.assertEqual([p.pattern for p in diff_contract.BRAND_PATTERNS], [p.pattern for p in shared])
        self.assertFalse(any('chasing' in p.pattern.lower() for p in shared))

    def test_app_js_callback_arguments_pass(self):
        lines = [
            'onPhoto: () => results.photo(S?.t),',
            'const input = installInput({blocked: () => pauseMenuOpen()});',
            'hooks.install(event => cockpit.message(event));',
        ]
        for line in lines:
            with self.subTest(line=line):
                self.assertEqual(diff_contract.review_diff(added('simulator/viewer/app.js', line)), [])

    def test_app_js_definitions_fail(self):
        lines = ['const place = (el, x, y) => {', 'async function startIntro() {', 'class Extra {']
        for line in lines:
            with self.subTest(line=line):
                errors = diff_contract.review_diff(added('simulator/viewer/app.js', line))
                self.assertTrue(any('app.js' in error for error in errors))

    def test_app_js_function_fails_and_import_passes(self):
        function = diff_contract.review_diff(added('simulator/viewer/app.js', 'function added() { return 1; }'))
        imported = diff_contract.review_diff(added('simulator/viewer/app.js', "import { rcResendLive } from './x.js';"))
        self.assertTrue(any('app.js' in error for error in function))
        self.assertEqual(imported, [])

    def test_relative_import_in_data_url_module_fails(self):
        line = "import { getFidelity } from './fidelity.js';"
        errors = diff_contract.review_diff(added('simulator/viewer/camera_rig.js', line))
        self.assertTrue(any('relative import' in error for error in errors))

    def test_new_module_needs_a_header(self):
        self.assertIsNone(diff_contract.header_error('simulator/qysim/example.py', '"""Job."""\n'))
        self.assertIn('header', diff_contract.header_error('simulator/viewer/extra.js', 'export const n = 1;\n'))

    def test_showcase_and_blob_limits(self):
        showcase = diff_contract.review_tree(['docs/showcase/index.html'], {})
        self.assertTrue(any('showcase' in error for error in showcase))
        allowed = diff_contract.review_tree(
            ['docs/showcase/index.html', 'simulator/tools/build_showcase.py'],
            {},
        )
        self.assertEqual(allowed, [])
        rebuilt = diff_contract.review_tree(['docs/showcase/index.html', 'docs/showcase/.build-stamp'], {})
        self.assertEqual(rebuilt, [])
        blob = diff_contract.review_tree([], {'simulator/viewer/models/big.bin': (2_097_153, None)})
        self.assertTrue(any('2' in error and 'bytes' in error for error in blob))


if __name__ == '__main__':
    unittest.main()
