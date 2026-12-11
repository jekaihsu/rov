"""Mechanical energy, distributed flotation and relief contact of the lumped cable; snag entry and wrap."""
import math
import unittest

import numpy as np

from qysim import tether_contact, tether_solver
from qysim.ecology import SeabedTerrain
from qysim.physics import RHO
from qysim.tether import Tether, TetherParams
from qysim.tether_contact import ContactSet
from qysim.tether_snag import Hook, run_turn, wrap_angle
from qysim.world import Box, Cylinder, SnagFeature, World


class CableMechanics(unittest.TestCase):
    def test_float_sleeve_adds_mass_and_displaces_water(self):
        for density in (300.0, RHO, 1300.0):
            with self.subTest(density=density):
                p = TetherParams(density=RHO, float_area=0.0001, float_density=density)
                bare = TetherParams(density=RHO)
                self.assertAlmostEqual(p.mass - bare.mass, p.float_area * density)
                self.assertAlmostEqual(p.wet_weight, p.float_area * (density - RHO))

    def test_bend_relaxes_without_an_external_energy_source(self):
        p = TetherParams(segments=2, density=RHO, added_mass_normal=0, reel_mode="hold")
        points = np.array([[0., 0., 8.], [1., 0.6, 8.], [2., 0., 8.]])
        cable = Tether(World(40), points[0], points[-1], 3, p, gland_body=np.zeros(3))
        cable.layout(points)
        mass = cable._node_masses()[0]
        energies = []
        for i in range(301):
            segments = np.diff(cable.x, axis=0)
            length = np.linalg.norm(segments, axis=1)
            cosine = np.dot(*segments) / np.prod(length)
            axial = 0.5 * p.ea * np.sum(np.maximum(length - cable.l0, 0)**2 / cable.l0)
            kinetic = 0.5 * np.sum(mass[:, None] * cable.v**2)
            energies.append(kinetic + axial + p.ei * (1.0 - cosine) / cable.l0.mean())
            cable.step(0.01, i * 0.01, points[-1], np.array([1., 0., 0., 0.]), np.zeros(3))
        self.assertLess(max(energies), energies[0] + 1e-12)
        self.assertLess(energies[-1], 0.9 * energies[0])

    def test_folded_slack_segment_keeps_a_bounded_bending_force(self):
        """A slack segment folded to ~0 length must not turn EI / length into an explicit kick."""
        for accelerated in (False, True):
            with self.subTest(accelerated=accelerated):
                p = TetherParams(segments=3, density=RHO, added_mass_normal=0, reel_mode="hold", ei=0.004,
                                 accelerated=accelerated)
                points = np.array([[0., 0., 8.], [0.5, 0., 8.], [0.5 + 1e-5, 1e-5, 8.], [0., 0.3, 8.]])
                cable = Tether(World(40), points[0], points[-1], 3, p, gland_body=np.zeros(3))
                cable.layout(points)
                cable.x = points.copy()                        # layout resamples evenly; fold one segment
                cable.l0[:] = 1.0                              # every segment slack
                cable.step(0.001, 0.0, points[-1], np.array([1., 0., 0., 0.]), np.zeros(3))
                # Floored lever 0.1 m: about 0.04 N on a 0.07 kg node for 1 ms, not ~6 m/s.
                self.assertLess(float(np.abs(cable.v).max()), 0.01)

    def test_long_span_cannot_pass_through_a_seabed_crest(self):
        world = World(20)
        world.terrain = SeabedTerrain(20, 42, 1.0)
        world.terrain.depths[:] = 20.0
        world.terrain.depths[20, :] = 19.0
        x = np.array([[-10., 0., 19.02], [-5., 0., 19.02], [5., 0., 19.02], [10., 0., 19.02]])
        radius = 0.01
        c = tether_contact.build(world, x, [], False, radius, 0.25, 0.01)
        self.assertTrue(np.any(c.dist0 < 0))
        tether_solver.project(x, False, c.seg, c.s, c.anchor, c.dist0, c.normal, radius)
        probes = np.linspace(x[1], x[2], 501)
        self.assertTrue(np.all(world.seabed_at_many(probes) - probes[:, 2] >= radius - 1e-8))

    def test_rotating_vehicle_carries_offset_gland_and_feels_its_moment(self):
        p = TetherParams(density=RHO, reel_mode="hold")
        offset = np.array([0., 0.4, 0.])
        pos = np.array([5., 0., 8.])
        cable = Tether(World(40), np.array([0., 0.4, 8.]), pos + offset, 5., p, gland_body=offset)
        omega = np.array([0., 0., -0.6])
        wrench = cable.step(0.01, 0., pos, np.array([1., 0., 0., 0.]), np.zeros(3), omega)
        np.testing.assert_allclose(cable.x[-1], pos + offset + 0.01 * np.cross(omega, offset))
        self.assertLess(wrench[0], 0.)
        np.testing.assert_allclose(wrench[3:], np.cross(offset, wrench[:3]))

    def test_long_payouts_replay_identically_in_crossflow(self):
        from qysim.tether_reference import CableCase, run_from_bight

        for length in (60, 120):
            case = CableCase("repeat", length, 0.8 * length, 50., 0.3)
            first = run_from_bight(case, 5.0)
            second = run_from_bight(case, 5.0)
            self.assertFalse(first.broken)
            self.assertTrue(np.isfinite(first.v).all())
            np.testing.assert_array_equal(first.x, second.x)
            np.testing.assert_array_equal(first.force_on_rov, second.force_on_rov)

    def test_deck_friction_resists_both_tender_directions(self):
        from qysim._cable_accel import REEL_DRIVE, REEL_KINETIC, REEL_STATIC
        from qysim.reel import Reel

        for mode in ("pay_out", "haul_in"):
            p = TetherParams(deck_drag_n=3.0)
            line = Reel(p.reel_params(), p.mass, p.max_length, mode).prepare(60.0)
            bare = TetherParams(deck_drag_n=0.0)
            free = Reel(bare.reel_params(), bare.mass, bare.max_length, mode).prepare(60.0)
            self.assertEqual(line[REEL_DRIVE], free[REEL_DRIVE])
            self.assertAlmostEqual(line[REEL_STATIC] - free[REEL_STATIC], 3.0)
            self.assertAlmostEqual(line[REEL_KINETIC] - free[REEL_KINETIC], 3.0)


class SnagEntry(unittest.TestCase):
    def cable_past_a_rock(self):
        world = World(20)
        world.obstacles.append(SnagFeature("rock", (6.0, 0.3, 20.0), 0.25, 0.4, hold_n=(150.0, 150.0)))
        cable = Tether(world, np.array([0., 0., 19.6]), np.array([12., 0., 19.6]), 12.0,
                       TetherParams(segments=4, reel_mode="hold"), gland_body=np.zeros(3))
        cable.layout([cable.spool, np.array([12., 0., 19.6])])
        cable.l0[:] = 3.0
        cable._seg_tension[:] = 50.0
        cable.v[:] = (0.0, 0.5, 0.0)
        return cable

    def test_one_split_per_hook_even_with_several_points_on_the_last_segment(self):
        """Contact points after a split must not re-split the new segment from stale rest lengths."""
        cable = self.cable_past_a_rock()
        count = 3
        contacts = ContactSet(np.full(count, 3, np.int64), np.array([0.2, 0.3, 0.4]), np.zeros((count, 3)),
                              np.zeros(count), np.tile([0., 0., -1.], (count, 1)), np.zeros(count, np.int64),
                              np.ones(count, bool), 0)
        cable.snags._hook_new(cable, contacts, np.ones(count, bool), 0.0)
        self.assertEqual(len(cable.l0), 5)
        self.assertGreater(cable.l0.min(), 0.15)
        self.assertAlmostEqual(float(cable.l0.sum()), 12.0)
        self.assertEqual(len(cable.snags.hooks), 1)

    def hook_after_drive_by(self, wound):
        """A hook formed while driving +x; the gland is still 0.1 m past the hook-time spot, slack and straight."""
        cable = self.cable_past_a_rock()
        cable.v[:] = 0.0
        cable._seg_tension[:] = 0.0
        hook = Hook(0, "rock", cable.x[2].copy(), 6.0, 150.0, 150.0, 0.0, 1.0,
                    np.array([11.9, 0., 19.6]), np.array([1., 0., 0.]), wound=wound)
        cable.snags.hooks.append(hook)
        empty = ContactSet(np.zeros(0, np.int64), np.zeros(0), np.zeros((0, 3)), np.zeros(0), np.zeros((0, 3)),
                           np.zeros(0, np.int64), np.zeros(0, bool), 0)
        for step in range(100):
            cable.snags.update(cable, empty, np.zeros(0, bool), np.zeros(1), 0.01, step * 0.01)
        return cable.snags.hooks

    def test_a_straight_touch_that_never_wound_frees_when_slack(self):
        self.assertEqual(self.hook_after_drive_by(False), [])

    def test_a_wrap_straightened_by_slack_waits_for_the_vehicle_to_back_out(self):
        self.assertEqual(len(self.hook_after_drive_by(True)), 1)


class WrapMeasure(unittest.TestCase):
    """A hook is wound only when the cable goes round the hooked obstacle, not when it bends near it."""

    PANEL = Box("pen-net-0-0", (0., 0., 8.), (1.2, 0.025, 8.), 0.0, "pen_net")   # face normals +-y

    @staticmethod
    def angle(obstacle, points, node):
        x = np.array([[px, py, 6.] for px, py in points])
        l0 = np.linalg.norm(np.diff(x, axis=0), axis=1)
        return math.degrees(wrap_angle(obstacle, x, l0, node))

    def test_a_hairpin_lying_on_the_middle_of_a_flat_panel_is_not_a_wrap(self):
        # Laid along the outer face, folded back on itself 0.4 m from the panel centre.
        hairpin = [(-2.0, .06), (-1.0, .06), (.4, .06), (-1.0, .14), (-2.0, .14)]
        self.assertAlmostEqual(self.angle(self.PANEL, hairpin, 2), 0.0, delta=1.0)

    def test_a_cable_pressed_into_a_face_and_pulled_away_is_not_a_wrap(self):
        vee = [(-2.0, 1.5), (-1.0, .8), (0.0, .06), (1.0, .8), (2.0, 1.5)]
        self.assertAlmostEqual(self.angle(self.PANEL, vee, 2), 0.0, delta=1.0)

    def test_round_the_end_of_a_panel_is_a_wrap(self):
        # Along the outer face, round the panel's free vertical edge and back along the inner face.
        around = [(-1.0, .06), (0.0, .06), (1.24, .0), (0.0, -.06), (-1.0, -.06)]
        self.assertGreater(abs(self.angle(self.PANEL, around, 2)), 150.0)

    def test_round_a_stanchion_or_rope_is_a_wrap(self):
        post = Cylinder("pen-post-0", (0., 0., 0.), (0., 0., 12.), 0.055, "pen_frame")
        quarter = [(-2.0, .07), (-1.0, .07), (.05, .05), (.07, -1.0), (.07, -2.0)]
        self.assertGreater(abs(self.angle(post, quarter, 2)), 80.0)
        half = [(-2.0, .07), (-1.0, .07), (.07, 0.0), (-1.0, -.07), (-2.0, -.07)]
        self.assertGreater(abs(self.angle(post, half, 2)), 170.0)

    def test_a_cable_dragged_over_a_seabed_item_wraps_it_where_it_turns(self):
        # Lying over a 0.3 m rock and dragged sideways: the sampled bend sits just past the rock.
        rock = SnagFeature("rock", (0., 0., 6.4), 0.3, 0.4)
        dragged = [(-2.0, 0.), (-1.0, 0.), (.25, .08), (1.0, .8), (1.8, 1.6)]
        self.assertGreater(abs(self.angle(rock, dragged, 2)), 40.0)

    def test_laid_round_a_polygonal_pen_counts_the_turn_to_the_vehicle_side(self):
        touch = np.ones(9, bool)
        step = math.radians(7.5)
        normals = np.array([[math.cos(i * step), math.sin(i * step), 0.] for i in range(9)])
        self.assertAlmostEqual(math.degrees(run_turn(touch, normals, 2)), 45.0, places=6)
        self.assertEqual(run_turn(touch, normals, 8), 0.0)        # nothing laid beyond the hook
        back = np.concatenate((normals[:5], normals[3::-1]))     # out along the panels and folded back
        self.assertAlmostEqual(math.degrees(run_turn(np.ones(9, bool), back, 0)), 0.0, places=6)
        lifted = touch.copy()
        lifted[5:7] = False                                       # two lifted nodes end the run
        self.assertAlmostEqual(math.degrees(run_turn(lifted, normals, 2)), 15.0, places=6)
