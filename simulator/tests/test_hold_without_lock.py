"""Training hold: centred sticks keep the vehicle still without DVL bottom lock.

The option is off unless a client opts in, so older packets still drift on lock loss.
"""
import unittest

import numpy as np

from qysim.engine import Simulator
from qysim.server import SimHost


def moved(sim, seconds):
    origin = sim.vehicle.s.pos.copy()
    steps = int(round(seconds / sim.dt))
    for _ in range(steps):
        sim.step()
    delta = sim.vehicle.s.pos - origin
    horizontal = float(np.linalg.norm(delta[:2]))
    vertical = abs(float(delta[2]))
    return horizontal, vertical


def unlock(sim, assist=0, hold=0):
    sim.rc_physical.rc_lock = 0
    sim.rc_physical.assist = assist
    sim.rc_physical.hold_without_lock = hold


class TestHoldWithoutLock(unittest.TestCase):
    def test_centred_real_flight_stays_still(self):
        sim = Simulator("open_water", 1)
        unlock(sim, assist=0, hold=1)
        horizontal, vertical = moved(sim, 6.0)
        state = sim.controller.assist_state()
        self.assertLess(horizontal, 0.2)
        self.assertLess(vertical, 0.2)
        self.assertTrue(state["holding"])
        self.assertTrue(state["training_hold"])
        self.assertEqual(state["level"], 0)

    def test_centred_real_flight_drifts_when_the_option_is_off(self):
        sim = Simulator("open_water", 1)
        unlock(sim, assist=0, hold=0)
        horizontal, _vertical = moved(sim, 6.0)
        self.assertGreater(horizontal, 0.3)
        self.assertNotIn("training_hold", sim.controller.assist_state())

    def test_manual_hold_survives_loss_of_bottom_lock(self):
        sim = Simulator("open_water", 1)
        unlock(sim, assist=0, hold=1)
        sim.sensors.set_fault("dvl", 1.0)
        horizontal, vertical = moved(sim, 6.0)
        self.assertEqual(sim.viewer_state()["sensors"]["dvl"]["status"], "lost")
        self.assertLess(horizontal, 0.2)
        self.assertLess(vertical, 0.2)
        self.assertTrue(sim.controller.assist_state()["holding"])
        self.assertEqual(sim.controller.assist_state()["level"], 0)

    def test_position_assist_holds_through_bottom_lock_loss(self):
        sim = Simulator("open_water", 1)
        for layer in ("surface_kn", "mid_kn", "bottom_kn"):
            setattr(sim.world.current, layer, 0.5)
        unlock(sim, assist=2, hold=1)
        sim.sensors.set_fault("dvl", 1.0)
        horizontal, vertical = moved(sim, 5.0)
        state = sim.controller.assist_state()
        self.assertEqual(sim.viewer_state()["sensors"]["dvl"]["status"], "lost")
        self.assertLess(horizontal, 0.25)
        self.assertLess(vertical, 0.2)
        self.assertEqual(state["level"], 2)
        self.assertTrue(state["holding"])
        self.assertTrue(state["training_hold"])

    def test_lock_loss_without_the_option_drops_to_manual(self):
        sim = Simulator("open_water", 1)
        unlock(sim, assist=2, hold=0)
        sim.sensors.set_fault("dvl", 1.0)
        for _ in range(50):
            sim.step()
        state = sim.controller.assist_state()
        self.assertEqual(state["level"], 0)
        self.assertFalse(state["holding"])
        self.assertNotIn("training_hold", state)

    def test_a_deflected_stick_still_commands_manual_thrust(self):
        sim = Simulator("open_water", 1)
        for layer in ("surface_kn", "mid_kn", "bottom_kn"):
            setattr(sim.world.current, layer, 0.0)
        sim.world.current.turbulence = 0.0
        unlock(sim, assist=0, hold=1)
        sim.rc_physical.set_channel("right_ud", 1800)
        origin = sim.vehicle.s.pos[0]
        for _ in range(300):
            sim.step()
        self.assertGreater(sim.vehicle.s.pos[0] - origin, 0.4)
        self.assertNotIn("training_hold", sim.controller.assist_state())

    def test_packet_omits_invalid_values_and_partial_updates_keep_the_flag(self):
        host = SimHost(Simulator())
        host.handle_viewer({"type": "rc", "rc": {"hold_without_lock": True, "rc_lock": 0}})
        self.assertEqual(host.sim.rc_physical.hold_without_lock, 1)
        host.handle_viewer({"type": "rc", "rc": {"right_ud": 1600}})
        self.assertEqual(host.sim.rc_physical.hold_without_lock, 0)
        self.assertEqual(host.sim.rc_physical.right_ud, 1600)
        reply = host.handle_viewer({"type": "rc", "rc": {"hold_without_lock": "yes", "assist": 2}})
        self.assertIsNone(reply)
        self.assertEqual(host.sim.rc_physical.hold_without_lock, 0)
        self.assertEqual(host.sim.rc_physical.assist, 2)
        host.handle_viewer({"type": "rc", "rc": {"hold_without_lock": 1, "profile": "cine"}})
        host.sim.apply_viewer_rc({"right_ud": 1500}, partial=True)
        self.assertEqual(host.sim.rc_physical.hold_without_lock, 1)
        self.assertEqual(host.sim.rc_physical.profile, "cine")
        self.assertEqual(host.sim.viewer_state()["rc"]["hold_without_lock"], 1)


if __name__ == "__main__":
    unittest.main()
