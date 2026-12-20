"""Independent load, wave, mooring and rigid-body checks of the moving support vessel."""
import math
import unittest

import numpy as np

from qysim.flow import AiryWave, wave_number
from qysim.physics import KNOT, q_rot
from qysim.vessel import (
    BEAM, FAIRLEAD_ARM, HEAVE_STIFFNESS, LENGTH, MAX_EXCURSION, MOORING_STIFFNESS, PITCH_STIFFNESS,
    SupportVessel, _wave_plane,
)
from qysim.world import World


def site():
    world = World(12.0)
    world.current.use_compiled = False
    return world


def northbound():
    return SupportVessel((-FAIRLEAD_ARM, 0, 0), (-20, 0, 5))


def advance(vessel, world, steps, line=(0, 0, 0), dt=0.01):
    for _ in range(steps):
        world.current.step_gust(dt)
        vessel.step(dt, world, line)


class SupportVesselTest(unittest.TestCase):
    def test_calm_reset_uses_fixed_spool_and_faces_away_from_start(self):
        world = site()
        start = np.array([4.5, -0.8, 1.0])
        home = np.array([4.5, -3.1, 0.0])
        boat = SupportVessel(home, start)
        initial = boat.as_dict()
        self.assertEqual(initial["heading_deg"], 270)
        np.testing.assert_allclose(boat.pos, [4.5, -3.1 - FAIRLEAD_ARM, 0])
        advance(boat, world, 50)
        self.assertEqual(boat.as_dict(), initial)
        np.testing.assert_array_equal(boat.spool, home)
        np.testing.assert_array_equal(boat.spool_velocity, np.zeros(3))
        self.assertEqual(SupportVessel(home, home).as_dict()["heading_deg"], 0)

    def test_wave_targets_against_independent_waterplane_fit(self):
        world = site()
        wave = AiryWave(0.48, 5.9, 58)
        world.current.wave = wave
        world.current.step_gust(1.8)
        pos = (2.0, -4.0, 0.0)
        heading = -0.4
        # Fit z = down + roll*y - pitch*x to a grid of wave heights in the same finite-depth sea.
        x, y = np.meshgrid(np.linspace(-0.5, 0.5, 301) * LENGTH, np.linspace(-0.5, 0.5, 101) * BEAM)
        n = pos[0] + x * math.cos(heading) - y * math.sin(heading)
        e = pos[1] + x * math.sin(heading) + y * math.cos(heading)
        bearing = math.radians(wave.direction_deg)
        omega = math.tau / wave.period_s
        phase = wave_number(omega, world.seabed_depth) * (n * math.cos(bearing) + e * math.sin(bearing))
        z = -0.5 * wave.height_m * np.cos(phase - omega * 1.8)
        expected = [z.mean(), (y*z).mean() / (y*y).mean(), -(x*z).mean() / (x*x).mean()]
        result = _wave_plane(world.current, world.seabed_depth, pos, heading)
        np.testing.assert_allclose(result, expected, rtol=5e-4)

    def test_wave_direction_and_clock(self):
        world = site()
        boat = northbound()
        world.current.wave = AiryWave(0.45, 4.0, 90)
        world.current.step_gust(1.0)
        boat.step(0.01, world)
        self.assertEqual(world.current._clock, 1.0)
        self.assertLess(boat.as_dict()["roll_deg"], 0)
        self.assertAlmostEqual(boat.as_dict()["pitch_deg"], 0)
        world.current.wave = AiryWave(0.45, 4.0, 0)
        boat = northbound()
        boat.step(0.01, world)
        self.assertGreater(boat.as_dict()["pitch_deg"], 0)
        self.assertAlmostEqual(boat.as_dict()["roll_deg"], 0)

    def test_tilted_fairlead_position_and_step_velocity(self):
        world = site()
        world.current.wave = AiryWave(0.45, 4.0, 75)
        boat = SupportVessel((2, -3, 0), (10, -2, 3))
        advance(boat, world, 190)
        before = boat.spool.copy()
        advance(boat, world, 1, (300, -10, 100))
        state = boat.as_dict()
        self.assertGreater(abs(state["roll_deg"]), 0.1)
        self.assertGreater(abs(state["pitch_deg"]), 0.1)
        endpoint = state["pos"] + q_rot(state["q"], (-FAIRLEAD_ARM, 0, 0))
        np.testing.assert_allclose(state["spool"], endpoint, atol=1e-12)
        np.testing.assert_allclose(state["spool_velocity"], (endpoint - before) / 0.01, atol=1e-12)
        self.assertGreater(np.linalg.norm(boat.spool_velocity), 0.01)

    def test_steady_load_and_release(self):
        world = site()
        boat = northbound()
        advance(boat, world, 2500, (600, 0, 800))
        self.assertAlmostEqual(boat.pos[0], 600 / MOORING_STIFFNESS, places=5)
        self.assertAlmostEqual(boat.pos[2], 800 / HEAVE_STIFFNESS, places=7)
        angle = math.radians(boat.as_dict()["pitch_deg"])
        moment = FAIRLEAD_ARM * (600 * math.sin(angle) + 800 * math.cos(angle))
        self.assertAlmostEqual(PITCH_STIFFNESS * angle, moment, places=6)
        self.assertGreater(boat.spool[2], boat.pos[2])
        advance(boat, world, 2500)
        np.testing.assert_allclose(boat.pos, 0.0, atol=1e-5)

    def test_cross_current_and_radial_stop(self):
        world = site()
        world.current.surface_kn = world.current.mid_kn = 1.0 / KNOT
        boat = northbound()
        advance(boat, world, 2200)
        # One m/s beam current against the assumed 5.2 m² drag area.
        self.assertAlmostEqual(boat.pos[1], 0.5 * 1025 * 5.2 / MOORING_STIFFNESS, places=4)
        self.assertAlmostEqual(boat.pos[0], 0.0)
        for _ in range(400):
            advance(boat, world, 1, (18000, 18000, 0))
            self.assertLessEqual(math.hypot(*boat.pos[:2]), MAX_EXCURSION + 1e-9)
        self.assertAlmostEqual(math.hypot(*boat.pos[:2]), MAX_EXCURSION)
        advance(boat, world, 50)
        self.assertLess(math.hypot(*boat.pos[:2]), MAX_EXCURSION)


if __name__ == "__main__":
    unittest.main()
