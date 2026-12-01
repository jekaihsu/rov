"""Optional assisted start point: only the spawn point moves; locked, procedure-free vehicles only."""
import math
import unittest

import numpy as np

from qysim.engine import Simulator
from qysim.physics import q_rot
from qysim.server import SimHost
from qysim.start_point import SCENARIOS, apply_near_target_start, near_target_pose

# The onboard camera in viewer/app.js: 55° vertical, 16:9, body FRD mount from the vehicle definition.
_VERTICAL_FOV = math.radians(55)
_HORIZONTAL_FOV = 2 * math.atan(math.tan(_VERTICAL_FOV / 2) * 16 / 9)
_CAMERA_BODY = np.array([0.39, 0.0, -0.03])


def heading_error(left, right):
    return abs((left - right + 180.0) % 360.0 - 180.0)


def onboard_hits(sim, max_range):
    """Names and world points the onboard frame reaches within ``max_range`` (a 5×7 ray fan)."""
    state = sim.vehicle.s
    origin = state.pos + q_rot(state.q, _CAMERA_BODY)
    hits = []
    for vertical in np.linspace(-0.85, 0.85, 5):
        for horizontal in np.linspace(-0.85, 0.85, 7):
            body = np.array([
                1.0,
                math.tan(horizontal * _HORIZONTAL_FOV / 2),
                math.tan(vertical * _VERTICAL_FOV / 2),
            ])
            direction = q_rot(state.q, body / np.linalg.norm(body))
            travelled = 0.0
            while travelled < max_range:
                point = origin + direction * travelled
                distance, _, name = sim.world.sdf(point)
                if distance < 0.08:
                    hits.append((name, point.copy()))
                    break
                travelled += max(0.1, min(float(distance) * 0.9, 1.2))
    return hits


def loaded(key):
    sim = Simulator()
    sim.load_scenario(key, 42)
    return sim


class NearTargetStartTest(unittest.TestCase):
    def test_every_listed_scenario_offers_a_clear_point_in_front_of_its_work(self):
        for key in SCENARIOS:
            with self.subTest(key=key):
                sim = loaded(key)
                pose = near_target_pose(sim)
                self.assertIsNotNone(pose)
                point = np.asarray(pose["pos"])
                self.assertGreaterEqual(sim.world.depth_at(point) - point[2], 2.5 - 1e-6)
                self.assertGreater(sim.world.sdf(point)[0], 1.5)
                start = np.asarray(sim.scenario.start_pos, float)
                goal = np.asarray(next(o.point for o in sim.scenario.objectives if o.point is not None), float)
                self.assertLess(np.linalg.norm(goal - point), np.linalg.norm(goal - start))

    def test_spawn_pitch_and_heading_reach_the_onboard_state(self):
        for key in ("hull_inspection", "wreck_survey", "aquaculture_pen", "aquaculture_pen_inside"):
            with self.subTest(key=key):
                sim = loaded(key)
                state = sim.viewer_state()
                np.testing.assert_allclose(state["pos"], sim.scenario.start_pos)
                self.assertAlmostEqual(state["euler"][1], sim.scenario.start_pitch_deg, places=1)
                self.assertAlmostEqual(state["euler"][2], sim.scenario.start_heading_deg % 360, places=1)
                if not sim.scenario.start_depth_hold:
                    continue
                # The viewer frees the motors with depth hold after the lock latch. Twelve seconds later the
                # framing attitude is still the one the onboard camera is flying, and the subject is in it.
                sim.rc_physical.rc_lock = 0
                sim.rc_physical.keep_depth = 1
                for _ in range(int(round(12 / sim.dt))):
                    sim.step()
                state = sim.viewer_state()
                self.assertGreaterEqual(state["t"], 12)
                self.assertLess(abs(state["pos"][2] - sim.scenario.start_pos[2]), 0.35)
                self.assertAlmostEqual(state["depth_hold"], sim.scenario.start_pos[2], delta=0.05)
                self.assertAlmostEqual(state["euler"][1], sim.scenario.start_pitch_deg, delta=2.0)
                # A current leaves a few degrees of heading lag. Six degrees still faces the subject;
                # the ray fan below is what proves the subject is in the onboard frame.
                self.assertLess(heading_error(state["euler"][2], sim.scenario.start_heading_deg), 6.0)
                self.assertTrue(self._subject_in_frame(sim))

    def _subject_in_frame(self, sim):
        hits = onboard_hits(sim, sim.scenario.visibility_m)
        names = [name for name, _point in hits]
        if sim.scenario.key == "hull_inspection":
            side = any("船殼" in name and "bilge" not in name for name in names)
            keel = any("bilge keel" in name for name in names)
            return side and keel
        wreck = sim.scenario.obstacles[0]
        for name, point in hits:
            if name == "Chenjiao" and float(wreck.to_local(point[None, :])[0, 0]) > 14:
                return True
        return False

    def test_bow_camera_starts_in_free_water_with_a_slack_tether(self):
        for model in ("x1", "falcon"):
            with self.subTest(model=model):
                sim = Simulator("wreck_survey", 42, model_id=model)
                self.assertGreater(sim.world.sdf(sim.vehicle.s.pos)[0], 1.0)
                tether = sim.tether.state()
                self.assertFalse(tether["warn"])
                self.assertFalse(tether["broken"])

    def test_surface_starts_stay_where_the_scenario_puts_them(self):
        for key in ("tutorial_pool", "sonar_search", "incident_silt", "tether_untangle"):
            with self.subTest(key=key):
                self.assertIsNone(near_target_pose(loaded(key)))
                self.assertNotIn("near_start", loaded(key).world_description())

    def test_applying_moves_only_the_spawn_and_rebuilds_tether_and_sensors(self):
        sim = loaded("coral_reef")
        objectives = [o.as_dict() for o in sim.scenario.objectives]
        result = apply_near_target_start(sim)
        self.assertTrue(result["ok"])
        np.testing.assert_allclose(sim.vehicle.s.pos, result["start"]["pos"])
        self.assertAlmostEqual(math.degrees(sim.vehicle.euler[2]) % 360, result["start"]["heading"], places=3)
        self.assertEqual([o.as_dict() for o in sim.scenario.objectives], objectives)
        gland = sim.tether.x[-1]
        self.assertLess(np.linalg.norm(gland - sim.vehicle.s.pos), 1.0)
        self.assertAlmostEqual(sim.sensors.frame.depth, sim.vehicle.s.pos[2], delta=0.3)
        for _ in range(200):
            sim.step()
        self.assertLess(np.linalg.norm(sim.vehicle.s.pos - result["start"]["pos"]), 1.0)

    def test_refused_once_unlocked_or_inside_the_procedure(self):
        sim = loaded("coral_reef")
        sim.rc_physical.rc_lock = 0
        with self.assertRaises(ValueError):
            apply_near_target_start(sim)
        sim = loaded("coral_reef")
        sim.procedure.action({"action": "begin"})
        with self.assertRaises(ValueError):
            apply_near_target_start(sim)

    def test_server_message_and_world_field(self):
        server = SimHost(loaded("coral_reef"))
        world = server.sim.world_description()
        self.assertEqual(world["near_start"], near_target_pose(server.sim))
        reply = server.handle_viewer({"type": "start", "point": "near_target"})
        self.assertEqual(reply["type"], "start_result")
        self.assertTrue(reply["ok"])
        with self.assertRaises(ValueError):
            server.handle_viewer({"type": "start", "point": "seabed"})


if __name__ == "__main__":
    unittest.main()
