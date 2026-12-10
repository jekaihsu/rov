"""Chapter-1 physics turns (qysim/chapter1.py): clean starts, turbid stations, prop pull, three echoes, A3 snag."""
import math
import unittest

import numpy as np

from qysim import chapter1, sonar
from qysim.engine import Simulator
from qysim.scenarios import LIBRARY, build
from qysim.tether_snag import snag_hold

KEYS = (
    "harbor_inspection_turbid",
    "hull_inspection_berth",
    "sonar_search_echoes",
    "harbor_inspection_signoff",
)
# The viewer draws a wrap ring from a quarter turn (app.js); a clean start shows none.
RING_TURNS = 0.25


def pilot(sim, point, seconds, reverse=False, speed=0.6, until=None, keep=False):
    """Stick pilot on the physical RC channels: yaw to face the point (or away when reversing), surge, heave.

    ROV_USA mode: right_ud surge, left_lr yaw, left_wave heave (above 1500 rises). True once ``until()`` holds or
    the vehicle is within 0.8 m of the point; with ``keep`` it holds the point for the whole time instead.
    """
    rc = sim.rc_physical
    rc.rc_lock = 0
    rc.keep_depth = 0
    target = np.asarray(point, float)
    for _ in range(int(seconds / 0.1)):
        pos = sim.vehicle.s.pos
        delta = target[:2] - pos[:2]
        distance = float(np.linalg.norm(delta))
        if until is not None and until():
            return True
        if until is None and not keep and distance < 0.8:
            return True
        want = math.atan2(-delta[1], -delta[0]) if reverse else math.atan2(delta[1], delta[0])
        turn = (want - sim.yaw + math.pi) % (2 * math.pi) - math.pi if distance > 1.5 else 0.0
        c, s = math.cos(sim.yaw), math.sin(sim.yaw)
        ahead = c * delta[0] + s * delta[1]
        aside = -s * delta[0] + c * delta[1]
        vel = sim.vehicle.s.vel
        surge = 0.5 * ahead - 1.0 * vel[0] if abs(turn) < 0.6 else -1.0 * vel[0]
        sway = 0.5 * aside - 1.0 * vel[1]
        rc.left_lr = int(1500 + 500 * np.clip(turn, -0.6, 0.6))
        rc.right_ud = int(1500 + 500 * np.clip(surge, -speed, speed))
        rc.right_wave = int(1500 + 500 * np.clip(sway, -speed, speed))
        rc.left_wave = int(1500 + 500 * np.clip(-(target[2] - pos[2]) * 0.8, -0.6, 0.6))
        for _ in range(10):
            sim.step()
    return until() if until is not None else False


def hold_still(sim, seconds):
    """Sticks centred, depth hold on."""
    rc = sim.rc_physical
    rc.rc_lock = 0
    rc.keep_depth = 1
    rc.right_ud = rc.right_wave = rc.left_lr = rc.left_wave = 1500
    for _ in range(int(seconds / sim.dt)):
        sim.step()


def ring_wraps(sim):
    return {name: turns for name, turns in (sim.tether.wraps or {}).items() if abs(turns) >= RING_TURNS}


class Chapter1CatalogueTests(unittest.TestCase):
    def test_variant_keys_build(self):
        for key in KEYS:
            self.assertIn(key, LIBRARY)
            sc = build(key, 42)
            self.assertEqual(sc.key, key)
            self.assertGreater(len(sc.obstacles), 0)

    def test_every_launch_starts_unwrapped(self):
        """Review item: no wrap ring and no hook at the start of any C1 mission (before and after settling)."""
        for key in KEYS:
            with self.subTest(key=key):
                sim = Simulator(key, seed=42)
                self.assertEqual(ring_wraps(sim), {})
                for _ in range(300):
                    sim.step()
                self.assertEqual(ring_wraps(sim), {})
                self.assertFalse(sim.tether.snags.hooks)


class TurbidStationTests(unittest.TestCase):
    """C1-1: the 12 m stations sit in murk the pile only shows through at laser range; 4 m is clearer."""

    def test_visibility_falls_towards_the_lower_station(self):
        sim = Simulator("harbor_inspection_turbid", seed=42)
        base = sim.scenario.visibility_m
        lower = sim.world.visibility_at(np.array([33.0, -13.0, 12.0]), base)
        upper = sim.world.visibility_at(np.array([33.0, -13.0, 4.0]), base)
        self.assertAlmostEqual(lower, chapter1.TURBID_LOWER_VIS_M, delta=0.3)
        self.assertAlmostEqual(upper, chapter1.TURBID_UPPER_VIS_M, delta=0.6)
        self.assertLess(lower, upper)

    def test_lower_station_is_reachable_without_touching_a3(self):
        sim = Simulator("harbor_inspection_turbid", seed=42)
        before = len(sim.world.events)
        # Inside the contract standoff of a3_lower (pile centre, 1.3-3.1 m), 1.2 m off the pile surface.
        station = (31.3, -11.8, 12.0)
        pilot(sim, (31.3, -14.5, 12.0), 15.0, speed=0.3, keep=True)
        pilot(sim, station, 20.0, speed=0.3, keep=True)
        clearance = chapter1.pile_a3_surface_distance(sim.vehicle.s.pos)
        self.assertGreater(clearance, 0.4)
        touched = [e for e in sim.world.events[before:] if e.obstacle == chapter1.PILE_A3_NAME]
        self.assertEqual(touched, [])


class BerthPullTests(unittest.TestCase):
    """C1-2: waiting on the station astern of the rudder, the vehicle is drawn towards the propeller."""

    def test_station_astern_drifts_towards_the_prop(self):
        sim = Simulator("hull_inspection_berth", seed=42)
        self.assertEqual(sim.scenario.visibility_m, chapter1.BERTH_VIS_M)
        self.assertAlmostEqual(sim.scenario.current.mid_kn, chapter1.SUCTION_CURRENT_KN[1])
        self.assertTrue(pilot(sim, chapter1.PROP_GATE, 60.0, speed=0.5))
        start = sim.vehicle.s.pos.copy()
        hub = np.asarray(chapter1.PROP_HUB[:2])
        hold_still(sim, 8.0)
        before = float(np.linalg.norm(start[:2] - hub))
        after = float(np.linalg.norm(sim.vehicle.s.pos[:2] - hub))
        self.assertLess(after, before - 0.5, "the flow pulls the waiting vehicle towards the prop")

    def test_propeller_hub_matches(self):
        sc = build("hull_inspection_berth", 42)
        hubs = [o for o in sc.obstacles if o.name == chapter1.PROP_HUB_NAME]
        self.assertEqual(len(hubs), 1)
        mid = 0.5 * (np.asarray(hubs[0].p0, float) + np.asarray(hubs[0].p1, float))
        self.assertLess(float(np.linalg.norm(mid - np.asarray(chapter1.PROP_HUB))), 0.2)


class SonarEchoesTests(unittest.TestCase):
    """C1-3: the launch scan shows three separate echoes; the straight approach clears both decoys."""

    def test_launch_scan_shows_three_echoes(self):
        sim = Simulator("sonar_search_echoes", seed=42)
        s = sim.vehicle.s
        result = sonar.scan(sim.world, s.pos.copy(), s.q.copy(), range_m=20.0, noise=0.0, multipath=0.0, seed=1)
        hits = np.asarray(result["distance_m"]) < 19.5
        groups = int(hits[0]) + int(np.count_nonzero(hits[1:] & ~hits[:-1]))
        self.assertEqual(groups, 3)

    def test_one_objective_and_a_clear_straight_approach(self):
        sc = build("sonar_search_echoes", 42)
        names = [o.name for o in sc.obstacles]
        for name in (chapter1.INSTRUMENT_NAME, chapter1.STRINGS["rock_west"], chapter1.STRINGS["rock_east"]):
            self.assertIn(name, names)
        self.assertEqual(len(sc.objectives), 1)
        self.assertEqual(sc.objectives[0].target, chapter1.INSTRUMENT_NAME)
        start = np.asarray(sc.start_pos[:2], float)
        goal = np.asarray(sc.objectives[0].point[:2], float)
        for rock in (chapter1.ROCK_WEST_POS, chapter1.ROCK_EAST_POS):
            centre = np.asarray(rock[:2], float)
            k = float(np.clip(np.dot(centre - start, goal - start) / np.dot(goal - start, goal - start), 0, 1))
            gap = float(np.linalg.norm(start + k * (goal - start) - centre)) - chapter1.ECHO_HALF[0]
            self.assertGreater(gap, 0.7)


class SignoffSnagTests(unittest.TestCase):
    """C1-4: rushing round A3 into the bay hooks the tether; backing out releases it; between A2 and A3 is clear."""

    def test_a3_is_snaggable(self):
        sc = build("harbor_inspection_signoff", 42)
        self.assertEqual(sc.visibility_m, chapter1.SIGNOFF_VIS_M)
        names = {o.name: o for o in sc.obstacles}
        self.assertEqual(snag_hold(names[chapter1.SNAG_PILE]), chapter1.SNAG_HOLD)
        self.assertEqual(sc.tether_length, chapter1.SIGNOFF_TETHER_M)

    def test_rushed_crossing_hooks_a3_and_backing_out_releases(self):
        sim = Simulator("harbor_inspection_signoff", seed=42)
        self.assertEqual(ring_wraps(sim), {})
        self.assertFalse(sim.tether.snags.hooks)
        pilot(sim, (27.0, -12.0, 10.0), 20.0)
        pilot(sim, chapter1.SIGNOFF_LANE_NORTH, 30.0)
        hooked = pilot(sim, chapter1.SIGNOFF_CROSS, 30.0, until=lambda: bool(sim.tether.snags.hooks))
        self.assertTrue(hooked, "the rushed crossing hooks the tether on A3")
        peak = 0.0
        for _ in range(40):
            pilot(sim, (33.5, 4.0, 10.0), 0.1)
            peak = max(peak, sim.tether.tension_rov)
        self.assertGreater(peak, 100.0, "pushing on against the hook loads the tether")
        freed = pilot(sim, chapter1.SIGNOFF_LANE_NORTH, 40.0, reverse=True,
                      until=lambda: not sim.tether.snags.hooks)
        self.assertTrue(freed, "backing out the way in releases the hook")
        pilot(sim, chapter1.SIGNOFF_LANE_NORTH, 20.0, reverse=True)
        pilot(sim, chapter1.SIGNOFF_WEST, 20.0)
        pilot(sim, chapter1.SIGNOFF_BETWEEN, 30.0)
        pilot(sim, chapter1.SIGNOFF_CROSS, 20.0)
        self.assertFalse(sim.tether.snags.hooks, "the way between A2 and A3 does not hook again")
        self.assertFalse(any(abs(turns) >= 1.0 for turns in (sim.tether.wraps or {}).values()))


if __name__ == "__main__":
    unittest.main()
