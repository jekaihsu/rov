"""Regressions for the implicit vehicle step, tilted thrusters, pressure centres and inter-disk wakes."""
import math
import unittest

import numpy as np

from qysim.physics import Vehicle, momentum_coriolis, q_from_axis_angle, q_from_euler, q_matrix, q_mul, skew
from qysim.vehicles import VEHICLE_DEFINITIONS


def bollard(vehicle, command):
    """A settled shaft eliminates the startup transient. Step once from rest."""
    vehicle.shaft[:] = vehicle._settled_shaft(command)
    vehicle.step(.01, command)
    return vehicle.s.thrust


class VehicleStepTests(unittest.TestCase):
    def test_direct_coriolis_matches_the_three_skew_blocks_including_signed_zero(self):
        for momentum in (np.array([0., -0.] * 3), np.array([.3, -.1, 2., -3., 4., 1.]), np.arange(6)):
            linear = -skew(momentum[:3])
            angular = -skew(momentum[3:])
            reference = np.block([[np.zeros((3, 3)), linear], [linear, angular]])
            self.assertEqual(momentum_coriolis(momentum).tobytes(), reference.tobytes())

    def test_unpowered_step_matches_separate_force_and_torque_damping_exactly(self):
        vehicle = Vehicle()
        vehicle.p.gm = vehicle.p.net_buoyancy = 0.
        state = vehicle.s
        state.pos[2] = 4.
        state.q = q_from_euler(.31, -.27, .7)
        state.vel[:] = (.51, -.32, .21)
        state.omega[:] = (-.36, .14, .33)
        dt = .01
        motion = np.concatenate((state.vel, state.omega))
        rigid = momentum_coriolis(vehicle.rigid_matrix @ motion)
        added = momentum_coriolis(vehicle.added_matrix @ motion)
        lin = np.asarray(vehicle.p.linear_drag)
        speed = np.sqrt(state.vel @ state.vel)
        force = -lin[:3] * state.vel - vehicle.quad_drag * state.vel * speed
        torque = -lin[3:] * state.omega - vehicle.quad_rdrag * state.omega * abs(state.omega)
        loads = np.concatenate((force, torque)) - (rigid @ motion + added @ motion)
        damping = lin + np.concatenate((vehicle.quad_drag * speed, vehicle.quad_rdrag * abs(state.omega)))
        lhs = vehicle.mass_matrix + dt * (rigid + added + np.diag(damping))
        expected = motion + dt * np.linalg.solve(lhs, loads)
        omega = expected[3:]
        q = q_mul(state.q, q_from_axis_angle(omega, np.linalg.norm(omega) * dt))
        q /= np.linalg.norm(q)
        vehicle.step(dt, np.zeros(len(vehicle.thrusters)))
        self.assertEqual(np.concatenate((state.vel, state.omega)).tobytes(), expected.tobytes())
        self.assertEqual(state.q.tobytes(), q.tobytes())


class SurfaceTests(unittest.TestCase):
    def test_inclined_aft_disks_clear_the_water_even_with_the_origin_at_the_surface(self):
        vehicle = Vehicle()
        for i in (2, 3):
            radius = vehicle.bore[i] / 2
            lowest = vehicle.disks[i, 2] + radius * np.linalg.norm(vehicle.axes[i, :2])
            self.assertLess(lowest, 0.)
        thrust = bollard(vehicle, np.ones(6))
        self.assertGreater(thrust[0], 0.)
        self.assertGreater(vehicle.shaft[2], 0.)
        np.testing.assert_array_equal(thrust[2:4], 0.)
        np.testing.assert_array_equal(vehicle.efflux_thrust()[2:4], 0.)

    def test_small_wet_segment_matches_numerically_integrated_strips(self):
        vehicle = Vehicle()
        i = 2
        axis = vehicle.axes[i]
        radius = vehicle.bore[i] / 2
        # Only the outer 1% of the radius is in the water. Area limits thrust before ventilation does.
        down = np.array([0., 0., 1.])
        direction = down - (down @ axis) * axis
        vehicle.s.pos[2] = -.99 * radius * np.linalg.norm(direction) - vehicle.disks[i, 2]
        wet, moments = vehicle._surface_loading(np.eye(3))
        width = .01 * radius / 8192
        y = .99 * radius + (np.arange(8192) + .5) * width
        strips = 2 * width * np.sqrt(radius ** 2 - y ** 2)
        centre = np.average(y, weights=strips) * direction / np.linalg.norm(direction)
        self.assertAlmostEqual(wet[i], strips.sum() / (math.pi * radius ** 2), delta=1e-9)
        np.testing.assert_allclose(moments[i], np.cross(centre, axis), atol=1e-9)

    def test_half_disk_force_acts_through_its_centroid_for_both_directions(self):
        for sign in (-1., 1.):
            vehicle = Vehicle(model_id="bluerov2_heavy")
            vehicle.p.net_buoyancy = 0.
            centre = vehicle.disks[0].copy()
            self.assertEqual(centre[2], 0.)
            centre[2] = 4 * (vehicle.fit.diameter / 2) / (3 * math.pi)
            thrust = bollard(vehicle, sign * np.eye(8)[0])[0]
            self.assertGreater(sign * thrust, 0.)
            force = thrust * vehicle.axes[0]
            # Initial velocity is zero, leaving only the mass and implicit linear damping terms.
            lhs = vehicle.mass_matrix + .01 * np.diag(vehicle.p.linear_drag)
            # Use the acceleration before the separate waterline constraint clips upward speed.
            actual = lhs @ np.r_[vehicle.s.accel, vehicle.s.omega / .01]
            np.testing.assert_allclose(actual, np.r_[force, np.cross(centre, force)], atol=1e-11)

    def test_dry_and_partially_submerged_sources_only_shed_their_wet_wake(self):
        def receiver(depth, source):
            vehicle = Vehicle(model_id="bluerov2_heavy")
            vehicle.s.pos[2] = depth * vehicle.fit.diameter - vehicle.disks[4, 2]
            self.assertGreater(vehicle.forward_wake[0, 4], 0.)
            self.assertAlmostEqual(vehicle._immersion()[0], 1.)
            return bollard(vehicle, np.eye(8)[0] + source * np.eye(8)[4])[0]

        solo = receiver(-.25, 0.)
        self.assertEqual(receiver(-.25, 1.), solo)
        self.assertEqual(receiver(0., 1.), solo)
        wet = receiver(1., 1.)
        self.assertLess(wet, solo)
        self.assertAlmostEqual(receiver(.25, 1.), .5 * (wet + solo))

    def test_load_increases_continuously_from_dry_to_fully_wet_at_fixed_attitude(self):
        for model in VEHICLE_DEFINITIONS:
            vehicle = Vehicle(model_id=model)
            for angles in ((0., 0., 0.), (.2, -.4, 1.1), (0., math.pi / 2, 0.)):
                rotation = q_matrix(q_from_euler(*angles))
                gains = []
                for depth in np.linspace(-.6, .6, 301):
                    vehicle.s.pos[2] = depth
                    gains.append(vehicle._immersion(rotation))
                np.testing.assert_array_equal(gains[0], 0.)
                np.testing.assert_array_equal(gains[-1], 1.)
                self.assertTrue(np.all(np.diff(gains, axis=0) >= 0.))
                self.assertLess(np.diff(gains, axis=0).max(), .1)

    def test_deep_flow_preserves_each_fully_wet_calibration(self):
        for model in VEHICLE_DEFINITIONS:
            vehicle = Vehicle(model_id=model)
            vehicle.s.pos[2] = 3.
            vehicle.s.q = q_from_euler(-.3, .4, .8)
            rotation = q_matrix(vehicle.s.q)
            self.assertEqual(vehicle._surface_loading(rotation), (None, None))
            command = np.linspace(-1., 1., len(vehicle.thrusters))
            shaft = vehicle._settled_shaft(command)
            vehicle.s.vel[:] = (.2, -.3, .07)
            vehicle.s.omega[:] = (.3, -.2, .1)
            flow = vehicle._flow_factor(shaft, vehicle.s.vel, vehicle.s.omega, rotation)
            expected = vehicle.p.thruster_max * shaft * abs(shaft) * flow
            np.testing.assert_array_equal(bollard(vehicle, command), expected)
