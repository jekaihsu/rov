"""Check every physical observable and replay all deterministic traces."""
import json
import unittest

import numpy as np


class PhysicsBench(unittest.TestCase):
    def test_manoeuvres(self):
        from tools.physics_bench.cases import EXPECTED_FAILURES, cases
        from tools.physics_bench.report import HERE, check

        seen = []
        for first, replay in zip(cases(), cases(), strict=True):
            seen.append(first.name)
            with self.subTest(case=first.name):
                self.assertEqual(first.name, replay.name)
                if first.name not in EXPECTED_FAILURES:
                    self.assertEqual(check(first), [])
                if first.name != "timing":
                    np.testing.assert_array_equal(first.rows, replay.rows)
                    self.assertEqual(first.metrics, replay.metrics)
        self.assertCountEqual(seen, json.loads((HERE / "bands.json").read_text(encoding="utf8"))["cases"])

    def test_full_speed_limits_stay_strict(self):
        from tools.physics_bench.cases import PITCH_LIMIT_DEG, YAW_RATE_LIMIT
        from tools.physics_bench.report import HERE

        spec = json.loads((HERE / "bands.json").read_text(encoding="utf8"))["cases"]["full_speed"]
        self.assertEqual(PITCH_LIMIT_DEG, 3.0)
        self.assertEqual(YAW_RATE_LIMIT, 0.02)
        self.assertEqual(spec["pitch_amp_deg"][1], PITCH_LIMIT_DEG)
        self.assertEqual(spec["yaw_rate"][1], YAW_RATE_LIMIT)

    def test_statistics_only_columns_exist(self):
        """Columns exempt from the pointwise curve check must name real reference columns."""
        from tools.physics_bench.report import HERE, REFERENCES

        config = json.loads((HERE / "bands.json").read_text(encoding="utf8"))
        for name, columns in config["statistics_only_columns"].items():
            header = (REFERENCES / (name + ".csv")).read_text(encoding="utf8").splitlines()[0].split(",")
            self.assertTrue(set(columns) <= set(header[1:]), name)
            self.assertIn(name, config["rationale"]["statistics_only"])

    def test_full_speed_stability(self):
        """全速 60 秒穩定性：俯仰振幅須小於 3 度，偏航率須小於 0.02 rad/s。

        PA（#153）合併後改為一般測試，上限維持規格值。
        """
        from tools.physics_bench.cases import PITCH_LIMIT_DEG, YAW_RATE_LIMIT, full_speed

        result = full_speed()
        self.assertLess(result.metrics["pitch_amp_deg"], PITCH_LIMIT_DEG)
        self.assertLess(result.metrics["yaw_rate"], YAW_RATE_LIMIT)

    def test_live_open_water_coupled_stays_finite(self):
        """The shipped open_water (mooring and all) flies the full coupled cycle stably.

        Not banded: the bench pins its own layout (docs/physics/bench.md). This only checks that the
        scenery the pilot sees keeps the coupled sim finite, the tether whole and the attitude normalised
        for all 60000 steps; coupled_run raises on any of those.
        """
        from tools.physics_bench.cases import coupled_run, live_open_water

        sim = live_open_water()
        self.assertTrue(any(o.name.startswith("Site mooring") for o in sim.scenario.obstacles))
        rows = coupled_run(sim)
        self.assertEqual(rows.shape, (60000, 5))
        self.assertTrue(np.isfinite(rows).all())
        self.assertFalse(sim.tether.broken)

    def test_bench_open_water_layout_is_pinned(self):
        """The bench's open_water carries the pinned layout, not the live scene dressing."""
        from tools.physics_bench.cases import PINNED_OPEN_WATER, open_water

        sc = open_water().scenario
        self.assertEqual(list(sc.obstacles), [])
        self.assertEqual([tuple(s["home"]) for s in sc.fish_schools], list(PINNED_OPEN_WATER["fish_schools"]))
        self.assertEqual({s["count"] for s in sc.fish_schools}, {12})
        self.assertEqual(tuple(sc.start_pos), (0, 0, 2))
