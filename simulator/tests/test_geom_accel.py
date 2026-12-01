"""Compiled sphere traces match the NumPy march, including the fallback for odd obstacles.

World.sdf_many stays the contact query. These tests only lock the ray path and the packed
signed-distance kernel that the march calls.
"""
import unittest

import numpy as np

from qysim import scenarios
from qysim._geom_accel import SceneGeom, available
from qysim.sensors import raycast_many
from qysim.world import Box, World


def _world(key, seed=42):
    scene = scenarios.build(key, seed)
    world = World(scene.seabed_depth)
    world.obstacles = list(scene.obstacles)
    world.configure_habitat(scene.biome, seed, keep_clear=[scene.start_pos])
    return world, scene


class _Blob:
    """Obstacle the packer does not know, so the march must stay on the NumPy path."""

    kind = "blob"

    def __init__(self):
        self.name = "blob"

    def sdf(self, point):
        distance, normal = self.sdf_many(np.asarray(point, float).reshape(1, 3))
        return float(distance[0]), normal[0]

    def sdf_many(self, points):
        centre = np.array([5.0, 0.0, 5.0])
        delta = points - centre
        length = np.linalg.norm(delta, axis=1)
        distance = length - 1.0
        normal = delta / np.maximum(length, 1e-9)[:, None]
        return distance, normal

    def aabb(self):
        return np.array([4.0, -1.0, 4.0]), np.array([6.0, 1.0, 6.0])


class GeomAccelTests(unittest.TestCase):
    def test_kernel_available(self):
        self.assertTrue(available())

    def test_packed_distance_matches_numpy(self):
        rng = np.random.default_rng(7)
        for key in ("coral_reef", "hull_inspection", "wreck_survey", "aquaculture_pen", "harbor_inspection"):
            world, scene = _world(key)
            geom = SceneGeom(world.obstacles, world.terrain, world.seabed_depth)
            self.assertTrue(geom.ok, key)
            start = np.asarray(scene.start_pos, float)
            points = start + rng.normal(scale=(8.0, 6.0, 3.0), size=(24, 3))
            got_d, got_n, got_i = geom.sdf(points, True, None)
            ref_d, ref_n, ref_i = world.sdf_many(points)
            with self.subTest(scenario=key):
                self.assertTrue(np.array_equal(got_i, ref_i))
                self.assertLess(float(np.max(np.abs(got_d - ref_d))), 1e-9)
                self.assertLess(float(np.max(np.abs(got_n - ref_n))), 1e-9)

    def test_raycast_matches_numpy_march(self):
        rng = np.random.default_rng(9)
        directions = np.array([
            [0.0, 0.0, 1.0],
            [0.0, 0.0, -1.0],
            [1.0, 0.2, 0.1],
            [-0.4, 1.0, 0.3],
            [0.2, -0.3, 1.0],
            [0.0, 1.0, 0.0],
        ], dtype=float)
        for key in ("open_water", "hull_inspection", "wreck_survey", "aquaculture_pen", "korean_castle"):
            world, scene = _world(key)
            origin = np.repeat(np.asarray(scene.start_pos, float).reshape(1, 3), len(directions), axis=0)
            origin = origin + rng.normal(scale=0.4, size=origin.shape)
            world.use_accelerated_geom = False
            slow = raycast_many(world, origin, directions, 30.0)
            world.use_accelerated_geom = True
            fast = raycast_many(world, origin, directions, 30.0)
            with self.subTest(scenario=key):
                self.assertTrue(np.array_equal(fast[1], slow[1]))
                self.assertTrue(np.array_equal(fast[3], slow[3]))
                self.assertLess(float(np.max(np.abs(fast[0] - slow[0]))), 1e-9)
                self.assertLess(float(np.max(np.abs(fast[2] - slow[2]))), 1e-9)

    def test_unknown_obstacle_uses_numpy(self):
        world = World(20.0)
        world.obstacles = [Box("block", (0.0, 0.0, 10.0), (1.0, 1.0, 1.0)), _Blob()]
        origin = np.array([[0.0, 0.0, 5.0], [5.0, 0.0, 2.0]])
        directions = np.array([[0.0, 0.0, 1.0], [0.0, 0.0, 1.0]])
        world.use_accelerated_geom = False
        slow = raycast_many(world, origin, directions, 20.0)
        world.use_accelerated_geom = True
        fast = raycast_many(world, origin, directions, 20.0)
        self.assertIsNone(world._scene_geom())
        self.assertTrue(np.array_equal(fast[0], slow[0]))
        self.assertTrue(np.array_equal(fast[1], slow[1]))
        self.assertTrue(np.array_equal(fast[3], slow[3]))

    def test_replacing_an_obstacle_rebuilds_the_pack(self):
        world = World(20.0)
        world.obstacles = [Box("block", (0.0, 0.0, 8.0), (0.4, 0.4, 0.4))]
        origin = np.array([[0.0, 0.0, 4.0]])
        directions = np.array([[0.0, 0.0, 1.0]])
        before = raycast_many(world, origin, directions, 20.0)
        world.obstacles[0] = Box("block", (0.0, 0.0, 12.0), (0.4, 0.4, 0.4))
        after = raycast_many(world, origin, directions, 20.0)
        world.use_accelerated_geom = False
        reference = raycast_many(world, origin, directions, 20.0)
        self.assertGreater(float(after[0][0]), float(before[0][0]) + 1.0)
        self.assertAlmostEqual(float(after[0][0]), float(reference[0][0]), delta=1e-9)

    def test_sdf_pairs_match_single_queries(self):
        world, _scene = _world("aquaculture_pen")
        rng = np.random.default_rng(1)
        points = rng.uniform(-5.0, 30.0, size=(12, 3))
        points[:, 2] = rng.uniform(1.0, 18.0, size=12)
        pairs = world.sdf_pairs(points)
        for point, (distance, normal) in zip(points, pairs):
            single, direction, _name = world.sdf(point)
            self.assertEqual(float(distance), float(single))
            self.assertTrue(np.array_equal(normal, direction))


if __name__ == "__main__":
    unittest.main()
