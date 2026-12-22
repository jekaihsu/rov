"""Attitude and depth loops matched to the motor lag (qysim/stabiliser.py)."""
import math
import unittest

import numpy as np

from qysim.controller import FlightController
from qysim.motion_fits import CONTROL_LOOPS, STICK_YAW_RATE, UNSTEADY_FITS
from qysim.physics import Vehicle
from qysim.stabiliser import RateLoop, braking_rate, headroom, share_motors
from qysim.vehicles import VEHICLE_DEFINITIONS, thrust_rise_time
from tools.physics_bench.real_flight import build, fly, site

DT = .01
MODELS = tuple(VEHICLE_DEFINITIONS)
HOLD = {"keep_depth": 1}


def flown(model, seconds, *packets):
    return fly(site, model, seconds, packets)


def index(seconds):
    return round(seconds / DT) - 1


class LoopGainTests(unittest.TestCase):
    def test_gain_follows_the_motor_lag(self):
        for model in MODELS:
            with self.subTest(model=model):
                vehicle = Vehicle(model_id=model)
                loops = FlightController(vehicle).stabiliser
                lag = thrust_rise_time(vehicle.p.motor_tau) + UNSTEADY_FITS[model].delay_s
                self.assertAlmostEqual(loops.rate_gain * lag, .5)
                self.assertAlmostEqual(loops.rate_gain / loops.hold_gain, CONTROL_LOOPS["outer_ratio"]["value"])

    def test_rate_loop_keeps_a_margin_against_motor_lag_and_delay(self):
        """Sensitivity peak of the cascade below 2 on every axis: a phase margin of at least 29 deg."""
        frequency = np.geomspace(.05, 200., 4000)
        s = 1j * frequency
        for model in MODELS:
            with self.subTest(model=model):
                vehicle = Vehicle(model_id=model)
                loops = FlightController(vehicle).stabiliser
                # The slowest case, a thrust that starts from a stopped propeller.
                rise = thrust_rise_time(vehicle.motor_lag.max())
                motor = np.exp(-s * UNSTEADY_FITS[model].delay_s) / (1. + s * rise)
                inertia = vehicle.mass_matrix.diagonal()
                for axis, loop in ((2, loops.climb), *zip((3, 4, 5), loops.turn)):
                    if loop.limit < 1e-9:
                        continue
                    self.assertAlmostEqual(loop.inertia, inertia[axis])
                    righting = loops.righting / loop.inertia if axis in (3, 4) else 0.
                    hull = s * s + vehicle.p.linear_drag[axis] / loop.inertia * s + righting
                    demand = loop.gain * (1. + loop.reset_rate / s) * (s + loops.hold_gain)
                    self.assertLess(np.abs(1. / (1. + demand * motor / hull)).max(), 2., (model, axis))

    def test_ideal_sensors_keep_the_former_law(self):
        controller = FlightController(Vehicle())
        controller.update(DT, {"yaw": 1.}, "A", False, True)
        self.assertEqual(controller.stabiliser.turn[2].reference, 0.)


class ReferenceTests(unittest.TestCase):
    def test_braking_rate_is_linear_near_and_stops_in_time_from_afar(self):
        gain, limit = 1.5, 4.7
        self.assertAlmostEqual(braking_rate(.1, gain, limit), .15)
        far = braking_rate(3., gain, limit)
        self.assertLess(far, gain * 3.)
        self.assertLessEqual(far ** 2 / (2. * limit), 3.)
        self.assertEqual(braking_rate(-3., gain, limit), -far)
        knee = limit / gain ** 2
        self.assertAlmostEqual(braking_rate(knee - 1e-9, gain, limit), braking_rate(knee + 1e-9, gain, limit), 6)

    def test_integral_stops_when_the_motors_are_out_of_thrust(self):
        loop = RateLoop(2., 4., .5, 0., 0., 10.)
        for _ in range(500):
            loop.act(DT, 1., 0., 100., False, True)
        self.assertEqual(loop.carried, 0.)
        for _ in range(500):
            loop.act(DT, .5, 0., 100., False, False)
        grown = loop.carried
        self.assertGreater(grown, 0.)
        loop.act(DT, -.5, 0., 100., False, True)
        self.assertLess(loop.carried, grown)


class MotorSharingTests(unittest.TestCase):
    def test_headroom_is_exact(self):
        base = np.array([.5, -.5, 0.])
        self.assertAlmostEqual(headroom(base, np.array([1., 0., 0.])), .5)
        self.assertAlmostEqual(headroom(base, np.array([0., 1., 0.])), 1.5)
        self.assertEqual(headroom(base, np.zeros(3)), math.inf)

    def test_a_light_demand_is_mixed_as_before(self):
        for model in MODELS:
            vehicle = Vehicle(model_id=model)
            steady = np.array([0., 0., .2, 0., 0., .1])
            pilot = np.array([.2, .1, 0., 0., 0., 0.])
            motors, met = share_motors(vehicle, steady, pilot)
            self.assertTrue(met)
            np.testing.assert_allclose(motors, vehicle.allocate(steady + pilot), atol=1e-12)

    def test_attitude_keeps_its_moment_while_the_pilot_asks_for_everything(self):
        vehicle = Vehicle(model_id="bluerov2_heavy")
        steady = np.array([0., 0., 0., 0., 0., .3])
        motors, met = share_motors(vehicle, steady, np.array([1., 0., 0., 0., 0., 0.]))
        self.assertTrue(met)
        self.assertLessEqual(np.abs(motors).max(), 1. + 1e-12)
        delivered = vehicle.B @ motors * vehicle.p.thruster_max
        self.assertAlmostEqual(delivered[5], .3 * vehicle.authority[5], places=6)
        self.assertGreaterEqual(delivered[0], .5 * vehicle.authority[0])

    def test_a_hard_turn_never_stops_the_travel(self):
        vehicle = Vehicle(model_id="bluerov2_heavy")
        motors, met = share_motors(vehicle, np.array([0., 0., 0., 0., 0., 1.]), np.array([1., 0., 0., 0., 0., 0.]))
        self.assertFalse(met)
        self.assertLessEqual(np.abs(motors).max(), 1. + 1e-12)
        delivered = vehicle.B @ motors * vehicle.p.thruster_max
        least = CONTROL_LOOPS["thrust_floor"]["value"]
        self.assertAlmostEqual(delivered[0], least * vehicle.authority[0], places=6)
        self.assertGreater(delivered[5], 0.)


class FlightTests(unittest.TestCase):
    def test_a_released_turn_runs_on_then_holds_where_it_stopped(self):
        """The recorded vehicle turned on for 0.17-0.31 s times its rate and swung back a few degrees."""
        for model in MODELS:
            with self.subTest(model=model):
                data = flown(model, 12, (0, HOLD), (2, {**HOLD, "left_lr": 2000}), (6, HOLD))
                heading = np.degrees(np.unwrap(np.radians(data["yaw_deg"])))
                release = index(6)
                rate = data["yaw_rate_deg_s"][release - 50:release].mean()
                self.assertAlmostEqual(rate / STICK_YAW_RATE[model]["value"], 1., delta=.45)
                run_on = heading[release:].max() - heading[release]
                self.assertTrue(.1 < run_on / rate < .4, run_on / rate)
                self.assertLess(heading[release:].max() - heading[-1], 3.6)
                # The vehicle whose motors have no brake hunts a little inside their dead band.
                self.assertLess(np.ptp(heading[-300:]), 2.5)

    def test_a_released_descent_brakes_and_holds_the_depth_it_reached(self):
        for model in MODELS:
            with self.subTest(model=model):
                data = flown(model, 12, (0, HOLD), (2, {**HOLD, "left_wave": 1000}), (6, HOLD))
                depth = data["depth_m"]
                release = index(6)
                run_on = depth[release:].max() - depth[release]
                self.assertTrue(.05 < run_on < .4, run_on)
                self.assertLess(depth[release:].max() - depth[-1], .05)
                self.assertLess(np.ptp(depth[-200:]), .03)

    def test_a_steady_moment_leaves_no_steady_angle(self):
        sim = build(site, "x1")
        sim.apply_viewer_rc({"rc_lock": 0, "keep_depth": 1})
        for _ in range(3000):
            sim.tool_wrench = np.array([0., 0., 0., 0., 4., 1.])
            sim.step()
        roll, pitch, yaw = np.degrees(sim.vehicle.euler)
        self.assertLess(abs(pitch), .3)
        self.assertLess(abs(yaw), 1.)

    def test_an_autopilot_depth_target_is_flown_to(self):
        sim = build(site, "x1")
        sim.apply_viewer_rc({"rc_lock": 0, "keep_depth": 1})
        for _ in range(200):
            sim.step()
        sim.controller.depth_hold += 1.
        target = sim.controller.depth_hold
        for _ in range(900):
            sim.step()
        self.assertEqual(sim.controller.depth_hold, target)
        self.assertAlmostEqual(sim.sensors.depth(sim), target, delta=.02)

    def test_sensor_noise_does_not_rattle_the_thrusters(self):
        data = flown("x1", 10, (0, HOLD))
        for motor in range(1, 7):
            self.assertLess(data[f"thrust{motor}_N"][400:].std(), 2.)

    def test_full_ahead_stays_near_level_and_on_depth(self):
        for model, most in (("x1", 5.5), ("bluerov2_heavy", 6.), ("falcon", 20.)):
            with self.subTest(model=model):
                data = flown(model, 9, (0, HOLD), (2, {**HOLD, "right_ud": 2000}))
                self.assertLess(np.abs(data["pitch_deg"][200:]).max(), most)
                self.assertLess(np.abs(data["pitch_deg"][600:].mean()), 4.)
                self.assertLess(np.abs(data["depth_m"][200:] - 12.).max(), .2)


if __name__ == "__main__":
    unittest.main()
