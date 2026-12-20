"""Pressure calibration, DVL reference frames and beam geometry in deterministic test conditions."""
import math
import unittest
from unittest.mock import patch

import numpy as np

from qysim.engine import Simulator
from qysim.physics import q_conj, q_from_euler, q_rot
from qysim.sensors import SensorConfig
from qysim.trim import scenario_trim
from qysim.world import World


class PressureDensityTests(unittest.TestCase):
    @staticmethod
    def simulated_site(site="open_water", setting=None):
        config = SensorConfig(water_setting=setting, depth_noise_m=0., depth_zero_sigma_m=0., depth_temp_m_per_c=0.)
        return Simulator(site, 7, sensor_config=config)

    def test_custom_scenario_density_uses_instrument_setting(self):
        sim = self.simulated_site(setting="fresh")
        sim.scenario.water_density = 1040.
        sim.vehicle.trim_load = scenario_trim(sim.vehicle, sim.scenario)
        sim.vehicle.s.pos[2] = 10.
        sim.sensors.reset(sim)
        self.assertAlmostEqual(sim.sensors.depth(sim), 10 * 1040 / 997, delta=.001)

    def test_deck_change_applies_on_next_pressure_sample(self):
        sim = self.simulated_site()
        sim.procedure.action(dict(action="begin", flow="deck", checks="crew", trim=True, water_density=1040.))
        sim.vehicle.s.pos[2] = 10.
        for _ in range(2):
            sim.sensors.step(.01, sim)
        self.assertAlmostEqual(sim.sensors.depth(sim), 10 * 1040 / 1029, delta=.001)
        self.assertEqual(sim.depth, 10.)

    def test_tools_do_not_recalibrate_nominal_water(self):
        for site in ("open_water", "tutorial_pool"):
            sim = self.simulated_site(site)
            sim.procedure.action(dict(action="begin", flow="deck", checks="crew", trim=True, equipment=["gripper"]))
            self.assertIsNotNone(sim.vehicle.trim_load)
            sim.vehicle.s.pos[2] = 10.
            self.assertEqual(sim.sensors._depth_reading(sim), 10.)


class DvlSamplingTests(unittest.TestCase):
    def setUp(self):
        config = SensorConfig(dvl_rate_hz=(4., 4.), dvl_scale_error=0., dvl_noise_mps=(0., 0.),
                              gyro_walk_deg_min=0., gyro_drift_deg_min=(0., 0.), mag_noise_deg=0., deviation=False)
        self.sim = Simulator("open_water", 7, sensor_config=config)
        self.sim.world = World(20.)
        self.s = self.sim.vehicle.s
        self.s.pos[:] = [0., 0., 10.]
        self.s.vel[:] = [1., 0., 0.]
        self.s.q = q_from_euler(0., 0., 0.)
        self.sensors = self.sim.sensors
        self.sensors.reset(self.sim)
        self.sensors.seabed_type = "sand"

    def drift_and_yaw(self, yaw_rate):
        # Uniform northward drift with no translational acceleration in NED.
        self.s.pos[0] += .01
        self.s.q = q_from_euler(0., 0., yaw_rate * self.s.pos[0])
        self.s.vel = q_rot(q_conj(self.s.q), np.array([1., 0., 0.]))
        self.s.omega[:] = [0., 0., yaw_rate]
        self.s.accel = -np.cross(self.s.omega, self.s.vel)
        return self.sensors.step(.01, self.sim)

    def test_ping_attitude_is_fixed_during_yaw(self):
        for _ in range(400):
            frame = self.drift_and_yaw(.7)
        self.assertEqual(frame.dvl_status, "locked")
        np.testing.assert_allclose(frame.pos[:2], [4., 0.], atol=1e-10)
        np.testing.assert_allclose(frame.vel_world, [1., 0., 0.], atol=1e-10)

    def test_coasting_then_lost_and_reacquired(self):
        self.drift_and_yaw(1.)
        with patch.object(self.sim.world, "silt_at", return_value=1.):
            for _ in range(75):
                frame = self.drift_and_yaw(1.)
            self.assertEqual(frame.dvl_status, "coasting")
            self.assertEqual(frame.dvl_reason, "silt")
            np.testing.assert_allclose(frame.pos[:2], [.76, 0.], atol=1e-10)
            for _ in range(30):
                self.drift_and_yaw(1.)
            self.assertEqual(frame.dvl_status, "lost")
            stopped = frame.pos[:2].copy()
            self.assertFalse(self.sensors.sdk_dvl_extras(self.sim)["velocity_valid"])
            np.testing.assert_array_equal(frame.vel_world, [0., 0., 0.])
        for _ in range(50):
            self.drift_and_yaw(1.)
        self.assertEqual(frame.dvl_status, "lost")
        np.testing.assert_array_equal(frame.pos[:2], stopped)
        for _ in range(25):
            self.drift_and_yaw(1.)
        self.assertEqual(frame.dvl_status, "locked")
        np.testing.assert_allclose(frame.vel_world, [1., 0., 0.], atol=1e-10)
        self.assertGreater(frame.pos[0], stopped[0])

    def test_fractional_ping_period_does_not_drift(self):
        self.sensors.config.dvl_rate_hz = (15., 15.)
        pings = []
        for step in range(1000):
            self.sensors.step(.01, self.sim)
            if self.sensors._dvl_last_valid == self.sensors.time:
                pings.append(step)
        self.assertEqual(len(pings), 150)
        self.assertEqual(set(np.diff(pings)), {6, 7})

    def test_adaptive_pings_respect_the_last_range_window(self):
        self.sensors.config.dvl_rate_hz = (4., 15.)
        earliest = 0.
        pings = []
        for step in range(100):
            frame = self.sensors.step(.01, self.sim)
            if self.sensors._dvl_last_valid == self.sensors.time:
                self.assertGreaterEqual(self.sensors.time + 1e-9, earliest)
                self.assertLessEqual(self.sensors.time, earliest + .010000001)
                rate = np.interp(frame.dvl_altitude, (1., 50.), (15., 4.))
                earliest = self.sensors.time + 1. / rate
                pings.append(step)
        self.assertGreater(len(pings), 10)

    def test_repeated_short_faults_each_need_three_new_fixes(self):
        self.drift_and_yaw(0.)
        for outage in (1, 2):
            with self.subTest(outage=outage):
                self.sensors.set_fault("dvl", 1.)
                self.drift_and_yaw(0.)  # Loss between two pings.
                self.sensors.clear_fault("dvl")
                for _ in range(49):
                    frame = self.drift_and_yaw(0.)
                self.assertEqual(frame.dvl_status, "lost")
                for _ in range(25):
                    self.drift_and_yaw(0.)
                self.assertEqual(frame.dvl_status, "locked")

    def test_entering_blind_zone_while_lost_requires_clearance(self):
        self.sensors.set_fault("dvl", 1.)
        self.drift_and_yaw(0.)
        self.sensors.clear_fault("dvl")
        self.s.pos[2] = 19.75  # Instrument 0.05 m above the bottom.
        for _ in range(25):
            frame = self.drift_and_yaw(0.)
        self.assertEqual(frame.dvl_reason, "too_low")
        self.s.pos[2] = 19.5  # 0.30 m, still below the configured re-acquisition threshold.
        for _ in range(75):
            self.drift_and_yaw(0.)
        self.assertEqual(frame.dvl_status, "lost")
        self.s.pos[2] = 19.0
        for _ in range(75):
            self.drift_and_yaw(0.)
        self.assertEqual(frame.dvl_status, "locked")

    def synthetic_plane(self, rejected=()):
        # Plane through body Z = 9 m, sloping in both horizontal axes.
        beam = math.radians(self.sensors.config.dvl_beam_deg)
        xy = math.sin(beam) / math.sqrt(2.)
        azimuth = np.array([[1, 1], [-1, 1], [-1, -1], [1, -1]])
        distances = 9. / (math.cos(beam) + xy * (azimuth @ [.5, .3]))
        normals = np.tile(np.array([-.5, -.3, -1.]) / math.sqrt(1.34), (4, 1))
        for k in rejected:
            distances[k] = 1.
            normals[k] = [1., 0., 0.]  # An intervening vertical wall fails the slope gate.
        traced = distances, np.ones(4, bool), normals, np.full(4, -1)
        with patch("qysim.sensors.raycast_many", return_value=traced):
            self.sensors._ping_dvl(self.sim)
            self.sensors._update_lock(self.sim)

    def test_correct_intersection_with_three_or_four_good_beams(self):
        for rejected in ((), (0,), (1,), (2,), (3,)):
            with self.subTest(rejected=rejected):
                self.synthetic_plane(rejected)
                self.assertEqual(self.sensors.frame.dvl_status, "locked")
                self.assertAlmostEqual(self.sensors.nav_altitude(self.sim), 9., places=10)

    def test_two_beams_cannot_supply_a_new_bottom_fix(self):
        self.synthetic_plane((1, 2))
        self.assertEqual(self.sensors.frame.dvl_status, "coasting")
        self.assertEqual(self.sensors.frame.dvl_reason, "slope")
        self.assertIsNone(self.sensors.frame.dvl_altitude)
