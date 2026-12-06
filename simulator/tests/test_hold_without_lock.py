"""Training hold: stay put when the DVL has no bottom lock, and drift again when the option is off."""
import unittest

import numpy as np

from qysim.controller import FlightController
from qysim.engine import Simulator
from qysim.physics import Vehicle
from qysim.server import SimHost


def _frozen(vehicle):
    return type("Measured", (), {
        "q": vehicle.s.q.copy(),
        "vel_world": np.zeros(3),
        "pos": vehicle.s.pos.copy(),
    })()


def _fly(controller, vehicle, steps, **kwargs):
    measured = kwargs.pop("measured", None)
    for _ in range(steps):
        motors = controller.update(0.01, kwargs.get("cmd", {}), "A", False, False,
                                   assist=kwargs.get("assist", 0), dvl_valid=kwargs.get("dvl_valid", False),
                                   measured=measured, hold_without_lock=kwargs.get("hold", False))
        vehicle.step(0.01, motors)


class HoldWithoutLockTests(unittest.TestCase):
    def _vehicle(self):
        vehicle = Vehicle()
        vehicle.s.pos[2] = 20
        vehicle.current_ned = np.array([0.25, 0.0, 0.0])
        return vehicle

    def test_manual_flight_holds_on_truth_when_the_log_is_lost(self):
        vehicle = self._vehicle()
        origin = vehicle.s.pos.copy()
        controller = FlightController(vehicle)
        measured = _frozen(vehicle)
        _fly(controller, vehicle, 500, measured=measured, hold=True)
        drift = float(np.linalg.norm(vehicle.s.pos[:2] - origin[:2]))
        self.assertLess(drift, 0.2)
        self.assertTrue(controller.assist_state()["holding"])
        self.assertEqual(controller.assist_state()["level"], 0)
        self.assertTrue(controller.assist_state()["hold_without_lock"])

    def test_the_same_loss_drifts_when_the_option_is_off(self):
        vehicle = self._vehicle()
        origin = vehicle.s.pos.copy()
        controller = FlightController(vehicle)
        _fly(controller, vehicle, 500, hold=False)
        drift = float(np.linalg.norm(vehicle.s.pos[:2] - origin[:2]))
        self.assertGreater(drift, 0.3)
        self.assertFalse(controller.assist_state()["holding"])
        self.assertNotIn("hold_without_lock", controller.assist_state())

    def test_bottom_lock_still_lets_manual_flight_drift(self):
        vehicle = self._vehicle()
        origin = vehicle.s.pos.copy()
        controller = FlightController(vehicle)
        _fly(controller, vehicle, 500, dvl_valid=True, hold=True)
        drift = float(np.linalg.norm(vehicle.s.pos[:2] - origin[:2]))
        self.assertGreater(drift, 0.3)
        self.assertFalse(controller.assist_state()["holding"])

    def test_a_translation_stick_releases_the_hold(self):
        vehicle = self._vehicle()
        controller = FlightController(vehicle)
        _fly(controller, vehicle, 50, hold=True)
        self.assertTrue(controller.assist_state()["holding"])
        controller.update(0.01, {"surge": 0.6}, "A", False, False, assist=0,
                          dvl_valid=False, hold_without_lock=True)
        self.assertFalse(controller.assist_state()["holding"])

    def test_position_assist_keeps_its_level_without_bottom_lock(self):
        vehicle = self._vehicle()
        origin = vehicle.s.pos.copy()
        controller = FlightController(vehicle)
        measured = _frozen(vehicle)
        _fly(controller, vehicle, 400, assist=2, measured=measured, hold=True)
        drift = float(np.linalg.norm(vehicle.s.pos[:2] - origin[:2]))
        self.assertLess(drift, 0.2)
        self.assertEqual(controller.assist_state()["level"], 2)
        self.assertTrue(controller.assist_state()["holding"])

    def test_packet_defaults_and_a_faulted_dive(self):
        host = SimHost(Simulator())
        host.handle_viewer({"type": "rc", "rc": {"right_ud": 1600}})
        self.assertFalse(host.sim.hold_without_lock)
        host.handle_viewer({"type": "rc", "rc": {"hold_without_lock": True, "assist": 0}})
        self.assertTrue(host.sim.hold_without_lock)
        host.handle_viewer({"type": "rc", "rc": {"hold_without_lock": "yes", "right_ud": 1500}})
        self.assertFalse(host.sim.hold_without_lock)
        host.handle_viewer({"type": "rc", "rc": {"hold_without_lock": 1}})
        self.assertTrue(host.sim.hold_without_lock)
        host.handle_viewer({"type": "rc", "rc": {"right_ud": 1500}}, controller_bridge=True)
        self.assertTrue(host.sim.hold_without_lock)

        sim = Simulator("open_water", 4)
        for layer in ("surface_kn", "mid_kn", "bottom_kn"):
            setattr(sim.world.current, layer, 0.6)
        sim.sensors.set_fault("dvl", 1.0)
        sim.hold_without_lock = True
        sim.rc_physical.rc_lock = 0
        sim.rc_physical.keep_depth = 1
        origin = sim.vehicle.s.pos.copy()
        for _ in range(400):
            sim.step()
        drift = float(np.linalg.norm(sim.vehicle.s.pos[:2] - origin[:2]))
        self.assertEqual(sim.viewer_state()["sensors"]["dvl"]["status"], "lost")
        self.assertLess(drift, 0.25)
        self.assertTrue(sim.controller.assist_state()["holding"])
        self.assertEqual(sim.controller.assist_state()["level"], 0)


if __name__ == "__main__":
    unittest.main()
