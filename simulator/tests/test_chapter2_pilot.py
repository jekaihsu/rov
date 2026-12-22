"""Chapter 2 smoke pilot: the deck ballast it fits, and the C2-2 descent from the surface that depends on it.

browser_chapter2_smoke.py walks the deck trim card. It used to pick the foam block whenever the gear list named
the gripper, which it always does, so the Falcon went into sea water with fresh-water foam (about 22 N light).
Since the propeller immersion model (PR #153) a thruster at the surface ventilates, and 60 % down stick no
longer pulled that vehicle under. Since the hull floats at its waterline (qysim/waterline.py) the propeller stays
wet and the descent starts, only slower. A real pilot reads the card: keel in sea water with nothing extra fitted.
"""
import sys
import unittest
from pathlib import Path

import numpy as np

from qysim.engine import Simulator
from qysim.motion_fits import WATERLINE_FITS
from qysim.trim import RHO_FRESH, RHO_REF, build_offer, realize

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
import _chapter2_pilot as pilot  # noqa: E402


def trim_card(vehicle, density, equipment):
    """What state.procedure.trim shows the deck for this water and gear (procedure._trim_public)."""
    offer = build_offer(vehicle, density, equipment)
    return offer, {'water': offer['water'], 'gear': offer['gear'], 'choices': offer['choices']}


class DeckTrimPlanTests(unittest.TestCase):
    def test_pilot_fits_the_plan_the_deck_expects(self):
        for model in ('falcon', 'x1'):
            vehicle = Simulator('aquaculture_pen_inside', seed=1, model_id=model).vehicle
            for density, equipment in ((RHO_REF, ()), (RHO_FRESH, ()), (RHO_REF, ('gripper',)),
                                       (RHO_FRESH, ('gripper',))):
                offer, card = trim_card(vehicle, density, equipment)
                with self.subTest(model=model, density=density, equipment=equipment):
                    self.assertEqual(pilot.deck_trim_plan(card), offer['match'])

    def test_gripper_row_that_is_off_does_not_call_for_foam(self):
        card = {'water': 'salt', 'gear': [{'id': 'camera', 'state': 'baseline'},
                                          {'id': 'gripper', 'state': 'off', 'kg': 0.4}]}
        self.assertEqual(pilot.deck_trim_plan(card), 'keel')


class MortRecoveryDescentTests(unittest.TestCase):
    """C2-2 on the Falcon: lowered in at the walkway, floats up while the crew confirms, then the pilot's
    descend() holds 60 % down stick (manual, no depth hold) from the surface."""

    def descend(self, plan):
        sim = Simulator('aquaculture_pen_inside', seed=1, model_id='falcon')
        offer, card = trim_card(sim.vehicle, RHO_REF, ())
        sim.vehicle.trim_load = realize(sim.vehicle, RHO_REF, (), plan, offer)
        sim.procedure._lower_in()
        sim.procedure.phase = 'diving'
        rc = sim.rc_physical
        rc.rc_lock = 0
        rc.keep_depth = 0
        for _ in range(int(10 / sim.dt)):
            sim.step()
        top_of_hull = float(sim.vehicle.s.pos[2]) + WATERLINE_FITS['falcon'].top
        self.assertLess(abs(top_of_hull), 0.05)
        heave = pilot.steer({'pos': list(sim.vehicle.s.pos), 'euler': [0, 0, 0], 'vel': [0, 0, 0]},
                            {'point': [*sim.vehicle.s.pos[:2], 8.0], 'speed': 0.3})['heave']
        self.assertEqual(heave, -0.6)
        rc.left_wave = int(1500 + 500 * heave)
        for _ in range(int(15 / sim.dt)):
            sim.step()
        return float(sim.vehicle.s.pos[2]), np.asarray(sim.vehicle.s.thrust)

    def test_pilot_plan_gets_the_falcon_under(self):
        vehicle = Simulator('aquaculture_pen_inside', seed=1, model_id='falcon').vehicle
        plan = pilot.deck_trim_plan(trim_card(vehicle, RHO_REF, ())[1])
        depth, _ = self.descend(plan)
        self.assertGreater(depth, 2.0)

    def test_fresh_water_foam_slows_the_descent(self):
        """The wrong ballast costs a quarter of the way down, although the vertical thruster gives full force.

        While the centre of the hull could rise to the surface, that thruster sucked air and never beat the foam.
        """
        foam, thrust = self.descend('block')
        plan, wet_thrust = self.descend('keel')
        self.assertLess(foam, 0.75 * plan)
        self.assertGreater(abs(float(thrust[-1])), 0.6 * 110.0 * 0.5)
        self.assertAlmostEqual(float(thrust[-1]), float(wet_thrust[-1]), delta=1.0)


if __name__ == '__main__':
    unittest.main()
