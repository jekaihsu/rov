"""End-to-end RC motion and still-water observation comparison."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import numpy as np

from qysim import scenarios
from tools.physics_bench.at_controls import observations, residuals, trial
from tools.physics_bench.cases import trace


class RCResponse(unittest.TestCase):
    def test_packet_to_motion_and_release(self):
        # A partial stick must pass through the actual RC curvature. The heave pilot convention
        # is up-positive while the fixed test scale reads increasing depth downwards.
        factory = scenarios.LIBRARY["open_water"]
        for axis, pwm, pilot, sign in (("surge", 1750, .30875, 1), ("sway", 1250, -.30875, -1),
                                      ("heave", 2000, 1, -1), ("yaw", 1000, -1, -1)):
            with self.subTest(axis=axis):
                result = trial(axis, pwm)
                self.assertIs(scenarios.LIBRARY["open_water"], factory)
                time, packets, commands, pos, speed, tension = result.rows.T
                np.testing.assert_allclose(time, np.arange(701) / 100)
                held = (time > 0) & (time <= 5)
                np.testing.assert_array_equal(packets, np.where(held, pwm, 1500))
                np.testing.assert_allclose(commands, np.where(held, pilot, 0))
                self.assertGreater(max(tension), 0)
                self.assertGreater(sign * speed[500], sign * speed[1])
                self.assertGreater(sign * speed[501], 0)
                self.assertLess(abs(speed[-1]), abs(speed[500]))
                self.assertAlmostEqual(result.metrics["delta_2s"], pos[-1] - pos[500])
                self.assertGreater(result.metrics["t90_s"], 0)
                if axis == "yaw":
                    self.assertLess(pos[500], -180)
                    self.assertLess(result.metrics["peak_delta_2s"], result.metrics["delta_2s"])
                    self.assertLess(max(abs(np.diff(pos))), 180)
                else:
                    self.assertGreater(sign * result.metrics["delta_2s"], 0)


class Observations(unittest.TestCase):
    def read(self, body):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "run.csv"
            path.write_text("axis,pulse_pwm,time_s,position,unit\n" + body, encoding="utf-8")
            return observations(path)

    def test_release_error_is_relative_to_measured_release(self):
        data = self.read("surge,2000,0,10,m\nsurge,2000,2.5,14,m\nsurge,2000,5,18,m\nsurge,2000,7,18.5,m")
        # Observed displacements 4 and 8 vs simulated 5 (interpolated) and 10. The extra
        # 0.5 m simulated during release must be distinguished from the 2 m error already present.
        result = trace("synthetic", (), [(0, 0, 0, 0), (5, 0, 0, 10), (7, 0, 0, 11)])
        errors = residuals(result, data["surge", 2000])
        self.assertAlmostEqual(errors["drive_rmse"], np.sqrt(2.5))
        self.assertAlmostEqual(errors["release_rmse"], .5)

    def test_heading_wrap_and_nonzero_start(self):
        data = self.read("yaw,1000,0,10,deg\nyaw,1000,2,280,deg\nyaw,1000,5,130,deg\nyaw,1000,6,129,deg")
        np.testing.assert_allclose(data["yaw", 1000][1], [0, -90, -240, -241])

    def test_sparse_yaw_cannot_be_unwrapped_reliably(self):
        data = self.read("yaw,2000,0,0,deg\nyaw,2000,5,240,deg\nyaw,2000,7,240,deg")
        result = trace("synthetic", ("time_s", "pwm", "pilot", "offset_deg"),
                       [(0, 0, 0, 0), (5, 0, 0, 240), (7, 0, 0, 240)])
        with self.assertRaises(ValueError):
            residuals(result, data["yaw", 2000])

    def test_rejects_invalid_units_pulses_clocks_and_samples(self):
        for bad in ("surge,2000,5,2,deg", "surge,500,5,1,m", "surge,2000,5,nan,m", "surge,2000,5.1,2,m",
                    "surge,2000,5,2,m\nsurge,2000,5,3,m", "surge,2000,5,2,m\nsurge,2000,4,3,m"):
            with self.subTest(sample=bad), self.assertRaises(ValueError):
                self.read(f"surge,2000,0,0,m\n{bad}\nsurge,2000,7,3,m")
