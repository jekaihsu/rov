"""Drag of the cable against speed and strumming (tether_drag.py), checked with published drag coefficients.

Published numbers used here, none of them from the X1's cable:

* White, Viscous Fluid Flow: a smooth cylinder's drag coefficient is about 1 + 10 Re^(-2/3).
* Measured strumming cables and pipes with their amplitudes (NRL / BSEE report 074AF): drag coefficient 3.01 at 0.51
  diameters rms, 3.15 at 0.47, 2.61 at 0.52 and 2.43 at 0.61.
* Vandiver's tidal tests at Castine, uniform flow and a taut cable: drag coefficient 2.4 to 3.2.
* Kim, Vandiver and Holler 1985, a long cable in sheared flow off St. Croix: about 1.5 against 1.2 for a still one.
"""
import unittest

import numpy as np

from qysim import tether_drag
from qysim._cable_accel import compiled_available
from qysim.tether import Tether, TetherParams
from qysim.tether_drag import REFERENCE_RE, VISCOSITY, reynolds_factor, strumming_factor
from qysim.world import World

DT = 0.01
IDENTITY = np.array([1.0, 0.0, 0.0, 0.0])
STILL_CYLINDER = 1.2


class Stream:
    """A steady current whose speed may change along the cable (north), without turbulence."""
    wave = None
    z0 = None
    _clock = 0.0

    def __init__(self, speed, slope=0.0):
        self.speed = speed
        self.slope = slope

    def sample_many(self, positions, seabed, t=0.0, bed=None, z0=None):
        positions = np.atleast_2d(positions)
        flow = np.zeros((len(positions), 3))
        flow[:, 1] = self.speed * (1.0 + self.slope * positions[:, 0])
        return flow

    def mean_at(self, depth, seabed):
        return np.array([0.0, self.speed, 0.0])

    def shedding_travel(self, depth, seabed):
        return np.zeros(len(np.atleast_1d(depth)))


def settled_line(speed, length_ratio, slope=0.0, seconds=20.0, **params):
    """A cable strung across the flow between two fixed ends 20 m apart, after it has come to rest."""
    world = World(60.0)
    world.obstacles = []
    world.current = Stream(speed, slope)
    a, b = np.array([0.0, 0.0, 30.0]), np.array([20.0, 0.0, 30.0])
    settings = dict(adaptive=True, strumming=True, density=1025.0, reel_mode="hold")
    settings.update(params)
    line = Tether(world, a, b, 20.0 * length_ratio, TetherParams(**settings), gland_body=np.zeros(3))
    for tick in range(int(seconds / DT)):
        line.step(DT, tick * DT, b, IDENTITY, np.zeros(3))
    return line


def measured_coefficient(line, flow):
    """Drag coefficient from the pull on both ends against the load of the flow across the cable's own pieces."""
    pull = -(line.force_on_rov[1] + line.force_on_spool[1])
    pieces = np.diff(line.x, axis=0)
    length = np.linalg.norm(pieces, axis=1)
    middle = 0.5 * (line.x[1:] + line.x[:-1])
    speed = flow.sample_many(middle, 60.0)[:, 1]
    across = np.sqrt(np.maximum(1.0 - (pieces[:, 1] / length) ** 2, 0.0))
    # east part of the drag of a leaning piece: across the piece, so the speed enters times cos and the force again
    load = 0.5 * 1025.0 * line.p.diameter * length * speed ** 2 * across ** 3
    return abs(pull) / load.sum()


class Coefficients(unittest.TestCase):
    def test_the_bare_coefficient_keeps_its_meaning_at_the_reference_speed(self):
        diameter = 0.0095
        speed = REFERENCE_RE * VISCOSITY / diameter
        self.assertAlmostEqual(reynolds_factor(speed, diameter), 1.0, places=12)
        speeds = np.geomspace(0.001, 2.0, 40)
        factors = [reynolds_factor(s, diameter) for s in speeds]
        self.assertTrue(np.all(np.diff(factors) < 0.0))
        # Re 100: a drag coefficient near 1.45 for a smooth cylinder that has 1.06 at the reference
        slow = reynolds_factor(100.0 * VISCOSITY / diameter, diameter) * (1.0 + 10.0 * REFERENCE_RE ** (-2.0 / 3.0))
        self.assertAlmostEqual(slow, 1.46, delta=0.02)
        # nothing a pilot could feel above 0.25 m/s
        self.assertLess(abs(reynolds_factor(1.5, diameter) - 1.0), 0.05)

    def test_strumming_adds_what_shaking_cables_and_pipes_were_measured_to_add(self):
        self.assertEqual(strumming_factor(0.0), 1.0)
        for amplitude, measured in ((0.51, 3.01), (0.47, 3.15), (0.52, 2.61), (0.61, 2.43)):
            with self.subTest(amplitude=amplitude, measured=measured):
                self.assertAlmostEqual(STILL_CYLINDER * strumming_factor(amplitude), measured, delta=0.25 * measured)


class LiveCable(unittest.TestCase):
    def test_a_taut_cable_in_even_flow_drags_like_the_tidal_tests(self):
        line = settled_line(0.5, 1.001)
        self.assertLess(line.drag.shear, 0.05)
        coefficient = measured_coefficient(line, line.world.current)
        self.assertGreater(coefficient, 2.4)
        self.assertLess(coefficient, 3.2)

    def test_uneven_flow_spoils_the_lock_on(self):
        # 0.25 m/s at one end, 0.75 m/s at the other; the part above half the fastest flow gives a shear of 0.29
        line = settled_line(0.25, 1.001, slope=2.0 / 20.0)
        self.assertGreater(line.drag.shear, 0.25)
        self.assertAlmostEqual(measured_coefficient(line, line.world.current), 1.5, delta=0.15)

    def test_strumming_needs_tension_and_some_shedding_cycles(self):
        """A bight in a current is held taut by its own drag, so the slack cable here is one that has no tension."""
        n, speed = 40, 0.5
        params = TetherParams(strumming=True, density=1025.0)
        drag = tether_drag.CableDrag(params, n + 1)
        x = np.stack([np.linspace(0.0, 20.0, n + 1), np.zeros(n + 1), np.full(n + 1, 30.0)], axis=1)
        water = np.tile([0.0, speed, 0.0], (n + 1, 1))
        lw = np.full(n + 1, 0.5)
        lw[[0, -1]] = 0.25
        masses = params.mass * lw, params.added_mass_normal * 1025.0 * params.area * lw

        def run(tension, seconds):
            for _ in range(int(seconds / DT)):
                factor = drag.factors(x, np.zeros_like(x), water, np.full(n, tension), *masses, lw, DT)
            return factor

        cycle = params.diameter / (tether_drag.STROUHAL * speed)
        self.assertLess(run(80.0, params.strum_cycles * cycle)[1:-1].max(), strumming_factor(0.33))
        taut = run(80.0, 5.0)
        np.testing.assert_allclose(taut, strumming_factor(0.5) * reynolds_factor(speed, params.diameter), rtol=0.01)
        slack = run(0.0, 10.0)
        np.testing.assert_allclose(slack, reynolds_factor(speed, params.diameter), rtol=0.01)

    @unittest.skipUnless(compiled_available(), "compares the optional Numba kernel with its Python source")
    def test_the_compiled_kernel_matches_its_source(self):
        rng = np.random.default_rng(3)
        n = 30
        x = np.cumsum(rng.normal(size=(n + 1, 3)) + [1.0, 0.0, 0.0], axis=0)
        v, water = rng.normal(size=(2, n + 1, 3))
        masses = rng.uniform(0.05, 0.2, (3, n + 1))
        given = (x, v, water, rng.uniform(0.0, 80.0, n), *masses, DT, 0.0095)
        settings = (0.5, 0.055, 5.0, 20.0, 0.2, 10.0)
        results = []
        for kernel in (tether_drag._drag_factors, tether_drag.drag_factors):
            shaken, factor = np.full(n + 1, 0.2), np.empty(n + 1)
            shear = kernel(*given, shaken, *settings, factor)
            results.append((shear, shaken, factor))
        for plain, compiled in zip(*results):
            np.testing.assert_allclose(compiled, plain, rtol=0.0, atol=1e-12)


if __name__ == "__main__":
    unittest.main()
