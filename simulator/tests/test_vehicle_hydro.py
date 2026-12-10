"""Coupled kinetic energy, hydrostatic signs and installed-disk regressions."""
import math
import unittest

import numpy as np

from qysim.physics import G, Vehicle, momentum_coriolis, q_from_euler, q_to_euler
from qysim.vehicles import VEHICLE_DEFINITIONS


def single_disk(depth=10., speed=0., current=0., command=1., reverse_ratio=None):
    vehicle = Vehicle()
    if reverse_ratio is not None:
        vehicle.p.reverse_ratio = reverse_ratio
    vehicle.s.pos[2] = depth
    vehicle.s.vel = speed * vehicle.axes[4]
    vehicle.current_ned = current * vehicle.axes[4]
    vehicle.step(.01, command * np.eye(6)[4])
    return vehicle


class VehicleHydroTests(unittest.TestCase):
    def test_mass_and_coriolis_structure(self):
        velocity = np.array([1., -.4, .3, .25, -.7, .8])
        for model in VEHICLE_DEFINITIONS:
            vehicle = Vehicle(model_id=model)
            for matrix in (vehicle.rigid_matrix, vehicle.added_matrix, vehicle.mass_matrix):
                np.testing.assert_allclose(matrix, matrix.T)
                self.assertGreater(min(np.linalg.eigvalsh(matrix)), 0.)
                c = momentum_coriolis(matrix @ velocity)
                self.assertAlmostEqual(velocity @ c @ velocity, 0.)
        vehicle = Vehicle()
        self.assertAlmostEqual(vehicle.added_matrix[0, 4], -.015 * vehicle.p.added_mass[0])
        self.assertAlmostEqual(vehicle.added_matrix[1, 3], .015 * vehicle.p.added_mass[1])
        oblique = np.array([1., 2., 0., 0., 0., 0.])
        loads = -momentum_coriolis(vehicle.added_matrix @ oblique) @ oblique
        sway_minus_surge = vehicle.p.added_mass[1] - vehicle.p.added_mass[0]
        self.assertAlmostEqual(loads[5], -2 * sway_minus_surge)
        # Catalogue X1 added mass is provisionally isotropic. Keep the Munk product
        # locked on an explicit anisotropic inertia.
        anisotropic = np.diag((15., 25., 30., .2, .3, .4))
        reference = -momentum_coriolis(anisotropic @ oblique) @ oblique
        self.assertAlmostEqual(reference[5], -20.)

    def test_neutral_unpowered_energy_after_impulse(self):
        for model in VEHICLE_DEFINITIONS:
            vehicle = Vehicle(model_id=model)
            vehicle.s.pos[2] = 500
            vehicle.seabed_depth = 1000
            vehicle.p.net_buoyancy = vehicle.p.gm = 0.
            idle = np.zeros(len(vehicle.thrusters))
            vehicle.step(.01, idle, np.array([8e4, -2e4, 3e4, 1e4, -2e4, 1e4]))
            previous = float('inf')
            for _ in range(300):
                velocity = np.concatenate((vehicle.s.vel, vehicle.s.omega))
                energy = .5 * velocity @ vehicle.mass_matrix @ velocity
                self.assertTrue(np.isfinite(energy))
                self.assertLessEqual(energy, previous)
                previous = energy
                vehicle.step(.01, idle)

    def test_drag_opposes_relative_flow_on_all_six_axes(self):
        for axis in range(6):
            for sign in (-1., 1.):
                v = Vehicle(model_id="bluerov2_heavy")
                v.s.pos[2] = 10
                v.p.net_buoyancy = 0.
                relative = np.eye(6)[axis] * sign * .5
                v.s.vel = relative[:3].copy()
                v.s.omega = relative[3:].copy()
                if axis < 3:
                    v.current_ned[axis] = 1.
                    v.s.vel[axis] += 1.
                dt = .01
                damping = v.p.linear_drag[axis] + .5 * v.p.quadratic_drag[axis]
                expected = -relative[axis] * damping / (v.mass_matrix[axis, axis] + dt * damping)
                v.step(dt, np.zeros(8))
                actual = np.concatenate((v.s.vel - v.current_ned, v.s.omega))
                self.assertAlmostEqual((actual[axis] - relative[axis]) / dt, expected)

    def test_static_restoring_loads(self):
        for roll, pitch in ((.1, 0.), (0., -.1)):
            v = Vehicle()
            v.s.pos[2] = 10
            v.s.q = q_from_euler(roll, pitch, 0)
            dt = 1e-7
            v.step(dt, np.zeros(6))
            loads = v.mass_matrix @ np.concatenate((v.s.vel, v.s.omega)) / dt
            buoyancy = v.p.mass * G + v.p.net_buoyancy
            self.assertAlmostEqual(loads[3], -v.p.gm * buoyancy * np.sin(roll), places=5)
            self.assertAlmostEqual(loads[4], -v.p.gm * buoyancy * np.sin(pitch), places=5)
            self.assertAlmostEqual(np.linalg.norm(loads[:3]), v.p.net_buoyancy, places=5)
            self.assertLess(loads[2], 0.)

    def test_shaft_inflow_and_ventilation(self):
        bollard = single_disk()
        forward = bollard.s.thrust[4]
        self.assertAlmostEqual(bollard.shaft[4], -np.expm1(-.01 / bollard.p.motor_tau))
        self.assertAlmostEqual(single_disk(command=-1.).s.thrust[4], -bollard.p.reverse_ratio * forward)
        self.assertAlmostEqual(single_disk(command=-1., reverse_ratio=.8).s.thrust[4], -.8 * forward)
        self.assertLess(single_disk(speed=.5).s.thrust[4], forward)
        self.assertAlmostEqual(single_disk(speed=.5, current=.5).s.thrust[4], forward)
        self.assertLess(single_disk(depth=0.).s.thrust[4], forward)
        self.assertEqual(single_disk(depth=-.2).s.thrust[4], 0.)
        # A reversal must cross zero over time.
        bollard.step(.001, -np.eye(6)[4])
        self.assertGreater(bollard.shaft[4], 0.)

    def test_pair_wake_and_hull_loss(self):
        v = Vehicle()
        v.s.pos[2] = 10
        i, j = np.unravel_index(np.argmax(v.forward_wake), v.forward_wake.shape)
        self.assertGreater(v.forward_wake[i, j], 0.)
        solo = np.eye(6)[i]
        v.step(.01, solo)
        isolated = v.s.thrust[i]
        self.assertAlmostEqual(isolated, v.p.thruster_max * v.shaft[i]**2 * (1 - v.fit.hull_loss))
        pair = Vehicle()
        pair.s.pos[2] = 10
        pair.step(.01, solo + np.eye(6)[j])
        self.assertLess(pair.s.thrust[i], isolated)

    def test_x1_full_ahead_stays_level_at_published_speed(self):
        vehicle = Vehicle()
        vehicle.s.pos[2] = 15
        vehicle.seabed_depth = 200
        command = vehicle.allocate(np.array([1., 0., 0., 0., 0., 0.]))
        pitch = []
        yaw_rate = []
        for _ in range(6000):
            vehicle.step(.01, command)
            pitch.append(q_to_euler(vehicle.s.q)[1])
            yaw_rate.append(vehicle.s.omega[2])
        self.assertLess(max(abs(value) for value in pitch), math.radians(3))
        self.assertLess(max(abs(value) for value in yaw_rate), 0.02)
        target = 4.5 * 0.514444
        self.assertLess(abs(vehicle.s.vel[0] / target - 1), 0.03)

    def test_state_thrust_is_demand_and_delivered_is_installed(self):
        from qysim.engine import Simulator

        sim = Simulator()
        sim.rc_physical.rc_lock = 0
        sim.rc_physical.right_ud = 2000
        for _ in range(80):
            sim.step()
        state = sim.viewer_state()
        demand = [round(float(x), 3) for x in sim.vehicle.command_fraction()]
        delivered = [round(float(x) / sim.vehicle.p.thruster_max, 3) for x in sim.vehicle.s.thrust]
        self.assertEqual(state["thrust"], demand)
        self.assertEqual(state["thrust_delivered"], delivered)
        self.assertTrue(any(abs(value) > 0.05 for value in demand))
        self.assertLess(max(abs(value) for value in delivered), max(abs(value) for value in demand))

    def test_wash_is_propeller_thrust_not_delivered_force(self):
        from qysim.engine import vehicle_world_source

        moving = single_disk(speed=.5)
        propeller = moving.p.thruster_max * moving.shaft[4] * abs(moving.shaft[4])
        self.assertLess(moving.s.thrust[4], propeller)
        self.assertAlmostEqual(moving.efflux_thrust()[4], propeller)
        dry = single_disk(depth=-1.)
        self.assertEqual(dry.efflux_thrust()[4], 0.)
        # A thrust written straight into the state, with no step, is its own wash.
        written = Vehicle()
        written.s.thrust[:] = np.arange(6.)
        np.testing.assert_allclose(written.efflux_thrust(), np.arange(6.))

        class Pilot:
            vehicle = moving
            vehicle_id = "rov"
            rc = type("Rc", (), {"right_switch": 0})()

        jets = vehicle_world_source(Pilot())["jets"]
        np.testing.assert_allclose([jet[2] for jet in jets], abs(moving.efflux_thrust()))

    def test_station_hold_in_cross_current_holds_the_old_error(self):
        from qysim.controller import FlightController

        vehicle = Vehicle()
        vehicle.s.pos[2] = 20
        vehicle.seabed_depth = 100
        vehicle.current_ned[1] = .4
        controller = FlightController(vehicle)
        controller.depth_hold = 20
        errors = []
        for _ in range(1500):
            motors = controller.update(.01, {}, "A", False, True, 0, assist=2, dvl_valid=True)
            vehicle.step(.01, motors)
            errors.append(np.linalg.norm(vehicle.s.pos[:2]))
        errors = np.asarray(errors)
        # Before the six-axis model: peak 0.0685 m, RMS 0.0335 m (P0 bench station case).
        self.assertLess(errors.max(), .0685)
        self.assertLess(np.sqrt(np.mean(errors ** 2)), .0335)
        self.assertLess(errors[-1], .01)

    def test_hold_damping_reads_filtered_dvl_velocity(self):
        from types import SimpleNamespace

        from qysim.controller import HOLD_VELOCITY_TAU, FlightController

        vehicle = Vehicle()
        vehicle.s.pos[2] = 20
        controller = FlightController(vehicle)
        controller.assist_level = 2
        pilot = {"surge": 0.0, "sway": 0.0, "heave": 0.0}
        frame = SimpleNamespace(q=vehicle.s.q.copy(), vel_world=np.zeros(3), pos=np.zeros(3), depth=20.0, vz=0.0)
        for _ in range(5):
            controller.assist_force(.01, pilot, "A", True, frame)
        self.assertIsNotNone(controller.position_hold)
        # One DVL ping 0.1 m/s off: the hold's damping sees only the first-order filtered share of it.
        frame.vel_world = np.array([.1, 0.0, 0.0])
        controller.assist_force(.01, pilot, "A", True, frame)
        self.assertAlmostEqual(controller.hold_velocity[0], .1 * .01 / (HOLD_VELOCITY_TAU + .01))
        self.assertIsNotNone(controller.position_hold)

    def test_released_assist_does_not_creep(self):
        from qysim.controller import FlightController

        for assist in (1, 2):
            vehicle = Vehicle()
            vehicle.s.pos[2] = 20
            controller = FlightController(vehicle)
            for tick in range(3000):
                pilot = {"surge": 1 if tick < 1500 else 0}
                motors = controller.update(.01, pilot, "A", False, False, assist=assist, profile="sport")
                vehicle.step(.01, motors)
            # Before the release anti-windup the cruise integral held 0.085 m/s indefinitely.
            self.assertLess(abs(vehicle.world_velocity()[0]), .01)
            if assist == 2:
                self.assertTrue(controller.assist_state()["holding"])
