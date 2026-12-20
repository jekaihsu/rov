"""Fracture topology and post-break loads in both dynamics kernels."""
import unittest

import numpy as np

from qysim.debrief import extract_events_from_frames
from qysim.tether import Tether, TetherParams
from qysim.tether_snag import Hook, locate
from qysim.world import Cylinder, World


class TestFracture(unittest.TestCase):
    def line(self, accelerated=False, **params):
        p = TetherParams(accelerated=accelerated, chafe_failure=True, reel_mode="hold", **params)
        line = Tether(World(20), np.array([0., 0., 8.]), np.array([8., 0., 8.]), 8., p, gland_body=np.zeros(3))
        return line

    def advance(self, line, t=0., speed=0., position=8.):
        return line.step(.01, t, np.array([position, 0., 8.]), np.array([1., 0., 0., 0.]), np.array([speed, 0., 0.]))

    def test_abraded_section_yields_two_free_ends_and_a_fixed_offcut(self):
        for accelerated in (False, True):
            line = self.line(accelerated)
            self.assertNotIn('tail_nodes', line.state())
            index = len(line.l0) // 3
            distance = line.l0[:index].sum() + line.l0[index] * .5
            line.chafe[index] = line.p.chafe_limit_j * 1.1
            self.advance(line, 1.)
            frame = line.state()
            self.assertEqual(frame['break_reason'], 'chafe')
            self.assertAlmostEqual(frame['fracture']['from_spool_m'], distance, places=3)
            self.assertEqual(frame['nodes'][-1], frame['tail_nodes'][-1])
            self.assertAlmostEqual(line.length + line.tail.length, 8.)
            length = line.tail.length
            line.reel_command('haul_in')
            for i in range(40):
                wrench = self.advance(line, 1.01 + i * .01, .4, 8. + i * .004)
            self.assertTrue(np.isfinite(wrench).all())
            self.assertLess(line.length, distance)
            self.assertAlmostEqual(line.tail.length, length)
            self.assertAlmostEqual(line.tail.x[0, 0], 8.16)
            self.assertGreater(np.linalg.norm(line.x[-1] - line.tail.x[-1]), .03)
            self.assertEqual(sum(e['type'] == 'tether_break' for e in line.events), 1)
            events = extract_events_from_frames([{'t': 1.2, 'tether': line.state()}])
            event = next(e for e in events if e['kind'] == 'tether_break')
            self.assertEqual(event['t'], 1.)
            self.assertEqual(event['where'], 'chafe')

    def test_gland_piece_follows_motion_and_matches_reference_load(self):
        from qysim import _cable_accel
        lines = [self.line(flag) for flag in (False, True)]
        for line in lines:
            line.chafe[3] = 2 * line.p.chafe_limit_j
            self.advance(line)
        peak = 0.
        for tick in range(20):
            time = (tick + 1) * .01
            reference, candidate = [self.advance(line, time, .8, 8. + .008 * tick) for line in lines]
            peak = max(peak, np.linalg.norm(reference[:3]))
            np.testing.assert_allclose(reference, candidate, atol=1e-8)
            np.testing.assert_allclose(lines[0].tail.x, lines[1].tail.x, atol=1e-8)
            self.assertAlmostEqual(lines[0].tension_rov, lines[1].tension_rov, places=7)
        self.assertGreater(peak, .01)
        if _cable_accel.advance_batch_resume is not None:
            self.assertTrue(lines[1].tail.last_batch_complete)

    def test_hooks_remain_on_the_same_material_then_release_under_slack(self):
        for accelerated in (False, True):
            # Half-metre spacing leaves one node in contact per post. The straight runs are slack.
            line = self.line(accelerated, segments=16)
            line.layout([[i, 0., 8.] for i in range(9)])
            for i, offset in enumerate((2, 6)):
                pos = np.array([float(offset), 0., 8.])
                ob = Cylinder(f"Hold {i}", (offset, .34, 5.), (offset, .34, 10.), .3)
                line.world.obstacles.append(ob)
                length_to_gland = line.length * (1. - offset / 8.)
                hook = Hook(i, ob.name, pos, length_to_gland, 35., 35., 0., 1., line.x[-1], None)
                line.snags.hooks.append(hook)
            line.chafe[len(line.l0) // 2] = line.p.chafe_limit_j * 1.1
            self.advance(line)
            self.assertEqual(len(line.state()['snags']), 2)
            for half, sense in ((line, 1.), (line.tail, -1.)):
                hook, = half.snags.hooks
                seg, u = locate(half.l0, hook.s_rov)
                material_point = half.x[seg] * (1 - u) + half.x[seg + 1] * u
                np.testing.assert_allclose(material_point, hook.target, atol=.01)
                self.assertEqual(hook.sense, sense)
            for i in range(int(line.p.snag_release_s / .01) + 3):
                self.advance(line, t=.01 * (i + 1))
            self.assertFalse(line.state()['snags'])
            releases = [e for e in line.events if e['type'] == 'tether_snag_released']
            self.assertCountEqual([e['obstacle'] for e in releases], ['Hold 0', 'Hold 1'])

    def test_haul_and_payout_targets_shrink_with_the_lost_material(self):
        for motion in (-1., 2.):
            line = self.line(max_length=10.)
            line.payout(motion)
            line.chafe[len(line.l0) // 3] = line.p.chafe_limit_j * 1.2
            self.advance(line)
            deployed = line.length
            self.assertLessEqual(line.reel.target, line.reel.max_length)
            for i in range(24):
                self.advance(line, (i + 1) * .01)
            self.assertGreater((line.length - deployed) * motion, 0.)
            self.assertLessEqual(line.length, line.reel.max_length)

    def test_peak_break_and_recoil(self):
        for accelerated in (False, True):
            line = self.line(accelerated, breaking_n=500., termination_ratio=3.)
            line.l0[2] *= .96
            self.advance(line)
            self.assertEqual(line.break_reason, 'cable')
            self.assertEqual(line._cut_segment, 2)
            self.advance(line, .01)
            self.assertGreater(line.tail.x[-1, 0] - line.x[-1, 0], .001)

    def test_gland_release_has_no_tail(self):
        line = self.line(breaking_n=50.)
        self.advance(line, speed=2.)
        self.assertEqual(line.break_reason, 'gland')
        self.assertNotIn('tail_nodes', line.state())
        np.testing.assert_array_equal(self.advance(line, .01, 2., 8.02), np.zeros(6))
