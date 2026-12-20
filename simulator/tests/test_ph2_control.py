"""Check motor allocation when optional horizontal braking competes with pilot control."""
import unittest

import numpy as np

from qysim.controller import FlightController
from qysim.physics import Vehicle, q_conj, q_from_euler, q_rot
from qysim.vehicles import VEHICLE_DEFINITIONS


def allocated(vehicle, motors):
    """Nominal world force and body torque before the supply and installed motor models."""
    body = vehicle.B @ motors * vehicle.p.thruster_max
    return q_rot(vehicle.s.q, body[:3]), body[3:]


class StationAllocation(unittest.TestCase):
    def test_braking_keeps_depth_force_and_turn_on_a_pitched_hull(self):
        for model in VEHICLE_DEFINITIONS:
            for sign in (-1, 1):
                with self.subTest(model=model, sign=sign):
                    vehicle = Vehicle(model_id=model)
                    vehicle.s.pos[2] = 12
                    vehicle.s.q = q_from_euler(0, np.radians(20), 0)
                    velocity = sign * np.array([1.8, .5, 0.])
                    vehicle.s.vel = q_rot(q_conj(vehicle.s.q), velocity)
                    controller = FlightController(vehicle)
                    controller.depth_hold = 12 + sign * .15
                    args = (.01, {'yaw': sign * .5}, 'A', False, True)
                    baseline, torque = allocated(vehicle, controller.update(*args))
                    motors = controller.update(*args, station_lock=True)
                    force, turning = allocated(vehicle, motors)
                    self.assertEqual(controller.station.status, 'limited')
                    self.assertAlmostEqual(np.max(np.abs(motors)), 1)
                    self.assertAlmostEqual(force[2], baseline[2])
                    self.assertAlmostEqual(turning[2], torque[2])
                    # A common braking fraction preserves the horizontal direction in world axes.
                    self.assertLess(force @ velocity, 0)
                    self.assertAlmostEqual(force[0] * velocity[1], force[1] * velocity[0])
                    # The former all-axis scale dropped both depth and turning authority.
                    scaled, reduced = allocated(vehicle, vehicle.allocate(controller.last_wrench))
                    self.assertLess(abs(scaled[2]), abs(force[2]))
                    self.assertLess(abs(reduced[2]), abs(turning[2]))

    def test_saturated_depth_can_still_use_idle_or_reversing_motors(self):
        for model in VEHICLE_DEFINITIONS:
            with self.subTest(model=model):
                vehicle = Vehicle(model_id=model)
                vehicle.s.pos[2] = 12
                vehicle.s.vel[0] = .1
                controller = FlightController(vehicle)
                controller.depth_hold = 13
                motors = controller.update(.01, {}, 'A', False, True, station_lock=True)
                self.assertTrue(controller.limited)
                self.assertLessEqual(np.max(np.abs(motors)), 1)
                force, _ = allocated(vehicle, motors)
                self.assertAlmostEqual(force[2], vehicle.authority[2])
                self.assertLess(force[0], 0)

    def test_no_change_when_feasible_or_when_pilot_resumes(self):
        vehicle = Vehicle()
        vehicle.s.pos[2] = 12
        vehicle.s.vel[1] = .1
        controller = FlightController(vehicle)
        motors = controller.update(.01, {}, 'A', False, True, station_lock=True)
        self.assertEqual(controller.station.status, 'holding')
        np.testing.assert_array_equal(motors, vehicle.allocate(controller.last_wrench))
        vehicle.s.pos[1] += 10
        controller.update(.01, {}, 'A', False, True, station_lock=True)
        self.assertTrue(controller.limited)
        args = (.01, {'surge': 1, 'sway': -.5, 'yaw': .6}, 'A', False, True)
        actual = controller.update(*args, station_lock=True)
        np.testing.assert_array_equal(actual, FlightController(vehicle).update(*args))
        self.assertIsNone(controller.station.target)
        self.assertFalse(controller.limited)

    def test_cross_current_pulse_and_recovery(self):
        vehicle = Vehicle()
        vehicle.s.pos[2] = 12
        controller = FlightController(vehicle)
        controller.depth_hold = 12.15
        limited_turn = False
        for step in range(600):
            vehicle.current_ned[1] = 2.1 if step < 200 else 0.
            turning = 60 <= step < 160
            command = {'yaw': .8 if turning else 0.}
            bias = controller.station.bias.copy()
            motors = controller.update(.01, command, 'A', False, True, station_lock=True)
            if controller.limited:
                limited_turn |= turning
                np.testing.assert_array_equal(controller.station.bias, bias)
            self.assertLessEqual(np.max(np.abs(motors)), 1)
            vehicle.step(.01, motors)
            if step == 199:
                excursion = np.linalg.norm(vehicle.s.pos[:2])
        self.assertTrue(limited_turn)
        self.assertEqual(controller.station.status, 'holding')
        np.testing.assert_array_equal(controller.station.target, [0., 0.])
        self.assertLess(np.linalg.norm(vehicle.s.pos[:2]), excursion / 2)
        self.assertLess(abs(vehicle.s.pos[2] - controller.depth_hold), .02)
