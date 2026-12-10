"""Keep the photographic launch within the original mission and tether envelope."""
import math
import unittest

from qysim.scenarios import aquaculture_pen, harbor_inspection, hull_inspection, tutorial_pool, wreck_survey


class LaunchLayoutTest(unittest.TestCase):
    def test_inspections_launch_from_the_original_tether_layout(self):
        framed = (
            (hull_inspection(), (-5, 0, 0), 70, (49.0, 13.0, 5.6), 270, -12),
            (wreck_survey(), (-4, 0, 0), 80, (35.79, 23.06, 28.0), 332, -14),
        )
        for site, spool, length, pos, heading, pitch in framed:
            with self.subTest(site=site.key):
                self.assertEqual(site.start_pos, pos)
                self.assertEqual(site.start_heading_deg, heading)
                self.assertEqual(site.start_pitch_deg, pitch)
                self.assertTrue(site.start_depth_hold)
                self.assertEqual(site.spool_pos, spool)
                self.assertEqual(site.tether_length, length)

    def test_shifted_sites_preserve_mission_and_cable(self):
        for site, original, spool, cable, points in (
            (aquaculture_pen(), (3, 0, 7), (-2, 0, 0), 150, [(3, 0, 7), (3, 0, 7), (9, 1, 15)]),
            # Y5 route: the launch sits at the head of the A-row lane.
            (harbor_inspection(), (14, -18, 5), (10, -21, 0), 90,
             [(19, -14, 6), (31, -14.5, 6), (33.5, -12, 6), (33.5, -2, 6), (33.5, 7.4, 6), (20, 4, 1)]),
            (tutorial_pool(), (0, 0, 3), (-3, 0, 0), 35, []),
        ):
            with self.subTest(site=site.key):
                self.assertLessEqual(math.dist(site.start_pos, original), 3)
                self.assertEqual(site.tether_length, cable)
                self.assertEqual(site.spool_pos, spool)
                self.assertEqual([o.point for o in site.objectives], points)
