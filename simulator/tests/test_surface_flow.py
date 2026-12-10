"""Scenario flow extensions sampled at the same NED points and clock as physics."""
import math
import unittest

import numpy as np

from qysim.aquaculture import CENTER, RADIUS
from qysim.flow import AiryWave, Tide
from qysim.scenarios import aquaculture_pen, jacket_inspection
from qysim.world import CurrentProfile, World


class SurfaceFlowTests(unittest.TestCase):
    def test_regular_wave_depth_direction_and_phase(self):
        wave = AiryWave(0.4, 4, 90)
        k = (math.tau / 4) ** 2 / 9.81
        points = np.array([[0, 0, 0], [0, 0, 1 / k], [0, math.pi / k, 0]])
        amplitude = 0.2 * math.tau / 4
        np.testing.assert_allclose(wave.velocity(points, 0)[:, 1], amplitude * np.array([1, 1 / math.e, -1]))
        np.testing.assert_allclose(wave.velocity(points, 1)[0], [0, 0, amplitude], atol=1e-12)

    def test_scenario_period_slack_and_reversal(self):
        tide = Tide.from_dict({"period_s": 80})
        profile = CurrentProfile(surface_kn=1, tide=tide)
        initial = profile.at(0, 30)
        profile.step_gust(20)
        np.testing.assert_allclose(profile.at(0, 30), 0, atol=1e-12)
        profile.step_gust(20)
        np.testing.assert_allclose(profile.mean_at(0, 30)[1], -0.514444, atol=1e-5)
        self.assertGreater(initial[1], 0)
        for invalid in (True, 0, float("inf")):
            with self.assertRaises(ValueError):
                Tide.from_dict({"period_s": invalid})

    def test_seeded_shared_queries_are_order_independent(self):
        points = np.array([[0, 1, 2], [1, 2, 8], [2, 3, 18]])
        a, b = (jacket_inspection().current for _ in range(2))
        for profile in (a, b):
            profile.reseed(723)
            profile.step_gust(0.01)
        np.testing.assert_array_equal(a.sample_many(points, 32), b.sample_many(points[::-1], 32)[::-1])

    def test_net_shelters_and_accelerates_flanks(self):
        world = World()
        scene = aquaculture_pen()
        world.obstacles = scene.obstacles
        world.current = CurrentProfile(1, 0, 1, 0, 1, 0, 0, bypass_flow=True)
        n, e = CENTER
        speeds = world.current_at_many([[n, e, 6], [n, e + 1.05 * RADIUS, 6], [n + 4 * RADIUS, e, 6]])[:, 0]
        self.assertLess(speeds[0], speeds[2])
        self.assertGreater(speeds[1], speeds[2])

    def test_hull_shelter_and_shoulder_match_reference(self):
        from qysim.world import ShipHull
        world = World()
        world.obstacles = [ShipHull("test hull", (0., 0., 0.), 0., 40., 10., 5.)]
        world.current = CurrentProfile(1, 0, 1, 0, 1, 0, 0, bypass_flow=True)
        points = [[21, 0, 3], [0, 7, 3], [0, 7, 15]]
        fast = world.current_at_many(points)
        self.assertLess(fast[0, 0], fast[2, 0])
        self.assertGreater(fast[1, 0], fast[2, 0])
        world.structure_flow().use_compiled = False
        np.testing.assert_allclose(fast, world.current_at_many(points), atol=1e-12)

    def test_wave_reaches_viewer_grid(self):
        from qysim.engine import Simulator
        sim = Simulator("jacket_inspection", seed=12)
        sim.world.current = CurrentProfile(wave=AiryWave(0.45, 4, 90))
        sim.world.current.step_gust(1)
        grid = sim.flow_field_state()
        origin = grid["origin"]
        expected = sim.world.current_at(origin)
        self.assertGreater(np.linalg.norm(expected), 0.1)
        np.testing.assert_allclose(np.array(grid["cm_s"][:3]) / 100, expected, atol=0.0051)

    def test_surface_wave_drives_vehicle_and_tether_in_still_water(self):
        from qysim.engine import Simulator
        calm, swell = (Simulator("open_water", seed=9) for _ in range(2))
        calm.world.current = CurrentProfile()
        swell.world.current = CurrentProfile(wave=AiryWave(0.4, 4., 90.))
        for _ in range(25):
            calm.step(.01)
            swell.step(.01)
        self.assertGreater(np.linalg.norm(swell.vehicle.s.vel - calm.vehicle.s.vel), 0.01)
        self.assertGreater(np.linalg.norm(swell.tether.v - calm.tether.v), 0.01)
        self.assertGreater(np.ptp(swell.tether._cur[:, 1]), 0.01)


class FlowFieldReviewTests(unittest.TestCase):
    """Review fixes: finite-depth Airy waves, pen geometry, compiled and NumPy paths agree."""

    def test_finite_depth_wave_follows_linear_dispersion_and_stops_at_the_bed(self):
        from qysim.flow import wave_number
        wave = AiryWave(1.0, 8.0, 0.0)
        omega = math.tau / 8.0
        depth = 6.0
        k = wave_number(omega, depth)
        self.assertAlmostEqual(9.81 * k * math.tanh(k * depth), omega ** 2, places=12)
        amplitude = 0.5 * omega
        surface, bed = np.array([[0.0, 0.0, 0.0]]), np.array([[0.0, 0.0, depth]])
        np.testing.assert_allclose(wave.velocity(surface, 0.0, depth, False)[0, 0],
                                   amplitude / math.tanh(k * depth), rtol=1e-12)
        np.testing.assert_allclose(wave.velocity(bed, 0.0, depth, False)[0, 0],
                                   amplitude / math.sinh(k * depth), rtol=1e-12)
        quarter = wave.velocity(bed, 2.0, depth, False)[0]
        self.assertAlmostEqual(quarter[2], 0.0, places=12)
        deep = wave.velocity(np.array([[0.0, 0.0, 3.0]]), 0.0, math.inf, False)[0, 0]
        shallow = wave.velocity(np.array([[0.0, 0.0, 3.0]]), 0.0, depth, False)[0, 0]
        self.assertGreater(shallow, deep)

    def test_deep_site_wave_matches_the_deep_water_limit(self):
        wave = AiryWave(0.45, 4.0, 75.0)
        points = np.array([[0.0, 0.0, 0.0], [3.0, 4.0, 5.0], [1.0, -2.0, 10.0]])
        np.testing.assert_allclose(wave.velocity(points, 1.3, 32.0, False), wave.velocity(points, 1.3, math.inf, False),
                                   atol=1e-6)
        surface = np.linalg.norm(wave.velocity(points[:1], 0.0, 32.0, False))
        ten_metres = np.linalg.norm(wave.velocity(np.array([[0.0, 0.0, 10.0]]), 0.0, 32.0, False))
        self.assertAlmostEqual(surface, 0.353, places=3)
        self.assertLess(ten_metres, 0.035)

    def test_wave_orbit_has_no_mean_flow_over_a_period(self):
        wave = AiryWave(0.6, 5.0, 30.0)
        points = np.array([[2.0, 1.0, 1.5], [0.0, 0.0, 6.0]])
        times = np.arange(200) * 5.0 / 200
        mean = np.mean([wave.velocity(points, t, 12.0, False) for t in times], axis=0)
        np.testing.assert_allclose(mean, 0.0, atol=1e-12)

    def test_compiled_wave_pen_hull_and_profile_match_numpy(self):
        from qysim import _flow_accel
        from qysim.flow import StructureFlow
        from qysim.scenarios import hull_inspection
        if _flow_accel.njit is None:
            self.skipTest("numba not installed")
        rng = np.random.default_rng(5)
        wave = AiryWave(0.8, 6.0, 120.0)
        points = rng.uniform([-30, -30, -1], [30, 30, 14], (400, 3))
        np.testing.assert_allclose(wave.velocity(points, 3.7, 12.0, True), wave.velocity(points, 3.7, 12.0, False),
                                   rtol=1e-12, atol=1e-14)
        cases = ((aquaculture_pen(), ([-40, -40, 0], [90, 40, 20])), (hull_inspection(), ([0, -40, 0], [100, 40, 18])))
        for scene, box in cases:
            world = World()
            world.obstacles = scene.obstacles
            world.current = scene.current
            world.current.reseed(3)
            world.current.step_gust(0.01)
            samples = rng.uniform(*box, (600, 3))
            fast = world.current_at_many(samples)
            try:
                StructureFlow.use_compiled = False
                CurrentProfile.use_compiled = False
                reference = world.current_at_many(samples)
            finally:
                StructureFlow.use_compiled = True
                CurrentProfile.use_compiled = True
            np.testing.assert_allclose(fast, reference, rtol=1e-9, atol=1e-12)

    def test_pen_bypass_moves_with_the_pen_and_has_no_upstream_lee(self):
        from qysim.world import Box
        scene = aquaculture_pen()
        shifted = []
        for obstacle in scene.obstacles:
            if isinstance(obstacle, Box) and obstacle.kind == "pen_net":
                moved = Box(obstacle.name, (obstacle.center[0] + 60.0, obstacle.center[1], obstacle.center[2]),
                            obstacle.half, obstacle.yaw_deg, obstacle.kind)
                shifted.append(moved)
        world = World()
        world.seabed_depth = 25.0
        world.obstacles = shifted
        world.current = CurrentProfile(1, 0, 1, 0, 1, 0, 0, bypass_flow=True)
        n, e = CENTER[0] + 60.0, CENTER[1]
        free = world.current.sample_many(np.array([[n, e, 6.0]]), 25.0)[0, 0]
        probes = [[n, e, 6], [n - 1.3 * RADIUS, e, 6], [n - 2.5 * RADIUS, e, 6], [n + 2.0 * RADIUS, e, 6],
                  [CENTER[0], CENTER[1], 6]]
        speeds = world.current_at_many(probes)[:, 0]
        self.assertLess(speeds[0], 0.8 * free)
        self.assertAlmostEqual(speeds[1], free, places=12)
        self.assertAlmostEqual(speeds[2], free, places=12)
        self.assertLess(speeds[3], free)
        self.assertGreater(speeds[4], 0.99 * free)
