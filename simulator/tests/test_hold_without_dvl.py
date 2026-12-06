"""Training hold: a first flight stays put, and position keeping survives loss of bottom lock."""
import unittest

import numpy as np

from qysim.controller import FlightController
from qysim.engine import Simulator
from qysim.physics import Vehicle


def arm(sim, assist=0, hold=True, lock=0):
    sim.rc_physical.rc_lock = lock
    sim.rc_physical.assist = assist
    sim.rc_physical.keep_depth = 0
    sim.rc_physical.hold_without_dvl = hold


def run(sim, seconds):
    for _ in range(int(seconds / sim.dt)):
        sim.step()


def calm(sim):
    for layer in ("surface_kn", "mid_kn", "bottom_kn"):
        setattr(sim.world.current, layer, 0.0)
    sim.world.current.turbulence = 0.0


class HoldWithoutDvlTests(unittest.TestCase):
    def test_loss_of_lock_still_drops_to_manual_when_the_option_is_off(self):
        vehicle = Vehicle()
        vehicle.s.pos[2] = 20
        controller = FlightController(vehicle)
        controller.update(0.01, {}, "A", False, False, assist=2, dvl_valid=False)
        self.assertEqual(controller.assist_state()["level"], 0)
        self.assertFalse(controller.assist_state()["holding"])
        self.assertNotIn("hold_without_dvl", controller.assist_state())

    def test_locked_first_flight_does_not_drift(self):
        sim = Simulator("tutorial_pool", 1)
        start = sim.vehicle.s.pos.copy()
        arm(sim, lock=1)
        run(sim, 4)
        np.testing.assert_allclose(sim.vehicle.s.pos, start, atol=1e-9)
        self.assertEqual(float(np.linalg.norm(sim.vehicle.s.vel)), 0.0)

    def test_unlocked_first_flight_stays_still_until_the_pilot_flies(self):
        held = Simulator("open_water", 1)
        loose = Simulator("open_water", 1)
        arm(held, hold=True)
        arm(loose, hold=False)
        start = held.vehicle.s.pos.copy()
        run(held, 6)
        run(loose, 6)
        held_move = float(np.linalg.norm(held.vehicle.s.pos - start))
        loose_move = float(np.linalg.norm(loose.vehicle.s.pos - start))
        self.assertLess(held_move, 0.2)
        self.assertGreater(loose_move, 0.4)
        self.assertTrue(held.controller.assist_state()["holding"])
        self.assertTrue(held.controller.assist_state()["hold_without_dvl"])
        self.assertEqual(held.controller.assist_state()["level"], 0)

    def test_after_the_pilot_flies_a_locked_dvl_still_lets_depth_change(self):
        sim = Simulator("tutorial_pool", 1)
        arm(sim, hold=True)
        sim.rc_physical.set_channel("right_ud", 1700)
        while sim.vehicle.s.pos[0] <= 2.5 and sim.t < 20:
            sim.step()
        self.assertTrue(sim.controller.training_flown)
        sim.rc_physical.set_channel("right_ud", 1500)
        depth = float(sim.vehicle.s.pos[2])
        released = sim.t
        while sim.t - released < 15:
            sim.step()
            if abs(float(sim.vehicle.s.pos[2]) - depth) > 0.18:
                break
        self.assertGreater(abs(float(sim.vehicle.s.pos[2]) - depth), 0.18)
        self.assertLess(sim.t - released, 15)
        self.assertFalse(sim.controller.assist_state()["holding"])

    def test_no_bottom_lock_holds_position_in_a_current(self):
        sim = Simulator("open_water", 3)
        calm(sim)
        for layer in ("surface_kn", "mid_kn", "bottom_kn"):
            setattr(sim.world.current, layer, 0.5)
        arm(sim, assist=2, hold=True)
        sim.sensors.set_fault("dvl", 1.0)
        run(sim, 0.5)
        start = sim.vehicle.s.pos.copy()
        run(sim, 4)
        drift = float(np.linalg.norm(sim.vehicle.s.pos - start))
        state = sim.viewer_state()
        self.assertEqual(state["sensors"]["dvl"]["status"], "lost")
        self.assertEqual(state["assist"]["level"], 2)
        self.assertTrue(state["assist"]["holding"])
        self.assertTrue(state["assist"]["hold_without_dvl"])
        self.assertLess(drift, 0.25)

    def test_full_packet_omits_the_flag_and_a_bad_value_does_not_reject(self):
        from qysim.server import SimHost

        sim = Simulator("open_water", 1)
        sim.apply_viewer_rc({"assist": 0, "hold_without_dvl": 1})
        self.assertTrue(sim.rc_physical.hold_without_dvl)
        sim.apply_viewer_rc({"assist": 0})
        self.assertFalse(sim.rc_physical.hold_without_dvl)
        sim.apply_viewer_rc({"hold_without_dvl": 1})
        sim.apply_viewer_rc({"right_ud": 1600}, partial=True)
        self.assertTrue(sim.rc_physical.hold_without_dvl)
        host = SimHost(sim)
        reply = host.handle_viewer({
            "type": "rc",
            "rc": {"right_ud": 1600, "hold_without_dvl": "yes", "assist": 0},
        })
        self.assertIsNone(reply)
        self.assertFalse(host.sim.rc_physical.hold_without_dvl)


if __name__ == "__main__":
    unittest.main()
