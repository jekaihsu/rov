"""Offline tests for the headless render suite. No browser or running server required."""
import csv
import json
import tempfile
import unittest
from pathlib import Path

from PIL import Image

from qysim import scenarios
from tools.render_check.browser import CONFIG, VIEWS
from tools.render_check.report import compare, summarize, visual_change, write_table

BASELINE = Path(__file__).with_name('render_baselines')


def result(times):
    return {'runs': [[dict(ms=ms, triangles=120, calls=6)] for ms in times], 'errors': []}


class RenderChecks(unittest.TestCase):
    def test_checkpoint_coverage(self):
        self.assertEqual(set(VIEWS), set(scenarios.LIBRARY) | {'random', 'free_dive_wreck'})
        for site, (eye, target) in VIEWS.items():
            with self.subTest(site=site):
                self.assertEqual(len(eye), 3)
                self.assertEqual(len(target), 3)
                self.assertNotEqual(eye, target)
                self.assertGreater(eye[2], 0)
                self.assertLess(eye[2], scenarios.build(site, CONFIG['seed']).seabed_depth)

    def test_baseline_set_matches_capture_settings(self):
        manifest = json.loads((BASELINE / 'manifest.json').read_text(encoding='utf-8'))
        self.assertEqual(CONFIG, manifest['config'])
        self.assertEqual(VIEWS, manifest['views'])
        for site in VIEWS:
            with self.subTest(site=site), Image.open(BASELINE / f'{site}.png') as image:
                self.assertEqual(image.size, (CONFIG['width'], CONFIG['height']))
                self.assertEqual(image.format, 'PNG')
                image.verify()
                self.assertGreater(manifest['metrics'][site]['triangles'], 0)
                self.assertGreater(manifest['metrics'][site]['calls'], 0)

    def test_median_of_round_medians_and_minimum(self):
        runs = result([1, 7, 200])['runs']
        with self.assertRaises(ValueError):
            summarize(runs[:2])
        runs[1] += [dict(ms=ms, triangles=120, calls=6) for ms in (6, 999)]
        self.assertEqual(summarize(runs), dict(ms=7, triangles=120, calls=6))

    def test_include_small_differences_but_only_gate_them_in_strict_mode(self):
        row = dict(diff_pixels=1, diff_percent=.001, diff_max=1, pair_pixels=0, pair_percent=0, pair_max=0)
        self.assertFalse(visual_change(row))
        self.assertTrue(visual_change(row, strict=True))
        self.assertTrue(visual_change(dict(row, pair_max=9, pair_pixels=1)))
        self.assertTrue(visual_change(dict(row, diff_percent=.02)))

    def test_differences_and_csv(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for sub in ['golden', 'before', 'after', 'diff', 'pair', 'drift']:
                (root / sub).mkdir()
            shot = Image.new('RGB', (2, 2))
            shot.save(root / 'golden/site.png')
            shot.putpixel((0, 0), (1, 0, 0))
            shot.save(root / 'before/site.png')
            shot.putpixel((1, 1), (0, 255, 0))
            shot.save(root / 'after/site.png')
            after = result([3, 8, 7])
            after['errors'] = ['WebGL context lost']
            row = compare('site', [result([5, 4, 20]), after], root, root / 'golden')
            self.assertEqual(row['diff_pixels'], 2)
            self.assertEqual(row['diff_percent'], 50)
            self.assertEqual(row['pair_pixels'], 1)
            self.assertEqual(row['drift_pixels'], 1)
            self.assertEqual(row['ms_delta'], 2)
            self.assertEqual(row['ms_delta_percent'], 40)
            with Image.open(root / 'diff/site.png') as diff:
                self.assertEqual(diff.getpixel((0, 0)), (8, 0, 0))
                self.assertEqual(diff.getpixel((1, 1)), (0, 255, 0))
            write_table(root / 'summary.csv', [row])
            with (root / 'summary.csv').open(encoding='utf-8') as stream:
                self.assertEqual(next(csv.DictReader(stream))['errors_after'], '1')
