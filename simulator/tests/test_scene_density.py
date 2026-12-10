"""T1 scene density: the open-water mooring and the wreck debris band are collidable, placed and scoped."""
import math
import unittest

import numpy as np

from qysim import scenarios
from qysim.scene_density import BUOY_DRAFT, CHAIN_RADIUS
from qysim.site_dressing import APPURTENANCE_KINDS, NO_WAKE_KINDS
from qysim.world import World

NEW_KINDS = {"marker_buoy", "wreck_plate"}


def named(site, prefix):
    return [ob for ob in site.obstacles if ob.name.startswith(prefix)]


def world_for(site):
    world = World(site.seabed_depth)
    world.obstacles = list(site.obstacles)
    return world


class OpenWaterMooringTest(unittest.TestCase):
    def setUp(self):
        self.site = scenarios.build("open_water")
        self.parts = named(self.site, "Site mooring")

    def test_riser_runs_unbroken_from_sinker_to_floating_buoy(self):
        riser = named(self.site, "Site mooring riser")
        self.assertGreaterEqual(len(riser), 4)
        for a, b in zip(riser, riser[1:]):
            self.assertEqual(a.p1, b.p0)
        self.assertAlmostEqual(riser[-1].p1[2], BUOY_DRAFT)
        buoy = named(self.site, "Site mooring buoy")[0]
        self.assertEqual(buoy.kind, "marker_buoy")
        self.assertLess(buoy.p0[2], 0)                  # its top stands out of the water
        self.assertEqual(buoy.p1, riser[-1].p1)
        sinker = named(self.site, "Site mooring sinker")[0]
        self.assertAlmostEqual(sinker.center[2] + sinker.half[2], self.site.seabed_depth)
        self.assertLess(math.dist(riser[0].p0[:2], sinker.center[:2]), 1.0)

    def test_riser_is_chain_off_the_sinker_and_rope_above(self):
        riser = named(self.site, "Site mooring riser")
        self.assertEqual(riser[0].kind, "mooring_chain")
        self.assertEqual(riser[0].radius, CHAIN_RADIUS)
        self.assertLessEqual(math.dist(riser[-1].p0, riser[-1].p1), 1.5)
        for leg in riser[1:]:
            self.assertEqual(leg.kind, "hawser", leg.name)
            self.assertLess(leg.radius, CHAIN_RADIUS)

    def test_riser_school_stays_out_of_detail_range_at_launch(self):
        home = np.array(self.site.fish_schools[-1]["home"], float)
        # Orbit radius 5 m; the kit fish distance level loads within 8 m of the camera.
        self.assertGreater(math.dist(home, self.site.start_pos) - 5.0, 8.0)

    def test_seabed_fittings_snag_and_lie_on_the_bed(self):
        for ob in named(self.site, "Site mooring ground chain") + named(self.site, "Site mooring sinker"):
            self.assertEqual(ob.snag_hold, (150.0, 400.0))
        for ob in named(self.site, "Site mooring ground chain"):
            for end in (ob.p0, ob.p1):
                self.assertAlmostEqual(end[2] + CHAIN_RADIUS, self.site.seabed_depth)

    def test_route_and_launch_stay_clear(self):
        world = world_for(self.site)
        self.assertGreater(world.sdf(np.array(self.site.start_pos, float))[0], 5.0)
        for objective in self.site.objectives:
            clearance = min(ob.sdf(np.array(objective.point, float))[0] for ob in self.parts)
            self.assertGreater(clearance, objective.radius + 2.0, objective.label)

    def test_a_school_holds_station_on_the_riser(self):
        riser = named(self.site, "Site mooring riser")
        homes = [np.array(spec["home"], float) for spec in self.site.fish_schools]
        near = min(min(ob.sdf(home)[0] for ob in riser) for home in homes)
        self.assertLess(near, 3.0)


class WreckScatterTest(unittest.TestCase):
    def setUp(self):
        self.site = scenarios.build("wreck_survey")
        self.wreck = self.site.obstacles[0]
        self.parts = [ob for ob in self.site.obstacles if ob.name.startswith(
            ("Wreck anchor chain", "Wreck fallen plate", "Wreck derrick boom", "Wreck loose chain"))]
        self.pot = named(self.site, "Wreck lost pot")[0]

    def test_every_piece_snags_and_none_sinks_into_the_bed(self):
        self.assertGreaterEqual(len(self.parts), 12)
        sea = self.site.seabed_depth
        for ob in self.parts:
            self.assertEqual(ob.snag_hold, (150.0, 400.0), ob.name)
            if hasattr(ob, "p0"):
                for end in (ob.p0, ob.p1):
                    self.assertLessEqual(end[2] + ob.radius, sea + 0.02, ob.name)
            else:
                self.assertAlmostEqual(ob.center[2] + ob.half[2], sea, places=3)

    def test_anchor_chain_leaves_the_deck_and_reaches_the_bed(self):
        chain = named(self.site, "Wreck anchor chain")
        for a, b in zip(chain, chain[1:]):
            self.assertEqual(a.p1, b.p0)
        deck = np.array(chain[0].p0, float)
        self.assertLess(self.wreck.sdf(deck)[0], 0.4)     # starts on the forecastle
        self.assertAlmostEqual(chain[-1].p1[2] + CHAIN_RADIUS, self.site.seabed_depth, places=1)
        for ob in chain[1:]:
            mid = (np.array(ob.p0) + np.array(ob.p1)) / 2
            self.assertGreater(self.wreck.sdf(mid)[0], -0.3, ob.name)    # lies on, not inside, the hull

    def test_lost_pot_rests_on_the_bed(self):
        self.assertEqual(self.pot.snag_hold, (150.0, 400.0))
        self.assertAlmostEqual(self.pot.p0[2], self.site.seabed_depth)
        self.assertGreater(self.wreck.sdf(np.array(self.pot.p0, float))[0], 1.0)

    def test_launch_and_survey_points_stay_clear(self):
        start = np.array(self.site.start_pos, float)
        self.assertGreater(min(ob.sdf(start)[0] for ob in self.parts), 2.5)
        for objective in self.site.objectives:
            self.assertGreater(min(ob.sdf(np.array(objective.point, float))[0] for ob in self.parts), 3.0)

    def test_schools_are_placed_round_the_hull(self):
        self.assertEqual(len(self.site.fish_schools), 4)
        for spec in self.site.fish_schools:
            home = np.array(spec["home"], float)
            self.assertLess(self.wreck.sdf(home)[0], 8.0)
            self.assertLess(home[2], self.site.seabed_depth - 1.5)


class LaunchLampsTest(unittest.TestCase):
    def test_wreck_launches_with_lamps_on_and_other_sites_without(self):
        from qysim.engine import Simulator
        wreck = Simulator("wreck_survey", 1)
        self.assertEqual(wreck.rc_physical.right_switch, 2)
        self.assertEqual(wreck.scenario.summary()["start_lamps"], 2)
        plain = Simulator("open_water", 1)
        self.assertEqual(plain.rc_physical.right_switch, 0)
        self.assertNotIn("start_lamps", plain.scenario.summary())


class WindFarmFramingTest(unittest.TestCase):
    def test_launches_frame_the_structure_inside_visibility(self):
        # The monopile launch stays locked without depth hold: the flow-field test moves the vehicle before unlock.
        sites = (("jacket_inspection", (-4, 0, 0), 60.0, True), ("monopile_current", (-4, 0, 0), 30.0, False))
        for key, spool, cable, hold in sites:
            site = scenarios.build(key)
            world = world_for(site)
            start = np.array(site.start_pos, float)
            with self.subTest(site=key):
                self.assertEqual(site.start_depth_hold, hold)
                self.assertEqual(site.spool_pos, spool)
                self.assertEqual(site.tether_length, cable)
                clearance = world.sdf(start)[0]
                self.assertGreater(clearance, 3.0)
                self.assertLess(clearance, site.visibility_m)
                self.assertLess(math.dist(site.start_pos, site.spool_pos) + 2, site.tether_length)

    def test_schools_hold_round_the_structure(self):
        for key in ("jacket_inspection", "monopile_current"):
            site = scenarios.build(key)
            world = world_for(site)
            with self.subTest(site=key):
                self.assertGreaterEqual(len(site.fish_schools), 3)
                for spec in site.fish_schools:
                    home = np.array(spec["home"], float)
                    self.assertLess(world.sdf(home)[0], 5.0)
                    self.assertLess(home[2], site.seabed_depth - 3.0)

    def test_objectives_are_unchanged(self):
        self.assertEqual([o.point for o in scenarios.build("monopile_current").objectives], [(10.5, 0.0, 12.0)])
        self.assertEqual(len(scenarios.build("jacket_inspection").objectives), 5)


class ScopeTest(unittest.TestCase):
    def test_new_kinds_are_fittings_without_wake(self):
        self.assertTrue(NEW_KINDS <= APPURTENANCE_KINDS)
        self.assertTrue(NEW_KINDS <= NO_WAKE_KINDS)

    def test_only_the_open_water_and_wreck_scenes_carry_them(self):
        for key in scenarios.LIBRARY:
            site = scenarios.build(key)
            kinds = {ob.kind for ob in site.obstacles}
            names = {ob.name for ob in site.obstacles}
            with self.subTest(site=key):
                if key == "open_water":
                    self.assertIn("marker_buoy", kinds)
                elif key == "wreck_survey":
                    self.assertIn("wreck_plate", kinds)
                else:
                    self.assertFalse(kinds & NEW_KINDS)
                    self.assertFalse(any(n.startswith(("Site mooring", "Wreck anchor chain")) for n in names))


if __name__ == "__main__":
    unittest.main()
