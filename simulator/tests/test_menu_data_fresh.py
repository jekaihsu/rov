"""The exported menu data must describe the current vehicles and sites.

The launch menu reads scene_previews.json and menu_catalogue.json before any server exists. They are written by
tools/build_menu_previews.py; run it again when one of these tests fails.
"""
import json
import unittest
from pathlib import Path

from qysim.server import _json_default
from qysim.vehicles import VEHICLE_DEFINITIONS
from tools.build_menu_previews import catalogue, chapter_entries, vehicle_entry, world_entry

VIEWER = Path(__file__).resolve().parents[1] / 'viewer'
# One of each family, and the pen that test_site_kits.mjs reads.
SITES = ('jacket_inspection', 'aquaculture_pen', 'aquaculture_pen_inside', 'hull_inspection', 'open_water')
ADVICE = 'run simulator/tools/build_menu_previews.py'


def exported(name):
    return json.loads((VIEWER / name).read_text(encoding='utf8'))


def as_json(value):
    return json.loads(json.dumps(value, default=_json_default))


class MenuDataFreshTests(unittest.TestCase):
    def test_vehicles_and_chapters(self):
        menu = exported('menu_catalogue.json')
        vehicles = [vehicle_entry(definition) for definition in VEHICLE_DEFINITIONS.values()]
        self.assertEqual(menu['vehicles'], as_json(vehicles), ADVICE)
        self.assertEqual(menu['chapters'], as_json(chapter_entries()), ADVICE)

    def test_sites(self):
        previews = {entry['key']: entry for entry in exported('scene_previews.json')}
        items = {item['key']: item for item in catalogue()}
        self.assertEqual(list(previews), list(items), ADVICE)
        for key in SITES:
            with self.subTest(site=key):
                self.assertTrue(previews[key] == as_json(world_entry(items[key])), f'{key} is out of date: {ADVICE}')


if __name__ == '__main__':
    unittest.main()
