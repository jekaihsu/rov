"""Assist responsiveness: firm braking and on-time thrust without leaving the T01 smoothness bounds."""
import unittest

import numpy as np

from qysim.controller import BRAKE, PROFILES, FlightController
from qysim.physics import Vehicle

MODELS = ('x1', 'bluerov2_heavy', 'falcon')


def push_and_release(model, profile, sticks, push_steps=1500, steps=3000):
    vehicle = Vehicle(model_id=model)
    vehicle.s.pos[2] = 20
    controller = FlightController(vehicle)
    speeds = []
    positions = []
    references = []
    for i in range(steps):
        command = sticks(i, push_steps)
        motors = controller.update(.01, command, 'A', False, False, assist=1, profile=profile)
        references.append(controller.acceleration.copy())
        vehicle.step(.01, motors)
        speeds.append(float(vehicle.world_velocity()[0]))
        positions.append(float(vehicle.s.pos[0]))
    return vehicle, controller, np.asarray(speeds), np.asarray(positions), np.asarray(references)


def release(i, push_steps):
    return {'surge': 1 if i < push_steps else 0}


def reverse(i, push_steps):
    return {'surge': 1 if i < push_steps else -1}


class TestFlightAssistResponse(unittest.TestCase):
    def test_normal_release_stops_quickly_on_every_model(self):
        for model in MODELS:
            with self.subTest(model=model):
                _, controller, speeds, positions, _ = push_and_release(model, 'normal', release)
                limit = controller.assist_state()['speed_limit'][0]
                reach = np.flatnonzero(speeds[:1500] >= .9 * limit)
                self.assertLess(reach[0] * .01, .75)
                stop = int(np.flatnonzero(np.abs(speeds[1500:]) < .05)[0])
                self.assertLessEqual(stop * .01, .8)
                self.assertLessEqual(positions[1500 + stop] - positions[1499], .35)
                self.assertLess(max(positions) - min(positions[1500 + stop:]), .03)
                self.assertLessEqual(max(speeds), limit * 1.05)

    def test_reference_brakes_within_bounds_and_reverses_smoothly(self):
        for model in MODELS:
            for profile in PROFILES:
                with self.subTest(model=model, profile=profile):
                    vehicle, _, speeds, _, references = push_and_release(model, profile, reverse, steps=2500)
                    _, fraction, jerk, _, _ = PROFILES[profile]
                    amax = vehicle.authority[0] / vehicle.M[0] * fraction
                    brake = vehicle.authority[0] / vehicle.M[0] * max(BRAKE[profile], fraction)
                    surge = references[:, 0]
                    self.assertLessEqual(np.max(np.abs(surge)), brake + 1e-12)
                    self.assertLessEqual(np.max(np.abs(np.diff(surge))), amax * jerk * .01 + 1e-12)
                    # Once reversing, acceleration settles back inside the ordinary bound.
                    self.assertLessEqual(abs(surge[-1]), amax + 1e-12)
                    self.assertLess(speeds[-1], 0)

    def test_release_order_follows_profiles(self):
        for model in MODELS:
            with self.subTest(model=model):
                stops = []
                for profile in ('cine', 'normal', 'sport'):
                    _, _, speeds, _, _ = push_and_release(model, profile, release)
                    stops.append(int(np.flatnonzero(np.abs(speeds[1500:]) < .05)[0]))
                self.assertGreater(stops[0], stops[1])
                self.assertGreater(stops[1], stops[2])
                self.assertLessEqual(stops[2] * .01, .6)

if __name__ == '__main__':
    unittest.main()
