"""Training station-keep that holds position when the DVL has no bottom lock."""
import unittest

import numpy as np

from qysim.engine import Simulator


def fly(sim, seconds):
    steps = int(seconds / sim.dt)
    for _ in range(steps):
        sim.step()


class TestHoldWithoutDvl(unittest.TestCase):
    def test_first_flight_stays_still_without_bottom_lock(self):
        sim = Simulator("open_water", 1)
        sim.sensors.set_fault("dvl", 1.0)
        sim.apply_viewer_rc({"assist": 0, "rc_lock": 0, "hold_without_dvl": 1})
        origin = sim.vehicle.s.pos.copy()
        fly(sim, 8.0)
        state = sim.viewer_state()
        drift = float(np.linalg.norm(sim.vehicle.s.pos - origin))
        self.assertEqual(state["sensors"]["dvl"]["status"], "lost")
        self.assertEqual(state["assist"]["level"], 0)
        self.assertTrue(state["assist"]["holding"])
        self.assertLess(drift, 0.25)

    def test_pool_first_flight_stays_still(self):
        sim = Simulator("tutorial_pool", 1)
        sim.apply_viewer_rc({"assist": 0, "rc_lock": 0, "hold_without_dvl": 1})
        origin = sim.vehicle.s.pos.copy()
        fly(sim, 5.0)
        drift = float(np.linalg.norm(sim.vehicle.s.pos - origin))
        self.assertLess(drift, 0.15)

    def test_omitted_field_drifts_when_the_lock_is_lost(self):
        sim = Simulator("open_water", 1)
        sim.sensors.set_fault("dvl", 1.0)
        sim.apply_viewer_rc({"assist": 2, "rc_lock": 0})
        origin = sim.vehicle.s.pos.copy()
        fly(sim, 5.0)
        drift = float(np.linalg.norm(sim.vehicle.s.pos[:2] - origin[:2]))
        state = sim.viewer_state()
        self.assertFalse(sim.hold_without_dvl)
        self.assertEqual(state["sensors"]["dvl"]["status"], "lost")
        self.assertEqual(state["assist"]["level"], 0)
        self.assertFalse(state["assist"]["holding"])
        self.assertGreater(drift, 0.2)

    def test_position_assist_survives_a_lost_lock(self):
        sim = Simulator("open_water", 1)
        sim.sensors.set_fault("dvl", 1.0)
        sim.apply_viewer_rc({"assist": 2, "rc_lock": 0, "hold_without_dvl": 1})
        origin = sim.vehicle.s.pos.copy()
        fly(sim, 6.0)
        state = sim.viewer_state()
        drift = float(np.linalg.norm(sim.vehicle.s.pos - origin))
        self.assertEqual(state["assist"]["level"], 2)
        self.assertTrue(state["assist"]["holding"])
        self.assertLess(drift, 0.25)

    def test_pool_without_the_option_rises(self):
        sim = Simulator("tutorial_pool", 1)
        sim.apply_viewer_rc({"assist": 0, "rc_lock": 0})
        start = float(sim.vehicle.s.pos[2])
        fly(sim, 4.0)
        self.assertFalse(sim.hold_without_dvl)
        self.assertLess(float(sim.vehicle.s.pos[2]), start - 0.05)

    def test_partial_packet_keeps_the_flag_and_a_full_packet_clears_it(self):
        from qysim.server import SimHost

        host = SimHost(Simulator("tutorial_pool", 1))
        host.qirc_enabled = True
        previous = {}
        packet = {"type": "rc", "rc": {"hold_without_dvl": 1, "rc_lock": 0, "assist": 0}}
        host.handle_viewer(packet, button_values=previous)
        host.handle_viewer(packet, button_values=previous)
        self.assertTrue(host.sim.hold_without_dvl)
        host.handle_viewer({"type": "rc", "rc": {"rc_lock": 0, "assist": 0}}, button_values=previous)
        self.assertFalse(host.sim.hold_without_dvl)
        host.sim.apply_viewer_rc({"hold_without_dvl": 1}, partial=True)
        host.sim.apply_viewer_rc({"right_ud": 1600}, partial=True)
        self.assertTrue(host.sim.hold_without_dvl)
        host.sim.apply_viewer_rc({"right_ud": 1500})
        self.assertFalse(host.sim.hold_without_dvl)


if __name__ == "__main__":
    unittest.main()
