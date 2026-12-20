"""Cross-system behaviour when either loose length drags across a school or the bed."""
import unittest

import numpy as np

from qysim.ecology import line_avoidance
from qysim.world import World


class TestPassingLine(unittest.TestCase):
    def test_transverse_drag_only_and_gap_between_pieces(self):
        p = np.array([[0., .7, 4], [6., .5, 4.], [12., .6, 4.]])
        x = np.array([[-2., 0., 4.], [2., 0., 4.]])
        slide = np.array([[1., 0., 0.], [1., 0., 0.]])
        sweep = slide[:, [1, 0, 2]]
        quiet = line_avoidance(p, [{"tether": (x, slide, .01)}])
        np.testing.assert_array_equal(quiet, np.zeros_like(p))
        moving = line_avoidance(p, [{"tether": (x, sweep, .01), "tail": (x + [12, 0, 0], sweep, .01)}])
        self.assertGreater(moving[0, 1], .5)
        self.assertGreater(moving[2, 1], .5)
        np.testing.assert_array_equal(moving[1], np.zeros(3))

    def plume(self, count):
        world = World(20.)
        world.configure_silt("mud")
        x = np.zeros((count, 3))
        x[:, 0] = np.linspace(-4, 4, count)
        x[:, 2] = 19.99
        v = np.zeros_like(x)
        v[:, 1] = .5
        world.silt_field.tether_drag(.1, x, v, .01, "test")
        return world.silt_field

    def test_bed_trace_independent_of_segmentation(self):
        a, b = self.plume(17), self.plume(33)
        self.assertGreater(a.suspended(), 0)
        self.assertAlmostEqual(a.suspended(), b.suspended())
        self.assertLess(a.pos[:, 0].min(), -3.)
        self.assertGreater(a.pos[:, 0].max(), 3.)
        self.assertTrue(np.all(a.pos[:, 2] < 20.))
