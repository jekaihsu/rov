"""Keep the pile-growth node test fixture in step with the turbid harbour scenario.

test_pile_growth.mjs runs in the frontend CI job, which has no numpy, so it reads the harbour piles from
tests/fixtures/harbor_turbid_cylinders.json. This test rebuilds that dump from qysim and fails on any drift.
"""
import json
import pathlib
import unittest

from qysim import scenarios

FIXTURE = pathlib.Path(__file__).resolve().parent / 'fixtures' / 'harbor_turbid_cylinders.json'


def scenario_cylinders():
    scenario = scenarios.harbor_inspection_turbid()
    dumped = [obstacle.as_dict() for obstacle in scenario.obstacles if hasattr(obstacle, 'as_dict')]
    return [obstacle for obstacle in dumped if obstacle.get('type') == 'cylinder']


class PileGrowthFixtureTest(unittest.TestCase):
    def test_fixture_matches_scenario(self):
        expected = json.loads(json.dumps(scenario_cylinders()))
        stored = json.loads(FIXTURE.read_text(encoding='utf-8'))
        self.assertEqual(stored, expected, 'regenerate tests/fixtures/harbor_turbid_cylinders.json')


if __name__ == '__main__':
    unittest.main()
