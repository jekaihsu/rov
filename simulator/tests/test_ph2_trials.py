"""PH2 sea-trial observables and coupling through production controller, cable and support vessel."""
import unittest

import numpy as np

from tools.physics_bench.sea_trials import DT, LENGTH_M, PWM, WAVE, braking_turn, launch, wave_metrics, wave_trial
from tools.physics_bench.station import AFTER, RELEASE


class SeaTrials(unittest.TestCase):
    def test_dry_aft_pair_has_no_initial_thrust_but_recovers_on_immersion(self):
        # Let go with its origin at the waterline, the hull sinks to its floating draught and wets the pair within
        # 0.07 s. Five centimetres higher the pair is still dry when the thrust is read.
        rows, surface = launch(-.05)
        _, deep = launch(2.)
        self.assertEqual(surface['aft_pair_100ms_N'], 0.)
        self.assertGreater(deep['aft_pair_100ms_N'], 0.)
        self.assertGreater(max(r['aft_pair_N'] for r in rows), 0.)
        self.assertLess(surface['north_2s_m'], deep['north_2s_m'])
        self.assertGreater(surface['coast_2s_m'], 0.)
        self.assertEqual(rows[-1]['pwm'], 1500)

    def test_full_turn_while_braking_enters_then_leaves_allocation_limit(self):
        rows, stats = braking_turn()
        self.assertEqual(rows[RELEASE - 1]['surge_pwm'], 2000)
        self.assertEqual(rows[RELEASE]['surge_pwm'], 1500)
        self.assertEqual(rows[RELEASE]['yaw_pwm'], 2000)
        self.assertEqual(rows[RELEASE + round(1 / DT)]['yaw_pwm'], 1500)
        self.assertGreater(stats['yaw_1s_deg'], 0.)
        self.assertGreater(stats['peak_drift_m'], stats['drift_4s_m'])
        self.assertGreater(stats['limited_s'], 0.)
        self.assertEqual(stats['dvl_locked_s'], 4.)
        self.assertEqual(rows[-1]['station'], 'holding')

    def test_reference_is_last_driven_pose_and_load_window_covers_two_complete_periods(self):
        rows = [dict(time_s=tick * DT, north_m=3., east_m=4., down_m=12., gland_N=1., spool_N=2.,
                     outlet_down_m=0., line_to_boat_W=-2., dvl='locked', station='holding')
                for tick in range(1, RELEASE + AFTER + 1)]
        rows[RELEASE - 1].update(north_m=0., east_m=0., gland_N=100.)
        count = round(2 * WAVE.period_s / DT)
        rows[-count - 1]['outlet_down_m'] = 5.
        rows[-count].update(outlet_down_m=-.25, station='limited')
        rows[-1]['outlet_down_m'] = .25
        metrics = wave_metrics(rows)
        self.assertEqual(metrics['drift_rms_m'], 5.)
        self.assertEqual(metrics['outlet_down_pp_m'], .5)
        self.assertEqual(metrics['gland_peak_N'], 100.)
        self.assertEqual(metrics['gland_pp_N'], 0.)
        self.assertEqual(metrics['line_to_boat_J'], -2 * count * DT)
        self.assertEqual(metrics['limited_s'], DT)
        with self.assertRaises(ValueError):
            wave_metrics(rows[:-1])
        rows[1]['time_s'] = rows[0]['time_s']
        with self.assertRaises(ValueError):
            wave_metrics(rows)
        rows[1].update(time_s=2 * DT, gland_N=np.nan)
        with self.assertRaises(ValueError):
            wave_metrics(rows)

    def test_moving_stern_transmits_waves_to_the_same_braked_line(self):
        fixed = wave_trial(False)
        moving = wave_trial(True)
        for rows in (fixed, moving):
            self.assertEqual(rows[RELEASE - 1]['pwm'], PWM)
            self.assertEqual(rows[RELEASE]['pwm'], 1500)
            self.assertTrue(all(abs(row['length_m'] - LENGTH_M) < 1e-8 for row in rows))
            self.assertTrue(any(row['station'] == 'holding' for row in rows[RELEASE:]))
        shore = wave_metrics(fixed)
        vessel = wave_metrics(moving)
        self.assertEqual(shore['outlet_down_pp_m'], 0.)
        self.assertEqual(shore['line_to_boat_J'], 0.)
        self.assertGreater(vessel['outlet_down_pp_m'], 0.)
        self.assertGreater(vessel['yaw_pp_deg'], 0.)
        self.assertGreater(vessel['roll_pp_deg'], 0.)
        self.assertGreater(vessel['pitch_pp_deg'], 0.)
        self.assertGreater(max(abs(r['line_to_boat_W']) for r in moving), 0.)
        self.assertFalse(np.allclose([r['gland_N'] for r in fixed], [r['gland_N'] for r in moving]))
        self.assertFalse(np.allclose([r['down_m'] for r in fixed], [r['down_m'] for r in moving]))
