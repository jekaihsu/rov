"""The scene tool behind docs/reference/tether-improvement.md: its taut stop ends where thrust and length say it must."""
import contextlib
import io
import math
import tempfile
import unittest
from pathlib import Path

import numpy as np

from tools import tether_scenes

SOLVER = Path(__file__).resolve().parents[1]
THRUST_N = 12.0
CABLE_M = 10.0


class TetherScenes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.stop = tether_scenes.Bench(SOLVER).stop()

    def test_vehicle_ends_at_the_cable_length_with_its_thrust_in_the_cable(self):
        resting = self.stop[-200:]
        self.assertAlmostEqual(resting[:, tether_scenes.TENSION].mean(), THRUST_N, delta=0.1)
        self.assertAlmostEqual(np.linalg.norm(resting[:, tether_scenes.FORCE], axis=1).mean(), THRUST_N, delta=0.1)
        self.assertAlmostEqual(resting[-1, tether_scenes.PLACE][0], CABLE_M, delta=0.02)

    def test_first_pull_stays_just_below_that_of_a_mass_on_a_spring(self):
        """20 kg arriving with speed v on a spring EA / L pull v sqrt(m EA / L) plus the thrust, if nothing is lost."""
        pulled = (self.stop[:, tether_scenes.TENSION] > 1.0) & (self.stop[:, tether_scenes.TIME] > 3.0)
        arrival = int(np.flatnonzero(pulled)[0])
        place = self.stop[:, tether_scenes.PLACE][:, 0]
        speed = (place[arrival] - place[arrival - 20]) / (20 * tether_scenes.STEP_S)
        lossless = speed * math.sqrt(20.0 * 1.2e5 / CABLE_M) + THRUST_N
        ratio = self.stop[:, tether_scenes.TENSION].max() / lossless
        self.assertLess(ratio, 1.0)
        self.assertGreater(ratio, 0.8)

    def test_a_shake_never_crosses_more_than_half_a_piece_in_one_step(self):
        for piece in (0.025, 0.046, 0.125, 0.8):
            step = tether_scenes.STEP_S / tether_scenes.steps_for(piece)
            shake = math.sqrt(tether_scenes.HARDEST_PULL_N / tether_scenes.WET_MASS)
            self.assertLessEqual(shake * step, 0.5 * piece + 1e-12)
        self.assertEqual(tether_scenes.steps_for(0.8), 10)

    def test_stored_scenes_are_read_back_into_the_table(self):
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "now.npz"
            np.savez_compressed(target, stop=self.stop)
            printed = io.StringIO()
            with contextlib.redirect_stdout(printed):
                tether_scenes.table([target])
        line = next(row for row in printed.getvalue().splitlines() if row.startswith("stop"))
        self.assertIn(f"max{self.stop[:, tether_scenes.TENSION].max():6.1f}", line)


if __name__ == "__main__":
    unittest.main()
