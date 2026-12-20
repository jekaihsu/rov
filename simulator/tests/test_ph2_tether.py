"""Moving fairlead force, timing, reel and fracture checks against analytic cases and the NumPy solver."""
import json
import unittest
from unittest.mock import patch

import numpy as np

from qysim import _cable_accel
from qysim.flow import AiryWave
from qysim.physics import G, RHO
from qysim.tether import Tether, TetherParams, submerged_lengths
from qysim.world import World


DT = .01
ORIGIN = np.array([0., 0., 5.])
GLAND = np.array([8., 0., 5.])
Q = np.array([1., 0., 0., 0.])
ZERO = np.zeros(3)


def cable(accelerated, segments=1, **kwargs):
    params = TetherParams(segments=segments, accelerated=accelerated, reel_mode="hold", density=RHO, **kwargs)
    return Tether(World(20.), ORIGIN, GLAND, 8., params, gland_body=ZERO)


class FairleadTest(unittest.TestCase):
    def test_contact_counts_round_trip_through_standard_json(self):
        for accelerated in (False, True):
            for depth, expected in ((20., 0), (5., 15)):
                line = cable(accelerated, segments=16)
                line.world.seabed_depth = depth
                line.step(DT, 0., GLAND, Q, ZERO, fairlead_end=ORIGIN)
                state = json.loads(json.dumps(line.state(), allow_nan=False))
                self.assertEqual(state["contact_nodes"], expected)

    def test_braked_single_link_load_matches_axial_strain_and_rate(self):
        # With no free masses the force is k * extension + damping * separation rate.
        for accelerated in (False, True):
            line = cable(accelerated)
            end = ORIGIN - np.array([.002, 0., 0.])
            for i, speed in enumerate((0., .2)):
                # The second tick holds the vessel still while the ROV continues to stretch the line.
                velocity = np.array([speed, 0., 0.])
                wrench = line.step(DT, DT * i, GLAND, Q, velocity, fairlead_end=end)
                n = line.p.substeps
                mean_extension = .002 * (i + (n + 1) / (2 * n))
                damping = line.p.internal_damping * .2
                self.assertAlmostEqual(line.force_on_spool[0], line.p.ea * mean_extension / 8 + damping)
                self.assertAlmostEqual(line.tension_spool, line.p.ea * .002 * (i + 1) / 8 + damping)
                np.testing.assert_allclose(line.force_on_spool, -wrench[:3], atol=1e-10)
                np.testing.assert_array_equal(line.spool, end)
                np.testing.assert_array_equal(line.x[0], end)
                np.testing.assert_allclose(line.v[0], [-.2 if i == 0 else 0., 0., 0.])
                self.assertEqual(line.length, 8.)
            end[0] = 42.
            self.assertEqual(line.spool[0], -.002)

    def test_rigid_translation_and_slack_do_not_generate_pull(self):
        velocity = np.array([.4, -.1, .3])
        for accelerated in (False, True):
            line = cable(accelerated)
            line.step(DT, 0., GLAND, Q, velocity, fairlead_end=ORIGIN + velocity * DT)
            np.testing.assert_allclose(line.force_on_spool, ZERO, atol=1e-9)
            np.testing.assert_allclose(line.x[-1], GLAND + velocity * DT)
            line.step(DT, DT, GLAND + velocity * DT, Q, ZERO, fairlead_end=line.spool + [.01, 0., 0.])
            np.testing.assert_array_equal(line.force_on_spool, ZERO)
            self.assertEqual(line.tension_spool, 0.)

    def test_slack_bend_reactions_balance_middle_node_momentum(self):
        for accelerated in (False, True):
            line = cable(accelerated, segments=2, substeps=1, added_mass_normal=0., ei=.1)
            line.x[1, 1] = 1.
            line.l0[:] = 4.5
            mass = line._node_masses()[0][1]
            line.step(DT, 0., GLAND, Q, ZERO, fairlead_end=ORIGIN)
            self.assertEqual(line.tension_spool, 0.)
            self.assertGreater(line.force_on_spool[1], 0.)
            residual = mass * line.v[1] / DT + line.force_on_spool + line.force_on_rov
            np.testing.assert_allclose(residual, ZERO, atol=1e-12)

    def test_moving_root_and_reel_stay_in_sync_through_contact_refreshes(self):
        lines = [cable(fast, segments=16, contact_cache_m=1e-5) for fast in (False, True)]
        for line in lines:
            line.world.seabed_depth = 5. + line.p.node_radius
            line.reel_command("free")
        refreshes = 0
        for tick in range(15):
            end = ORIGIN + np.array([-.003, .001, -.0005]) * (tick + 1)
            for line in lines:
                line.step(DT, tick * DT, GLAND, Q, ZERO, fairlead_end=end)
            a, b = lines
            if _cable_accel.advance_batch_resume is not None:
                self.assertTrue(b.last_batch_complete)
                refreshes += b.last_batch_refreshes
            for attr in ("force_on_spool", "force_on_rov", "x", "v", "l0"):
                np.testing.assert_allclose(getattr(a, attr), getattr(b, attr), atol=1e-8)
        self.assertGreater(lines[0].length, 8.)
        if _cable_accel.advance_batch_resume is not None:
            self.assertGreater(refreshes, 0)

    def test_after_fracture_ship_motion_only_loads_the_spool_piece(self):
        for accelerated in (False, True):
            fixed, moving = [cable(accelerated, segments=16, chafe_failure=True) for _ in range(2)]
            for line in (fixed, moving):
                line.chafe[8] = 2 * line.p.chafe_limit_j
                line.step(DT, 0., GLAND, Q, ZERO, fairlead_end=ORIGIN)
                self.assertIsNotNone(line.tail)
            fixed.step(DT, DT, GLAND, Q, ZERO, fairlead_end=ORIGIN)
            moving.step(DT, DT, GLAND, Q, ZERO, fairlead_end=ORIGIN - [.003, 0., 0.])
            self.assertGreater(moving.force_on_spool[0], fixed.force_on_spool[0])
            np.testing.assert_array_equal(moving.tail.x, fixed.tail.x)
            np.testing.assert_array_equal(moving.force_on_rov, fixed.force_on_rov)
            np.testing.assert_array_equal(moving.tail.force_on_spool, ZERO)

    def test_invalid_endpoint_does_not_contaminate_the_next_step(self):
        line = cable(False)
        for point in ([0., 0.], [0., np.nan, 0.], [0., 0., np.inf]):
            with self.assertRaises(ValueError):
                line.step(DT, 0., GLAND, Q, ZERO, fairlead_end=point)
        np.testing.assert_array_equal(line.spool, ORIGIN)
        line.step(DT, 0., GLAND, Q, ZERO)
        np.testing.assert_array_equal(line.force_on_spool, ZERO)


class ImmersionTest(unittest.TestCase):
    def test_surface_phase_and_normal_match_orbital_velocity_and_measured_slopes(self):
        wave = AiryWave(.55, 4.3, 58.)
        p = np.array([[0., 1., 0.], [5., -3., 0.], [1., .3, 0.]])
        time, depth, h = .7, 3., 1e-5
        z, normals = wave.surface_down(p, time, depth, with_normals=True)
        np.testing.assert_array_equal(z, wave.surface_down(p[:, :2], time, depth))
        np.testing.assert_allclose(np.linalg.norm(normals, axis=1), 1.)
        self.assertTrue(np.all(normals[:, 2] > 0.))
        for axis in range(2):
            offset = h * np.eye(3)[axis]
            slope = (wave.surface_down(p + offset, time, depth) - wave.surface_down(p - offset, time, depth)) / (2*h)
            np.testing.assert_allclose(normals[:, axis], -slope * normals[:, 2], atol=1e-10)
        rate = (wave.surface_down(p, time + h, depth) - wave.surface_down(p, time - h, depth)) / (2*h)
        np.testing.assert_allclose(rate, wave.velocity(p, time, depth, False)[:, 2], atol=1e-10)

    def test_partial_spans_conserve_submerged_material_in_both_directions(self):
        rest = np.array([2., 1., 3., 1., 1.])
        down = np.array([-.5, .5, .3, -.1, -.1, 0.])
        wet = submerged_lengths(rest, down)
        self.assertAlmostEqual(wet.sum(), 1. + 1. + 3. * .75)
        self.assertAlmostEqual(wet[0], .25)
        self.assertAlmostEqual(wet[3], 3. * .75**2 / 2)
        np.testing.assert_array_equal(wet[4:], [0., 0.])
        np.testing.assert_allclose(wet[::-1], submerged_lengths(rest[::-1], down[::-1]))

    def test_half_wet_loose_end_has_partial_buoyancy_drag_and_added_mass(self):
        for accelerated in (False, True):
            line = cable(accelerated, substeps=1)
            line.broken = True
            line.spool[:] = line.x[0] = [0., 0., -.5]
            line.x[1] = [0., 0., .5]
            line.l0[:] = 2.
            p = line.p
            # A single slack vertical span in crossflow. 0.75 m of the immersed metre loads the loose tip.
            with patch.object(line.world, "current_at_many", return_value=np.array([[0., .5, 0.]] * 2)):
                line.step(DT, 0., GLAND, Q, ZERO, fairlead_end=line.spool)
            drag = .5 * RHO * p.diameter * .75 * p.cd_normal * .5**2
            added = p.added_mass_normal * RHO * p.area * .75
            expected = [0., DT * drag / (p.mass + added), DT * .25 * G]
            np.testing.assert_allclose(line.v[1], expected, atol=1e-10)
            self.assertAlmostEqual(line.force_on_spool[2], p.mass * G * .75)

    def test_wave_trough_exposes_both_loose_pieces_even_below_mean_waterline(self):
        for accelerated in (False, True):
            for tail in (False, True):
                line = cable(accelerated)
                line.broken = True
                line._on_gland = tail
                line.world.current.wave = AiryWave(.6, 4., 90.)
                line.spool[:] = line.x[0] = [0., 0., .1]
                line.x[1] = [2., 0., .1]
                self.assertFalse(len(line._water_loads(line._node_masses()[2], None)))
                line.world.current.step_gust(2.)
                line.step(DT, 2., line.spool, Q, ZERO, fairlead_end=None if tail else line.spool)
                np.testing.assert_allclose(line.v[1], [0., 0., DT * G], atol=1e-10)
                if tail:
                    np.testing.assert_array_equal(line.force_on_spool, ZERO)
