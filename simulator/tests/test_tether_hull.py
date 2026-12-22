"""The cable against its own vehicle (tether_hull.py, _cable_accel._own_hull).

Balance: what the cable gains the vehicle loses, in momentum and in angular momentum. Geometry: a taut cable bends over
the edge of the hull instead of running through it, and a piece laid through the vehicle gets out. Statics: the pull
then acts along the free part of the cable, not at the clamp.
"""
import unittest

import numpy as np

from qysim import _cable_accel
from qysim.engine import Simulator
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


class Still:
    wave = None
    z0 = None
    _clock = 0.0

    def sample_many(self, positions, seabed, t=0.0, bed=None, z0=None):
        return np.zeros((len(np.atleast_2d(positions)), 3))

    def mean_at(self, depth, seabed):
        return np.zeros(3)

    def shedding_travel(self, depth, seabed):
        return np.zeros(len(np.atleast_1d(depth)))


def slab():
    return hull_slab(Simulator("open_water", seed=1).vehicle.definition)


def still_water():
    world = World(60.0)
    world.obstacles = []
    world.current = Still()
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


def cut_into_hull(line):
    """Deepest point of the cable inside the hull shape the solver uses, m (0 = outside)."""
    share = np.linspace(0.0, 1.0, 11)[None, :, None]
    points = ((1.0 - share) * line.x[:-1, None] + share * line.x[1:, None]).reshape(-1, 3) - POSITION
    half_length, half_width, radius = HULL
    inner = points - np.clip(points, [-half_length, -half_width, 0.0], [half_length, half_width, 0.0])
    to_gland = np.linalg.norm(points - line.gland_body, axis=1)
    size = np.minimum(radius, line.own_hull.gland_radius + 0.5 * to_gland)
    return float(np.maximum(size - np.linalg.norm(inner, axis=1), 0.0).max())


HULL = slab()


class Balance(unittest.TestCase):
    def push(self, x, v, ms, ma):
        own = OwnHull(HULL, DECK_GLAND)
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

    def test_a_cable_that_leads_away_never_asks_for_the_hull(self):
        line = line_to([-9.0, 0.0, 12.0], STERN_GLAND)
        for tick in range(100):
            line.step(DT, tick * DT, POSITION, IDENTITY, np.zeros(3), np.zeros(3))
        body = line.own_hull.prepare(line.x, line.l0, POSITION + [40.0, 0.0, 0.0], np.eye(3), np.zeros(3), np.zeros(3))
        self.assertIs(body, CLEAR)
        np.testing.assert_array_equal(line.hull_force, np.zeros(3))


if __name__ == "__main__":
    unittest.main()
