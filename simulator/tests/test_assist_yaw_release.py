"""Assist yaw release: the vehicle stops promptly where it comes to rest instead of springing back."""
import math
import unittest

import numpy as np

from qysim.controller import FlightController, PROFILES, YAW_BRAKE_GAIN
from qysim.physics import Vehicle, q_from_euler, q_to_euler

MODELS = ('x1', 'bluerov2_heavy', 'falcon')
PUSH = 300
AFTER = 800


def heading_trace(model, profile, mode='A', assist=1):
    vehicle = Vehicle(model_id=model)
    vehicle.s.pos[2] = 20
    controller = FlightController(vehicle)
    headings = []
    steps = []
    for i in range(PUSH + AFTER):
        previous = controller.yaw_rate
        motors = controller.update(.01, {'yaw': 1 if i < PUSH else 0}, mode, False, False,
                                   assist=assist, profile=profile)
        steps.append(abs(controller.yaw_rate - previous))
        vehicle.step(.01, motors)
        headings.append(q_to_euler(vehicle.s.q)[2])
    return np.degrees(np.unwrap(headings)), np.asarray(steps), controller


def settle_seconds(headings):
    after = headings[PUSH:]
    outside = np.flatnonzero(np.abs(after - after[-1]) > 1.0)
    return (outside[-1] + 1) * .01 if len(outside) else 0.0


class TestAssistYawRelease(unittest.TestCase):
    def test_release_settles_without_spring_back(self):
        for model in MODELS:
            for profile in PROFILES:
                for mode in ('A', 'S'):
                    with self.subTest(model=model, profile=profile, mode=mode):
                        headings, _, controller = heading_trace(model, profile, mode)
                        furthest = headings[PUSH:].max()
                        self.assertLess(furthest - headings[-1], 1.0)
                        self.assertLess(settle_seconds(headings), .5)
                        self.assertFalse(controller.yaw_braking)

    def test_yaw_reference_steps_stay_bounded(self):
        for model in MODELS:
            for profile in PROFILES:
                with self.subTest(model=model, profile=profile):
                    _, steps, controller = heading_trace(model, profile)
                    bound = math.radians(controller.assist_state()['yaw_rate_limit']) * .01
                    self.assertTrue(np.all(steps[:PUSH] <= bound + 1e-12))
                    self.assertTrue(np.all(steps <= bound * YAW_BRAKE_GAIN + 1e-12))

    def test_reversal_past_zero_uses_spin_up_rate(self):
        v = Vehicle()
        v.s.pos[2] = 20
        c = FlightController(v)
        for i in range(300):
            v.step(.01, c.update(.01, {'yaw': 1}, 'A', False, False, assist=1))
        bound = math.radians(c.assist_state()['yaw_rate_limit']) * .01
        for i in range(300):
            previous = c.yaw_rate
            v.step(.01, c.update(.01, {'yaw': -1}, 'A', False, False, assist=1))
            if previous <= 0:
                self.assertLessEqual(abs(c.yaw_rate - previous), bound + 1e-12)

    def test_disturbed_heading_still_returns_to_hold(self):
        v = Vehicle()
        v.s.pos[2] = 20
        v.s.q = q_from_euler(0, 0, .3)
        c = FlightController(v)
        v.step(.01, c.update(.01, {}, 'A', False, False, assist=1))
        v.s.omega[2] = .6
        for i in range(500):
            v.step(.01, c.update(.01, {}, 'A', False, False, assist=1))
        self.assertFalse(c.yaw_braking)
        self.assertAlmostEqual(q_to_euler(v.s.q)[2], .3, delta=math.radians(1))

    def test_manual_unchanged(self):
        headings, _, controller = heading_trace('x1', 'normal', assist=0)
        self.assertFalse(controller.yaw_braking)
        self.assertEqual(controller.yaw_rate, 0.0)


if __name__ == '__main__':
    unittest.main()
