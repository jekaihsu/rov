#!/usr/bin/env python3
"""Import a folder of dry takes, match them to line ids, and normalise loudness.

Loudness is EBU R128 integrated, target −18 LUFS, true-peak ceiling −1.5 dBTP.
Nothing in this step adds radio bandwidth, compression, noise or key clicks.

Accepted names, relative to the inbox:
  zh-TW/P1-001.wav
  P1-001.zh-TW.wav
  P1-001.wav          (needs --language)

zh-Hant is accepted as zh-TW, and zh-Hans as zh-CN.
A missing voiced line or a take that runs too long fails the command after the
report is written. Good takes are still copied.
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from catalog import (
    DEFAULT_CSV,
    LANGUAGE_ALIASES,
    LANGUAGE_ORDER,
    canonical_language,
    load_rows,
    text_for,
    too_long,
    voiced,
)
from loudness import SAMPLE_RATE, integrated_lufs, normalize, read_wav, resample, write_wav

AUDIO_SUFFIXES = {'.wav', '.flac', '.aiff', '.aif', '.mp3', '.ogg', '.opus'}


def decode_to_wav(path: Path, destination: Path) -> None:
    """Decode a non-wav take with ffmpeg. Wav files are read directly."""
    if path.suffix.lower() == '.wav':
        shutil.copyfile(path, destination)
        return
    if shutil.which('ffmpeg') is None:
        raise RuntimeError(f'{path.name} is not wav and ffmpeg is not installed')
    result = subprocess.run(
        ['ffmpeg', '-y', '-hide_banner', '-loglevel', 'error', '-i', str(path), str(destination)],
        capture_output=True, text=True,
    )
    if result.returncode != 0:
        raise RuntimeError(f'ffmpeg could not read {path.name}: {result.stderr[-400:]}')


def load_pcm(path: Path):
    with tempfile.TemporaryDirectory(prefix='rov-voice-in-') as tmp:
        wav = Path(tmp) / 'decoded.wav'
        decode_to_wav(path, wav)
        samples, rate = read_wav(wav)
    return resample(samples, rate, SAMPLE_RATE), SAMPLE_RATE


def parse_take(path: Path, inbox: Path, default_language: str | None):
    """Return (line id, canonical language) or None when the name does not match."""
    relative = path.relative_to(inbox)
    suffix = path.suffix.lower()
    if len(relative.parts) == 2:
        language, filename = relative.parts
        stem = Path(filename).stem
        if suffix not in AUDIO_SUFFIXES:
            return None
        canonical = LANGUAGE_ALIASES.get(language)
        if canonical and stem:
            return stem, canonical
        return None
    if len(relative.parts) != 1:
        return None
    stem = path.stem
    if suffix not in AUDIO_SUFFIXES:
        return None
    for code, canonical in LANGUAGE_ALIASES.items():
        marker = f'.{code}'
        if stem.endswith(marker):
            return stem[:-len(marker)], canonical
    if default_language:
        return stem, canonical_language(default_language)
    return None


def wanted_rows(rows: list[dict], ids: set[str] | None, languages: list[str]):
    selected = []
    for row in rows:
        if not voiced(row):
            continue
        if ids and row['id'] not in ids:
            continue
        for language in languages:
            if not text_for(row, language).strip():
                continue
            selected.append((row, language))
    return selected


def encode_opus(wav_path: Path, opus_path: Path) -> None:
    """Encode without filters. Radio colour is not baked in."""
    if shutil.which('ffmpeg') is None:
        raise RuntimeError('ffmpeg is required to write Opus')
    opus_path.parent.mkdir(parents=True, exist_ok=True)
    result = subprocess.run(
        [
            'ffmpeg', '-y', '-hide_banner', '-loglevel', 'error',
            '-i', str(wav_path),
            '-c:a', 'libopus', '-b:a', '32k', '-ac', '1', '-ar', '48000',
            '-application', 'voip',
            str(opus_path),
        ],
        capture_output=True, text=True,
    )
    if result.returncode != 0:
        raise RuntimeError(f'opus encode failed: {result.stderr[-400:]}')


def session_payload(rows: list[dict], ids: set[str] | None, languages: list[str]) -> dict:
    lines = []
    for row in rows:
        if not voiced(row):
            continue
        if ids and row['id'] not in ids:
            continue
        texts = {}
        durations = {}
        for language in languages:
            text = text_for(row, language).strip()
            if not text:
                continue
            texts[language] = text
            column = {
                'zh-TW': '時長估計_繁中',
                'en': '時長估計_英文',
                'zh-CN': '時長估計_簡中',
                'ja': '時長估計_日文',
            }[language]
            durations[language] = float(row[column])
        lines.append({
            'id': row['id'],
            'speaker': row['角色'],
            'chapter': row['章節'],
            'mission': row['關卡'],
            'trigger': row['觸發時機'],
            'emotion': row['給配音的情緒指示'],
            'intensity': row['強度'],
            'texts': texts,
            'durations': durations,
        })
    return {'lines': lines}


def import_takes(inbox: Path, output: Path, rows: list[dict], ids: set[str] | None,
                 languages: list[str], default_language: str | None, audio_format: str,
                 session: bool) -> dict:
    found = {}
    unknown = []
    for path in sorted(inbox.rglob('*')):
        if not path.is_file() or path.name.startswith('.'):
            continue
        parsed = parse_take(path, inbox, default_language)
        if parsed is None:
            unknown.append(path.name)
            continue
        line_id, language = parsed
        found[(line_id, language)] = path
    expected = {(row['id'], language) for row, language in wanted_rows(rows, ids, languages)}
    missing = sorted(f'{line_id}.{language}' for line_id, language in expected - found.keys())
    rows_by_id = {row['id']: row for row in rows}
    too_long_rows = []
    written = []
    measured = {}
    index = {language: [] for language in languages}
    for (line_id, language), path in sorted(found.items()):
        row = rows_by_id.get(line_id)
        if row is None or not voiced(row) or language not in languages:
            unknown.append(path.name)
            continue
        samples, rate = load_pcm(path)
        duration = len(samples) / rate
        estimate = float(row[{
            'zh-TW': '時長估計_繁中',
            'en': '時長估計_英文',
            'zh-CN': '時長估計_簡中',
            'ja': '時長估計_日文',
        }[language]])
        if too_long(duration, estimate):
            too_long_rows.append({
                'id': line_id,
                'language': language,
                'seconds': round(duration, 3),
                'estimate': estimate,
            })
            continue
        normalised, _before, limited = normalize(samples, rate)
        loudness = integrated_lufs(normalised, rate)
        destination = output / language / f'{line_id}.{audio_format}'
        if audio_format == 'wav':
            write_wav(destination, normalised, rate)
        else:
            with tempfile.TemporaryDirectory(prefix='rov-voice-opus-') as tmp:
                wav = Path(tmp) / 'norm.wav'
                write_wav(wav, normalised, rate)
                encode_opus(wav, destination)
        index[language].append(line_id)
        measured[f'{line_id}.{language}'] = {
            'lufs': round(loudness, 2),
            'limited': limited,
            'seconds': round(duration, 3),
        }
        written.append(str(destination.relative_to(output)))
    for language in list(index):
        index[language] = sorted(set(index[language]))
        if not index[language]:
            del index[language]
    if index:
        index['ext'] = {language: audio_format for language in index if language != 'ext'}
    output.mkdir(parents=True, exist_ok=True)
    (output / 'index.json').write_text(json.dumps(index, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    if session:
        payload = session_payload(rows, ids, languages)
        (output / 'session.json').write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    report = {
        'target_lufs': -18.0,
        'format': audio_format,
        'written': written,
        'missing': missing,
        'too_long': too_long_rows,
        'unknown': unknown,
        'measured': measured,
    }
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--csv', type=Path, default=DEFAULT_CSV)
    parser.add_argument('--inbox', type=Path, required=True)
    parser.add_argument('-o', '--output', type=Path, required=True)
    parser.add_argument('--ids', default='', help='Comma-separated ids that must be present.')
    parser.add_argument('--language', action='append', default=[])
    parser.add_argument('--default-language', default='',
                        help='Language for files named <id>.wav with no language in the path.')
    parser.add_argument('--format', choices=('wav', 'opus'), default='wav')
    parser.add_argument('--session', action='store_true', help='Also write session.json for the voice lab.')
    parser.add_argument('--report', type=Path)
    args = parser.parse_args(argv)
    languages = args.language or list(LANGUAGE_ORDER)
    ids = {item.strip() for item in args.ids.split(',') if item.strip()} or None
    report = import_takes(
        args.inbox, args.output, load_rows(args.csv), ids, languages,
        args.default_language or None, args.format, args.session,
    )
    text = json.dumps(report, ensure_ascii=False, indent=2)
    print(text)
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(text + '\n', encoding='utf-8')
    if report['missing'] or report['too_long'] or report['unknown']:
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
