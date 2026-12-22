"""Chapter 2 turning points: lee-side net snag, stirred silt at the net floor, escape-hole schools.

Each crisis is ordinary scenario data (qysim/chapter2.py). Tests drive the physical RC sticks so the
vehicle, tether and silt models run exactly as in a dive — same pattern as test_cold_open.py.
"""
import math
import unittest

import numpy as np

from qysim import chapter2 as c2
from qysim.engine import Simulator
from qysim.scenarios import LIBRARY, build


def fly_to(sim, target, seconds, yaw=None, speed=0.35, until=None):
    """Point at (or hold yaw while sliding to) a horizontal target with depth hold on."""
    rc = sim.rc_physical
    rc.rc_lock = 0
    rc.keep_depth = 1
    for _ in range(int(seconds / sim.dt)):
        pos = sim.vehicle.s.pos
        delta = np.asarray(target, float) - pos[:2]
        distance = float(np.linalg.norm(delta))
        heading = sim.yaw
        want = math.atan2(delta[1], delta[0]) if yaw is None else yaw
        turn = (want - heading + math.pi) % (2 * math.pi) - math.pi
        cos_h, sin_h = math.cos(heading), math.sin(heading)
        body = np.array([cos_h * delta[0] + sin_h * delta[1], -sin_h * delta[0] + cos_h * delta[1]])
        gain = min(1.0, distance / 2.0) * speed / max(distance, 1e-6) if distance > 0.3 else 0.0
        rc.right_ud = int(1500 + 500 * np.clip(body[0] * gain, -1, 1))
        rc.right_wave = int(1500 + 500 * np.clip(body[1] * gain, -1, 1))
        rc.left_lr = int(1500 + 500 * np.clip(turn * 0.8, -0.6, 0.6))
        sim.step()
        if until is not None and until():
            return True
    return False


def sticks(sim, seconds, surge=0.0, until=None):
    rc = sim.rc_physical
    rc.rc_lock = 0
    rc.keep_depth = 1
    rc.right_ud = int(1500 + 500 * surge)
    rc.right_wave = 1500
    rc.left_lr = 1500
    for _ in range(int(seconds / sim.dt)):
        sim.step()
        if until is not None and until():
            return True
    return False


class Chapter2SiteTests(unittest.TestCase):
    def test_variants_are_registered(self):
        for key in ("aquaculture_pen_net", "aquaculture_pen_slack", "aquaculture_pen_inside",
                    "aquaculture_pen_escape"):
            self.assertIn(key, LIBRARY)
            sc = build(key, 1)
            aqua = sc.summary()["aquaculture"]
            self.assertIn("chapter2", aqua)
            self.assertEqual(aqua["chapter2"]["mission"], {
                "aquaculture_pen_net": "net_inspection",
                "aquaculture_pen_slack": "net_inspection",
                "aquaculture_pen_inside": "mort_recovery",
                "aquaculture_pen_escape": "escape",
            }[key])

    def test_billow_zone_is_the_lee_east_arc(self):
        # Current toward east (90°): lee face is +E. Clock 3 is due east of the pen centre.
        self.assertTrue(c2.in_billow_zone([24.0, 20.0, 7.0]))
        self.assertAlmostEqual(c2.clock_on_pen([24.0, 18.0, 7.0]), 3.0, delta=0.2)
        self.assertFalse(c2.in_billow_zone([6.0, 0.0, 7.0]))  # west / hole side
        self.assertFalse(c2.in_billow_zone([42.0, 0.0, 7.0]))  # north


def net_radius(sc, bearing_deg, depth):
    """Radius where the pen wall (net panels only) sits along one bearing, found by marching outward to it."""
    nets = [ob for ob in sc.obstacles if ob.kind == "pen_net" and str(ob.name).startswith("pen-net-")]
    angle = math.radians(bearing_deg)
    radius = 15.0
    while radius < 25.0:
        point = np.array([24.0 + radius * math.cos(angle), radius * math.sin(angle), depth])
        if min(ob.sdf(point)[0] for ob in nets) <= 0.0:
            return radius
        radius += 0.01
    return radius


class Chapter2BillowTests(unittest.TestCase):
    """C2-1: the C2-1 launch site bows the downstream (east) wall outward; frame, sinker and west wall stay put."""

    def setUp(self):
        self.net = build("aquaculture_pen_net", 1)
        self.slack = build("aquaculture_pen_slack", 1)

    def test_lee_wall_bellies_out_at_mid_depth(self):
        bowed = net_radius(self.net, 90.0, 8.0) - net_radius(self.slack, 90.0, 8.0)
        self.assertAlmostEqual(bowed, c2.BILLOW_PEAK_M, delta=0.15)
        self.assertEqual(self.net.summary()["aquaculture"]["chapter2"]["mission"], "net_inspection")

    def test_frame_sinker_and_upstream_wall_do_not_move(self):
        for bearing, depth in ((90.0, 0.3), (90.0, 15.7), (270.0, 8.0), (0.0, 8.0)):
            moved = net_radius(self.net, bearing, depth) - net_radius(self.slack, bearing, depth)
            self.assertLess(abs(moved), 0.25, (bearing, depth, moved))
        kinds = {ob.kind for ob in self.net.obstacles} - {"pen_net"}
        self.assertEqual(kinds, {ob.kind for ob in self.slack.obstacles} - {"pen_net"})

    def test_the_usual_lap_radius_is_tight_on_the_lee_face(self):
        lap = np.array([24.0, 19.6, 8.0])
        clear_slack = min(ob.sdf(lap)[0] for ob in self.slack.obstacles)
        clear_net = min(ob.sdf(lap)[0] for ob in self.net.obstacles)
        self.assertGreater(clear_slack, 1.2)
        self.assertLess(clear_net, 0.5)

    def test_bowed_net_keeps_its_snag_hold(self):
        slices = [ob for ob in self.net.obstacles if "-b" in str(ob.name) and ob.kind == "pen_net"]
        self.assertGreaterEqual(len(slices), c2.BILLOW_SLICES * 10)
        self.assertTrue(all(ob.snag_hold for ob in slices))


class Chapter2NetSnagTests(unittest.TestCase):
    """C2-1: flying the outer inspection arc with the lee current hooks the tether on the net."""

    PEN_ITEMS = ("pen-net-", "pen-sinker", "pen-mooring")
    INNER_M = 18.8   # just off the net (radius 18 m), outside the lee billow
    # The same line along the lee face (0.7 m off the billowed net): with the maker's side thrust and drag on the whole
    # speed the vehicle runs 0.3 m wide of its waypoints on this arc, so they lie that much closer.
    LEE_M = 18.5
    OUTER_M = 20.5   # stand-off for the way back
    LAP_DEG = (165, 150, 135, 120)
    LEE_DEG = (105, 90, 75, 60, 50, 42, 35, 28, 20)
    BACK_DEG = (30, 45, 60, 75, 90, 105, 120, 135, 150, 165, 180, 195)

    @staticmethod
    def waypoint(sim, degrees, radius):
        """A point on the arc at ``degrees`` from +x round the pen centre, ``radius`` off the unbillowed net."""
        angle = math.radians(degrees)
        radius += c2.billow_offset(angle, sim.vehicle.s.pos[2])
        return 24.0 + radius * math.cos(angle), radius * math.sin(angle)

    def fly_arc(self, sim, degrees, radius, until):
        """Fly the waypoints in turn; True as soon as ``until`` holds."""
        for step in degrees:
            target = self.waypoint(sim, step, radius)

            def stop(target=target):
                return until() or float(np.hypot(*(sim.vehicle.s.pos[:2] - target))) < 1.0

            if fly_to(sim, target, 30.0, speed=0.45, until=stop) and until():
                return True
        return False

    def lap(self, seed):
        sim = Simulator("aquaculture_pen_net", seed=seed)
        release = math.radians(sim.tether.snags.p.release_angle_deg)
        sticks(sim, 1.0)
        held = {"hook": None, "since": None}

        def caught():
            # Caught means wound round a pen item and loaded: a touch, a hairpin on a flat panel or a hook
            # already counting down to release is not a catch.
            wound = [hook for hook in sim.tether.snags.hooks if hook.wound and hook.slack_clock == 0.0]
            hook = wound[0] if wound else None
            if hook is not held["hook"]:
                held["hook"], held["since"] = hook, sim.t
                return False
            return hook is not None and sim.t - held["since"] >= 0.6

        # South outer, then north along the lee (east) face and its billow, hugging the net.
        self.assertTrue(self.fly_arc(sim, self.LAP_DEG, self.INNER_M, caught)
                        or self.fly_arc(sim, self.LEE_DEG, self.LEE_M, caught),
                        "seed %d: the tether winds round a pen item on the outer lap" % seed)
        hook = held["hook"]
        self.assertTrue(hook.name.startswith(self.PEN_ITEMS), hook.name)

        # Hands off: while it is wound the hook holds (same expectation as the cold open).
        def let_go():
            return hook not in sim.tether.snags.hooks

        self.assertFalse(sticks(sim, 8.0, until=let_go), "seed %d: the hook holds hands off" % seed)

        # Back out the way it came, at a stand-off: the hook frees only once the pilot has gone back past
        # the snag point and the cable has unwound.
        last = {"wrap": hook.wrap, "gland": None}

        def freed():
            if hook in sim.tether.snags.hooks:
                last["wrap"] = hook.wrap
                last["gland"] = sim.tether.x[-1].copy()
                return False
            return True

        here = math.degrees(math.atan2(sim.vehicle.s.pos[1], sim.vehicle.s.pos[0] - 24.0))
        route = (here,) + tuple(step for step in self.BACK_DEG if step > here)
        self.assertTrue(self.fly_arc(sim, route, self.OUTER_M, freed),
                        "seed %d: backing out the way it came frees the hook" % seed)
        self.assertLess(last["wrap"], release, "seed %d: freed only once unwound" % seed)
        if hook.approach is not None:
            self.assertLess(float(np.dot(last["gland"] - hook.target, hook.approach)), 0.0,
                            "seed %d: freed only once the vehicle is back past the snag" % seed)

    def test_outer_lap_hooks_a_pen_net(self):
        for seed in range(1, 8):
            with self.subTest(seed=seed):
                self.lap(seed)


class Chapter2SiltTests(unittest.TestCase):
    """C2-2: take-off thrust near the morts silts out the onboard camera (incident_silt pattern)."""

    def fly(self, channel, value, seconds):
        sim = Simulator("aquaculture_pen_inside", seed=1)
        sim.rc_physical.rc_lock = 0
        bed = sim.world.seabed_depth
        sim.vehicle.s.pos[:] = [13.0, -3.0, bed - 0.45]
        sim.vehicle.s.vel[:] = 0
        setattr(sim.rc_physical, channel, value)
        worst = sim.camera_turbidity()["visibility_m"]
        for _ in range(int(seconds / 0.01)):
            sim.step(0.01)
            worst = min(worst, sim.camera_turbidity()["visibility_m"])
        return sim, worst

    def test_inside_variant_is_a_fluff_net_floor(self):
        sim = Simulator("aquaculture_pen_inside", seed=1)
        self.assertEqual(sim.world.seabed_depth, c2.INSIDE_SEABED)
        self.assertEqual(sim.world.silt_field.seabed_type, "fluff")
        self.assertFalse(any(str(o.name).startswith("pen-floor-") for o in sim.scenario.obstacles))

    def test_take_off_thrust_near_morts_silts_out(self):
        sim, idle = self.fly("left_wave", 1500, 1.0)
        self.assertGreater(idle, 1.5)
        sim, worst = self.fly("left_wave", 1900, 1.0)
        self.assertLess(worst, 1.5)
        self.assertGreater(sim.world.silt_field.emitted, 0.01)


    def test_falcon_set_down_by_a_mort_then_take_off_silts_out(self):
        # The mission vehicle settles its skids beside mort-1 to pick it, then lifts off at full up.
        sim = Simulator("aquaculture_pen_inside", seed=1, model_id="falcon")
        sim.rc_physical.rc_lock = 0
        sim.vehicle.s.pos[:] = [12.6, -2.0, sim.world.seabed_depth - 1.0]
        sim.vehicle.s.vel[:] = 0
        sim.rc_physical.left_wave = 1300
        for _ in range(300):
            sim.step(0.01)
        self.assertGreater(sim.vehicle.s.pos[2], sim.world.seabed_depth - 0.8)
        sim.rc_physical.left_wave = 1950
        worst = sim.camera_turbidity()["visibility_m"]
        for _ in range(300):
            sim.step(0.01)
            worst = min(worst, sim.camera_turbidity()["visibility_m"])
        self.assertLess(worst, 2.5)

class Chapter2EscapeTests(unittest.TestCase):
    """C2-3: escape hole metadata and school soft bounds toward the priority tear."""

    def test_escape_hole_and_window(self):
        sim = Simulator("aquaculture_pen_escape", seed=1)
        aqua = sim.scenario.summary()["aquaculture"]
        self.assertTrue(aqua["escape"]["priority"])
        self.assertEqual(aqua["escape"]["window_s"], c2.ESCAPE_WINDOW_S)
        self.assertIsNotNone(sim.world.escape_hole)
        self.assertAlmostEqual(sim.world.escape_hole[0], aqua["escape"]["truth"]["pos"][0], places=4)

    def test_escape_launch_streams_the_tether_clear_of_the_net(self):
        import json
        from pathlib import Path
        from qysim.aquaculture import CENTER, RADIUS
        sc = build("aquaculture_pen_escape", 0)
        # Inside the mooring grid (its south rope runs along north = 0) and off the net.
        for point in (sc.start_pos, sc.spool_pos):
            self.assertGreater(point[0], 0.5)
            self.assertGreater(math.hypot(point[0] - CENTER[0], point[1] - CENTER[1]), RADIUS + 4)
        # Upstream (west) of the breach: the east-setting current carries the tether along the south face.
        self.assertLess(sc.spool_pos[1], 0.)
        contracts = json.loads((Path(__file__).resolve().parents[1] / "viewer/career/contracts.json").read_text())
        order = next(c for c in contracts["contracts"] if c["id"] == "c2_escape_event")
        recover = next(d for d in order["deliverables"] if d["id"] == "recover")
        self.assertLessEqual(math.dist(recover["point"][:2], sc.start_pos[:2]), recover["radius"])
        sim = Simulator("aquaculture_pen_escape", seed=1)
        sim.rc_physical.rc_lock = 0
        for _ in range(3000):
            sim.step(0.01)
        self.assertEqual(sim.viewer_state()["tether"]["snags"], [])

    def test_schools_are_drawn_toward_the_hole(self):
        sim = Simulator("aquaculture_pen_escape", seed=1)
        hole = np.asarray(sim.world.escape_hole, float)
        pens = [school for school in sim.world.fish_schools if school.get("pen")]
        self.assertGreaterEqual(len(pens), 4)
        before = [float(np.linalg.norm(school["pos"][:2] - hole[:2])) for school in pens]
        for _ in range(800):
            sim.step(0.01)
        after = [float(np.linalg.norm(school["pos"][:2] - hole[:2])) for school in pens]
        # Soft attractor: at least half the pen schools end closer to the tear than they started.
        closer = sum(1 for a, b in zip(after, before) if a < b - 0.2)
        self.assertGreaterEqual(closer, max(1, len(pens) // 2), (before, after))


if __name__ == "__main__":
    unittest.main()
