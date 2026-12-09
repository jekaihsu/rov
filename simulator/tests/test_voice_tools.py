"""Voice extract, inventory, import and synthesize CLI guards."""
import csv
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
REPO = ROOT.parent
VOICE = ROOT / 'tools' / 'voice'
EXTRACT = VOICE / 'extract_lines.py'
SYNTH = VOICE / 'synthesize.py'
CATALOG = VOICE / 'catalog.py'
EXPORT = VOICE / 'export_scripts.py'
IMPORT = VOICE / 'import_audio.py'
LINES = REPO / 'docs' / 'story' / 'lines.csv'
sys.path.insert(0, str(VOICE))
from loudness import SAMPLE_RATE, integrated_lufs, read_wav, write_wav  # noqa: E402


class VoiceToolsTests(unittest.TestCase):
    def test_extract_prologue_ids_stable(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / 'manifest.json'
            result = subprocess.run(
                [sys.executable, str(EXTRACT), '-o', str(out), '--chapter', 'prologue', '--language', 'zh-TW'],
                cwd=ROOT, capture_output=True, text=True, check=True)
            self.assertIn('Wrote', result.stdout)
            manifest = json.loads(out.read_text(encoding='utf-8'))
            self.assertGreaterEqual(manifest['count'], 7)
            first = manifest['lines'][0]
            again = subprocess.run(
                [sys.executable, str(EXTRACT), '-o', str(out), '--chapter', 'prologue', '--language', 'zh-TW'],
                cwd=ROOT, capture_output=True, text=True, check=True)
            self.assertEqual(again.returncode, 0)
            second = json.loads(out.read_text(encoding='utf-8'))
            self.assertEqual([row['id'] for row in manifest['lines']],
                             [row['id'] for row in second['lines']])
            self.assertEqual(first['speaker'], '林岑')

    def test_synthesize_requires_api_key(self):
        env = {key: value for key, value in os.environ.items() if key != 'OPENAI_API_KEY'}
        result = subprocess.run(
            [sys.executable, str(SYNTH), '--chapter', 'prologue', '--language', 'zh-TW'],
            cwd=ROOT, capture_output=True, text=True, env=env)
        self.assertEqual(result.returncode, 2)
        self.assertIn('OPENAI_API_KEY', result.stderr)

    def test_synthesize_does_not_bake_radio(self):
        source = SYNTH.read_text(encoding='utf-8')
        self.assertNotIn('acrusher', source)
        self.assertNotIn('anoisesrc', source)
        self.assertNotIn('highpass', source)
        self.assertIn('encode_clean', source)

    def test_inventory_keeps_existing_cells_and_checks(self):
        original = subprocess.check_output(['git', 'show', 'HEAD:docs/story/lines.csv'], cwd=REPO)
        before = list(csv.DictReader(original.decode('utf-8-sig').splitlines()))
        with LINES.open(encoding='utf-8-sig', newline='') as handle:
            after = list(csv.DictReader(handle))
        self.assertEqual([row['id'] for row in before], [row['id'] for row in after])
        kept = (
            '章節', '關卡', '觸發時機', '角色', '繁中文字', '給配音的情緒指示', '英文', '簡中', '日文',
        )
        for old, new in zip(before, after):
            for column in kept:
                self.assertEqual(old[column], new[column], new['id'])
        by_id = {row['id']: row for row in after}
        self.assertEqual(by_id['P1-001']['繁中文字'], '向潮－指揮呼叫 R-1。')
        self.assertEqual(by_id['P1-001']['強度'], '平靜')
        self.assertEqual(by_id['C23-001']['強度'], '緊急')
        self.assertEqual(by_id['C23-031']['強度'], '緊急')
        self.assertEqual(by_id['P1-100']['時長估計_繁中'], '0.0')
        self.assertIn('zh-TW', by_id['P1-001']['語言'])
        result = subprocess.run(
            [sys.executable, str(CATALOG), '--check'],
            cwd=REPO, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('voiced', result.stdout)

    def test_k1_speakers_and_broadcast_colour(self):
        sys.path.insert(0, str(VOICE))
        from catalog import CREW, speaker_colours  # noqa: E402
        for name in ('余禾', '谷弦', '播報'):
            self.assertIn(name, CREW)
        self.assertEqual(speaker_colours(), {'播報': 'broadcast'})
        shipped = json.loads((ROOT / 'viewer' / 'audio' / 'voice' / 'catalog.json').read_text(encoding='utf-8'))
        self.assertEqual(shipped['colours'], {'播報': 'broadcast'})
        with LINES.open(encoding='utf-8-sig', newline='') as handle:
            by_id = {row['id']: row for row in csv.DictReader(handle)}
        self.assertEqual(by_id['K1-N01']['角色'], '播報')

    def test_export_script_has_context_and_tone(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = subprocess.run(
                [sys.executable, str(EXPORT), '-o', tmp, '--character', '林岑'],
                cwd=REPO, capture_output=True, text=True, check=True)
            self.assertIn('林岑.md', result.stdout)
            script = (Path(tmp) / '林岑.md').read_text(encoding='utf-8')
            self.assertIn('向潮－指揮呼叫 R-1。', script)
            self.assertIn('乾聲', script)
            self.assertIn('情緒：', script)
            self.assertIn('觸發：', script)
            self.assertEqual(list(Path(tmp).glob('*.md')), [Path(tmp) / '林岑.md'])

    def test_import_normalises_without_filtering_the_take(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            csv_path = root / 'lines.csv'
            inbox = root / 'inbox' / 'zh-TW'
            out = root / 'out'
            self._write_mini(csv_path)
            seconds = 3.0
            times = np.arange(int(seconds * SAMPLE_RATE)) / SAMPLE_RATE
            quiet = 0.01 * np.sin(2 * np.pi * 100 * times)
            write_wav(inbox / 'T-1.wav', quiet)
            result = subprocess.run(
                [sys.executable, str(IMPORT), '--csv', str(csv_path), '--inbox', str(root / 'inbox'),
                 '-o', str(out), '--ids', 'T-1', '--language', 'zh-TW', '--format', 'wav'],
                cwd=REPO, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            report = json.loads(result.stdout)
            self.assertEqual(report['missing'], [])
            self.assertEqual(report['too_long'], [])
            samples, rate = read_wav(out / 'zh-TW' / 'T-1.wav')
            self.assertEqual(rate, SAMPLE_RATE)
            self.assertAlmostEqual(integrated_lufs(samples, rate), -18.0, delta=0.6)
            if shutil.which('ffmpeg'):
                measured = self._ffmpeg_lufs(out / 'zh-TW' / 'T-1.wav')
                self.assertAlmostEqual(measured, -18.0, delta=1.0)
            spectrum = np.abs(np.fft.rfft(samples))
            bins = np.fft.rfftfreq(len(samples), 1 / rate)
            peak = float(bins[int(np.argmax(spectrum))])
            self.assertGreater(peak, 90)
            self.assertLess(peak, 110)

    def test_import_reports_missing_unknown_and_too_long(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            csv_path = root / 'lines.csv'
            inbox = root / 'inbox' / 'zh-TW'
            self._write_mini(csv_path, extra=True)
            write_wav(inbox / 'T-1.wav', np.zeros(int(12 * SAMPLE_RATE)))
            write_wav(inbox / 'NOPE.wav', np.zeros(SAMPLE_RATE))
            result = subprocess.run(
                [sys.executable, str(IMPORT), '--csv', str(csv_path), '--inbox', str(root / 'inbox'),
                 '-o', str(root / 'out'), '--language', 'zh-TW'],
                cwd=REPO, capture_output=True, text=True)
            self.assertEqual(result.returncode, 1, result.stdout)
            report = json.loads(result.stdout)
            self.assertIn('T-2.zh-TW', report['missing'])
            self.assertEqual(report['too_long'][0]['id'], 'T-1')
            self.assertIn('NOPE.wav', report['unknown'])
            self.assertFalse((root / 'out' / 'zh-TW' / 'T-1.wav').exists())

    def _write_mini(self, path, extra=False):
        from catalog import EXISTING_COLUMNS, NEW_COLUMNS, expected_fields
        row = {
            'id': 'T-1', '章節': '測', '關卡': 't', '觸發時機': '測試', '角色': '林岑',
            '繁中文字': '向前。', '給配音的情緒指示': '平穩', '英文': 'Ahead.',
            '簡中': '向前。', '日文': '前へ。',
        }
        rows = [row]
        if extra:
            rows.append({**row, 'id': 'T-2', '繁中文字': '停。', '英文': 'Stop.', '簡中': '停。', '日文': '止まれ。'})
        fields = list(EXISTING_COLUMNS) + list(NEW_COLUMNS)
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open('w', encoding='utf-8-sig', newline='') as handle:
            writer = csv.DictWriter(handle, fieldnames=fields, lineterminator='\n')
            writer.writeheader()
            for item in rows:
                writer.writerow({**item, **expected_fields(item)})

    def _ffmpeg_lufs(self, path):
        result = subprocess.run(
            ['ffmpeg', '-hide_banner', '-i', str(path), '-af', 'ebur128', '-f', 'null', '-'],
            capture_output=True, text=True)
        value = None
        for line in result.stderr.splitlines():
            stripped = line.strip()
            if stripped.startswith('I:') and 'LUFS' in stripped:
                value = float(stripped.split('I:')[1].split('LUFS')[0].strip())
        if value is None:
            self.fail(result.stderr[-400:])
        return value


if __name__ == '__main__':
    unittest.main()
