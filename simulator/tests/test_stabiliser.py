"""Attitude and depth loops matched to the motor lag (qysim/stabiliser.py)."""
import math
import unittest

import numpy as np

from qysim.controller import FlightController
from qysim.model_o import demand_thrust
from qysim.motion_fits import CONTROL_LOOPS, STICK_YAW_RATE, UNSTEADY_FITS
from qysim.physics import Vehicle
from qysim.stabiliser import RateLoop, braking_rate, headroom, share_motors
from qysim.station import allocate_limited_station
from qysim.vehicles import VEHICLE_DEFINITIONS, thrust_rise_time
from tools.physics_bench.real_flight import build, fly, site

DT = .01
MODELS = tuple(VEHICLE_DEFINITIONS)
HOLD = {"keep_depth": 1}


def flown(model, seconds, *packets):
    return fly(site, model, seconds, packets)


def index(seconds):
    return round(seconds / DT) - 1


def motor_through_zero(lag, frequency, steps=400, cycles=6):
    """First harmonic of the thrust when a sine demand drives the shaft model back and forth through a stop.

    Thrust grows with the square of the speed, so both the demand and its response scale alike and the result does
    not depend on the size of the demand.
    """
    turn = 2. * math.pi / steps
    blend = -np.expm1(-turn / (frequency * lag))
    shaft, total = np.zeros_like(frequency), np.zeros_like(frequency, dtype=complex)
    for step in range(steps * cycles):
        demand = math.sin((step + .5) * turn)
        shaft += (math.copysign(math.sqrt(abs(demand)), demand) - shaft) * blend
        if step >= steps * (cycles - 1):
            total += shaft * np.abs(shaft) * np.exp(-1j * (step + 1) * turn)
    return 2j * total / steps


class LoopGainTests(unittest.TestCase):
    def test_gains_follow_the_delay_that_each_loop_has_to_live_with(self):
        for model in MODELS:
            with self.subTest(model=model):
                vehicle = Vehicle(model_id=model)
                loops = FlightController(vehicle).stabiliser
                delay = UNSTEADY_FITS[model].delay_s
                outer = CONTROL_LOOPS["outer_ratio"]["value"]
                self.assertAlmostEqual(loops.rate_gain * (delay + CONTROL_LOOPS["gyro_filter_s"]["value"]), .5)
                self.assertAlmostEqual(loops.rate_gain / loops.hold_gain, outer)
                self.assertAlmostEqual(loops.climb_gain * (delay + thrust_rise_time(vehicle.p.motor_tau)), .5)
                self.assertAlmostEqual(loops.climb_gain / loops.depth_gain, outer)
                self.assertEqual({loop.lead for loop in loops.turn}, {vehicle.motor_lag.max()})
                self.assertEqual(loops.climb.lead, 0.)

    def test_every_loop_keeps_a_margin_against_motor_lag_and_delay(self):
        """Sensitivity peak of the cascade below 2 on every axis: a phase margin of at least 29 deg.

        Once with the propellers loaded, where thrust follows with the lag of the shaft, and once with a thrust that
        swings through zero, where it follows the shaft model through its stop.
        """
        frequency = np.geomspace(.05, 200., 1500)
        s = 1j * frequency
        for model in MODELS:
            vehicle = Vehicle(model_id=model)
            loops = FlightController(vehicle).stabiliser
            lag = vehicle.motor_lag.max()
            wait = np.exp(-s * (UNSTEADY_FITS[model].delay_s + DT / 2.))
            inertia = vehicle.mass_matrix.diagonal()
            for state, motor in (("loaded", 1. / (1. + s * lag)), ("through zero", motor_through_zero(lag, frequency))):
                for axis, loop in ((2, loops.climb), *zip((3, 4, 5), loops.turn)):
                    if loop.limit < 1e-9:
                        continue
                    with self.subTest(model=model, axis=axis, motor=state):
                        self.assertAlmostEqual(loop.inertia, inertia[axis])
                        righting = loops.righting / loop.inertia if axis in (3, 4) else 0.
                        hull = s * s + vehicle.p.linear_drag[axis] / loop.inertia * s + righting
                        hold = loops.depth_gain if axis == 2 else loops.hold_gain
                        felt = s * (1. + loop.lead * s) / (1. + loop.smooth * s)
                        demand = loop.gain * (hold + felt + loop.reset_rate * (hold + s) / s)
                        self.assertLess(np.abs(1. / (1. + demand * motor * wait / hull)).max(), 2.)

    def test_the_lead_starts_without_a_kick_and_follows_a_commanded_turn(self):
        loop = RateLoop(2., 10., 0., 0., 0., 100., .05, .013)
        self.assertAlmostEqual(loop.felt(DT, 1.5), 1.5)
        # A turn that speeds up as commanded needs its inertia and nothing else, once the filter has settled.
        loop.reset()
        for step in range(1, 200):
            load = loop.act(DT, 1e9, .4 * step * DT, .4, True, False)
        self.assertAlmostEqual(load, 2. * .4 * (1. + 10. * loop.smooth), delta=.02)

    def test_gyro_noise_does_not_rattle_the_thrusters(self):
        """0.1 deg/s rms of white noise, more than the gyro of a small autopilot shows at this rate."""
        for model in MODELS:
            with self.subTest(model=model):
                sim = build(site, model)
                sim.apply_viewer_rc({"rc_lock": 0, **HOLD})
                attitude, noise = sim.controller.stabiliser.attitude, np.random.default_rng(3)

                def noisy(dt, q_now, omega, *rest, **named):
                    return attitude(dt, q_now, omega + math.radians(.1) * noise.standard_normal(3), *rest, **named)

                sim.controller.stabiliser.attitude = noisy
                thrust = []
                for _ in range(1000):
                    sim.step()
                    thrust.append(sim.vehicle.s.thrust.copy())
                self.assertLess(np.std(thrust[400:], axis=0).max(), .02 * sim.vehicle.p.thruster_max)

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

    def test_the_mixer_knows_how_far_each_motor_goes(self):
        """The published sheet ends at 39.9 N astern against 51.5 N ahead, at 16 V."""
        vehicle = Vehicle(model_id="bluerov2_heavy")
        for volts in (16., 12.):
            vehicle.supply_voltage = volts
            for limit, command in zip(vehicle.motor_limits(), (-1., 1.)):
                full = float(demand_thrust(command, volts, vehicle.p.thruster_max))
                self.assertAlmostEqual(limit * vehicle.p.thruster_max, full, places=6)
        low, high = Vehicle(model_id="x1").motor_limits()
        np.testing.assert_allclose(low, -1.)
        self.assertLess(high.min(), 1.)
        self.assertEqual(Vehicle(model_id="falcon").motor_limits(), (-1., 1.))

    def test_backing_up_leaves_room_for_the_heading(self):
        for model in ("x1", "bluerov2_heavy"):
            for turn in (.1, -.1):
                with self.subTest(model=model, turn=turn):
                    vehicle = Vehicle(model_id=model)
                    steady = np.array([0., 0., 0., 0., 0., turn])
                    motors, met = share_motors(vehicle, steady, np.array([-1., 0., 0., 0., 0., 0.]))
                    low, high = vehicle.motor_limits()
                    self.assertTrue(met)
                    self.assertTrue(np.all(motors >= low - 1e-12) and np.all(motors <= high + 1e-12))
                    delivered = vehicle.B @ motors * vehicle.p.thruster_max
                    self.assertAlmostEqual(delivered[5], turn * vehicle.authority[5], places=6)
                    self.assertLess(delivered[0], -.6 * vehicle.authority[0] * min(1., -np.min(low)))

    def test_a_limited_station_hold_stays_within_the_motors(self):
        vehicle = Vehicle(model_id="bluerov2_heavy")
        low, high = vehicle.motor_limits()
        force, torque = np.zeros(3), np.array([0., 0., .1])
        motors = allocate_limited_station(vehicle, force, torque, np.array([-3., 0., 0.]), low, high)
        self.assertAlmostEqual(motors.min(), low)
        delivered = vehicle.B @ motors * vehicle.p.thruster_max
        self.assertAlmostEqual(delivered[5], .1 * vehicle.authority[5], places=6)


class FlightTests(unittest.TestCase):
    def test_full_thrust_the_weaker_way_keeps_heading_and_attitude(self):
        """Without the motor limits in the mixer the small vehicle turned 40 deg backing up and pitched 22 deg."""
        for model, channel in (("x1", "right_ud"), ("bluerov2_heavy", "right_ud"), ("bluerov2_heavy", "left_wave")):
            with self.subTest(model=model, channel=channel):
                data = flown(model, 9, (0, {}), (1, {channel: 1000}), (6, {}))
                heading = np.degrees(np.unwrap(np.radians(data["yaw_deg"])))
                self.assertLess(np.abs(heading - heading[0]).max(), 8.)
                self.assertLess(np.abs(data["pitch_deg"]).max(), 10.)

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

    def test_a_turn_stops_like_the_recorded_ones(self):
        """51 recorded stops: the angle turned after the release over the rate at release, 0.16-0.32 s for 8 in 10."""
        for model in ("x1", "bluerov2_heavy"):
            for push, stick in ((0, 330), (200, 400)):
                with self.subTest(model=model, push=push):
                    ahead = {**HOLD, "right_ud": 1500 + push}
                    data = flown(model, 9, (0, HOLD), (1, ahead), (3, {**ahead, "left_lr": 1500 + stick}), (6, ahead))
                    heading = np.degrees(np.unwrap(np.radians(data["yaw_deg"])))
                    release = index(6)
                    turned = heading[release:].max() - heading[release]
                    self.assertTrue(.16 < turned / data["yaw_rate_deg_s"][release] < .32)

    def test_an_uneven_stream_tilts_the_hull_only_a_little(self):
        """1.5 N m at 0.25 Hz about each axis. Loops that waited for the thrust rise time let it swing 17 deg."""
        sim = build(site, "bluerov2_heavy")
        sim.apply_viewer_rc({"rc_lock": 0, **HOLD})
        angles = []
        for step in range(1600):
            load = 1.5 * math.sin(.5 * math.pi * step * DT)
            sim.tool_wrench = np.array([0., 0., 0., load, load, load])
            sim.step()
            angles.append(sim.vehicle.euler)
        angles = np.degrees(np.unwrap(angles, axis=0))[400:]
        self.assertLess(np.abs(angles - angles.mean(0)).max(), 5.)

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
