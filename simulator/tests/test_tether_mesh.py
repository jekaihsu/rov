"""The moving mesh of the live cable (tether_mesh.py) and the contact points that go with it (tether_contact.py).

Analytic: rest length, momentum and energy through a mesh change, capstan ratio at a corner. Convergence: the pull
on a vehicle that turns back into its own slack, against 400 equal pieces. Geometry: a thin pole holds the cable, a
contact set misses nothing while its points stay inside their allowance.
"""
import math
import unittest
from unittest.mock import patch

import numpy as np

from qysim import tether_contact, tether_mesh
from qysim._cable_accel import compiled_available
from qysim.flow import KNOT, CurrentProfile
from qysim.tether import Tether, TetherParams
from qysim.tether_reference import CableCase, steady_current_cable
from qysim.tether_snag import run_turn
from qysim.world import Box, Cylinder, World

DT = 0.01
IDENTITY = np.array([1.0, 0.0, 0.0, 0.0])
SPOOL = np.array([0.0, 0.0, 15.0])


def water(east=0.0, depth=60.0, *obstacles):
    """A world with nothing but these obstacles and an even current to the east (m/s) without turbulence."""
    world = World(depth)
    world.obstacles = list(obstacles)
    knots = east / KNOT
    world.current = CurrentProfile(knots, 90.0, knots, 90.0, knots, 90.0, turbulence=0.0)
    return world


def cable(world, points, length, **params):
    points = np.asarray(points, float)
    settings = dict(adaptive=True, density=1025.0, reel_mode="hold")
    settings.update(params)
    line = Tether(world, points[0], points[-1], length, TetherParams(**settings), gland_body=np.zeros(3))
    line.layout(points)
    line.length = length
    return line


def on_pieces(x, per_piece=21):
    """Points spread along every piece of a cable."""
    share = np.linspace(0.0, 1.0, per_piece)[None, :, None]
    return ((1.0 - share) * x[:-1, None] + share * x[1:, None]).reshape(-1, 3)


def pull_round_a_pole(leg, radius, metres, speed=0.5, **params):
    """The vehicle passes a vertical pole ``leg`` metres out, turns a right angle and drags the cable round it."""
    centre = np.array([leg, 0.3 + radius])
    pole = Cylinder("pole", (*centre, 0.0), (*centre, 60.0), radius)
    gland = np.array([leg + 3.0, 0.0, 15.0])
    line = cable(water(0.0, 60.0, pole), [SPOOL, gland], (leg + 3.0) * 1.02, reel_mode="free",
                 snag_hook_tension_n=1e9, **params)
    loads = []
    for tick in range(int(metres / speed / DT)):
        velocity = np.array([0.0, speed * min(1.0, tick * DT / 2.0), 0.0])
        line.step(DT, tick * DT, gland, IDENTITY, velocity)
        gland = gland + velocity * DT
        loads.append((line.tension_rov, line.tension_spool))
    return line, np.array(loads), centre


class GradedLengths(unittest.TestCase):
    def test_pieces_add_up_and_grow_away_from_the_vehicle(self):
        for length in (3.0, 12.0, 50.0, 150.0, 350.0):
            plateau = tether_mesh.plateau_length(length, 0.25, 0.2, 48, 0.5)
            rest = tether_mesh.graded_lengths(length, 0.25, 0.2, plateau)
            self.assertAlmostEqual(rest.sum(), length, places=9)
            self.assertLessEqual(len(rest), 49)
            self.assertTrue(np.all(np.diff(rest) <= 1e-9), length)
            self.assertAlmostEqual(rest[-1], 0.25, delta=0.05)
            self.assertLessEqual(rest.max(), plateau * 1.05)

    def test_pieces_over_the_hull_are_short_and_alike(self):
        hull = (0.12, 0.56)                 # length of the pieces, metres of cable that can lie on the vehicle
        for length in (3.0, 20.0, 150.0, 350.0):
            plateau = tether_mesh.plateau_length(length, 0.25, 0.2, 48, 0.5, hull)
            from_gland = tether_mesh.graded_lengths(length, 0.25, 0.2, plateau, hull)[::-1]
            self.assertAlmostEqual(from_gland.sum(), length, places=9)
            self.assertLessEqual(len(from_gland), 49)
            on_hull = from_gland[np.cumsum(from_gland) <= hull[1]]
            self.assertGreaterEqual(len(on_hull), 4)
            self.assertLess(np.ptp(on_hull), 0.002)
            self.assertAlmostEqual(on_hull.mean(), hull[0], delta=0.02)
            self.assertTrue(np.all(np.diff(from_gland) >= -1e-9), length)

    def test_a_cable_laid_round_a_mast_starts_outside_it(self):
        mast = Cylinder("mast", (30.0, 0.0, 0.0), (30.0, 0.0, 60.0), 0.6)
        turn = np.linspace(-0.5 * math.pi, 3.5 * math.pi, 200)
        helix = np.stack([30.0 + 0.63 * np.cos(turn), 0.63 * np.sin(turn), np.linspace(14.0, 16.0, 200)], axis=1)
        line = cable(water(0.0, 60.0, mast), np.vstack([SPOOL, helix, [60.0, 5.0, 16.0]]), 72.0)
        inside = np.array([mast.sdf(point)[0] for point in on_pieces(line.x)])
        self.assertGreater(inside.min(), 0.03 - 2.0 * tether_mesh.CHORD_M)
        self.assertLessEqual(len(line.l0), line.p.mesh_max_segments)


class MeshChanges(unittest.TestCase):
    def test_splitting_and_merging_keep_length_and_momentum_and_add_no_energy(self):
        rng = np.random.default_rng(4)
        line = cable(water(), [SPOOL, [40.0, 0.0, 15.0]], 44.0)
        line.v = rng.normal(0.0, 0.5, line.x.shape)

        def totals():
            mass = line._node_masses()[0]
            return (line.length, mass @ line.v, 0.5 * float(mass @ (line.v ** 2).sum(axis=1)))

        for change in (lambda: line.split_segment(7, 0.3), lambda: line.merge_at(20), lambda: line.merge_at(1),
                       lambda: line.split_segment(len(line.l0) - 1, 0.5), lambda: line.merge_at(len(line.l0) - 1)):
            length, momentum, energy = totals()
            change()
            length_after, momentum_after, energy_after = totals()
            self.assertAlmostEqual(length_after, length, places=9)
            np.testing.assert_allclose(momentum_after, momentum, atol=1e-12)
            self.assertLessEqual(energy_after, energy + 1e-12)

    def test_an_open_water_mesh_stops_changing(self):
        line = cable(water(0.2), [SPOOL, [40.0, 0.0, 15.0]], 48.0)
        changes = []
        with patch.object(line, "split_segment", wraps=line.split_segment) as split:
            with patch.object(line, "merge_at", wraps=line.merge_at) as merge:
                for tick in range(600):
                    line.step(DT, tick * DT, np.array([40.0, 0.0, 15.0]), IDENTITY, np.zeros(3))
                    changes.append(split.call_count + merge.call_count)
        self.assertLessEqual(changes[-1] - changes[300], 1)


@unittest.skipUnless(compiled_available(), "long runs need the optional Numba accelerator")
class Corner(unittest.TestCase):
    """A cable dragged round something: the pull must be steady and follow the capstan law."""

    def test_the_pull_round_a_pile_is_steady_and_follows_the_capstan_law(self):
        line, loads, centre = pull_round_a_pole(15.0, 0.5, 24.0)
        self.assertFalse(line.broken)
        late = loads[-1000:]
        # With 40 equal pieces the same drag swings by 46 N and ends in a false break (tether-improvement.md).
        self.assertLess(late[:, 0].std(), 1.5)
        self.assertLess(np.abs(np.diff(late[:, 0])).max(), 3.0)
        first, last = line.x[1] - line.x[0], line.x[-1] - line.x[-2]
        wrap = math.acos(first @ last / np.linalg.norm(first) / np.linalg.norm(last))
        ratio = np.median(late[:, 0] / late[:, 1])
        # Water drag on the moving line adds a little to the friction round the pile.
        self.assertAlmostEqual(ratio, math.exp(line.p.mu_kinetic * wrap), delta=0.15 * ratio)
        depth = 0.5 - np.linalg.norm(on_pieces(line.x)[:, :2] - centre, axis=1).min()
        self.assertLess(depth, 0.01)

    def test_a_full_mesh_still_gives_a_contact_its_nodes(self):
        # Near many obstacles the mesh reaches its limit. A corner that then gets no node leaves a long piece running
        # through the pole: 118 mm deep with 20 pieces, and pulls that swing by 59 N with 32.
        for leg, most in ((15.0, 20), (40.0, 32)):
            line, loads, centre = pull_round_a_pole(leg, 0.5, 8.0, mesh_max_segments=most)
            self.assertLessEqual(len(line.l0), most + tether_mesh.SPARE)
            depth = 0.5 - np.linalg.norm(on_pieces(line.x)[:, :2] - centre, axis=1).min()
            self.assertLess(depth, 0.0)
            late = np.abs(np.diff(loads[len(loads) // 2:, 0]))
            self.assertLess(np.percentile(late, 99), 4.0)

    def test_a_cable_winding_onto_an_anode_stays_out_of_the_steel(self):
        # A piece of 20-30 cm that leaves a round member had no contact between its ends: it passed 6 cm under the
        # surface of an anode, and the snag then held far more than the friction round it allows.
        for hold in (None, (170.0, 170.0)):
            anode = Cylinder("anode", (0.0, 0.0, 0.0), (0.0, 0.0, 60.0), 0.13)
            anode.snag_hold = hold
            side = -(anode.radius + 0.03)
            gland = np.array([4.0, side, 15.0])
            line = cable(water(0.0, 60.0, anode), [[-10.0, side, 15.0], [0.0, side, 15.0], gland], 14.02,
                         reel_mode="free")
            deepest = -math.inf
            for tick in range(800):
                bearing = math.atan2(gland[1], gland[0])
                velocity = 0.6 * min(1.0, tick * DT) * np.array([-math.sin(bearing), math.cos(bearing), 0.0])
                line.step(DT, tick * DT, gland, IDENTITY, velocity)
                gland = gland + velocity * DT
                deepest = max(deepest, anode.radius - np.linalg.norm(on_pieces(line.x)[:, :2], axis=1).min())
            self.assertEqual(bool(line.snags.hooks), hold is not None)
            self.assertFalse(line.broken)
            self.assertLess(deepest, 0.0)           # the centre line never enters the steel

    def test_a_pole_thinner_than_the_sample_spacing_holds_the_cable(self):
        line, loads, centre = pull_round_a_pole(15.0, 0.05, 20.0)
        self.assertFalse(line.broken)
        points = on_pieces(line.x)
        beside = points[np.linalg.norm(points[:, :2] - centre, axis=1).argmin()]
        self.assertLess(np.linalg.norm(beside[:2] - centre), 0.15)
        # the vehicle is far past the pole, so a cable that had slipped through would run straight to it
        chord = (line.x[-1] - line.x[0])[:2]
        to_pole = centre - line.x[0, :2]
        away = abs(chord[0] * to_pole[1] - chord[1] * to_pole[0]) / np.linalg.norm(chord)
        self.assertGreater(away, 3.0)
        self.assertLess(loads[-1000:, 0].std(), 3.0)


@unittest.skipUnless(compiled_available(), "long runs need the optional Numba accelerator")
class TurningBack(unittest.TestCase):
    def pull(self, pieces, adaptive):
        """Gland force while the vehicle flies back toward the ship at 0.8 m/s, on 150 m of slack cable."""
        case = CableCase("back", 150.0, 120.0, 60.0, 0.25)
        gland = np.array([120.0, 0.0, 60.0])
        settings = dict(segments=pieces, max_segments=4 * pieces, min_segment_m=0.02)
        curve, _ = steady_current_cable(case, TetherParams(density=1025.0, **settings), 1500)
        world = water(0.25, 500.0)
        if adaptive:
            settings = {}
        line = cable(world, curve, 150.0, adaptive=adaptive, **settings)
        forces = []
        for tick in range(700):
            time = max(0.0, tick * DT - 1.0)
            speed = 0.8 * min(1.0, time)
            gone = 0.4 * time * time if time < 1.0 else 0.4 + 0.8 * (time - 1.0)
            line.step(DT, tick * DT, gland - [gone, 0.0, 0.0], IDENTITY, np.array([-speed, 0.0, 0.0]))
            forces.append(line.force_on_rov.copy())
        return np.array(forces[150:]), len(line.l0)

    def test_slack_at_the_vehicle_matches_a_much_finer_cable(self):
        reference, _ = self.pull(400, False)
        equal, _ = self.pull(40, False)
        live, pieces = self.pull(40, True)
        size = np.sqrt((reference ** 2).sum(axis=1).mean())

        def error(force):
            return np.sqrt(((force - reference) ** 2).sum(axis=1).mean()) / size

        self.assertLessEqual(pieces, 72)
        self.assertLess(error(live), 0.05)
        self.assertGreater(error(equal), 4.0 * error(live))


class ContactPoints(unittest.TestCase):
    def test_a_piece_crossing_a_thin_pole_gets_a_point_at_the_pole(self):
        pole = Cylinder("chain", (5.17, 0.06, 0.0), (5.17, 0.06, 60.0), 0.04)
        x = np.array([[0.0, 0.0, 15.0], [4.0, 0.0, 15.0], [7.0, 0.0, 15.0], [11.0, 0.0, 15.0]])
        world = water(0.0, 60.0, pole)
        contacts = tether_contact.build(world, x, [0], False, 0.03, 0.35, 0.01)
        inside = contacts.seg == 1
        points = x[1] + contacts.s[inside, None] * (x[2] - x[1])
        self.assertLess(np.abs(points[:, 0] - 5.17).min(), 0.02)
        self.assertLess(contacts.dist0[inside].min(), 0.03)

    def test_a_straight_piece_meets_a_corner_square_on(self):
        block = Box("block", (10.5, 0.53, 15.0), (0.5, 0.5, 2.0), 0.0)
        x = np.stack([np.linspace(0.13, 20.13, 21), np.zeros(21), np.full(21, 15.0)], axis=1)
        contacts = tether_contact.build(water(0.0, 60.0, block), x, [0], False, 0.03, 0.35, 0.01)
        beside = np.flatnonzero(contacts.dist0 < 0.05)
        self.assertGreater(len(beside), 2)
        np.testing.assert_allclose(contacts.normal[beside], np.tile([0.0, -1.0, 0.0], (len(beside), 1)), atol=1e-6)
        np.testing.assert_allclose(contacts.dist0[beside], 0.03, atol=1e-6)

    def test_a_cable_sliding_past_a_corner_is_not_stopped_by_it(self):
        """The corner presses the line 3 cm aside, so its friction is negligible. It used to be run into head-on."""

        def pulls(*obstacles):
            gland = np.array([20.0, 0.0, 15.0])
            line = cable(water(0.0, 60.0, *obstacles), [SPOOL, gland], 20.0, reel_mode="free", snag_hook_tension_n=1e9)
            loads = []
            for tick in range(800):
                velocity = np.array([min(1.0, tick * DT / 4.0), 0.0, 0.0])      # slowly, or the drum rings
                line.step(DT, tick * DT, gland, IDENTITY, velocity)
                gland = gland + velocity * DT
                loads.append(line.tension_rov)
            return np.array(loads)

        block = Box("block", (10.5, 0.5, 15.0), (0.5, 0.5, 2.0), 0.0)
        free, passing = pulls(), pulls(block)
        self.assertLess(np.abs(passing - free)[100:].max(), 2.0)

    def test_no_contact_goes_unseen_while_points_stay_inside_their_allowance(self):
        """Move the nodes as far as a contact set allows: whatever then lies in a surface has a contact point by it."""
        obstacles = [Cylinder("pile", (10.0, 0.0, 0.0), (10.0, 0.0, 60.0), 0.5),
                     Cylinder("brace", (4.0, -3.0, 14.0), (16.0, 3.0, 17.0), 0.06),
                     Box("block", (6.0, 2.5, 15.0), (0.5, 0.4, 1.0), 20.0)]
        world = water(0.0, 60.0, *obstacles)
        radius, spacing = 0.03, 0.35
        rng = np.random.default_rng(11)
        inside = 0
        for trial in range(150):
            steps = rng.normal(0.0, 0.7, (14, 3)) + [1.4, 0.0, 0.0]
            x = np.vstack([[0.0, 0.0, 15.0], [0.0, 0.0, 15.0] + np.cumsum(steps, axis=0)])
            contacts = tether_contact.build(world, x, [0, 1, 2], False, radius, spacing, 0.01)
            allowed = np.zeros(len(x))
            allowed[1:-1] = contacts.travel[:contacts.node_count]
            jump = rng.normal(size=x.shape)
            jump *= (allowed * rng.uniform(0.5, 1.0, len(x)) / np.linalg.norm(jump, axis=1))[:, None]
            moved = x + jump
            for piece in range(len(x) - 1):
                deep = world.sdf_many(on_pieces(moved[piece:piece + 2], 41), [0, 1, 2])[0] < radius - 1e-9
                if not deep.any():
                    continue
                inside += 1
                seen = np.concatenate([[0.0, 1.0], contacts.s[contacts.seg == piece]])
                gap = np.abs(np.linspace(0.0, 1.0, 41)[deep, None] - seen).min(axis=1)
                length = np.linalg.norm(moved[piece + 1] - moved[piece])
                self.assertLess(gap.max() * length, spacing, (trial, piece))
        self.assertGreater(inside, 50)


class WrapCount(unittest.TestCase):
    """The snag's wrap must not depend on how many nodes happen to lie beside the obstacle."""

    def turn(self, points, node):
        x = np.array([(a, b, 5.0) for a, b in points])
        away = x - np.array([0.0, 0.0, 5.0])                    # a thin upright bar at the origin
        distance = np.linalg.norm(away, axis=1)
        return math.degrees(run_turn(distance < 0.3, away / distance[:, None], node, x=x))

    def test_a_straight_cable_past_a_thin_bar_is_not_wound_round_it(self):
        self.assertEqual(self.turn([(-1.0, .1), (-.15, .1), (0.0, .1), (.15, .1), (1.0, .1)], 1), 0.0)

    def test_a_cable_led_round_the_bar_is(self):
        led = [(-1.0, .1), (-.05, .1), (.07, .07), (.1, -.05), (.1, -1.0)]
        self.assertAlmostEqual(self.turn(led, 1), -90.0, places=6)      # the normals turn by 143 degrees
        self.assertAlmostEqual(self.turn(led[::-1], 1), 90.0, places=6)


class SharedWaterSamples(unittest.TestCase):
    def test_samples_are_dense_near_a_surface_and_exact_for_a_linear_flow(self):
        rest = np.full(60, 0.3)
        along = np.concatenate([[0.0], np.cumsum(rest)])
        flow = np.stack([0.2 + 0.05 * along, -0.01 * along, np.zeros(61)], axis=1)
        counts = []
        for clear in (np.full(59, 9.0), np.full(59, 0.05), np.empty(0)):
            pick = np.empty(61, np.int64)
            pick = pick[:tether_mesh.pick_samples(rest, clear, pick)]
            self.assertEqual((pick[0], pick[-1]), (0, 60))
            self.assertTrue(np.all(np.diff(pick) > 0))
            counts.append(np.diff(along[pick]).max())
            out = np.empty((61, 3))
            tether_mesh.spread_samples(rest, pick, flow[pick], out)
            np.testing.assert_allclose(out, flow, atol=1e-12)
        self.assertLessEqual(counts[0], tether_mesh.FLOW_OPEN_M + 1e-9)
        self.assertGreater(counts[0], 1.0)
        self.assertLessEqual(counts[1], tether_mesh.FLOW_NEAR_M + 1e-9)
        self.assertEqual(counts[1], counts[2])                  # not known yet: taken as near


class VehicleEnd(unittest.TestCase):
    def test_a_vehicle_that_is_only_moved_pulls_like_one_that_reports_its_speed(self):
        """The end covers the distance to the vehicle over the whole tick, not as a jerk in the first substep."""
        peaks = []
        for reported in (0.0, 1.0):
            line = cable(water(), [SPOOL, [20.0, 0.0, 15.0]], 20.05)
            velocity = np.array([0.0, 0.4, 0.0])
            highest = 0.0
            for tick in range(300):
                gland = np.array([20.0, 0.0, 15.0]) + velocity * DT * tick
                line.step(DT, tick * DT, gland, IDENTITY, reported * velocity)
                if tick > 100:
                    highest = max(highest, line.tension_rov)
            peaks.append(highest)
        self.assertGreater(peaks[1], 20.0)                      # taut, so a jerk would show
        self.assertAlmostEqual(peaks[0], peaks[1], delta=0.05 * peaks[1])


class Paths(unittest.TestCase):
    def test_compiled_and_reference_paths_agree_on_the_live_cable(self):
        """Graded mesh, a node held at a corner, strumming and the vehicle's own hull, with and without Numba."""
        slab = (0.25, 0.11, 0.17)
        lines = []
        for fast in (True, False):
            pile = Cylinder("pile", (6.0, 0.8, 0.0), (6.0, 0.8, 60.0), 0.5)
            world = water(0.3, 60.0, pile)
            params = TetherParams.with_overrides(dict(accelerated=fast, reel_mode="free"))
            line = Tether(world, SPOOL, np.array([8.0, 3.0, 15.0]), 10.0, params,
                          gland_body=np.array([-0.38, 0.0, -0.06]), hull=slab)
            line.layout([SPOOL, [6.0, 0.25, 15.0], [7.62, 3.0, 14.94]])
            lines.append(line)
        held = 0
        for tick in range(150):
            position = np.array([8.0, 3.0 + 0.4 * tick * DT, 15.0])
            wrenches = [line.step(DT, tick * DT, position, IDENTITY, np.array([0.0, 0.4, 0.0])) for line in lines]
            np.testing.assert_allclose(wrenches[0], wrenches[1], atol=1e-6, err_msg=f"tick {tick}")
            held = max(held, len(lines[0].mesh.held))
        for name in ("x", "v", "l0"):
            np.testing.assert_allclose(getattr(lines[0], name), getattr(lines[1], name), atol=1e-7, err_msg=name)
        self.assertGreater(held, 0)


if __name__ == "__main__":
    unittest.main()
