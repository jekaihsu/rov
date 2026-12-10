"""Whole-tree rules, plus the guarantee that the current repository passes every rule quickly."""
import json
from pathlib import Path
import sys
import time
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from agent_rules import rules_repo, run  # noqa: E402
from agent_rules.core import ROOT, RULES_DIR, Context  # noqa: E402
from agent_rules.tests.repo_fixture import TempRepo  # noqa: E402

class BrowserScriptTests(unittest.TestCase):
    def test_fixed_ports_outside_docstrings(self):
        repo = TempRepo(self)
        repo.write('simulator/tools/browser_bad_smoke.py', '"""Serves http://127.0.0.1:8092 by default."""\n'
                   'def main(p):\n    b = launch(p)\n    b.goto("http://127.0.0.1:8080/")\n')
        repo.write('simulator/tools/browser_good_smoke.py', '"""Good."""\nfrom _browser import launch, http_base\n'
                   'def main(p):\n    launch(p).goto(f"{http_base()}/?ws=1")\n')
        repo.commit_base()
        found = rules_repo.browser_helpers(repo.context(diff=False))
        self.assertEqual([(v.path.rsplit('/', 1)[1], v.line) for v in found],
                         [('browser_bad_smoke.py', 4)])


class FidelityTests(unittest.TestCase):
    def test_exceeds_real_toggle_must_default_off(self):
        repo = TempRepo(self)
        repo.write('simulator/viewer/a.js', "// a\nregisterFidelityItem({id: 'x', type: 'toggle',\n"
                   "  defaults: {real: true, assisted: true}, exceedsReal: true});\n"
                   "registerFidelityItem({id: 'y', type: 'toggle', defaults: {real: false, assisted: true},"
                   " exceedsReal: true});\n")
        repo.commit_base()
        found = rules_repo.fidelity_defaults(repo.context(diff=False))
        self.assertEqual([(v.path, v.line) for v in found], [('simulator/viewer/a.js', 2)])

    def test_storage_key_and_url_parameter_have_one_owner(self):
        repo = TempRepo(self)
        repo.write('simulator/viewer/fidelity.js', "// owner\nconst KEY = 'rov.fidelity.v1';\n")
        repo.write('simulator/viewer/b.js', "// b, never writes rov.fidelity.v1\n"
                   "localStorage.getItem('rov.fidelity.v1');\nparams.get('fidelity');\n"
                   "localStorage.setItem('rov.realMode.assist', 1);\n")
        repo.commit_base()
        found = rules_repo.fidelity_single_source(repo.context(diff=False))
        self.assertEqual([v.line for v in found], [2, 3, 4])


class RcAssistGateTests(unittest.TestCase):
    GATE = ('// gate\nexport function assistFields(state, controls) {\n  const assist = state?.assist;\n'
            '  return {};\n}\n')

    def test_packet_fields_go_through_the_gate(self):
        repo = TempRepo(self)
        repo.write('simulator/viewer/input/actions.js', self.GATE)
        repo.write('simulator/viewer/app.js', "// app\nfunction rcMessage(){const m={};"
                   "Object.assign(m, assistFields(S, rc));\nm.assist = 2;\nreturn m;}\n"
                   "send({type:'rc', rc: {profile: 'sport'}});\n")
        repo.commit_base()
        found = rules_repo.rc_assist_gate(repo.context(diff=False))
        self.assertEqual([(v.path, v.line) for v in found], [('simulator/viewer/app.js', 3),
                                                              ('simulator/viewer/app.js', 5)])

    def test_gate_without_state_check_fails(self):
        repo = TempRepo(self)
        repo.write('simulator/viewer/input/actions.js', self.GATE.replace('state?.assist', 'controls'))
        repo.write('simulator/viewer/app.js', '// app\nassistFields(S, rc);\n')
        repo.commit_base()
        self.assertEqual(len(rules_repo.rc_assist_gate(repo.context(diff=False))), 1)


class ProtocolFieldTests(unittest.TestCase):
    def test_removing_a_frozen_name_fails(self):
        frozen = json.loads((RULES_DIR / 'protocol_fields.json').read_text(encoding='utf-8'))
        names = {name for spec in frozen['groups'].values() for name in spec['names']}
        self.assertIn('tension_rov', names)
        self.assertIn('yaw_rate_limit', names)
        repo = TempRepo(self)
        kept = sorted(names - {'yaw_rate_limit'})
        repo.write('simulator/PROTOCOL.md', ' '.join(sorted(names)) + '\n')
        repo.write('simulator/qysim/x.py', '"""x"""\nNAMES = ' + repr(kept) + '\n')
        repo.write('simulator/sdk_mock/y.py', '"""y"""\nNAMES = ' + repr(kept) + '\n')
        repo.commit_base()
        found = rules_repo.protocol_fields(repo.context(diff=False))
        self.assertEqual([v.message for v in found], ["state_assist_fields name 'yaw_rate_limit' is missing from "
                                                      "simulator/qysim/"])

    def test_snapshot_matches_the_generator_or_only_grows(self):
        from agent_rules import protocol_snapshot
        frozen = json.loads((RULES_DIR / 'protocol_fields.json').read_text(encoding='utf-8'))
        current = protocol_snapshot.build()
        for group, spec in frozen['groups'].items():
            missing = set(spec['names']) - set(current['groups'][group]['names'])
            self.assertEqual(missing, set(), group)


class CurrentRepositoryTests(unittest.TestCase):
    def test_tree_rules_pass_on_this_checkout_within_budget(self):
        started = time.monotonic()
        results = run.run(Context(ROOT, diff=False))
        elapsed = time.monotonic() - started
        failures = [v.render() for _, violations, _ in results for v in violations]
        self.assertEqual(failures, [])
        self.assertLess(elapsed, 20)

    def test_every_rule_has_a_docstring(self):
        for name, rule in run.all_rules().items():
            self.assertTrue((rule.__doc__ or '').strip(), name)


if __name__ == '__main__':
    unittest.main()
