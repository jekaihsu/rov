"""Optional presentation weather: story scenarios carry their own, everything else has none, and the
scenario command may set one (free dive) without touching physics."""
import unittest

import numpy as np

from qysim.scenarios import LIBRARY, Scenario, build
from qysim.weather import TIMES_OF_DAY, parse_weather

# Story launch scenarios (viewer/career/contracts.json launchScenario, the prologue, chapter 3, the cold open).
STORY = ("harbor_shallows", "harbor_inspection_turbid", "hull_inspection_berth", "sonar_search_echoes",
         "harbor_quay", "hull_sides", "harbor_inspection_signoff", "aquaculture_pen_net",
         "aquaculture_pen_escape", "aquaculture_pen_mooring", "wind_set", "wind_shadow", "wind_return",
         "cold_open_jacket", "cable_repair", "cable_perimeter")


class WeatherTests(unittest.TestCase):
    def test_legacy_summary(self):
        self.assertNotIn("weather", Scenario("custom", "", "").summary())

    def test_story_scenarios_carry_valid_weather(self):
        for key in STORY:
            with self.subTest(site=key):
                weather = build(key).summary()["weather"]
                self.assertEqual(parse_weather(weather), weather)
                self.assertEqual(set(weather), {"time_of_day", "cloud_cover", "sea_state", "rain"})
                self.assertIn(weather["time_of_day"], TIMES_OF_DAY)

    def test_training_and_free_dive_sites_have_no_weather(self):
        # The viewer's default (a clear morning) applies; nothing is attached automatically.
        for key in sorted(set(LIBRARY) - set(STORY)):
            with self.subTest(site=key):
                self.assertNotIn("weather", build(key).summary())
        self.assertNotIn("weather", build("free_dive_wreck").summary())

    def test_prologue_matches_its_location_card(self):
        # viewer/story/prologue_copy.js: "Overcast morning · Slack water · 6 m · Vis 7 m".
        weather = build("harbor_shallows").weather
        self.assertEqual(weather["time_of_day"], "morning")
        self.assertGreaterEqual(weather["cloud_cover"], 0.8)
        self.assertEqual(weather["rain"], 0)

    def test_weather_is_per_instance(self):
        site = build("harbor_shallows")
        site.weather["rain"] = 1
        self.assertEqual(build("harbor_shallows").weather["rain"], 0)

    def test_parse_rejects_bad_members(self):
        self.assertEqual(parse_weather({}), {})
        self.assertEqual(parse_weather({"sea_state": 6}), {"sea_state": 6})
        for bad in ({"time_of_day": "noon"}, {"cloud_cover": 1.5}, {"rain": -0.1}, {"rain": float("nan")},
                    {"sea_state": 10}, {"sea_state": 2.5}, {"sea_state": True}, {"wind": 3}, [], "rain"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                parse_weather(bad)

    def test_scenario_command_sets_weather_without_changing_physics(self):
        from qysim.engine import Simulator
        from qysim.server import SimHost
        host = SimHost(Simulator("open_water"))
        plain = Simulator("jacket_inspection", 42)
        chosen = {"time_of_day": "dusk", "cloud_cover": 0.3, "sea_state": 2, "rain": 0}
        host.handle_viewer({"type": "scenario", "key": "jacket_inspection", "seed": 42, "weather": chosen})
        sim = host.room.primary
        self.assertEqual(sim.world_description()["scenario"]["weather"], chosen)
        for name in ("visibility_m", "tether_length", "seabed_depth"):
            self.assertEqual(getattr(sim.scenario, name), getattr(plain.scenario, name))
        point = np.array([5.0, 0.0, 6.0])
        np.testing.assert_allclose(sim.world.current_at(point), plain.world.current_at(point))
        host.handle_viewer({"type": "reset"})
        self.assertEqual(host.room.primary.scenario.weather, chosen)
        host.handle_viewer({"type": "scenario", "key": "open_water"})
        self.assertNotIn("weather", host.room.primary.world_description()["scenario"])

    def test_scenario_command_rejects_bad_weather_before_loading(self):
        from qysim.engine import Simulator
        from qysim.server import SimHost
        host = SimHost(Simulator("open_water"))
        with self.assertRaises(ValueError):
            host.handle_viewer({"type": "scenario", "key": "jacket_inspection", "weather": {"rain": 2}})
        self.assertEqual(host.room.primary.scenario.key, "open_water")


if __name__ == "__main__":
    unittest.main()
