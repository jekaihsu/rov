"""Physical travel limits, back-drive and stall sensing for the tether reel."""

import math
import unittest

import numpy as np

from qysim._cable_accel import REEL_DRIVE, REEL_ROOM_OUT, REEL_SPEED, REEL_TENSION
from qysim.physics import RHO
from qysim.reel import MIN_LENGTH_M, TENSION_FILTER_S, Reel
from qysim.tether import Tether, TetherParams
from qysim.world import World


DT = 0.01
IDENTITY = np.array([1., 0., 0., 0.])


def straight(gland_x, length=10., **settings):
    start = np.array([0., 0., 10.])
    end = np.array([gland_x, 0., 10.])
    params = TetherParams(density=RHO, reel_mode='hold', **settings)
    tether = Tether(World(60), start, end, length, params, gland_body=np.zeros(3))
    tether.layout([start, end])
    tether.length = length
    return tether


def drive(tether, start, speed, ticks):
    """Move the vehicle attachment point at constant world velocity."""
    velocity = np.array([speed, 0., 0.])
    peak = 0.
    for tick in range(ticks):
        pos = np.array([start + speed * tick * DT, 0., 10.])
        tether.step(DT, tick * DT, pos, IDENTITY, velocity)
        peak = max(peak, tether.tension_rov)
        if tether.broken:
            break
    return peak


def drum():
    params = TetherParams()
    return Reel(params.reel_params(), params.mass, params.max_length)


class ReelTests(unittest.TestCase):
    def test_length_request_does_not_ratchet_an_overloaded_drum(self):
        for accelerated in (False, True):
            with self.subTest(accelerated=accelerated):
                target = straight(10., accelerated=accelerated)
                target.payout(-1.)
                rate = straight(10., accelerated=accelerated)
                rate.reel_command('haul_in')
                peak = drive(target, 10., 0.2, 150)
                rate_peak = drive(rate, 10., 0.2, 150)
                self.assertFalse(target.broken)
                self.assertLess(peak, target.p.gland_breaking_n)
                self.assertGreater(target.length, 10.2)
                self.assertAlmostEqual(peak, rate_peak)
                self.assertAlmostEqual(target.length, rate.length)
                self.assertAlmostEqual(target.reel.target, 9.)
                self.assertLess(target.reel.state[REEL_DRIVE], 0.)
                self.assertGreater(target.reel.speed, target.p.stall_speed)
                self.assertFalse(target.reel.stalled)

    def test_back_drive_keeps_the_motor_limit_and_physical_stop(self):
        reel = drum()
        reel.request_length(9., 10.)
        reel.state[REEL_SPEED] = 4.0
        state = reel.prepare(10.)
        self.assertEqual(state[REEL_DRIVE], -reel.p.pull_cap_n)
        self.assertEqual(state[REEL_ROOM_OUT], reel.max_length - 10.)
        self.assertEqual(reel.prepare(reel.max_length)[REEL_ROOM_OUT], 0.)

    def test_slack_haul_stops_on_request_and_resumes_brake(self):
        line = straight(5.)
        line.payout(-1.)
        drive(line, 5., 0., 350)
        self.assertAlmostEqual(line.length, 9., places=2)
        self.assertIsNone(line.reel.target)
        self.assertEqual(line.reel.mode, 'hold')
        self.assertAlmostEqual(line.reel.speed, 0.)

    def test_payout_goal_does_not_cancel_existing_inward_momentum(self):
        line = straight(5.)
        line.reel.state[REEL_SPEED] = -0.3
        line.payout(1.)
        drive(line, 5., 0., 1)
        self.assertLess(line.reel.speed, 0.)
        self.assertLess(line.length, 10.)

    def test_request_can_never_exceed_drum_capacity(self):
        line = straight(5., length=9.95, max_length=10.)
        line.payout(5.)
        drive(line, 5., 0., 100)
        self.assertAlmostEqual(line.length, line.p.max_length, places=2)
        self.assertLessEqual(line.length, line.p.max_length + 1e-9)
        self.assertIsNone(line.reel.target)

    def test_minimum_travel_is_not_a_stall(self):
        for mode in ('haul_in', 'auto'):
            with self.subTest(mode=mode):
                line = straight(1.98, length=MIN_LENGTH_M)
                line.reel_command(mode)
                drive(line, 1.98, 0., 200)
                self.assertAlmostEqual(line.length, MIN_LENGTH_M)
                self.assertFalse(line.reel.stalled)
                self.assertFalse(any(event['type'] == 'reel_stall' for event in line.events))

    def test_repeated_haul_command_cannot_mask_a_real_stall(self):
        reel = drum()
        for tick in range(200):
            if tick % 10 == 0:
                reel.command('haul_in')
            state = reel.prepare(10.)
            # Ideal locked drum. The line tension balances the drive.
            state[REEL_TENSION] = -state[REEL_DRIVE]
            reel.finish(DT, tick * DT)
        self.assertTrue(reel.stalled)
        self.assertEqual([e['type'] for e in reel.events], ['reel_stall'])
        reel.command('hold')
        self.assertFalse(reel.stalled)

    def test_load_cell_step_response_is_independent_of_sample_interval(self):
        for samples in (1, 10, 50):
            reel = drum()
            reel.state[REEL_TENSION] = 120.
            dt = TENSION_FILTER_S / samples
            for i in range(samples):
                reel.finish(dt, i * dt)
            self.assertAlmostEqual(reel.filtered_tension, 120. * (1. - math.exp(-1.)))
