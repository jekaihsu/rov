"""Optional trim: density and tools move the vehicle; an omitted trim leaves the published step."""
import math
import unittest

import numpy as np

from qysim.engine import Simulator
from qysim.physics import Vehicle, q_to_euler
from qysim.procedure import DECK_CHECKS, STATIONS, TRIM_ORDER
from qysim.trim import RHO_REF, assemble, classify, realize, scenario_trim


def _pose(vehicle):
    roll, pitch, _ = q_to_euler(vehicle.s.q)
    return float(vehicle.s.pos[2]), math.degrees(roll), math.degrees(pitch)


class TrimPhysicsTests(unittest.TestCase):
    def test_empty_load_at_reference_density_matches_the_published_step(self):
        plain = Vehicle()
        loaded = Vehicle()
        loaded.trim_load = assemble(loaded.p, RHO_REF, (), 'keel')
        command = np.zeros_like(plain.s.thrust)
        for _ in range(200):
            plain.step(0.01, command)
            loaded.step(0.01, command)
        np.testing.assert_allclose(loaded.s.pos, plain.s.pos, atol=1e-9)
        np.testing.assert_allclose(loaded.s.q, plain.s.q, atol=1e-9)

    def test_salt_keel_with_no_tools_is_absent(self):
        vehicle = Vehicle()
        offer = {'added': {'keel': (), 'block': ()}}
        self.assertIsNone(realize(vehicle, RHO_REF, (), 'keel', offer))

    def test_fresh_water_and_a_gripper_are_not_the_published_residual(self):
        vehicle = Vehicle()
        sinking = assemble(vehicle.p, 997.0, (), 'keel')
        self.assertLess(sinking.net, 0.0)
        self.assertEqual(classify(0.25, 0.0, 0.0), 'sink')
        self.assertEqual(classify(0.5, 0.0, -9.0), 'heavy')
        self.assertEqual(classify(-0.17, 0.0, 0.0), 'ok')
        self.assertEqual(classify(-0.4, 0.0, 0.0), 'rise')

    def test_scenario_without_trim_fields_changes_nothing(self):
        sim = Simulator('open_water', seed=1)
        self.assertIsNone(scenario_trim(sim.vehicle, sim.scenario))
        self.assertIsNone(sim.vehicle.trim_load)
        self.assertNotIn('trim', sim.viewer_state())


class TrimProcedureTests(unittest.TestCase):
    def setUp(self):
        self.sim = Simulator('tutorial_pool', seed=1)
        self.p = self.sim.procedure

    def act(self, action, **kw):
        return self.p.action(dict(action=action, **kw))

    def test_begin_without_trim_keeps_the_deck_order_and_the_crew_line(self):
        self.act('begin', flow='deck')
        self.assertEqual(self.p.state()['order'], list(DECK_CHECKS))
        self.assertNotIn('trim', self.p.state())
        self.p.step(4.1)
        self.assertIn('trim', self.p.crew)

    def test_bad_trim_fields_are_refused_before_the_vehicle_moves(self):
        before = self.sim.vehicle.s.pos.copy()
        with self.assertRaises(ValueError):
            self.act('begin', flow='deck', trim=True, equipment=['magnet'])
        self.assertFalse(self.p.active)
        np.testing.assert_allclose(self.sim.vehicle.s.pos, before)
        with self.assertRaises(ValueError):
            self.act('begin', flow='deck', trim=True, water_density=800)
        with self.assertRaises(ValueError):
            self.act('begin', trim=True)

    def _to_water(self, plan, equipment=('gripper',)):
        self.act('begin', flow='deck', trim=True, equipment=list(equipment))
        for station in range(len(STATIONS)):
            self.act('look', station=station)
        self.act('check', key='walkaround')
        self.act('ballast', plan=plan)
        self.act('skip')
        self.p.step(2.1)
        self.act('lower', point='upstream')
        self.act('trim_test')

    def _watch(self):
        steps = int(4.2 / self.sim.dt)
        for _ in range(steps):
            self.sim.step()
        return _pose(self.sim.vehicle)

    def test_wrong_kit_drifts_and_the_matching_kit_stays_level(self):
        self._to_water('keel')
        public = self.p.state()['trim']
        self.assertNotIn('match', public)
        self.assertEqual(public['water'], 'fresh')
        self.assertEqual(self.p.state()['order'], list(TRIM_ORDER))
        depth, roll, pitch = self._watch()
        self.assertIn(self.p.trim_verdict, ('heavy', 'sink', 'list'))
        self.assertGreater(depth - self.p.trim_z0, 0.15)
        self.assertTrue(abs(pitch) > 6.0 or abs(roll) > 6.0 or depth - self.p.trim_z0 > 0.2)
        self.assertIn(f'trim_{self.p.trim_verdict}', [e.get('key') for e in self.p.events])
        self.act('return_deck')
        self.assertEqual(self.p.phase, 'trim_adjust')
        self.assertAlmostEqual(float(self.sim.vehicle.s.pos[2]), -0.5, places=3)
        self.act('ballast', plan='block')
        self.act('lower')
        self.act('trim_test')
        depth, roll, pitch = self._watch()
        self.assertEqual(self.p.trim_verdict, 'ok')
        self.assertLess(depth - self.p.trim_z0, 0.05)
        self.assertLess(abs(roll), 6.0)
        self.assertLess(abs(pitch), 6.0)
        state = self.sim.viewer_state()
        self.assertEqual(state['trim']['level'], 'estimated')
        self.assertAlmostEqual(state['trim']['net_buoyancy'], self.sim.vehicle.p.net_buoyancy, places=2)


if __name__ == '__main__':
    unittest.main()
