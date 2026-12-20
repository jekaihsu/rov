"""RC step, measured braking and station keeping with the in-game sensors and tether."""
import unittest

import numpy as np

from tools.physics_bench.station import AFTER, RELEASE, motion, summarize, trial


class StationBench(unittest.TestCase):
    def test_crossflow_does_not_change_stick_response_when_station_is_armed(self):
        manual = trial(.7, 1750, False)
        station = trial(.7, 1750, True)
        np.testing.assert_array_equal(motion(manual[:RELEASE]), motion(station[:RELEASE]))
        self.assertEqual(station[RELEASE - 1]["station_lock"], "pilot")
        self.assertEqual(station[RELEASE - 1]["pwm"], 1750)
        self.assertEqual(station[RELEASE]["pwm"], 1500)
        self.assertEqual(station[RELEASE]["station_lock"], "holding")
        free, held = summarize(manual), summarize(station)
        self.assertGreater(free["east_10s_m"], 0)
        self.assertIsNone(free["settle_s"])
        self.assertGreater(held["settle_s"], 0)
        self.assertLess(held["drift_10s_m"], free["drift_10s_m"])
        self.assertGreater(held["peak_drift_m"], held["drift_10s_m"])
        self.assertEqual(held["dvl_locked_s"], 15)

    def test_reversal_is_not_settling_and_offsets_are_from_release(self):
        sample = dict(north_m=3, east_m=4, depth_m=12, depth_change_m=0, vn_m_s=0, ve_m_s=0, vd_m_s=0,
                      dvl="locked", station_lock="holding", allocation_peak=0, power_limited=0)
        rows = [sample.copy() for _ in range(RELEASE + AFTER)]
        rows[RELEASE - 1].update(north_m=0, east_m=0, vn_m_s=1)
        rows[RELEASE].update(station_lock="limited", allocation_peak=1.2)
        rows[RELEASE + 1].update(vn_m_s=-.5, dvl="coasting", station_lock="waiting")
        rows[RELEASE + 2].update(ve_m_s=-.2, dvl="lost", station_lock="lost")
        metrics = summarize(rows)
        self.assertEqual(metrics["slow_s"], .01)
        self.assertEqual(metrics["settle_s"], .04)
        self.assertEqual(metrics["tail_rms_m"], 5)
        for key in ("limited_s", "release_saturated_s", "dvl_coasting_s", "dvl_lost_s"):
            self.assertEqual(metrics[key], .01)
        rows[-10]["ve_m_s"] = .1
        self.assertIsNone(summarize(rows)["settle_s"])
