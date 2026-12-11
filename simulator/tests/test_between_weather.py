"""Y6 deck sets follow the U5 chapter weather (viewer/story/between_scenes.json against qysim scenario data).

The deck fragment that follows a work order is set at the site just worked: its weather is that order's launch
scenario weather; when that scenario carries none, the next order's; when neither does, the chapter's story
scenario (the prologue's harbour shallows).
"""
import json
import unittest
from pathlib import Path

from qysim import scenarios

VIEWER = Path(__file__).resolve().parents[1] / 'viewer'
CHAPTER_STORY = {'prologue': 'harbor_shallows'}


def launch_scenarios(contract):
    found = []

    def walk(node):
        if isinstance(node, dict):
            if isinstance(node.get('launchScenario'), str):
                found.append(node['launchScenario'])
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    walk(contract)
    return found or [contract['scenario']]


def weather_of(key):
    return scenarios.build(key).weather


class BetweenWeatherTest(unittest.TestCase):
    def setUp(self):
        self.scenes = json.loads((VIEWER / 'story/between_scenes.json').read_text(encoding='utf-8'))['beats']
        data = json.loads((VIEWER / 'career/contracts.json').read_text(encoding='utf-8'))
        items = data if isinstance(data, list) else data['contracts']
        self.contracts = {item['id']: item for item in items}
        source = (VIEWER / 'story/between_model.js').read_text(encoding='utf-8')
        self.order = {}
        for block in source.split("    id: '")[1:]:
            beat = block.split("'", 1)[0]
            after = block.split("after: '", 1)[1].split("'", 1)[0]
            before = block.split("before: '", 1)[1].split("'", 1)[0]
            self.order[beat] = (after, before)

    def expected_source(self, beat):
        after, before = self.order[beat]
        for contract in (after, before):
            if contract not in self.contracts:
                continue
            for key in launch_scenarios(self.contracts[contract]):
                if weather_of(key):
                    return key
        chapter = self.contracts.get(after, {}).get('chapter')
        return CHAPTER_STORY.get(chapter)

    def test_every_beat_has_a_deck_set(self):
        self.assertEqual(set(self.scenes), set(self.order))

    def test_weather_matches_the_scenario_it_names(self):
        for beat, scene in self.scenes.items():
            with self.subTest(beat=beat):
                self.assertEqual(scene['weather'], weather_of(scene['weatherFrom']))

    def test_weather_comes_from_the_neighbouring_work_order(self):
        for beat, scene in self.scenes.items():
            expected = self.expected_source(beat)
            if expected is None:
                # A fragment whose job is not on this branch yet: any story weather is accepted.
                self.assertTrue(weather_of(scene['weatherFrom']), beat)
                continue
            with self.subTest(beat=beat):
                self.assertEqual(weather_of(scene['weatherFrom']), weather_of(expected))


if __name__ == '__main__':
    unittest.main()
