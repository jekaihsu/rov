"""Flow past hulls, wrecks, blocks, quays and the seabed (docs/reference/current-engine.md).

Checks against an exact solution, one published wake experiment and conservation laws.
"""
import math
import unittest
from unittest import mock

import numpy as np

from qysim import flow_solver as solver
from qysim.engine import Simulator
from qysim.flow import CurrentProfile, StructureFlow
from qysim.physics import KNOT
from qysim.world import Box, ShipHull, Wall, World, ship_hull_local_sdf

# Relative velocity deficit on the wake centreline at 0.94 of the height of a block of 0.75 (along the flow) x 2.44 x
# 1 heights: (heights behind it, deficit). Read off figures of Hansen, Peterka & Cermak 1975 (NASA CR-2540, public
# domain). The first station lies inside the recirculation bubble, where the instrument was unreliable.
BLOCK_WAKE = ((0.56, 0.89), (2.55, 0.60), (4.86, 0.42), (7.17, 0.28))


ORIGINAL_FINISH = solver.finish


def steady(speed=1.0, direction=0.0, turbulence=0.0):
    """Uniform current in m/s toward ``direction``."""
    return CurrentProfile(speed / KNOT, direction, speed / KNOT, direction, speed / KNOT, direction, turbulence, seed=3)


def block_world(direction=0.0, depth=28.0, turbulence=0.0):
    """A block of 12 x 6 x 5 m standing on the seabed."""
    world = World(depth)
    world.current = steady(direction=direction, turbulence=turbulence)
    world.obstacles = [Box("block", (0.0, 0.0, depth - 2.5), (6.0, 3.0, 2.5), 20.0, "wreck")]
    return world


def quiet(name):
    """A shipped scene without ambient eddies or waves."""
    sim = Simulator(name, seed=7)
    sim.world.current.turbulence = 0.0
    sim.world.current.wave = None
    return sim.world


class PressureSolverTests(unittest.TestCase):
    def test_sphere_matches_potential_flow(self):
        radius = 5.0
        edges = solver.axis_edges(-7.0, 7.0, 0.7, -60.0, 60.0)
        centres = 0.5 * (edges[1:] + edges[:-1])
        size = np.diff(edges)

        def opening(x, y, z, width):
            gap = np.sqrt(x[:, None, None] ** 2 + y[None, :, None] ** 2 + z[None, None, :] ** 2) - radius
            part = np.clip(0.5 + gap / width, 0.0, 1.0)
            return np.where(part < 0.05, 0.0, part)

        open_x = opening(edges, centres, centres, np.minimum(size[None, :, None], size[None, None, :]))
        open_y = opening(centres, edges, centres, np.minimum(size[:, None, None], size[None, None, :]))
        open_z = opening(centres, centres, edges, np.minimum(size[:, None, None], size[None, :, None]))
        open_z[:, :, [0, -1]] = 0.0
        domain = solver.MassSolver([edges] * 3, open_x, open_y, open_z)
        flow = domain.project([np.ones_like(open_x), np.zeros_like(open_y), np.zeros_like(open_z)])
        self.assertLess(float(np.abs(domain.outflow(flow) * domain.wet).max()), 1e-3 * float(size.min()) ** 2)
        middle, level = int(np.argmin(np.abs(edges))), int(np.argmin(np.abs(centres)))
        for distance in (5.35, 6.05, 7.5, 10.0):
            row = int(np.argmin(np.abs(centres - distance)))
            exact = 1.0 + 0.5 * (radius / math.hypot(centres[row], centres[level])) ** 3
            with self.subTest(distance=distance):
                self.assertAlmostEqual(float(flow[0][middle, row, level]), exact, delta=0.01)

    def test_block_wake_matches_the_wind_tunnel(self):
        # The experiment: speed ~ height^0.25, block one tenth as high as the boundary layer. Here it is 10 m high.
        block = Box("block", (0.0, 0.0, 95.0), (3.75, 12.2, 5.0), 0.0, "wreck")
        flow = solver.BodyFlow(solver.large_bodies([block], set())[0], 100.0)
        speed = ((100.0 - flow.centres[2]) / 9.4) ** 0.25
        table = flow.solve(0.0, np.stack([speed, np.zeros_like(speed)], axis=1))
        stations = np.array([[3.75 + 10.0 * x, 0.0, 90.6] for x, _ in BLOCK_WAKE])
        count = len(stations)
        change = np.zeros((count, 3))
        solver.read_tables(stations, np.full(count, np.inf), change, np.zeros((count, 2)), flow.place, *flow.nodes,
                           table, table, np.array([1.0, 0.0]), flow.geometry, 0.006, 1.0, flow.small_share,
                           np.zeros(count), np.zeros((count, 3)))
        for (x, measured), modelled in zip(BLOCK_WAKE, -change[:, 0]):
            with self.subTest(heights_behind=x):
                self.assertAlmostEqual(float(modelled), measured, delta=0.05)


class BodyFlowTests(unittest.TestCase):
    def test_as_much_water_leaves_a_box_round_the_hull_as_enters(self):
        world = quiet("hull_inspection")
        for direction in (0.0, 90.0, 130.0):
            flow = world.structure_flow()
            low, high = np.array([-10.0, -25.0]), np.array([110.0, 60.0])
            depth = (np.arange(40) + 0.5) * world.seabed_depth / 40
            total = through = 0.0
            for axis in (0, 1):
                along = np.linspace(low[1 - axis], high[1 - axis], 241)
                along = 0.5 * (along[1:] + along[:-1])
                cell = (along[1] - along[0]) * (depth[1] - depth[0])
                for sign, place in ((-1.0, low[axis]), (1.0, high[axis])):
                    grid = np.stack(np.meshgrid(along, depth, indexing="ij"), axis=-1).reshape(-1, 2)
                    points = np.empty((len(grid), 3))
                    points[:, axis], points[:, 1 - axis], points[:, 2] = place, grid[:, 0], grid[:, 1]
                    a = math.radians(direction)
                    ambient = np.tile([math.cos(a), math.sin(a), 0.0], (len(points), 1))
                    flux = sign * cell * flow.apply(points, ambient)[:, axis]
                    total += flux.sum()
                    through += 0.5 * np.abs(flux).sum()
            with self.subTest(direction=direction):
                self.assertLess(abs(total) / through, 0.01)

    def test_no_flow_through_or_inside_a_block(self):
        world = block_world(direction=40.0)
        block = world.obstacles[0]
        rng = np.random.default_rng(2)
        points = np.array([0.0, 0.0, 25.0]) + rng.uniform(-8.0, 8.0, (4000, 3)) * [1.0, 1.0, 0.35]
        points = points[points[:, 2] < 27.5]
        distance, normal = block.sdf_many(points)
        inside = world.current_at_many(points[distance < -0.3])
        self.assertGreater(len(inside), 200)
        self.assertEqual(float(np.abs(inside).max()), 0.0)
        face = np.abs(distance) < 1.0
        close = points[face] - (distance[face] - 0.05)[:, None] * normal[face]
        level = np.abs(block.sdf_many(close)[0] - 0.05) < 0.01
        crossing = np.einsum("ij,ij->i", world.current_at_many(close[level]), normal[face][level])
        self.assertLess(float(np.sqrt(np.mean(crossing ** 2))), 0.01)       # edges included

    def test_hull_distance_is_a_distance_to_the_collision_hull(self):
        hull = ShipHull("hull", (0.0, 0.0, 0.0), 0.0, 80.0, 18.0, 8.0)
        local = np.random.default_rng(1).uniform([-42.0, -11.0, 0.0], [42.0, 11.0, 10.0], (30000, 3))
        distance = solver.hull_distance(local, hull.hp)
        other_side = (distance < 0.0) != (ship_hull_local_sdf(local, hull.hp) < 0.0)
        self.assertLess(float(np.mean(other_side)), 0.001)
        self.assertLess(float(np.abs(distance[other_side]).max()), 0.3)     # where the stern closes under the counter
        near = np.abs(distance) < 0.6
        slope = [(solver.hull_distance(local[near] + step, hull.hp) - solver.hull_distance(local[near] - step, hull.hp))
                 / 0.02 for step in 0.01 * np.eye(3)]
        low, high = np.quantile(np.linalg.norm(slope, axis=0), [0.01, 0.99])
        self.assertGreater(low, 0.95)
        self.assertLess(high, 1.4)

    def test_no_flow_through_the_hull_or_its_rudder(self):
        """5 cm off the steel at the sides, bilges, bottom, bow and stern, for a current onto the side."""
        world = quiet("hull_inspection")
        world.current = steady(direction=90.0)
        hull = next(o for o in world.obstacles if isinstance(o, ShipHull))
        rudder = next(o for o in world.obstacles if o.kind == "rudder")

        def hull_surface(points):
            local = hull.to_local(points)
            slope = np.stack([solver.hull_distance(local + step, hull.hp) - solver.hull_distance(local - step, hull.hp)
                              for step in 0.01 * np.eye(3)], axis=1)
            normal = slope / np.linalg.norm(slope, axis=1)[:, None]
            return solver.hull_distance(local, hull.hp), normal @ hull.R.T

        for name, surface, centre, reach, limit in (
                ("hull", hull_surface, hull.world_point((0.0, 0.0, 4.5)), (41.0, 10.0, 4.0), 0.03),
                ("rudder", rudder.sdf_many, rudder.center, (1.8, 0.9, 2.4), 0.01)):
            points = np.asarray(centre) + np.random.default_rng(4).uniform(-1.0, 1.0, (40000, 3)) * reach
            distance, normal = surface(points)
            points = points[np.abs(distance) < 0.4]
            for _ in range(3):
                distance, normal = surface(points)
                points = points - (distance - 0.05)[:, None] * normal
            distance, normal = surface(points)
            clear = np.abs(distance - 0.05) < 0.005
            for other in world.obstacles:
                if other is not hull and other is not rudder:
                    clear &= other.sdf_many(points)[0] > 0.3
            flow = world.current_at_many(points[clear])
            with self.subTest(surface=name):
                self.assertGreater(int(clear.sum()), 1000)
                crossing = np.einsum("ij,ij->i", flow, normal[clear])
                self.assertLess(float(np.sqrt(np.mean(crossing ** 2))), limit)
                self.assertGreater(float(np.linalg.norm(flow, axis=1).max()), 0.2)

    def test_water_speeds_up_over_and_beside_a_block_and_rises_in_front(self):
        world = block_world()
        world.obstacles[0] = Box("block", (0.0, 0.0, 25.5), (3.0, 6.0, 2.5), 0.0, "wreck")
        before, over, beside, lee = world.structure_flow().apply(
            np.array([[-4.0, 0.0, 23.5], [0.0, 0.0, 21.0], [0.0, 8.0, 25.0], [6.0, 0.0, 26.0]]),
            np.tile([1.0, 0.0, 0.0], (4, 1)))
        self.assertLess(before[2], -0.1)
        self.assertGreater(over[0], 1.15)
        self.assertGreater(beside[0], 1.1)
        self.assertLess(lee[0], 0.2)

    def test_flow_turns_smoothly_with_the_current(self):
        world = block_world()
        spots = np.array([[8.0, 0.0, 26.0], [0.0, 6.0, 25.0], [-9.0, 2.0, 26.5], [12.0, 5.0, 24.0]])
        flow = world.structure_flow()
        world.current.inject(1.0 / KNOT, 120.0, 60.0)
        mean = []
        for _ in range(240):
            world.current.step_gust(0.5)
            velocity = world.current.mean_many(spots[:, 2], 28.0)
            flow._large_scale(spots, velocity, np.full(4, np.inf), world.current, 28.0, 0.006)
            mean.append(velocity)
        change = np.linalg.norm(np.diff(mean, axis=0), axis=2)
        # The undisturbed current turns by at most 0.4 degrees per step, a change of 0.007.
        self.assertLess(float(change.max()), 0.05)
        self.assertGreater(float(np.abs(mean[-1] - mean[0]).max()), 0.5)

    def test_result_does_not_depend_on_what_was_solved_before(self):
        spots = np.random.default_rng(4).uniform([-10.0, -10.0, 18.0], [20.0, 10.0, 27.0], (60, 3))
        solver._CACHE.clear()
        direct = block_world(direction=77.0).current_at_many(spots)
        solver._CACHE.clear()
        world = block_world(direction=0.0)
        world.current_at_many(spots)
        world.current = steady(direction=77.0)
        np.testing.assert_array_equal(world.current_at_many(spots), direct)
        world.obstacles = list(world.obstacles)
        with mock.patch.object(solver.BodyFlow, "pieces", None):     # a rebuilt scene finds its solution in the cache
            np.testing.assert_array_equal(world.current_at_many(spots), direct)

    def test_a_turning_current_does_not_stop_the_simulation(self):
        """Its directions are solved ahead in short pieces, with the same result as when solved on the spot."""
        spots = np.random.default_rng(4).uniform([-10.0, -10.0, 18.0], [20.0, 10.0, 27.0], (40, 3))
        finished = []

        def finish(pieces):
            finished.append(pieces)
            return ORIGINAL_FINISH(pieces)

        def turn(start_kn, solve_ahead):
            solver._CACHE.clear()
            solver._AHEAD.clear()
            world = block_world()
            if not start_kn:
                world.current = CurrentProfile()
            seen = [world.current_at_many(spots)]
            finished.clear()
            # The fastest change an instructor can ask for: 180 degrees in 30 s.
            world.current.inject(1.0 / KNOT, 30.0, 180.0)
            with mock.patch.object(solver, "solve_ahead", solve_ahead):
                for i in range(3100):
                    world.current.step_gust(0.01)
                    flow = world.current_at_many(spots)
                    if i % 50 == 0:
                        seen.append(flow)
            return np.array(seen), len(finished)

        with mock.patch.object(solver, "finish", finish):
            for start_kn in (1.0, 0.0):
                with self.subTest(start_kn=start_kn):
                    ahead, stops = turn(start_kn, solver.solve_ahead)
                    self.assertEqual(stops, 0)
                    on_the_spot, stops = turn(start_kn, lambda wanted: None)
                    self.assertGreaterEqual(stops, 1 if not start_kn else 12)
                    np.testing.assert_array_equal(ahead, on_the_spot)

    def test_still_water_stays_still(self):
        world = block_world()
        world.current = CurrentProfile()
        spots = np.random.default_rng(4).uniform([-10.0, -10.0, 18.0], [20.0, 10.0, 27.0], (60, 3))
        np.testing.assert_array_equal(world.current_at_many(spots), np.zeros((60, 3)))

    def test_thin_blocks_shed_like_piles(self):
        ladder = Box("ladder", (0.0, 0.0, 5.0), (0.1, 0.3, 4.0), 0.0, "ladder")
        flow = StructureFlow([ladder])
        self.assertEqual((flow.members.count, flow.solved, flow.boxes), (1, [], []))

    def test_wreck_plates_hold_no_flow(self):
        world = quiet("wreck_survey")
        wreck = next(body.obstacle for body in world.structure_flow().solved[0].bodies if body.plates)
        centre = wreck.world_point(0.5 * (wreck.lo + wreck.hi))
        points = centre + np.random.default_rng(1).uniform(-1.0, 1.0, (20000, 3)) * [25.0, 25.0, 6.0]
        distance, normal = wreck.contact_sdf_many(points)
        plates = world.current_at_many(points[distance < 0.0])
        self.assertGreater(len(plates), 50)
        self.assertEqual(float(np.abs(plates).max()), 0.0)
        speed = float(np.linalg.norm(world.current.mean_at(26.0, world.seabed_depth)))
        near = (distance > 0.0) & (distance < 0.1) & (np.linalg.norm(normal, axis=1) > 0.8)
        crossing = np.einsum("ij,ij->i", world.current_at_many(points[near]), normal[near])
        self.assertLess(float(np.sqrt(np.mean(crossing ** 2))) / speed, 0.12)


class SeabedFlowTests(unittest.TestCase):
    def test_water_follows_the_reef(self):
        world = quiet("coral_reef")
        rng = np.random.default_rng(1)
        spots = np.column_stack([rng.uniform(-60.0, 35.0, (3000, 2)), np.zeros(3000)])
        bed, normal = world.terrain.sample_many(spots)
        spots[:, 2] = bed - 0.5
        ambient = world.current.sample_many(spots, world.seabed_depth, bed=bed, z0=world.bed_roughness())
        velocity = world.current_at_many(spots)
        speed = np.linalg.norm(ambient, axis=1)

        def crossing(flow):
            return float(np.sqrt(np.mean((np.einsum("ij,ij->i", flow, normal) / speed) ** 2)))

        self.assertGreater(crossing(ambient), 0.012)
        self.assertLess(crossing(velocity), 0.35 * crossing(ambient))
        self.assertGreater(float((np.abs(velocity[:, 2]) / speed).max()), 0.02)
        change = np.linalg.norm(velocity, axis=1) / speed - 1.0
        crest, hollow = np.argsort(bed)[:300], np.argsort(bed)[-300:]
        self.assertGreater(float(change[crest].mean()), float(change[hollow].mean()) + 0.01)

    def test_bed_layer_follows_the_local_seabed_at_whole_metre_depths(self):
        """The local seabed depth used to be cut to whole metres, which left still water over most of the reef."""
        world = quiet("seagrass_meadow")
        self.assertIsInstance(world.seabed_depth, int)
        spots = np.column_stack([np.random.default_rng(1).uniform(-50.0, 35.0, (500, 2)), np.zeros(500)])
        spots[:, 2] = world.terrain.sample_many(spots)[0] - 0.3
        self.assertGreater(float(np.linalg.norm(world.current_at_many(spots), axis=1).min()), 0.02)


class QuayTests(unittest.TestCase):
    def world(self, direction, kind="quay"):
        world = World(12.0)
        world.current = steady(direction=direction)
        world.obstacles = [Wall("quay", (20.0, 0.0, 0.0), 180.0, 60.0, 0.0, kind)]
        return world

    def test_current_onto_the_quay_turns_along_it(self):
        spots = np.array([[19.5, 0.0, 5.0], [19.0, 15.0, 5.0], [5.0, 0.0, 5.0], [-60.0, 0.0, 5.0]])
        middle, side, ahead, far = self.world(0.0).current_at_many(spots)
        self.assertLess(abs(middle[0]), 0.05)
        self.assertGreater(side[1], 0.4)
        self.assertAlmostEqual(float(ahead[0]), 15.0 / math.hypot(15.0, 30.0), delta=0.01)
        self.assertGreater(far[0], 0.9)

    def test_backdrop_and_tank_walls_only_stop_what_reaches_them(self):
        near, ahead = self.world(0.0, "wall").current_at_many(np.array([[19.9, 0.0, 5.0], [16.0, 0.0, 5.0]]))
        self.assertLess(abs(near[0]), 0.1)
        self.assertEqual(float(ahead[0]), 1.0)

    def test_current_along_the_quay_and_its_ends_have_no_step(self):
        self.assertAlmostEqual(float(self.world(90.0).current_at([10.0, 0.0, 5.0])[1]), 1.0, places=9)
        for direction in (0.0, 60.0, 90.0):
            path = np.column_stack([np.full(401, 18.0), np.linspace(20.0, 40.0, 401), np.full(401, 5.0)])
            flow = self.world(direction).current_at_many(path)
            with self.subTest(direction=direction):
                self.assertLess(float(np.linalg.norm(np.diff(flow, axis=0), axis=1).max()), 0.05)


class CompiledLoopTests(unittest.TestCase):
    def test_loops_match_numpy(self):
        if solver.read_loop is None:
            self.skipTest("numba not installed")
        for name in ("coral_reef", "harbor_shallows", "hull_inspection", "incident_wreck", "korean_castle"):
            world = quiet(name)
            flow = world.structure_flow()
            box = flow.solved[0] if flow.solved else None
            centre = box.origin if box is not None and flow.boxes else np.zeros(3)
            rng = np.random.default_rng(6)
            spots = centre + rng.uniform(-25.0, 25.0, (1500, 3)) * [1.0, 1.0, 0.0]
            spots[:, 2] = rng.uniform(max(0.0, world.seabed_depth - 25.0), world.seabed_depth, 1500)
            world.current.inject(1.0, 0.0, 25.0)
            world.current.step_gust(1.0)
            compiled = world.current_at_many(spots)
            flow.use_compiled = False
            reference = world.current_at_many(spots)
            with self.subTest(scene=name):
                np.testing.assert_allclose(compiled, reference, rtol=0.0, atol=1e-9)
                self.assertGreater(float(np.abs(compiled).max()), 0.1)

    def test_solver_steps_match_numpy(self):
        if solver.advance_loop is None:
            self.skipTest("numba not installed")
        flow = block_world().structure_flow().solved[0]
        inflow = np.stack([np.linspace(1.1, 0.7, len(flow.centres[2])), np.full(len(flow.centres[2]), 0.1)], axis=1)
        compiled = flow.solve(0.6, inflow)
        flow.solver().advance = solver.advance
        np.testing.assert_allclose(compiled, flow.solve(0.6, inflow), rtol=0.0, atol=1e-6)
        self.assertGreater(float(np.abs(compiled).max()), 0.5)

    def test_products_in_portions(self):
        rng = np.random.default_rng(2)
        matrix, stack = rng.random((7, 7)), rng.random((5, 7, 11))
        with mock.patch.object(solver, "BLAS_ALONE", 7 * 7 * 3):
            out = np.empty_like(stack)
            solver.products(matrix, stack, out)
        np.testing.assert_allclose(out, np.einsum("ij,sjk->sik", matrix, stack), rtol=1e-12)


if __name__ == "__main__":
    unittest.main()
