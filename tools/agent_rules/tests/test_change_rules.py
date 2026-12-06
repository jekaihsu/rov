"""app.js budget, brand strings, npm licences, large assets, showcase and kept tests, judged on the diff."""
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from agent_rules import rules_change  # noqa: E402
from agent_rules.tests.repo_fixture import TempRepo  # noqa: E402

APP = 'simulator/viewer/app.js'
SKIP = '@unittest.' + 'skip("later")'


class AppJsTests(unittest.TestCase):
    def test_growth_budget_and_reformatting(self):
        repo = TempRepo(self)
        base = ''.join(f'call{index}(a,b);\n' for index in range(20))
        repo.commit_base({APP: base})
        repo.write(APP, base + ''.join(f'extra{index}();\n' for index in range(41)))
        rules = [v.rule for v in rules_change.app_js_budget(repo.context())]
        self.assertEqual(rules, ['app-js-budget'])
        repo.write(APP, base.replace('(a,b)', '(a, b)'))
        rules = [v.rule for v in rules_change.app_js_budget(repo.context())]
        self.assertEqual(rules, ['app-js-reformat'])

    def test_small_import_and_call_pass(self):
        repo = TempRepo(self)
        repo.commit_base({APP: 'import a from "./a.js";\n'})
        repo.write(APP, 'import a from "./a.js";\nimport {b} from "./b.js";\nb();\n')
        self.assertEqual(rules_change.app_js_budget(repo.context()), [])


class BrandTests(unittest.TestCase):
    def test_locale_and_prose_literals_are_checked_but_ids_are_not(self):
        repo = TempRepo(self)
        repo.commit_base({'simulator/viewer/i18n/locales/en/x.json': '{}\n', 'simulator/desktop/m.cjs': '// m\n'})
        repo.write('simulator/viewer/i18n/locales/en/x.json', '{"title": "Fly the BlueROV"}\n')
        repo.write('simulator/desktop/m.cjs', '// m mentions Falcon in a comment\n'
                                              'const model = "falcon";\nconst label = "The Falcon wreck";\n')
        repo.write('simulator/viewer/v.js', '// covered by diff_contract.py\nconst label = "The Falcon wreck";\n')
        found = sorted((v.path, v.line) for v in rules_change.brand_strings(repo.context()))
        self.assertEqual(found, [('simulator/desktop/m.cjs', 3), ('simulator/viewer/i18n/locales/en/x.json', 1)])


class LicenceTests(unittest.TestCase):
    def lock(self, packages):
        return json.dumps({'packages': {'': {}, **packages}})

    def test_new_packages_need_an_allowed_licence(self):
        repo = TempRepo(self)
        old = {'node_modules/a': {'version': '1', 'license': 'GPL-3.0'}}
        repo.commit_base({'simulator/desktop/package-lock.json': self.lock(old)})
        new = {**old, 'node_modules/b': {'version': '1', 'license': 'MIT'},
               'node_modules/c': {'version': '1', 'license': 'GPL-2.0'},
               'node_modules/d': {'version': '1', 'license': '(MIT OR CC0-1.0)'}}
        repo.write('simulator/desktop/package-lock.json', self.lock(new))
        found = [v.message for v in rules_change.npm_licences(repo.context())]
        self.assertEqual(len(found), 1)
        self.assertIn('node_modules/c', found[0])

    def test_package_json_change_needs_the_lock(self):
        repo = TempRepo(self)
        repo.commit_base({'simulator/desktop/package.json': '{"dependencies": {}}'})
        repo.write('simulator/desktop/package.json', '{"dependencies": {"left-pad": "1.0.0"}}')
        self.assertEqual(len(rules_change.npm_licences(repo.context())), 1)

    def test_spdx_expressions(self):
        allowed = {'MIT', 'CC0-1.0', 'Apache-2.0'}
        self.assertTrue(rules_change.licence_allowed('(MIT OR GPL-3.0)', allowed))
        self.assertFalse(rules_change.licence_allowed('MIT AND GPL-3.0', allowed))
        self.assertFalse(rules_change.licence_allowed(None, allowed))


class GeneratedCreditsBackendTests(unittest.TestCase):
    def test_generated_files_and_recordings(self):
        repo = TempRepo(self)
        repo.commit_base()
        repo.write('simulator/output/run.json', '{}')
        repo.write('docs/clip.webm', 'x')
        repo.write('docs/note.md', 'ok')
        repo.git('add', '-f', 'simulator/output/run.json')
        found = sorted(v.path for v in rules_change.generated_files(repo.context()))
        self.assertEqual(found, ['docs/clip.webm', 'simulator/output/run.json'])

    def test_new_assets_need_credits(self):
        repo = TempRepo(self)
        repo.commit_base({'simulator/viewer/models/CREDITS.md': '# Credits\n'})
        repo.write_bytes('simulator/viewer/models/new.glb', b'glTF')
        self.assertEqual(len(rules_change.asset_credits(repo.context())), 1)
        repo.write('simulator/viewer/models/CREDITS.md', '# Credits\n- new.glb: original, CC0-1.0\n')
        self.assertEqual(rules_change.asset_credits(repo.context()), [])

    def test_backend_logic_needs_a_test_change(self):
        repo = TempRepo(self)
        repo.commit_base({'simulator/qysim/m.py': '"""m"""\n'})
        repo.write('simulator/qysim/m.py', '"""m"""\n' + ''.join(f'X{index} = {index}\n' for index in range(20)))
        self.assertEqual([v.rule for v in rules_change.backend_tests(repo.context())], ['backend-tests'])
        repo.write('simulator/tests/test_m.py', '"""t"""\n')
        self.assertEqual(rules_change.backend_tests(repo.context()), [])

    def test_bundlers_are_rejected(self):
        repo = TempRepo(self)
        repo.commit_base({'simulator/desktop/package-lock.json': '{"packages": {}}'})
        lock = {'packages': {'node_modules/vite': {'version': '5', 'license': 'MIT'}}}
        repo.write('simulator/desktop/package-lock.json', json.dumps(lock))
        self.assertIn('bundler', rules_change.npm_licences(repo.context())[0].message)


class TestsKeptTests(unittest.TestCase):
    BASE = ('"""t"""\nimport unittest\n\n\nclass T(unittest.TestCase):\n'
            '    def test_one(self):\n        pass\n\n    def test_two(self):\n        pass\n')

    def test_removed_test_and_deleted_file(self):
        repo = TempRepo(self)
        repo.commit_base({'simulator/tests/test_a.py': self.BASE, 'simulator/tests/test_b.mjs': 'test("x", f);\n'})
        repo.write('simulator/tests/test_a.py', self.BASE.split('    def test_two')[0])
        repo.delete('simulator/tests/test_b.mjs')
        found = sorted(v.message for v in rules_change.tests_kept(repo.context()))
        self.assertEqual(len(found), 2)
        self.assertIn("'test_two'", found[0] + found[1])

    def test_rename_is_allowed_but_skip_is_not(self):
        repo = TempRepo(self)
        repo.commit_base({'simulator/tests/test_a.py': self.BASE})
        renamed = self.BASE.replace('test_two', 'test_second')
        renamed = renamed.replace('    def test_one', f'    {SKIP}\n    def test_one')
        repo.write('simulator/tests/test_a.py', renamed)
        found = rules_change.tests_kept(repo.context())
        self.assertEqual([v.message for v in found], ['added a skip marker to a test'])

    def test_platform_conditional_skip_test_is_allowed(self):
        repo = TempRepo(self)
        repo.commit_base({'simulator/tests/test_a.py': self.BASE})
        guarded = self.BASE.replace('        pass\n', '        if os.name != "posix":\n'
                                    '            self.' + 'skipTest("posix only")\n', 1)
        repo.write('simulator/tests/test_a.py', guarded)
        self.assertEqual(rules_change.tests_kept(repo.context()), [])


if __name__ == '__main__':
    unittest.main()
