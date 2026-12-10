#!/usr/bin/env python3
"""Synthesize stand-in beeps whose length follows the line's duration estimate.

These are not speech. They exercise import, playback, caption timing and language
switching without an API key or a recorded take. Do not ship them as voices.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np

from catalog import (
    DEFAULT_CSV, LANGUAGE_ORDER, estimate_seconds, intensity_for, load_rows, text_for, voiced,
)
from loudness import SAMPLE_RATE, write_wav

# One pitch per language so a language switch is audible in the harness.
TONES = {
    'zh-TW': 880.0,
    'en': 660.0,
    'zh-CN': 990.0,
    'ja': 520.0,
}
BEEP_S = 0.07
GAP_S = 0.04


def beep_sequence(seconds: float, frequency: float, rate: int = SAMPLE_RATE) -> np.ndarray:
    """A row of short tones filling `seconds`. The take itself has no radio colour."""
    count = max(1, int(round(seconds * rate)))
    samples = np.zeros(count, dtype=np.float64)
    period = int(round((BEEP_S + GAP_S) * rate))
    beep = int(round(BEEP_S * rate))
    fade = max(1, int(round(0.005 * rate)))
    cursor = 0
    while cursor < count:
        length = min(beep, count - cursor)
        times = np.arange(length) / rate
        tone = 0.2 * np.sin(2 * np.pi * frequency * times)
        if length > fade * 2:
            ramp = np.linspace(0.0, 1.0, fade)
            tone[:fade] *= ramp
            tone[-fade:] *= ramp[::-1]
        samples[cursor:cursor + length] = tone
        cursor += period
    return samples


def duration_of(row: dict, language: str) -> float:
    column = {
        'zh-TW': '時長估計_繁中',
        'en': '時長估計_英文',
        'zh-CN': '時長估計_簡中',
        'ja': '時長估計_日文',
    }[language]
    stored = row.get(column)
    if stored:
        return float(stored)
    intensity = row.get('強度') or intensity_for(row['給配音的情緒指示'])
    return estimate_seconds(text_for(row, language), language, intensity)


def write_fakes(rows: list[dict], destination: Path, ids: set[str] | None,
                languages: list[str]) -> list[Path]:
    written = []
    for row in rows:
        if not voiced(row):
            continue
        if ids and row['id'] not in ids:
            continue
        for language in languages:
            seconds = duration_of(row, language)
            if seconds <= 0:
                continue
            samples = beep_sequence(seconds, TONES[language])
            path = destination / language / f'{row["id"]}.wav'
            write_wav(path, samples)
            written.append(path)
    return written


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--csv', type=Path, default=DEFAULT_CSV)
    parser.add_argument('-o', '--output', type=Path, required=True)
    parser.add_argument('--ids', default='', help='Comma-separated line ids. Default: every voiced line.')
    parser.add_argument('--language', action='append', default=[])
    args = parser.parse_args(argv)
    languages = args.language or list(LANGUAGE_ORDER)
    ids = {item.strip() for item in args.ids.split(',') if item.strip()} or None
    written = write_fakes(load_rows(args.csv), args.output, ids, languages)
    print(f'Wrote {len(written)} fake takes to {args.output}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
