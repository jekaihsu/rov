"""Tether against a moving support vessel, including contacts inside spans and broken ends."""
import unittest
from unittest import mock

import numpy as np

from qysim import scenarios, vessel_contact
from qysim.engine import Simulator
from qysim.physics import KNOT, q_matrix
from qysim.tether import Tether, TetherParams
from qysim.vessel import FAIRLEAD_ARM, SupportVessel
from qysim.vessel_contact import _clearance, fairlead_drop, vessel_cable_contact
from qysim.world import World


def rig(points, accelerated=True):
    x = np.asarray(points, float)
    world = World(30.)
    p = TetherParams(segments=len(x) - 1, accelerated=accelerated, reel_mode="hold")
    line = Tether(world, x[0], x[-1], (len(x) - 1) * 1.2, p, gland_body=np.zeros(3))
    line.x[:] = x
    line.l0[:] = 1.05 * np.linalg.norm(np.diff(x, axis=0), axis=1)
    world.support_vessel = SupportVessel((-FAIRLEAD_ARM, 0., 0.), (-20., 0., 2.))
    return line


def planes(line):
    ms, ma, _ = line._node_masses()
    return vessel_cable_contact(line, .01, ms, ma)


def kinetic_energy(line):
    ms, ma, _ = line._node_masses()
    tangent = np.gradient(line.x, axis=0)
    tangent /= np.linalg.norm(tangent, axis=1)[:, None]
    normal = np.cross(tangent, line.v)
    return .5 * (ms @ np.sum(line.v ** 2, axis=1) + ma @ np.sum(normal ** 2, axis=1))


def advance(line, gland):
    return line.step(.01, 0., gland, np.array([1., 0., 0., 0.]), np.zeros(3),
                     fairlead_end=line.world.support_vessel.spool)


class VesselCableTests(unittest.TestCase):
    def test_ordinary_drop_clears_the_transom_and_keeps_the_batch_path(self):
        points = [(-5.95, 0., 0.), (-5.95, 0., 1.), (-6.5, 0., 2.)]
        line = rig(points)
        control = rig(points)
        control.world.support_vessel = None
        self.assertIsNone(planes(line))
        self.assertIsNone(planes(control))
        gland = line.x[-1].copy()
        outlet = line.world.support_vessel.spool
        wrench = advance(line, gland)
        baseline = control.step(.01, 0., gland, np.array([1., 0., 0., 0.]), np.zeros(3), fairlead_end=outlet)
        np.testing.assert_array_equal(wrench, baseline)
        for name in ("x", "v", "force_on_spool", "force_on_rov", "chafe", "last_batch_complete"):
            np.testing.assert_array_equal(getattr(line, name), getattr(control, name))
        self.assertAlmostEqual(line.chafe.sum(), 0.)
        self.assertFalse(line.world.obstacles)

    def test_positive_clearance_allows_motion_and_separation(self):
        line = rig([(-6.3, 0., .2), (-5.831, 0., .2), (-6.4, 0., .2)])
        # 1 mm free gap behind the transom. Approach by 0.5 mm, then back away.
        for speed in (.5, -1.):
            line.v[1] = (speed, .1, 0.)
            before = line.v.copy()
            planes(line).resolve(line, .001, 0)
            np.testing.assert_array_equal(line.v, before)
            self.assertEqual(line.chafe.sum(), 0.)
        # A faster approach can use exactly the gap and no more.
        line.v[1] = (2., 0., 0.)
        planes(line).resolve(line, .001, 0)
        self.assertAlmostEqual(line.v[1, 0], 1.)

    def settle_the_bight(self, tension_limit):
        """Start the scene, run ten ticks and return the simulator."""
        sim = Simulator("monopile_current", seed=7, support_vessel=True)
        line = sim.tether
        ship = sim.vessel
        self.assertAlmostEqual(line.length, sim.scenario.tether_length)
        self.assertEqual(line.chafe.sum(), 0.)
        for _ in range(10):
            sim.step()
            x = (line.x - ship.pos) @ q_matrix(ship.q)
            points = np.vstack([np.linspace(a, b, 201) for a, b in zip(x[:3], x[1:4])])
            # Independent 4 mm sampling. Allow discretisation within the 30 mm guard.
            self.assertGreater(_clearance(points, np.zeros(len(points)))[0].min(), .02)
            self.assertLess(line.tension_max, tension_limit)
        self.assertFalse(line.broken)
        return sim

    def test_settling_a_downstream_bight_clears_the_steel_without_extra_payout(self):
        # Steady 0.5 m/s without the monopile. The 5 N limit dates from a flow model that left the water behind the
        # pile almost at rest (0.25 m/s along this cable); the scene as shipped has its own test below.
        shipped = scenarios.build

        def open_water(key, seed):
            scene = shipped(key, seed)
            scene.obstacles = []
            scene.current.turbulence = 0.
            for layer in ("surface_kn", "mid_kn", "bottom_kn"):
                setattr(scene.current, layer, .5 / KNOT)
            return scene

        with mock.patch.object(scenarios, "build", open_water):
            sim = self.settle_the_bight(5.)
        line = sim.tether
        ship = sim.vessel
        # No vertical lead can fit on a line with no available slack.
        tight = np.array([ship.spool, ship.spool + [.5, 0., .1], ship.spool + [1., 0., .2]])
        self.assertIsNone(fairlead_drop(ship, tight, 1.02, line.p.node_radius))

    def test_settling_in_the_measured_wake_of_the_monopile(self):
        # 0.7 m/s and eddies along the cable press it against the rudder guard. The same cable in a steady, uniform
        # 0.75 m/s reaches 6 N there.
        self.settle_the_bight(10.)

    def test_long_span_sliding_across_rudders_loses_energy_and_accumulates_wear(self):
        # Both free nodes miss the rudders. Only points inside the central span hit their bottoms.
        line = rig([(-5.47, y, 1.11) for y in (-2., -1.5, 1.5, 3.)])
        line.v[1:3] = [0., .5, -1.]
        x = line.x.copy()
        rest = line.l0.copy()
        before = kinetic_energy(line)
        planes(line).resolve(line, .001, 0)
        self.assertLess(kinetic_energy(line), before)
        self.assertGreater(line.chafe[1], 0.)
        self.assertGreater(line.v[1:3, 2].min(), -.5)
        np.testing.assert_array_equal(line.x, x)
        np.testing.assert_array_equal(line.l0, rest)
        np.testing.assert_array_equal(line.v[[0, -1]], 0.)

    def test_moving_propeller_guard_and_prescribed_points(self):
        # Translation + pitch give 0.68 m/s down at x = -4.8 m. Ship pose is at tick end.
        line = rig([(-4.8, .62, 1.8), (-4.8, .62, 1.12 - .0068), (-4.8, .62, 1.7)])
        ship = line.world.support_vessel
        ship._pitch.rate = .1
        ship._heave.rate = .2
        planes(line).resolve(line, .001, 0)
        self.assertAlmostEqual(line.v[1, 2], .68)
        np.testing.assert_array_equal(line.v[[0, -1]], 0.)
        # Matching rigid motion has no impulse, including friction.
        line.v[:] = ship.velocity + np.cross(ship.omega, line.x - ship.pos)
        before = line.v.copy()
        wear = line.chafe.copy()
        planes(line).resolve(line, .001, 0)
        np.testing.assert_array_equal(line.v, before)
        np.testing.assert_array_equal(line.chafe, wear)

    def test_static_ship_never_adds_kinetic_energy_with_unequal_node_masses(self):
        line = rig([(-5.47, y, 1.1102) for y in (-1.6, -1.5, 1.4, 5.)])
        rng = np.random.default_rng(81)
        for _ in range(80):
            line.v[1:3] = rng.normal(size=(2, 3))
            before = kinetic_energy(line)
            planes(line).resolve(line, .001, 0)
            self.assertLessEqual(kinetic_energy(line), before + 1e-13)

    def test_draped_line_is_compiled_and_matches_the_reference_loop(self):
        # A line along the hull keeps dozens of planes active in every substep. Interpreting that loop
        # used the whole real-time budget, so the compiled path must stay in use and agree.
        points = [(-5.95, 0., 0.)] + [(-5.5 + .55 * i, .1 * np.sin(i), .64) for i in range(14)]
        rng = np.random.default_rng(5)
        kick = .6 * rng.normal(size=(15, 3))
        kick[[0, -1]] = 0.
        for broken in (False, True):
            lines = []
            for accelerated in (False, True):
                line = rig(points, accelerated)
                line.v[:] = kick
                line.broken = broken
                contact = planes(line)
                self.assertGreater(len(contact.seg), 40)
                for step in range(10):
                    contact.resolve(line, .001, step)
                lines.append(line)
            self.assertGreater(lines[0].chafe.sum(), 0.)
            np.testing.assert_allclose(lines[1].v, lines[0].v, atol=1e-10)
            np.testing.assert_allclose(lines[1].chafe, lines[0].chafe, atol=1e-10)
        if vessel_contact.njit is not None:
            self.assertIsNotNone(vessel_contact._solve_compiled)

    def test_both_offcuts_have_a_free_tip_and_a_prescribed_root(self):
        results = []
        for accelerated in (False, True):
            line = rig([(-5.95, 0., 0.), (-5.95, 0., 1.40), (-5., .62, 1.12),
                        (-4.6, .62, 1.12), (-4.1, .62, 1.20)], accelerated)
            line.v[2:4, 2] = -1.
            gland = line.x[-1].copy()
            line._peak_segment = 2
            line._break(0., "cable", 3000.)
            line._separate()
            advance(line, gland)
            np.testing.assert_array_equal(line.x[0], line.world.support_vessel.spool)
            np.testing.assert_array_equal(line.tail.x[0], gland)
            for half in (line, line.tail):
                self.assertGreaterEqual(half.x[-1, 2], 1.12 - 1e-9)
                self.assertLess(half.tension_max, 5.)
                self.assertLess(np.max(np.linalg.norm(np.diff(half.x, axis=0), axis=1) / half.l0), 1.)
            results.append(np.vstack((line.x, line.tail.x, line.v, line.tail.v)))
        np.testing.assert_allclose(*results, atol=1e-10, rtol=0.)
