"""The cable against its own vehicle (tether_hull.py, _cable_accel._own_hull).

Balance: what the cable gains the vehicle loses, in momentum and in angular momentum. Geometry: a taut cable bends over
the edge of the hull instead of running through it, and a piece laid through the vehicle gets out. Statics: the pull
then acts along the free part of the cable, not at the clamp, and is as large as the tension there from 1 N to 100 N.
"""
import math
import unittest

import numpy as np

from qysim import _cable_accel
from qysim.engine import Simulator
from qysim.flow import CurrentProfile
from qysim.physics import G
from qysim.tether import Tether, TetherParams
from qysim.tether_hull import CLEAR, OwnHull, hull_slab
from qysim.world import World

DT = 0.01
IDENTITY = np.array([1.0, 0.0, 0.0, 0.0])
POSITION = np.array([0.0, 0.0, 20.0])
FRICTION = (0.6, 0.45, 0.05, 0.01)
CABLE_RADIUS = 0.00475
STERN_GLAND = np.array([-0.38, 0.0, -0.06])
DECK_GLAND = np.array([0.02, 0.0, -0.20])


def slab():
    return hull_slab(Simulator("open_water", seed=1).vehicle.definition)


def still_water():
    world = World(60.0)
    world.obstacles = []
    world.current = CurrentProfile(turbulence=0.0)
    return world


def line_to(spool, gland_body, length_ratio=1.0, **params):
    spool = np.asarray(spool, float)
    gland = POSITION + gland_body
    length = float(np.linalg.norm(gland - spool)) * length_ratio
    settings = dict(adaptive=True, density=1025.0, reel_mode="hold")
    settings.update(params)
    line = Tether(still_water(), spool, gland, length, TetherParams(**settings), gland_body=gland_body, hull=HULL)
    line.layout([spool, gland])
    line.length = length
    return line


def cut_into_hull(line, position=POSITION):
    """Deepest point of the cable inside the hull shape the solver uses, m (0 = outside)."""
    share = np.linspace(0.0, 1.0, 11)[None, :, None]
    points = ((1.0 - share) * line.x[:-1, None] + share * line.x[1:, None]).reshape(-1, 3) - position
    half_length, half_width, radius = HULL
    inner = points - np.clip(points, [-half_length, -half_width, 0.0], [half_length, half_width, 0.0])
    to_gland = np.linalg.norm(points - line.gland_body, axis=1)
    size = np.minimum(radius, line.own_hull.gland_radius + 0.5 * to_gland)
    return float(np.maximum(size - np.linalg.norm(inner, axis=1), 0.0).max())


HULL = slab()


class Balance(unittest.TestCase):
    def push(self, x, v, ms, ma):
        own = OwnHull(HULL, DECK_GLAND, 0.17)
        rng = np.random.default_rng(5)
        l0 = np.linalg.norm(np.diff(x, axis=0), axis=1)
        body = own.prepare(x, l0, POSITION, np.eye(3), 0.1 * rng.normal(size=3), 0.2 * rng.normal(size=3))
        self.assertTrue(len(body))
        after, reaction = v.copy(), np.zeros(6)
        _cable_accel._own_hull(x, after, ms, ma, 1e-3, 0, body, CABLE_RADIUS, *FRICTION, reaction)
        return after - v, reaction

    def test_the_vehicle_gets_the_momentum_the_cable_loses(self):
        rng = np.random.default_rng(8)
        for trial in range(20):
            # a cable lying along the deck, pressed down at random speeds
            along = np.linspace(-1.2, 0.0, 9)
            x = POSITION + np.stack([along, 0.05 * rng.normal(size=9), np.full(9, -HULL[2] - 0.003)], axis=1)
            x[-1] = POSITION + DECK_GLAND
            v = rng.normal(0.0, 0.3, x.shape) + [0.0, 0.0, 0.6]
            ms = np.full(9, 0.012)
            change, reaction = self.push(x, v, ms, np.zeros(9))
            self.assertGreater(np.abs(change).max(), 0.1)
            np.testing.assert_allclose((ms[:, None] * change).sum(axis=0), -reaction[:3], atol=1e-12)
            turned = np.cross(x - POSITION, ms[:, None] * change).sum(axis=0)
            np.testing.assert_allclose(turned, -reaction[3:], atol=1e-12)

    def test_added_mass_counts_across_the_cable_only(self):
        x = POSITION + np.stack([np.linspace(-1.2, 0.2, 9), np.zeros(9), np.full(9, -HULL[2] - 0.003)], axis=1)
        v = np.tile([0.4, 0.2, 0.6], (9, 1))
        ms, ma = np.full(9, 0.012), np.full(9, 0.012)
        change, reaction = self.push(x, v, ms, ma)
        across = change * [0.0, 1.0, 1.0]
        momentum = (ms[:, None] * change + ma[:, None] * across).sum(axis=0)
        np.testing.assert_allclose(momentum, -reaction[:3], atol=1e-12)

    def test_a_cable_bent_over_the_edge_keeps_the_balance(self):
        """At a bend the added mass counts across the node's own tangent, as where the tension pulls on it. With the
        direction of one piece instead, the vehicle got up to 1.3 times the pull."""
        half_width, radius = HULL[1], HULL[2]
        round_the_edge = [half_width + radius * math.sin(a) for a in (0.4, 0.9, 1.4)]
        down_the_side = [-radius * math.cos(a) for a in (0.4, 0.9, 1.4)]
        y = [half_width + radius, half_width + radius, *round_the_edge[::-1], half_width, 0.0]
        z = [0.5, 0.2, *down_the_side[::-1], -radius, DECK_GLAND[2]]
        x = POSITION + np.stack([np.full(7, 0.02), y, z], axis=1)
        v = np.tile([0.1, -0.5, 0.5], (7, 1))
        ms, ma = np.full(7, 0.008), np.full(7, 0.0085)
        change, reaction = self.push(x, v, ms, ma)
        self.assertGreater(np.count_nonzero(np.linalg.norm(change, axis=1)), 3)
        pieces = np.diff(x, axis=0) / np.linalg.norm(np.diff(x, axis=0), axis=1)[:, None]
        tangent = np.vstack([pieces[0], pieces[1:] + pieces[:-1], pieces[-1]])
        tangent /= np.linalg.norm(tangent, axis=1)[:, None]
        across = change - (change * tangent).sum(axis=1)[:, None] * tangent
        gained = ms[:, None] * change + ma[:, None] * across
        np.testing.assert_allclose(gained.sum(axis=0), -reaction[:3], atol=1e-12)
        np.testing.assert_allclose(np.cross(x - POSITION, gained).sum(axis=0), -reaction[3:], atol=1e-12)


class Geometry(unittest.TestCase):
    def pull(self, spool, gland_body):
        """Haul in a slack cable at 0.1 m/s until it pulls, then keep it at 20 N in steps of 0.1 mm."""
        line = line_to(spool, gland_body, 1.06)
        taut = False
        for tick in range(1500):
            taut = taut or tick > 100 and line.tension_spool > 20.0
            if line.tension_spool < 20.0:
                line.l0[0] -= 0.0001 if taut else 0.001
            wrench = line.step(DT, tick * DT, POSITION, IDENTITY, np.zeros(3), np.zeros(3))
        self.assertFalse(line.broken)
        return line, wrench

    def test_a_taut_cable_bends_over_the_hull(self):
        # The stern clamp stands inside the hull's rounding, so there the last centimetres pass through its edge.
        for gland, most in ((STERN_GLAND, 0.035), (DECK_GLAND, 0.012)):
            for spool in ([9.0, 0.0, 24.0], [0.5, 8.0, 27.0], [-6.0, -5.0, 27.0], [2.0, 1.0, 32.0]):
                with self.subTest(gland=gland.tolist(), spool=spool):
                    line, wrench = self.pull(spool, gland)
                    self.assertGreater(line.tension_rov, 5.0)
                    self.assertLess(cut_into_hull(line), most)

    def test_the_pull_acts_along_the_free_cable(self):
        """Cable over the front edge: the force is the tension beyond the edge and its line of action is the cable."""
        line, wrench = self.pull([9.0, 0.0, 24.0], DECK_GLAND)
        out = np.linalg.norm(line.x - POSITION, axis=1)
        k = int(np.flatnonzero(out > 0.9)[-1])
        direction = line.x[k - 1] - line.x[k]
        direction /= np.linalg.norm(direction)
        tension = line._seg_tension[k - 1]
        np.testing.assert_allclose(wrench[:3], tension * direction, atol=0.06 * tension)
        moment = np.cross(line.x[k] - POSITION, tension * direction)
        np.testing.assert_allclose(wrench[3:], moment, atol=0.03 * tension)
        at_the_clamp = np.cross(DECK_GLAND, tension * direction)
        self.assertGreater(np.linalg.norm(moment - at_the_clamp), 0.05 * tension)

    def test_a_piece_laid_through_the_vehicle_gets_out(self):
        gland = POSITION + DECK_GLAND
        line = line_to([-8.0, 0.0, 16.0], DECK_GLAND, 1.25)
        line.layout([line.spool, POSITION + [-0.1, 0.02, 1.0], POSITION + [-0.1, 0.02, -0.6], gland])
        self.assertGreater(cut_into_hull(line), 0.1)
        for tick in range(300):
            line.step(DT, tick * DT, POSITION, IDENTITY, np.zeros(3), np.zeros(3))
        self.assertLess(cut_into_hull(line), 0.012)
        self.assertLess(np.linalg.norm(line.v, axis=1).max(), 1.0)

    def test_a_cable_at_rest_in_the_hull_is_pushed_out(self):
        """A weightless cable laid level through a small hull in still water: the first push finds it sliding at exactly
        0 m/s. That used to divide by zero and end the tick."""
        definition = Simulator("open_water", seed=1, model_id="bluerov2_heavy").vehicle.definition
        gland = np.array(definition.gland_body, float)
        for ahead, abeam in ((9.0, 0.0), (gland[0], 9.0)):
            spool = POSITION + [ahead, abeam, gland[2]]
            line = Tether(still_water(), spool, POSITION + gland, None,
                          TetherParams(adaptive=True, density=1025.0, reel_mode="hold"), gland_body=gland,
                          hull=hull_slab(definition))
            line.layout([spool, POSITION + gland])
            line.length = float(np.linalg.norm(spool - POSITION - gland))
            for tick in range(100):
                line.step(DT, tick * DT, POSITION, IDENTITY, np.zeros(3), np.zeros(3))
            self.assertTrue(np.isfinite(line.x).all())
            self.assertGreater(np.linalg.norm(line.hull_force), 0.0)

    def test_a_climbing_vehicle_lifts_a_loop_far_along_its_cable(self):
        """A slack loop crosses above the vehicle, 2.4 to 4.6 m along the cable, and the vehicle climbs 2 m through its
        place. The loop used to pass through the hull."""
        climb = np.array([0.0, 0.0, -0.8])
        path = [POSITION + [6.0, 0.05, -1.2], POSITION + [-1.2, 0.05, -1.0], POSITION + [-1.2, 0.0, -0.6],
                POSITION + DECK_GLAND]
        length = np.linalg.norm(np.diff(path, axis=0), axis=1).sum()
        line = line_to(path[0], DECK_GLAND, length / np.linalg.norm(path[-1] - path[0]))
        line.layout(path)
        deepest = 0.0
        for tick in range(250):
            place = POSITION + climb * tick * DT
            line.step(DT, tick * DT, place, IDENTITY, climb, np.zeros(3))
            deepest = max(deepest, cut_into_hull(line, place + climb * DT))
        self.assertLess(deepest, 0.012)
        lying = np.linalg.norm(line.x[:-1] - place, axis=1) < HULL[0] + HULL[2]
        along = np.cumsum(line.l0[::-1])[::-1]
        self.assertGreater(along[lying].max(), 2.0)

    def test_the_solver_looks_from_the_farthest_near_piece_to_the_clamp(self):
        own = OwnHull(HULL, DECK_GLAND, 0.17)
        aside = [[-6.0, 0.0, -2.0], [-3.0, 0.0, -2.0]]
        loop = [[-0.8, 0.0, -0.3], [0.8, 0.0, -0.3]]
        back = [[2.0, 0.0, -1.0], [1.0, 0.0, -1.5], [0.02, 0.0, -0.9], DECK_GLAND.tolist()]
        for nodes, first in ((aside + loop + back, 2), (aside + back, 4)):
            x = POSITION + nodes
            l0 = np.linalg.norm(np.diff(x, axis=0), axis=1)
            body = own.prepare(x, l0, POSITION, np.eye(3), np.zeros(3), np.zeros(3))
            self.assertEqual(int(body[_cable_accel.HULL_FIRST_NODE]), first)

    def test_a_cable_that_leads_away_never_asks_for_the_hull(self):
        line = line_to([-9.0, 0.0, 12.0], STERN_GLAND)
        for tick in range(100):
            line.step(DT, tick * DT, POSITION, IDENTITY, np.zeros(3), np.zeros(3))
        body = line.own_hull.prepare(line.x, line.l0, POSITION + [40.0, 0.0, 0.0], np.eye(3), np.zeros(3), np.zeros(3))
        self.assertIs(body, CLEAR)
        np.testing.assert_array_equal(line.hull_force, np.zeros(3))


class Load(unittest.TestCase):
    """What the vehicle feels is the pull of the cable beyond the edge of the hull."""
    FROM = {"over the bow": [9.0, 0.0, 24.0], "from the side below": [0.02, 5.0, 28.0],
            "steeply from below": [0.02, 0.9, 29.0], "over a corner": [3.0, 3.0, 28.0]}

    def beyond_the_edge(self, line):
        """(node, pull) where the cable is free and straight again, about 1.5 m from the clamp: several times the
        bending length sqrt(EI / T) = 0.17 m at 1 N. The pull includes the weight of the cable up to there."""
        walked = np.cumsum(line.l0[::-1])
        k = len(line.l0) - 1 - int(np.searchsorted(walked, 1.5))
        piece = line.x[k] - line.x[k + 1]
        between = line.p.wet_weight * G * line.l0[k + 1:].sum()
        return k + 1, line._seg_tension[k] * piece / np.linalg.norm(piece) + [0.0, 0.0, between]

    def held_at(self, spool, load, **params):
        """Mean of the last two seconds with the cable hauled in until the spool holds ``load`` N."""
        line = line_to(spool, DECK_GLAND, 1.06, breaking_n=1e6, **params)
        give = line.length / line.p.ea
        rows = []
        for tick in range(1400):
            haul = 1e-3 if line.tension_spool == 0.0 else 0.3 * (load - line.tension_spool) * give
            line.l0[0] -= min(max(haul, -2e-3), 2e-3)
            wrench = line.step(DT, tick * DT, POSITION, IDENTITY, np.zeros(3), np.zeros(3))
            if tick >= 1200:
                node, pull = self.beyond_the_edge(line)
                rows.append(np.r_[wrench, pull, np.cross(line.x[node] - POSITION, pull), line._seg_tension[-1]])
        mean = np.mean(rows, axis=0)
        pieces = np.diff(line.x[node - 1:], axis=0)
        pieces /= np.linalg.norm(pieces, axis=1)[:, None]
        turn = np.arccos(np.clip((pieces[1:] * pieces[:-1]).sum(axis=1), -1.0, 1.0)).sum()
        return mean[:3], mean[3:6], mean[6:9], mean[9:12], mean[12], turn

    def test_force_and_moment_are_those_of_the_free_cable(self):
        for name, spool in self.FROM.items():
            for load in (1.0, 10.0, 100.0):
                with self.subTest(pull=name, load=load):
                    force, moment, pull, turned, clamp, turn = self.held_at(spool, load)
                    size = np.linalg.norm(pull)
                    self.assertAlmostEqual(size, load, delta=0.05 * load)
                    np.testing.assert_allclose(force, pull, atol=0.02 * size)
                    np.testing.assert_allclose(moment, turned, atol=0.01 * size)
                    # Friction decides how much of it reaches the clamp: the capstan law over all bends on the way.
                    self.assertGreater(turn, 0.35)
                    self.assertGreater(clamp, 0.0)
                    if load > 1.0:                  # at 1 N the stiffness of the cable carries part of it
                        self.assertLess(abs(math.log(clamp / size)), FRICTION[0] * turn + 0.05)

    def test_friction_holds_the_clamp_below_the_pull_and_without_it_both_are_equal(self):
        for name in ("from the side below", "steeply from below", "over a corner"):
            with self.subTest(pull=name):
                force, moment, pull, turned, clamp, turn = self.held_at(self.FROM[name], 10.0)
                self.assertLess(clamp, 0.8 * np.linalg.norm(pull))
                force, moment, pull, turned, clamp, turn = self.held_at(
                    self.FROM[name], 10.0, mu_static=0.0, mu_kinetic=0.0)
                self.assertAlmostEqual(clamp / np.linalg.norm(pull), 1.0, delta=0.08)

    def test_nothing_jerks_the_clamp_while_the_cable_is_hauled_over_the_hull(self):
        """The touching point may not come close to the clamped end: moving it there threw the free node about, and
        the clamp read 10 to 1000 kN."""
        for gland in (STERN_GLAND, DECK_GLAND):
            for spool in ([9.0, 0.0, 24.0], [2.0, 1.0, 32.0]):
                with self.subTest(gland=gland.tolist(), spool=spool):
                    line = line_to(spool, gland, 1.03, breaking_n=1e6)
                    most = 0.0
                    for tick in range(700):
                        if line.tension_spool < 20.0:
                            line.l0[0] -= 0.0005
                        line.step(DT, tick * DT, POSITION, IDENTITY, np.zeros(3), np.zeros(3))
                        most = max(most, line.tension_max)
                    self.assertGreater(line.tension_spool, 10.0)
                    self.assertLess(most, 150.0)

    def test_a_climbing_vehicle_feels_no_drag_of_the_cable_lying_on_it(self):
        """The water on the deck moves with the vehicle, so only the free part of the cable is pulled through it."""
        climb = np.array([0.0, 0.0, -0.77])
        line = line_to([0.5, 4.0, 24.0], DECK_GLAND, 1.3)
        rows = []
        for tick in range(300):
            place = POSITION + climb * tick * DT
            wrench = line.step(DT, tick * DT, place, IDENTITY, climb, np.zeros(3))
            if tick >= 200:
                rows.append(np.r_[wrench[:3], self.beyond_the_edge(line)[1]])
        mean = np.mean(rows, axis=0)
        size = np.linalg.norm(mean[3:])
        self.assertGreater(size, 0.5)
        np.testing.assert_allclose(mean[:3], mean[3:], atol=0.12 * size)

    def test_water_near_the_hull_moves_with_it(self):
        velocity, spin = np.array([0.3, -0.2, 0.1]), np.array([0.1, 0.2, -0.3])
        deck = -HULL[2]
        x = POSITION + [[0.0, 0.0, deck - 1.0], [0.1, 0.05, deck - 0.085], [0.2, 0.0, deck], DECK_GLAND]
        own = OwnHull(HULL, DECK_GLAND, 0.17)
        body = own.prepare(x, np.linalg.norm(np.diff(x, axis=0), axis=1), POSITION, np.eye(3), velocity, spin)
        current = np.tile([0.0, 0.5, 0.0], (4, 1))
        felt = own.shelter(x, body, current)
        surface = velocity + np.cross(spin, x - POSITION)
        np.testing.assert_allclose(felt[0], current[0])
        np.testing.assert_allclose(felt[1], 0.5 * (current[1] + surface[1]))
        np.testing.assert_allclose(felt[2], surface[2])
        np.testing.assert_array_equal(current, np.tile([0.0, 0.5, 0.0], (4, 1)))


if __name__ == "__main__":
    unittest.main()
