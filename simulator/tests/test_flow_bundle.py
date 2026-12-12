"""One bundled flow sample matches calling ``current_at_many`` on each block alone.

The room tick samples every tether, hull query, loose object and school together. The kernels
do not mix points, so the split rows have to be the same bytes as the separate calls.
"""
import unittest

import numpy as np

from qysim.engine import Simulator
from qysim.sensors import _cone_directions_py, cone_directions


class FlowBundleTests(unittest.TestCase):
    def test_bundle_matches_separate_calls(self):
        sim = Simulator("harbor_inspection", seed=42)
        world = sim.world
        school = world.fish_schools[0]["pos"]
        blocks = [sim.tether.x, sim.vehicle.s.pos, school]
        separate = []
        for block in blocks:
            separate.append(world.current_at_many(np.atleast_2d(np.asarray(block, dtype=np.float64))))
        world.bundle_currents(blocks)
        for block, reference in zip(blocks, separate):
            got = world.current_at(block) if np.shape(block) == (3,) else world.current_at_many(block)
            self.assertEqual(got.shape, reference.shape if np.shape(block) != (3,) else reference[0].shape)
            if np.shape(block) == (3,):
                self.assertTrue(np.array_equal(got, reference[0]))
            else:
                self.assertTrue(np.array_equal(got, reference))

    def test_solo_motion_matches_unbundled_sampling(self):
        for site in ('open_water', 'aquaculture_pen', 'cable_survey', 'monopile_current'):
            with self.subTest(site=site):
                a = Simulator(site, 42)
                b = Simulator(site, 42)
                b.world.bundle_currents = None
                for sim in (a, b):
                    sim.apply_viewer_rc({"rc_lock": 0, "right_ud": 1600})
                    for _ in range(50):
                        sim.step()
                np.testing.assert_array_equal(a.vehicle.s.pos, b.vehicle.s.pos)
                np.testing.assert_array_equal(a.tether.x, b.tether.x)
                for first, second in zip(a.world.fish_schools, b.world.fish_schools):
                    np.testing.assert_array_equal(first['pos'], second['pos'])
                for name, obj in a.world.work_objects.items():
                    np.testing.assert_array_equal(obj['pos'], b.world.work_objects[name]['pos'])

    def test_cone_matches_python(self):
        rng = np.random.default_rng(42)
        for _ in range(20):
            axis = rng.normal(size=3)
            got = cone_directions(axis, 25.0, 4)
            reference = _cone_directions_py(np.asarray(axis, dtype=np.float64), 25.0, 4)
            # The compiled cross product is at most one ulp from np.cross. Echo ranges are
            # quantised to at least a centimetre, so this does not move a reported range.
            self.assertLess(float(np.max(np.abs(got - reference))), 1e-15)


if __name__ == "__main__":
    unittest.main()
