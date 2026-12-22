"""Regression experiments for nonuniform currents, ballast, point loads and the manipulator."""
import math
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import numpy as np

from qysim.controller import FlightController
from qysim.engine import Simulator, hull_flow_points
from qysim.hull_contact import inverse_mass_matrix
from qysim.operations import JOINT_RAMP_S, JOINT_SPEED, OBJECT_ADDED_KG, arm_points
from qysim.physics import G, Vehicle, q_from_euler, q_matrix, skew
from qysim.power import PowerSystem
from qysim.rc import RCState
from qysim.room import Room
from qysim.trim import Part, RHO_FRESH, RHO_REF, assemble
from tests.test_operations import item_at_tip, operator


class TrimAndFlowTests(unittest.TestCase):
    def test_off_axis_mass_changes_coupling_and_rotational_energy(self):
        for model in ("x1", "falcon", "bluerov2_heavy"):
            v = Vehicle(model_id=model)
            before = v.mass_matrix.copy()
            parts = [Part("tool", 2, .001, (.33, -.12, .19)), Part("lead", .7, .0001, (-.4, 0., .16))]
            v.trim_load = assemble(v.p, RHO_REF, parts, "keel")
            motion = np.array([.5, .2, -.1, .2, 1.1, .3])
            extra = v.mass_matrix - before
            energy = sum(p.mass * np.linalg.norm(motion[:3] + np.cross(motion[3:], p.pos))**2 for p in parts)
            self.assertAlmostEqual(motion @ extra @ motion, energy, places=12)
            np.testing.assert_allclose(v.mass_matrix, v.mass_matrix.T)
            np.testing.assert_allclose(inverse_mass_matrix(v) @ v.mass_matrix, np.eye(6), atol=1e-13)
            v.trim_load = None
            np.testing.assert_array_equal(v.mass_matrix, before)

    def test_hydrostatic_moment_about_the_model_origin(self):
        v = Vehicle()
        tool = Part("tool", .8, .00012, (.3, -.12, .4))
        v.trim_load = assemble(v.p, RHO_REF, [tool], "keel")
        v.s.pos[2] = 10.
        v.step(1.e-8, np.zeros_like(v.s.thrust))
        wrench = v.mass_matrix @ np.r_[v.s.vel, v.s.omega] / 1.e-8
        weight = [0., 0., G * (tool.mass - RHO_REF * tool.volume)]
        np.testing.assert_allclose(wrench[:3], np.array(weight) - [0., 0., v.p.net_buoyancy], atol=1.e-7)
        np.testing.assert_allclose(wrench[3:], np.cross(tool.pos, weight), atol=1.e-7)

    def test_density_scales_fluid_inertia_and_bollard_force_only(self):
        v = Vehicle()
        fresh = Vehicle()
        fresh.trim_load = assemble(fresh.p, RHO_FRESH, (), "keel")
        ratio = RHO_FRESH / RHO_REF
        np.testing.assert_allclose(fresh.added_matrix, ratio * v.added_matrix)
        np.testing.assert_array_equal(fresh.rigid_matrix, v.rigid_matrix)
        for boat in (v, fresh):
            boat.s.pos[2] = 3.
            boat.step(.01, np.ones_like(boat.s.thrust))
        np.testing.assert_allclose(fresh.s.thrust, ratio * v.s.thrust)
        np.testing.assert_array_equal(fresh.shaft, v.shaft)

    def test_opposed_jets_turn_a_stationary_hull_with_quadratic_drag(self):
        v = Vehicle()
        points = hull_flow_points(v.definition)
        v.s.q = q_from_euler(.2, -.12, .4)
        rotation = q_matrix(v.s.q)
        local = np.zeros_like(points)
        local[:2, 1] = [.65, -.65]
        v.current_points = points, local @ rotation.T
        lin = np.asarray(v.p.linear_drag)
        force, moment = v._uneven_flow_wrench(np.zeros(3), lin, rotation)
        np.testing.assert_allclose(force, 0., atol=1.e-12)
        expected = (points[0, 0] - points[1, 0]) * (.65 * lin[1] + .65**2 * v.quad_drag[1]) / 6
        self.assertAlmostEqual(moment[2], expected, places=11)
        v.s.omega[2] = .4
        _, spinning = v._uneven_flow_wrench(np.zeros(3), lin, rotation)
        self.assertLess(spinning[2], expected)

    def test_one_hub_in_a_jet_uses_local_inflow_and_orientation(self):
        sim = Simulator("open_water", seed=4)
        v = sim.vehicle
        v.s.q = q_from_euler(.24, -.18, 1.3)
        rotation = q_matrix(v.s.q)
        v.s.pos[2] = 5.
        samples = sim.flow_query_points()
        np.testing.assert_allclose(samples[-len(v.disks):], v.s.pos + v.disks @ rotation.T)
        water = np.zeros_like(samples)
        water[-1] = -1.2 * rotation @ v.axes[-1]
        with patch.object(sim.world, "current_at_many", return_value=water) as query:
            v.current_ned = sim._sample_flow(v.s)
            query.assert_called_once()
        v.shaft[:] = 1.
        reference = v._installation_gain(v.shaft, np.zeros(3), np.zeros(3))
        v.step(.01, np.ones_like(v.shaft))
        actual = v.s.thrust / v.p.thruster_max
        np.testing.assert_allclose(actual[:-1], reference[:-1])
        self.assertLess(actual[-1], reference[-1])


class ManipulatorTests(unittest.TestCase):
    def test_unpowered_arm_cannot_move_or_capture_a_new_load(self):
        sim = operator()
        sim.power = PowerSystem(sim.model_id)
        sim.tether = SimpleNamespace(broken=False, length=50.)
        sim.battery = 100.
        item = item_at_tip(sim)
        op = sim.operations
        before = op.joints.copy()
        op.target[0] = 30.
        # Arm integration runs before this tick's supply allocation.
        sim.power.trip()
        op.step(.01)
        np.testing.assert_array_equal(op.joints, before)
        self.assertIsNone(item["held_by"])
        sim.power.reset()
        sim.tether.broken = True
        op.step(.01)
        np.testing.assert_array_equal(op.joints, before)
        self.assertIsNone(item["held_by"])
        sim.power.apply(sim, np.zeros_like(sim.vehicle.s.thrust), sim.rc)
        op.step(.01)
        self.assertIsNone(op.held)
        sim.tether.broken = False
        sim.power.apply(sim, np.zeros_like(sim.vehicle.s.thrust), sim.rc)
        op.step(.01)
        self.assertEqual(op.held, item["id"])

    def test_power_loss_in_mid_slew_keeps_a_rated_load_in_the_jaws(self):
        for mass in (4., 8.):
            sim = operator()
            sim.power = PowerSystem(sim.model_id)
            sim.tether = SimpleNamespace(broken=False, length=50.)
            sim.battery = 100.
            item = item_at_tip(sim, mass, mass * .75)
            op = sim.operations
            op.step(.01)
            self.assertEqual(op.held, item["id"])
            op.target[0] = 60.
            for _ in range(60):
                op.step(.01)
            self.assertGreater(abs(op.joint_rate[0]), 20.)
            sim.power.trip()
            start = op.joints[0]
            for _ in range(40):
                op.step(.01)
                self.assertEqual(op.held, item["id"], op.status)
            # It runs down over the actuator ramp, then stays put short of the target.
            self.assertEqual(op.joint_rate[0], 0.)
            self.assertLess(op.joints[0] - start, 4.)
            self.assertLess(op.joints[0], 60.)

    def test_disconnect_freezes_a_moving_arm(self):
        sim = operator()
        sim.controller = FlightController(sim.vehicle)
        sim.rc_physical = sim.rc
        sim.rc_sdk = RCState()
        sim.input_latched = False
        sim.control_generation = 0
        op = sim.operations
        op.target[0] = 60.
        for _ in range(50):
            op.step(.01)
        self.assertGreater(op.joint_rate[0], 0.)
        before = op.joints.copy()
        Room.lock(sim)
        np.testing.assert_array_equal(op.tip_rate, 0.)
        for _ in range(25):
            op.step(.01)
            np.testing.assert_array_equal(op.joints, before)

    def test_inelastic_capture_conserves_momentum_and_release_restores_matrix(self):
        sim = operator()
        item = item_at_tip(sim)
        v = sim.vehicle
        v.s.vel[:] = (.31, .07, .04)
        item["vel"][:] = (0., .24, .1)
        previous = v.mass_matrix.copy()
        jacobian = np.hstack((np.eye(3), -skew(arm_points(sim.operations.joints)[-1])))
        mass = item["mass"] + OBJECT_ADDED_KG
        before = np.r_[v.s.vel, v.s.omega]
        momentum = previous @ before + mass * jacobian.T @ item["vel"]
        energy = before @ previous @ before + mass * item["vel"] @ item["vel"]
        sim.operations.step(.01)
        after = np.r_[v.s.vel, v.s.omega]
        np.testing.assert_allclose(v.mass_matrix @ after, momentum, atol=1.e-12)
        self.assertLess(after @ v.mass_matrix @ after, energy)
        self.assertGreater(np.linalg.norm(v.s.omega), 0.)
        sim.operations.release()
        np.testing.assert_allclose(item["vel"], jacobian @ after)
        np.testing.assert_array_equal(v.mass_matrix, previous)

    def test_moving_arm_has_bounded_acceleration_and_transfers_tip_speed(self):
        sim = operator()
        item = item_at_tip(sim, 5., 4.)
        op = sim.operations
        op.step(.01)
        op.target[0] = 30.
        for _ in range(50):
            last = op.joint_rate.copy()
            op.step(.01)
            self.assertLessEqual(np.max(abs(op.joint_rate - last)), JOINT_SPEED / JOINT_RAMP_S * .01 + 1e-10)
            self.assertEqual(op.held, item["id"])
        speed = np.linalg.norm(item["vel"])
        self.assertGreater(speed, .25)
        sim.vehicle.s.q = q_from_euler(0., 0., math.pi / 2)
        op.sync_held()
        expected = item["vel"].copy()
        op.release()
        np.testing.assert_allclose(item["vel"], expected)
        self.assertAlmostEqual(np.linalg.norm(item["vel"]), speed)
        self.assertLess(item["vel"][0], 0.)

    def test_arm_reaches_target_without_overload_or_overshoot(self):
        sim = operator()
        ob = item_at_tip(sim, 6., 4.)
        op = sim.operations
        op.step(.01)
        op.target[0] = 20.
        for _ in range(150):
            op.step(.01)
            self.assertLessEqual(op.joints[0], 20. + 1.e-10)
            self.assertEqual(op.held, ob["id"])
        self.assertAlmostEqual(op.joints[0], 20.)
        self.assertAlmostEqual(op.joint_rate[0], 0.)
