"""The cable in whole dives: the dive tool of docs/reference/tether-improvement.md, the turns of the wreck incident,
and the pen's mooring ropes."""
import unittest

import numpy as np

from qysim import aquaculture, flow, tether, world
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


class PenMooringRope(unittest.TestCase):
    """The lap of work order C2-1 leads the cable across the south-east bridle of the pen."""
    SPEED = 0.3

    def draw_over(self, rope, seconds=25.0):
        """The vehicle leads the cable on across the rope, the drum runs free. Pull on the vehicle per tick."""
        water = world.World(40.0)
        water.obstacles = [rope]
        water.current = flow.CurrentProfile(0.0, 90.0, 0.0, 90.0, 0.0, 90.0, turbulence=0.0)
        middle = (np.array(rope.p0) + np.array(rope.p1)) / 2.0
        ahead = np.array([1.0, 1.0, 0.0]) / np.sqrt(2.0)
        over = middle - [0.0, 0.0, rope.radius + 0.01]
        spool = middle - 8.0 * ahead - [0.0, 0.0, 1.0]
        place = middle + 6.0 * ahead + [0.0, 0.0, 8.0]
        length = float(np.linalg.norm(over - spool) + np.linalg.norm(place - over)) + 0.3
        settings = tether.TetherParams.with_overrides({"reel_mode": "free"})
        line = tether.Tether(water, spool, place, length, settings, gland_body=np.zeros(3))
        line.layout([spool, over, place])
        pulls = []
        for tick in range(round(seconds / 0.01)):
            now = tick * 0.01
            velocity = self.SPEED * min(1.0, now / 2.0) * ahead
            line.step(0.01, now, place, np.array([1.0, 0.0, 0.0, 0.0]), velocity)
            place = place + velocity * 0.01
            pulls.append(float(np.linalg.norm(line.force_on_rov)))
        return line, np.array(pulls)

    def test_a_cable_drawn_over_a_mooring_rope_slides(self):
        """About the 20 N that turn the drum, and no more than the rope's friction on top."""
        rope = next(ob for ob in aquaculture.layout()[0] if ob.name == "pen-mooring-3-0")
        line, pulls = self.draw_over(rope)
        self.assertLess(min(float(rope.sdf(x)[0]) for x in line.x), 0.1)            # still lies over the rope
        self.assertEqual(line.snags.hooks, [])
        self.assertLess(pulls[-500:].mean(), 2.0 * line.p.reel_free_drag_n)

    def test_the_same_rope_would_hold_the_cable_if_it_were_marked_as_a_trap(self):
        """The scene does load the rope: marked like a net panel, it pins the cable."""
        rope = next(ob for ob in aquaculture.layout()[0] if ob.name == "pen-mooring-3-0")
        rope.snag_hold = (150.0, 400.0)
        line, pulls = self.draw_over(rope)
        self.assertEqual([hook.name for hook in line.snags.hooks], [rope.name])
        self.assertGreater(pulls[-500:].mean(), 5.0 * line.p.reel_free_drag_n)


if __name__ == "__main__":
    unittest.main()
