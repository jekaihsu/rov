"""Slack cable: a piece without tension pushes like a slightly bowed column (_cable_accel._push_columns).

Analytic: Euler's load. Convergence: one piece against the same cable in ten pieces that bend. Geometry: a slack cable
left alone keeps the length of its short pieces and comes to rest. Energy never grows, both ends get the push, and the
NumPy path does the same as the compiled one.
"""
import math
import unittest

import numpy as np

from qysim._cable_accel import COLUMN_ROWS, columns
from qysim.flow import CurrentProfile
from qysim.physics import G
from qysim.tether import Tether, TetherParams
from qysim.world import World

DT = 0.01
IDENTITY = np.array([1.0, 0.0, 0.0, 0.0])
SPOOL = np.array([0.0, 0.0, 15.0])


def still_water():
    world = World(60.0)
    world.obstacles = []
    world.current = CurrentProfile(0.0, 90.0, 0.0, 90.0, 0.0, 90.0, turbulence=0.0)
    return world


def cable(length, distance, **params):
    """A cable of this length between two held ends this far apart, its nodes on the straight line between them."""
    gland = SPOOL + [distance, 0.0, 0.0]
    settings = dict(columns=True, density=1025.0, reel_mode="hold", min_segment_m=0.01)
    settings.update(params)
    line = Tether(still_water(), SPOOL, gland, length, TetherParams(**settings), gland_body=np.zeros(3))
    line.x = SPOOL + np.outer(np.r_[0.0, np.cumsum(line.l0)] / line.l0.sum(), gland - SPOOL)
    line.v[:] = 0.0
    line._laid_out = True
    line._reset_flow_nodes()
    return line, gland


def hold(line, gland, ticks):
    """Both ends stay where they are. Returns the force on the vehicle and on the spool of every tick."""
    forces = []
    for tick in range(ticks):
        line.step(DT, tick * DT, gland, IDENTITY, np.zeros(3))
        forces.append((line.force_on_rov.copy(), line.force_on_spool.copy()))
    return np.array(forces)


def euler_load(line, length):
    return math.pi ** 2 * line.p.ei / length ** 2


def kept(line):
    """Chord of every piece as a share of its rest length."""
    return np.linalg.norm(np.diff(line.x, axis=0), axis=1) / line.l0


def energy(line):
    """Kinetic energy with the water carried along, and what is stored in bending, columns, stretch and weight."""
    ms, ma, lw = line._node_masses()
    pieces = np.diff(line.x, axis=0)
    chord = np.linalg.norm(pieces, axis=1)
    along = pieces / chord[:, None]
    tangent = np.vstack([along[:1], along[:-1] + along[1:], along[-1:]])
    tangent /= np.linalg.norm(tangent, axis=1)[:, None]
    speed = (line.v ** 2).sum(axis=1)
    kinetic = 0.5 * float(((ms + ma) * speed - ma * (line.v * tangent).sum(axis=1) ** 2).sum())
    column = np.empty((len(line.l0), COLUMN_ROWS))
    columns(line.l0, ms, lw, line.p.ei, line.p.set_radius_m, line.p.bend_damping_ratio, DT / line.p.substeps, column)
    push, rest, _ = column.T
    short = np.maximum(1.0 - chord / line.l0, rest)
    pressed = float((push * line.l0 * (short - rest - 2.0 * np.sqrt(rest) * (np.sqrt(short) - np.sqrt(rest)))).sum())
    bent = float((line.p.ei * (1.0 - (along[1:] * along[:-1]).sum(axis=1)) / lw[1:-1]).sum())
    stretched = 0.5 * line.p.ea * float((np.maximum(chord - line.l0, 0.0) ** 2 / line.l0).sum())
    weight = -line.p.wet_weight * G * float(lw @ line.x[:, 2])
    return kinetic + pressed + bent + stretched + weight


class Column(unittest.TestCase):
    def test_one_piece_pushed_together_carries_up_to_eulers_load(self):
        for length in (0.5, 1.0, 2.0):
            previous = 0.0
            for short in (0.01, 0.1, 0.2, 0.4, 0.8):
                with self.subTest(length=length, short=short):
                    line, gland = cable(length, (1.0 - short) * length, segments=1)
                    on_vehicle, on_spool = hold(line, gland, 1)[0]
                    load = euler_load(line, length)
                    np.testing.assert_allclose(on_spool, -on_vehicle, atol=1e-12)
                    np.testing.assert_allclose(on_vehicle[1:], 0.0, atol=1e-12)
                    self.assertGreaterEqual(on_vehicle[0], previous)
                    self.assertLess(on_vehicle[0], load)
                    self.assertEqual(line.tension_rov, 0.0)         # a push is no pull on the clamp
                    previous = on_vehicle[0]
                    if short < 0.02:
                        self.assertEqual(on_vehicle[0], 0.0)        # it lies in its own bend
            self.assertGreater(previous, 0.7 * load)

    def test_one_piece_pushes_like_the_same_cable_in_ten_pieces(self):
        """The ten pieces really buckle: they bend out sideways and hold their ends apart by their stiffness."""
        length = 1.2
        for short in (0.2, 0.4):
            with self.subTest(short=short):
                fine, gland = cable(length, (1.0 - short) * length, segments=10)
                fine.x[1:-1, 1] += 0.02 * np.sin(np.linspace(0.0, math.pi, 11))[1:-1]
                resolved = hold(fine, gland, 3000)[-300:, 0, 0].mean()
                self.assertGreater(np.ptp(fine.x[:, 1]), 0.2 * length)
                self.assertAlmostEqual(resolved / euler_load(fine, length), 1.0 + short / 2.0, delta=0.12)
                one, gland = cable(length, (1.0 - short) * length, segments=1, set_radius_m=1e3)
                single = hold(one, gland, 1)[0, 0, 0]
                self.assertLess(single, resolved)
                self.assertGreater(single, 0.55 * resolved)


class SlackCable(unittest.TestCase):
    def test_left_alone_its_short_pieces_keep_their_length_and_come_to_rest(self):
        for length, distance in ((12.0, 8.0), (40.0, 30.0)):
            with self.subTest(length=length):
                gland = SPOOL + [distance, 0.0, 0.0]
                params = TetherParams.with_overrides({"reel_mode": "hold"})         # as in the simulator
                line = Tether(still_water(), SPOOL, gland, length, params, gland_body=np.zeros(3))
                rng = np.random.default_rng(3)
                line.v[1:-1] = rng.normal(0.0, 0.1, line.v[1:-1].shape)
                pull = hold(line, gland, 1500)[:, 0]
                short = line.l0 < 1.0
                self.assertGreater(np.count_nonzero(short), 8)
                self.assertGreater(kept(line)[short].min(), 0.9)
                # Pieces that fold to a point snap about for ever: 0.08-0.3 N from one tick to the next.
                self.assertLess(np.abs(np.diff(pull[-600:], axis=0)).max(), 0.01)

    def test_released_it_gives_up_energy_and_never_gains_any(self):
        line, gland = cable(12.0, 9.0, segments=30)
        rng = np.random.default_rng(2)
        line.x[1:-1] += rng.normal(0.0, 0.01, line.x[1:-1].shape)
        first = lowest = energy(line)
        most = 0.0
        for tick in range(800):
            line.step(DT, tick * DT, gland, IDENTITY, np.zeros(3))
            now = energy(line)
            most = max(most, now - lowest)
            lowest = min(lowest, now)
        self.assertGreater(first, 1.0)
        self.assertLess(most, 2e-3 * first)
        self.assertLess(now, 0.7 * first)

    def test_numpy_and_compiled_paths_agree(self):
        ends = []
        for accelerated in (False, True):
            line, gland = cable(20.0, 14.0, segments=30, accelerated=accelerated)
            rng = np.random.default_rng(5)
            line.x[1:-1] += rng.normal(0.0, 0.05, line.x[1:-1].shape)
            forces = hold(line, gland, 60)
            self.assertLess(kept(line).min(), 0.95)
            ends.append((line.x, line.v, forces))
        for numpy_path, compiled in zip(*ends):
            np.testing.assert_allclose(numpy_path, compiled, rtol=0.0, atol=1e-8)


if __name__ == "__main__":
    unittest.main()
