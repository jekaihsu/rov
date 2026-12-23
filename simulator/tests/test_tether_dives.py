"""The cable in whole dives: the dive tool of docs/reference/tether-improvement.md, and the wreck incident's turns."""
import unittest

import numpy as np

from qysim.engine import Simulator
from tools import tether_dives


class DiveTool(unittest.TestCase):
    def test_the_programme_moves_one_stick_at_a_time_and_centres_it_again(self):
        self.assertEqual(set(tether_dives.sticks_at(0.0).values()), {tether_dives.CENTRE})
        self.assertEqual(tether_dives.sticks_at(10.0)["right_ud"], 1750)
        self.assertEqual(tether_dives.sticks_at(20.0)["right_ud"], 1250)
        for now in np.arange(0.0, tether_dives.STICKS_S, 0.5):
            moved = [stick for stick in tether_dives.sticks_at(now).values() if stick != tether_dives.CENTRE]
            self.assertLessEqual(len(moved), 1)

    def test_summary_reads_the_largest_change_in_one_tick(self):
        pulls = np.array([[0.0, 0.0, 0.0], [3.0, 4.0, 0.0], [3.0, 4.0, 1.0]])
        mean, most, jump = tether_dives.summary(pulls)
        self.assertAlmostEqual(most, np.sqrt(26.0))
        self.assertAlmostEqual(jump, 5.0)
        self.assertAlmostEqual(mean, (5.0 + np.sqrt(26.0)) / 3.0)

    def test_an_idle_vehicle_is_hardly_pulled(self):
        """Slack cable in a weak current: about 0.07 N, and nothing sudden. Sticks stay locked."""
        pulls = tether_dives.dive(Simulator, "open_water", 6.0, seed=42)[300:]
        mean, most, jump = tether_dives.summary(pulls)
        self.assertLess(most, 0.5)
        self.assertLess(jump, 0.05)
        self.assertGreater(mean, 0.0)


class WreckIncident(unittest.TestCase):
    def test_the_cable_starts_wound_round_the_pile_and_stays_there(self):
        """The dive opens with 1.25 turns or more round a pile of 0.6 m, on 140 m of cable. With pieces of 3.5 m the
        turns were gone at once, and the untangling objective completed itself after 3 s."""
        sim = Simulator("incident_wreck", seed=1, model_id="x1")
        untangle = next(goal for goal in sim.scenario.objectives if goal.kind == "untangle")
        while sim.t < 5.0:
            sim.step()
            self.assertGreater(abs(sim.tether.wraps.get(untangle.target, 0.0)), 1.25)
        self.assertFalse(untangle.done)


if __name__ == "__main__":
    unittest.main()
