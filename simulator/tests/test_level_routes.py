"""Career routes stay short, in front of the pilot, and clear of structure.

The scripted audit flies each required deliverable in order and stops short of a photo or measurement.
These checks use that same stop, so a straight leg cannot be a long empty transit, a return through a
pile, or a chord that passes through the hull. Sonar search stays blind on purpose; only the creep is short.
"""
import json
import math
import unittest
from pathlib import Path

import numpy as np

from qysim.scenarios import build
from qysim.world import World

ROOT = Path(__file__).resolve().parents[1]
MAX_LEG_M = 22.0
MIN_PATH_M = 0.7
FIRST_M = 12.0
HEADING_DEG = 40.0


def _wrap(deg):
    return (deg + 180.0) % 360.0 - 180.0


def _world(scenario):
    world = World(scenario.seabed_depth)
    world.obstacles = list(scenario.obstacles)
    return world


def _min_sdf(world, start, end, skip_m=0.0):
    start = np.asarray(start, float)
    end = np.asarray(end, float)
    length = float(np.linalg.norm(end - start))
    if length <= skip_m:
        return 99.0, length
    origin = start + (end - start) * (skip_m / length)
    remain = float(np.linalg.norm(end - origin))
    samples = max(2, int(remain / 0.25) + 1)
    worst = 99.0
    for step in np.linspace(0.0, 1.0, samples):
        point = origin * (1.0 - step) + end * step
        worst = min(worst, float(world.sdf(point)[0]))
    return worst, length


def _stop(previous, item):
    point = np.asarray(item["point"], float)
    standoff = item.get("standoff")
    if standoff and item["kind"] in ("photo", "measure"):
        mid = 0.5 * (standoff[0] + standoff[1])
        delta = point - previous
        horizontal = math.hypot(float(delta[0]), float(delta[1]))
        if horizontal > mid + 0.4:
            stop = point.copy()
            stop[0] -= delta[0] / horizontal * mid
            stop[1] -= delta[1] / horizontal * mid
            stop[2] = point[2]
            return stop
        stop = previous.copy()
        stop[2] = point[2]
        return stop
    return point


class LevelRouteTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        path = ROOT / "viewer" / "career" / "contracts.json"
        cls.contracts = json.loads(path.read_text(encoding="utf-8"))["contracts"]

    def test_required_legs_are_short_and_clear(self):
        for contract in self.contracts:
            key = contract.get("launchScenario", contract["scenario"])
            scenario = build(key, 0)
            world = _world(scenario)
            items = [item for item in contract["deliverables"]
                     if item.get("required", True) and "point" in item]
            if not items:
                continue
            previous = np.asarray(scenario.start_pos, float)
            previous_kind = ""
            first = np.asarray(items[0]["point"], float) - previous
            bearing = math.degrees(math.atan2(float(first[1]), float(first[0])))
            error = abs(_wrap(bearing - scenario.start_heading_deg))
            distance = float(np.linalg.norm(first))
            with self.subTest(contract=contract["id"], leg="first"):
                self.assertLessEqual(error, HEADING_DEG)
                limit = 9.0 if scenario.visibility_m < 2.0 else FIRST_M
                self.assertLessEqual(distance, limit)
            for item in items:
                stop = _stop(previous, item)
                skip = 1.2 if previous_kind == "lift" else 0.0
                clearance, length = _min_sdf(world, previous, stop, skip)
                floor = 0.1 if item["kind"] == "lift" else MIN_PATH_M
                with self.subTest(contract=contract["id"], leg=item["id"]):
                    self.assertLessEqual(length, MAX_LEG_M)
                    self.assertGreater(clearance, floor)
                previous = stop
                previous_kind = item["kind"]

    def test_shared_scenario_objectives_follow_the_same_lanes(self):
        expected = {
            "open_water": 5,
            "harbor_inspection": 6,
            "sonar_search": 1,
        }
        for key, count in expected.items():
            scenario = build(key, 0)
            world = _world(scenario)
            points = [scenario.start_pos] + [item.point for item in scenario.objectives]
            self.assertEqual(len(scenario.objectives), count, key)
            for index in range(len(points) - 1):
                clearance, length = _min_sdf(world, points[index], points[index + 1])
                with self.subTest(scenario=key, leg=index):
                    self.assertLessEqual(length, MAX_LEG_M)
                    self.assertGreater(clearance, MIN_PATH_M)


if __name__ == "__main__":
    unittest.main()
