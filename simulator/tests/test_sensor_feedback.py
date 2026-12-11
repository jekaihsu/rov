"""Sensor noise, filtered feedback, geometry rejection and imaging fan regressions."""
import math
import unittest

import numpy as np

from qysim.engine import Simulator
from qysim.navigation import Waypoint
from qysim.physics import q_from_euler
from qysim.sensors import SENSOR_STREAMS, SensorConfig
from qysim.sonar import scan
from qysim.world import Box, World
from tests.test_sensors import NAV, calm, hover, relocate


class FeedbackTests(unittest.TestCase):
    def test_temperature_offset_and_pressure_statistics(self):
        cfg = SensorConfig(depth_reference_c=10, depth_zero_sigma_m=0)
        sim = Simulator("open_water", 31, sensor_config=cfg)
        sim.vehicle.s.pos[2] = 20
        samples = [sim.sensors._depth_reading(sim) for _ in range(4096)]
        self.assertAlmostEqual(np.mean(samples), 20 + (23 - 10) * cfg.depth_temp_m_per_c, delta=0.0003)
        self.assertAlmostEqual(np.std(samples), cfg.depth_noise_m, delta=0.0003)

    def test_gyro_walk_increment_statistics(self):
        sim = Simulator("open_water", 17)
        cfg = sim.sensor_config
        bias = [sim.sensors.gyro_bias]
        for _ in range(1600):
            sim.sensors.step(sim.dt, sim)
            bias.append(sim.sensors.gyro_bias)
        increments = np.diff(bias)
        sigma = math.radians(cfg.gyro_walk_deg_min) / 60 * math.sqrt(sim.dt / 60)
        self.assertAlmostEqual(np.mean(increments), 0, delta=sigma * .1)
        self.assertAlmostEqual(np.std(increments), sigma, delta=sigma * .08)

    def test_pressure_rate_and_apparent_tilt(self):
        sim = Simulator("open_water", 33)
        sim.vehicle.s.q = q_from_euler(0, 0, 0)
        sim.sensors.reset(sim)
        sim.vehicle.s.accel[0] = 1
        for _ in range(200):
            sim.vehicle.s.pos[2] += .002
            sim.sensors.step(.01, sim)
        roll, pitch, _ = sim.sensors.attitude(sim)
        # First-order approach to the apparent-gravity tilt over the 2 s push.
        expected = math.atan(1 / 9.81) * -math.expm1(-2.0 / sim.sensor_config.tilt_tau_s)
        self.assertAlmostEqual(math.degrees(pitch), math.degrees(expected), delta=.1)
        self.assertAlmostEqual(roll, 0)
        self.assertAlmostEqual(sim.sensors.frame.vz, .2, delta=.06)
        self.assertAlmostEqual(sim.sensors.frame.omega[2], sim.sensors.gyro_bias)
        self.assertEqual(sim.viewer_state()["sensors"]["pitch"], round(math.degrees(pitch), 2))

    def test_net_and_tilt_disable_assist(self):
        for reason in ("net", "tilt"):
            with self.subTest(reason=reason):
                sim = Simulator("open_water", 34)
                sim.vehicle.s.pos[:] = (0, 0, 10)
                if reason == "net":
                    sim.world.obstacles = [Box("pen floor", (0, 0, 12), (6, 6, .025), kind="pen_net")]
                else:
                    sim.vehicle.s.q = q_from_euler(0, math.radians(50), 0)
                sim.rc_physical.assist = 2
                sim.rc_physical.rc_lock = 0
                sim.step()
                self.assertEqual(sim.sensors.frame.dvl_reason, reason)
                self.assertFalse(sim.sensors.frame.dvl_valid)
                self.assertEqual(sim.controller.assist_level, 0)

    def test_sidelobe_next_to_narrow_target(self):
        world = World(50)
        world.obstacles = [Box("target", (10.13, 0, 5), (.1, .1, 1))]
        args = world, np.array([0., 0., 5.]), q_from_euler(0, 0, 0)
        frame = scan(*args, noise=0, multipath=0)
        distance = frame["distance_m"][128]
        self.assertAlmostEqual(distance / .05, round(distance / .05))
        self.assertEqual(frame["distance_m"][132], 30)
        self.assertEqual(frame["sidelobe_m"][132], distance)
        self.assertGreater(frame["sidelobe_intensity"][132], 0)
        self.assertNotIn("sidelobe_m", scan(*args, ideal=True))

    def test_each_instrument_draws_from_its_own_stream(self):
        # A DVL rule that skips every random dropout draw must not move gyro, compass or depth noise.
        quiet = Simulator("jacket_inspection", 5)
        silted = Simulator("jacket_inspection", 5, sensor_config=SensorConfig(dvl_silt_limit=0.0))
        self.assertEqual(set(quiet.sensors.streams), set(SENSOR_STREAMS))
        for sim in (quiet, silted):
            relocate(sim, [0.0, -8.0, 26.0])
            hover(sim)
        for _ in range(400):
            quiet.sensors.step(quiet.dt, quiet)
            silted.sensors.step(silted.dt, silted)
            self.assertEqual(quiet.sensors.gyro_bias, silted.sensors.gyro_bias)
            self.assertEqual(quiet.sensors.yaw_est, silted.sensors.yaw_est)
            self.assertEqual(quiet.sensors.frame.depth, silted.sensors.frame.depth)
        self.assertEqual(quiet.sensors.frame.dvl_status, "locked")
        self.assertEqual(silted.sensors.frame.dvl_reason, "silt")

    def test_fixed_seed_feedback_is_repeatable(self):
        runs = []
        for _ in range(2):
            sim = Simulator("jacket_inspection", 9)
            relocate(sim, [0.0, -8.0, 26.0])
            hover(sim)
            sim.rc_physical.assist = 2
            for _ in range(300):
                sim.step()
            f = sim.sensors.frame
            runs.append((sim.vehicle.s.pos.tobytes(), f.q.tobytes(), f.omega.tobytes(), f.vz, f.pos.tobytes()))
        self.assertEqual(runs[0], runs[1])

    def test_lost_lock_pauses_sdk_guidance_but_keeps_depth_and_heading(self):
        sim = Simulator("jacket_inspection", 3)
        calm(sim)
        relocate(sim, [0.0, -8.0, 26.0])
        hover(sim, keep_depth=False)
        sim.sdk_call(NAV, "init_dr", [], {})
        lat, lng = sim.latlng()
        sim.sdk_call(NAV, "start_h_navi", ["DVL", lat + 4e-5, lng + 2e-5, 24.0], {})
        for _ in range(50):
            sim.step()
        target = sim.nav.target
        sim.sensors.set_fault("dvl", 1.0)
        for _ in range(200):
            sim.step()
            self.assertEqual(sim.last_pilot.get("surge", 0.0), 0.0)
            self.assertEqual(sim.last_pilot.get("sway", 0.0), 0.0)
        self.assertEqual(sim.nav.mode, "H_NAVI")
        self.assertIs(sim.nav.target, target)
        self.assertEqual(sim.controller.depth_hold, 24.0)
        self.assertEqual(sim.controller.assist_level, 0)
        sim.sensors.clear_fault("dvl")
        for _ in range(200):
            sim.step()
        self.assertTrue(sim.sensors.frame.dvl_valid)
        self.assertNotEqual(sim.last_pilot.get("surge", 0.0), 0.0)

    def test_pilot_stick_cancels_station_hold_while_lock_is_lost(self):
        sim = Simulator("jacket_inspection", 3)
        calm(sim)
        relocate(sim, [0.0, -8.0, 26.0])
        hover(sim, keep_depth=False)
        sim.nav.hold = Waypoint(0.0, -8.0, 25.5, 0.0)
        sim.sensors.set_fault("dvl", 1.0)
        for _ in range(20):
            sim.step()
        self.assertIsNotNone(sim.nav.hold)
        self.assertEqual(sim.controller.depth_hold, 25.5)
        sim.rc_physical.set_channel("right_ud", 1800)
        sim.step()
        self.assertIsNone(sim.nav.hold)

    def test_relocation_reinitialises_the_depth_rate_filter(self):
        sim = Simulator("open_water", 35)
        for _ in range(50):
            sim.sensors.step(sim.dt, sim)
        sim.vehicle.s.pos[2] += 5.0
        for _ in range(10):
            sim.sensors.step(sim.dt, sim)
        self.assertLess(abs(sim.sensors.frame.vz), 0.05)
        self.assertAlmostEqual(sim.sensors.depth_est, sim.sensors.frame.depth, delta=0.01)
