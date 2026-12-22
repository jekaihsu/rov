"""The cable at the water surface: a buoyant cable floats up to it, stays there and rides on the waves.

Without a vessel the wet part of the cable used to be taken for the whole of it, and a slack cable climbed out of the
water: 8.9 m in a minute in the pool.
"""
import unittest

import numpy as np

from qysim._cable_accel import compiled_available
from qysim.flow import AiryWave, CurrentProfile
from qysim.tether import Tether, TetherParams
from qysim.world import World

DT = 0.01
DEPTH = 40.0
IDENTITY = np.array([1.0, 0.0, 0.0, 0.0])
SPOOL = np.zeros(3)
GLAND = np.array([12.0, 0.0, 1.0])          # shallow: this cable floats up at 0.05 m/s
LENGTH = 20.0
SLACK = LENGTH - float(np.linalg.norm(GLAND - SPOOL))


def water(wave=None):
    world = World(DEPTH)
    world.obstacles = []
    world.current = CurrentProfile(0.05, 90.0, 0.05, 90.0, 0.05, 90.0, turbulence=0.0, wave=wave)
    return world


def slack_cable(world):
    """20 m of the simulator's cable between a reel at the waterline and a vehicle 12 m away."""
    line = Tether(world, SPOOL, GLAND, LENGTH, TetherParams.with_overrides({"reel_mode": "hold"}),
                  gland_body=np.zeros(3))
    line.v[1:-1] = np.random.default_rng(1).normal(0.0, 0.1, line.v[1:-1].shape)        # not all in one plane
    return line


@unittest.skipUnless(compiled_available(), "long runs need the optional Numba accelerator")
class FloatingCable(unittest.TestCase):
    def float_up(self, wave=None, fairlead=None, seconds=60):
        """Height of the highest point above the water (m), length afloat (m) and pull on the vehicle, last 10 s."""
        world = water(wave)
        line = slack_cable(world)
        above, afloat, pull = [], [], []
        for tick in range(int(seconds / DT)):
            line.step(DT, tick * DT, GLAND, IDENTITY, np.zeros(3), fairlead_end=fairlead)
            if tick * DT < seconds - 10.0:
                continue
            surface = np.zeros(len(line.x))
            if wave is not None:
                surface = wave.surface_down(line.x, world.current._clock, DEPTH)
            height = surface - line.x[:, 2]
            above.append(height.max())
            afloat.append(line._node_masses()[2][height > -0.05].sum())
            pull.append(np.linalg.norm(line.force_on_rov))
        self.assertFalse(line.broken)
        return max(above), min(afloat), max(pull)

    def test_slack_floats_up_and_stays_in_the_water(self):
        for name, fairlead in (("fixed reel", None), ("vessel", SPOOL)):
            with self.subTest(name):
                above, afloat, pull = self.float_up(fairlead=fairlead)
                self.assertLess(above, 0.01)
                self.assertGreater(afloat, 0.5 * SLACK)
                self.assertLess(pull, 0.3)

    def test_it_rides_on_the_waves(self):
        wave = AiryWave(0.6, 5.0, 0.0)
        for name, fairlead in (("fixed reel", None), ("vessel", SPOOL)):
            with self.subTest(name):
                above, afloat, pull = self.float_up(wave, fairlead)
                self.assertLess(above, 0.05)
                self.assertGreater(afloat, 0.5 * SLACK)
                self.assertLess(pull, 1.0)


if __name__ == "__main__":
    unittest.main()
