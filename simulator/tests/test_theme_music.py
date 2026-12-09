"""Theme-film music provenance, integrity and time-range regression checks (offline)."""

import copy
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tools.trailer.fetch_theme_music import (
    DEFAULT_MANIFEST,
    cue_filters,
    fetch_recording,
    loudness_filter,
    parse_loudness,
    sha256,
    validate_manifest,
)


class ThemeMusicTests(unittest.TestCase):
    def setUp(self):
        self.manifest = json.loads(DEFAULT_MANIFEST.read_text(encoding="utf-8"))

    def test_manifest_covers_the_film_and_has_recording_evidence(self):
        manifest = validate_manifest(self.manifest)
        self.assertIn(len(manifest["recordings"]), (2, 3))
        end = 0
        for cue in manifest["cues"]:
            self.assertEqual(cue["start"], end)
            end += cue["duration"]
        self.assertEqual(end, 108)
        self.assertEqual(manifest["duration"], end)
        for recording in manifest["recordings"]:
            self.assertIn("public domain by its author", recording["evidence"]["recording_quote"])
            self.assertTrue(recording["evidence"]["recording_page"].startswith("https://"))

    def test_rejects_conditional_recording_licences(self):
        for licence in ("CC-BY-4.0", "CC-BY-SA-4.0", "CC-BY-NC-4.0", "composition-public-domain"):
            with self.subTest(licence=licence):
                manifest = copy.deepcopy(self.manifest)
                manifest["recordings"][0]["license"] = licence
                with self.assertRaisesRegex(ValueError, "licence"):
                    validate_manifest(manifest)

    def test_rejects_missing_provenance_and_invalid_intervals(self):
        for field, value in (("duration", 0), ("start", -1), ("duration", 109),
                             ("source_start", float("nan")), ("fade_in", 40), ("gain_db", True)):
            with self.subTest(field=field, value=value):
                manifest = copy.deepcopy(self.manifest)
                manifest["cues"][0][field] = value
                with self.assertRaises(ValueError):
                    validate_manifest(manifest)
        self.manifest["recordings"][0]["evidence"] = {}
        with self.assertRaisesRegex(ValueError, "evidence"):
            validate_manifest(self.manifest)

    def test_cached_source_is_verified_without_network(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "test.mp3"
            source.write_bytes(b"known test data")
            recording = {"id": "test", "sha256": sha256(source)}
            with patch("urllib.request.urlopen", side_effect=AssertionError("network forbidden")):
                self.assertEqual(fetch_recording(recording, directory), source)
                source.write_bytes(b"tampered data")
                with self.assertRaisesRegex(ValueError, "SHA-256 mismatch"):
                    fetch_recording(recording, directory)

    def test_cuts_reset_timestamps_and_apply_fades_before_normalization(self):
        filters = cue_filters(self.manifest["cues"][-1])
        self.assertIn("atrim=start=518:duration=22,asetpts=PTS-STARTPTS", filters)
        self.assertIn("afade=t=out:st=18:d=4", filters)
        self.assertNotIn("loudnorm", filters)

    def test_second_pass_uses_measured_loudness_and_rejects_silence(self):
        measured = {"input_i": "-27.8", "input_tp": "-8.4", "input_lra": "5.2",
                    "input_thresh": "-38.1", "target_offset": "0.1"}
        parsed = parse_loudness("log prefix\n" + json.dumps(measured) + "\nlog suffix")
        filters = loudness_filter(self.manifest["loudness"], parsed)
        self.assertIn("measured_I=-27.8", filters)
        self.assertIn("measured_TP=-8.4", filters)
        self.assertIn("offset=0.1:linear=true", filters)
        measured["input_i"] = "-inf"
        with self.assertRaisesRegex(ValueError, "silent"):
            loudness_filter(self.manifest["loudness"], measured)


if __name__ == "__main__":
    unittest.main()
