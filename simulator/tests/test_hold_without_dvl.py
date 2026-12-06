"""Training hold: stay on station when the DVL has no bottom lock.

Omitted, the host still falls back to manual and drifts. The viewer's real preset
sends the option so a first flight stays still.
"""
import unittest

import numpy as np

from qysim.controller import FlightController
from qysim.engine import Simulator
from qysim.physics import Vehicle
from qysim.server import SimHost


def _drift(vehicle, origin):
    return float(np.linalg.norm(vehicle.s.pos[:2] - origin[:2]))


class TestHoldWithoutDvl(unittest.TestCase):
    def test_manual_with_a_lock_ignores_the_option(self):
        vehicle = Vehicle()
        vehicle.s.pos[2] = 20
        left = FlightController(vehicle)
        right = FlightController(vehicle)
        command = {"surge": 0.4, "sway": -0.2}
        for _ in range(20):
            motors = left.update(0.01, command, "A", False, False, assist=0, dvl_valid=True,
                                 hold_without_dvl=True)
            other = right.update(0.01, command, "A", False, False, assist=0, dvl_valid=True,
                                 hold_without_dvl=False)
            np.testing.assert_array_equal(motors, other)
        self.assertFalse(left.assist_state()["holding"])
        self.assertEqual(left.assist_state()["level"], 0)
        self.assertTrue(left.assist_state()["hold_without_dvl"])

    def test_centered_sticks_hold_on_truth_when_the_estimate_is_frozen(self):
        vehicle = Vehicle()
        vehicle.s.pos[2] = 20
        vehicle.current_ned = np.array([0.5 * 0.514444, 0.0, 0.0])
        origin = vehicle.s.pos.copy()
        controller = FlightController(vehicle)
        frozen = type("Frame", (), {})()
        frozen.q = vehicle.s.q.copy()
        frozen.pos = vehicle.s.pos.copy()
        frozen.vel_world = np.zeros(3)
        frozen.depth = 20.0
        frozen.vz = 0.0
        for _ in range(800):
            frozen.q = vehicle.s.q.copy()
            frozen.depth = float(vehicle.s.pos[2])
            motors = controller.update(
                0.01, {}, "A", False, True, assist=0, dvl_valid=False,
                measured=frozen, hold_without_dvl=True)
            vehicle.step(0.01, motors)
        self.assertLess(_drift(vehicle, origin), 0.2)
        self.assertTrue(controller.assist_state()["holding"])
        self.assertEqual(controller.assist_state()["level"], 0)

    def test_a_translation_stick_leaves_the_training_hold(self):
        vehicle = Vehicle()
        vehicle.s.pos[2] = 20
        controller = FlightController(vehicle)
        controller.update(0.01, {}, "A", False, False, assist=0, dvl_valid=False, hold_without_dvl=True)
        self.assertTrue(controller.assist_state()["holding"])
        controller.update(
            0.01, {"surge": 0.5}, "A", False, False, assist=0, dvl_valid=False, hold_without_dvl=True)
        self.assertFalse(controller.assist_state()["holding"])
        self.assertEqual(controller.assist_state()["level"], 0)

    def test_requested_position_assist_keeps_its_level_without_a_lock(self):
        vehicle = Vehicle()
        vehicle.s.pos[2] = 20
        vehicle.current_ned = np.array([0.0, 0.5 * 0.514444, 0.0])
        origin = vehicle.s.pos.copy()
        controller = FlightController(vehicle)
        for _ in range(800):
            motors = controller.update(
                0.01, {}, "A", False, False, assist=2, dvl_valid=False, hold_without_dvl=True)
            vehicle.step(0.01, motors)
        self.assertLess(_drift(vehicle, origin), 0.2)
        state = controller.assist_state()
        self.assertEqual(state["level"], 2)
        self.assertTrue(state["holding"])
        self.assertTrue(state["hold_without_dvl"])

    def test_without_the_option_a_lost_lock_still_drifts(self):
        held = self._open_water(True)
        lost = self._open_water(False)
        self.assertLess(held["drift"], 0.25)
        self.assertTrue(held["holding"])
        self.assertEqual(held["level"], 0)
        self.assertGreater(lost["drift"], 0.3)
        self.assertFalse(lost["holding"])
        self.assertEqual(lost["level"], 0)

    def _open_water(self, hold):
        sim = Simulator("open_water", 3)
        for layer in ("surface_kn", "mid_kn", "bottom_kn"):
            setattr(sim.world.current, layer, 0.5)
        sim.apply_viewer_rc({
            "assist": 0,
            "rc_lock": 0,
            "keep_depth": 1,
            "hold_without_dvl": 1 if hold else 0,
        })
        sim.sensors.set_fault("dvl", 1.0)
        for _ in range(200):
            sim.step()
        self.assertEqual(sim.viewer_state()["sensors"]["dvl"]["status"], "lost")
        origin = sim.vehicle.s.pos.copy()
        for _ in range(300):
            sim.step()
        state = sim.viewer_state()["assist"]
        return {
            "drift": _drift(sim.vehicle, origin),
            "holding": state["holding"],
            "level": state["level"],
        }

    def test_packet_defaults_and_partial_updates(self):
        host = SimHost(Simulator())
        host.handle_viewer({"type": "rc", "rc": {"assist": 2, "rc_lock": 0}})
        self.assertFalse(host.sim.rc_physical.hold_without_dvl)
        self.assertFalse(host.sim.viewer_state()["assist"]["hold_without_dvl"])
        host.handle_viewer({"type": "rc", "rc": {"hold_without_dvl": 1}})
        self.assertTrue(host.sim.rc_physical.hold_without_dvl)
        host.handle_viewer({"type": "rc", "rc": {"right_ud": 1600}}, controller_bridge=True)
        self.assertTrue(host.sim.rc_physical.hold_without_dvl)
        host.handle_viewer({"type": "rc", "rc": {"hold_without_dvl": True}})
        self.assertTrue(host.sim.rc_physical.hold_without_dvl)
        host.handle_viewer({"type": "rc", "rc": {"hold_without_dvl": 5, "right_ud": 1500}})
        self.assertFalse(host.sim.rc_physical.hold_without_dvl)
        host.handle_viewer({"type": "rc", "rc": {"hold_without_dvl": 1}})
        host.handle_viewer({"type": "rc", "rc": {"right_ud": 1500}})
        self.assertFalse(host.sim.rc_physical.hold_without_dvl)


if __name__ == "__main__":
    unittest.main()
