"""Validate theme manifests and the edit decisions that can lose speech or hide the subject."""

from __future__ import annotations

import copy
import contextlib
import io
import json
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

from tools.trailer import synthesize_theme
from tools.trailer.edit_theme import (
    DUCKING,
    LANGUAGES,
    ROOT,
    crop_filter,
    ducking_filter,
    fictional_map_filters,
    load_timeline,
    selections,
    selected_lines,
    srt_text,
    srt_time,
    validate_narration,
    validate_timeline,
    validate_source_video,
)


class ThemeFilmTests(unittest.TestCase):
    def setUp(self):
        self.timeline = load_timeline(ROOT / 'theme_timeline.json')
        self.narration = json.loads((ROOT / 'theme_narration.json').read_text(encoding='utf-8'))

    def test_every_recording_matches_timeline_and_runtime(self):
        self.assertEqual(self.timeline['duration'], 108)
        self.assertEqual(len(self.timeline['shots']), 12)
        self.assertEqual(sum(cut['duration'] for cut in selections(self.timeline, True)), 30)
        self.assertEqual(selections(self.timeline)[-1]['start'], 102)

    def test_rejects_gaps_duplicates_and_non_finite_times(self):
        for change in ('gap', 'duplicate', 'nan'):
            with self.subTest(change=change):
                data = copy.deepcopy(self.timeline)
                if change == 'gap':
                    data['shots'][1]['start'] += 0.1
                elif change == 'duplicate':
                    data['shots'][1]['id'] = data['shots'][0]['id']
                else:
                    data['shots'][0]['duration'] = float('nan')
                with self.assertRaises(ValueError):
                    validate_timeline(data)

    def test_rejects_social_crop_outside_image_and_overrun(self):
        for field, value in (('crop_x', 1.1), ('crop_x', -0.1), ('duration', 40), ('start', -1)):
            with self.subTest(field=field, value=value):
                data = copy.deepcopy(self.timeline)
                data['shots'][0]['social'][field] = value
                with self.assertRaises(ValueError):
                    validate_timeline(data)

    def test_rejects_card_missing_translation(self):
        data = copy.deepcopy(self.timeline)
        del data['shots'][0]['cards'][0]['text']['ja']
        with self.assertRaises(ValueError):
            validate_timeline(data)

    def test_rejects_storyboard_mismatch_and_path_escape(self):
        for path in ('../outside.json', 'shots/theme/02-piles.json'):
            with self.subTest(path=path), tempfile.NamedTemporaryFile(
                suffix='.json', dir=ROOT, mode='w', encoding='utf-8'
            ) as temporary:
                data = copy.deepcopy(self.timeline)
                data['shots'][0]['storyboard'] = path
                json.dump(data, temporary)
                temporary.flush()
                with self.assertRaises(ValueError):
                    load_timeline(temporary.name)

    def test_all_four_voice_languages_share_timing_and_ids(self):
        languages = validate_narration(self.narration, 108)
        self.assertEqual(set(languages), set(LANGUAGES))
        self.assertEqual(len(languages['zh-Hant']), 11)
        # The final sentence intentionally crosses the cut into the title. It must remain in the full SRT.
        text = srt_text(languages['zh-Hant'])
        self.assertIn('00:01:34,000 --> 00:01:46,000', text)
        self.assertIn(languages['zh-Hant'][-1]['text'], text)

    def test_rejects_overlapping_speech_and_missing_language(self):
        data = copy.deepcopy(self.narration)
        second = next(line for line in data['entries'] if line['id'] == 'theme-02')
        second['start'] = 9
        with self.assertRaises(ValueError):
            validate_narration(data, 108)
        data = copy.deepcopy(self.narration)
        data['entries'] = [line for line in data['entries'] if line['language'] != 'ja']
        with self.assertRaises(ValueError):
            validate_narration(data, 108)

    def test_social_narration_is_complete_in_four_languages(self):
        data = {'format': self.narration['format'], 'duration': 30,
                'entries': self.narration['social_entries']}
        languages = validate_narration(data, 30)
        self.assertEqual(len(languages['zh-Hant']), 3)
        self.assertEqual(languages['zh-Hant'][-1]['end'], 28)
        self.assertTrue(all(line['id'].startswith('theme-social-') for line in languages['ja']))

    def test_tts_dry_run_lists_both_edits_without_key_or_request(self):
        output = io.StringIO()
        with patch.dict('os.environ', {}, clear=True), patch.object(synthesize_theme, 'request_speech') as request:
            with contextlib.redirect_stdout(output):
                result = synthesize_theme.main(['--dry-run', '--language', 'ja'])
        self.assertEqual(result, 0)
        request.assert_not_called()
        text = output.getvalue()
        self.assertIn('theme-11 ja', text)
        self.assertIn('theme-social-03 ja', text)
        self.assertEqual(len(text.splitlines()), 14)

    def test_social_only_keeps_whole_sentences_without_new_script(self):
        cuts = [{'shot': {'start': 20}, 'source_start': 2, 'duration': 4, 'start': 0}]
        lines = [{'id': 'cut', 'start': 21, 'end': 24}, {'id': 'whole', 'start': 24, 'end': 25}]
        result = selected_lines(lines, cuts)
        self.assertEqual(result, [{'id': 'whole', 'start': 2, 'end': 3}])

    def test_srt_timestamp_rounds_with_carry(self):
        self.assertEqual(srt_time(59.9996), '00:01:00,000')
        self.assertEqual(srt_time(3661.25), '01:01:01,250')

    def test_ducking_uses_voice_detector_and_supported_ranges(self):
        spec = ducking_filter()
        self.assertIn('sidechaincompress=', spec)
        self.assertIn('detection=rms', spec)
        self.assertGreater(DUCKING['ratio'], 1)
        self.assertLess(DUCKING['attack'], DUCKING['release'])
        for bad in ({'threshold': 0}, {'ratio': 21}, {'release': float('inf')}, {'unknown': 1}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                ducking_filter(bad)

    def test_social_crop_moves_with_authored_subject_position(self):
        left = crop_filter(1080, 1920, 0.1)
        right = crop_filter(1080, 1920, 0.8)
        self.assertIn('x=(iw-ow)*0.1', left)
        self.assertIn('x=(iw-ow)*0.8', right)
        self.assertIn('scale=1080:1920', right)
        with self.assertRaises(ValueError):
            crop_filter(1080, 1920, 2)

    def test_production_refuses_draft_resolution_or_frame_rate(self):
        validate_source_video({'width': 1920, 'height': 1080, 'avg_frame_rate': '60/1'})
        for video in ({'width': 640, 'height': 360, 'avg_frame_rate': '10/1'},
                      {'width': 1920, 'height': 1080, 'avg_frame_rate': '10/1'}):
            with self.subTest(video=video):
                with self.assertRaises(ValueError):
                    validate_source_video(video)
                validate_source_video(video, preview=True)

    def test_map_is_original_geometry_with_localized_labels(self):
        with tempfile.TemporaryDirectory() as directory:
            filters = fictional_map_filters(1080, 1920, 'zh-Hant', True, Path(directory))
            self.assertEqual(sum('drawbox=' in item for item in filters), 7)
            self.assertIn('霧汀邦', (Path(directory) / 'map-label-0.txt').read_text(encoding='utf-8'))
            self.assertIn('非航海圖', (Path(directory) / 'map-label-2.txt').read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main()
