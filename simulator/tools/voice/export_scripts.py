#!/usr/bin/env python3
"""Write one recording script per character for a human actor or a TTS pass.

Each script lists the line id, where it plays, the tone, and the four languages
with a duration estimate. Record dry: radio bandwidth, compression, noise and
key clicks are added during playback, not in the file.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from catalog import CREW, LANGUAGES, DEFAULT_CSV, estimate_seconds, intensity_for, load_rows, text_for, voiced

LANGUAGE_LABELS = {
    'zh-TW': '繁中',
    'en': '英文',
    'zh-CN': '簡中',
    'ja': '日文',
}


def script_for(name: str, rows: list[dict]) -> str:
    profile = CREW[name]
    lines = [
        f'# {name}',
        '',
        f'角色代號：{profile["key"]}',
        f'年齡感：{profile["age"]}',
        f'語速：{profile["pace"]}',
        f'基調：{profile["tone"]}',
        f'播放時的無線電傾向：{profile["radio"]}',
        '',
        '請逐句交乾聲。不要在音檔裡加壓縮、頻寬限制、雜訊或按鍵喀聲；',
        '同一份錄音會在甲板上和水下用不同的即時處理播放。',
        '檔名：`<id>.<語言>.wav`，例如 `P1-001.zh-TW.wav`。48 kHz、單聲道、16-bit。',
        '語言代碼：zh-TW、en、zh-CN、ja。',
        '',
    ]
    for row in rows:
        intensity = row.get('強度') or intensity_for(row['給配音的情緒指示'])
        lines.append(f'## {row["id"]}')
        lines.append(f'章節：{row["章節"]}')
        lines.append(f'關卡：{row["關卡"]}')
        lines.append(f'觸發：{row["觸發時機"]}')
        lines.append(f'強度：{intensity}')
        lines.append(f'情緒：{row["給配音的情緒指示"]}')
        durations = []
        for code, _source, column in LANGUAGES:
            label = LANGUAGE_LABELS[code]
            stored = row.get(column)
            if stored:
                durations.append(f'{label} {stored} 秒')
            else:
                seconds = estimate_seconds(text_for(row, code), code, intensity)
                durations.append(f'{label} {seconds:.1f} 秒')
        lines.append('時長估計：' + '／'.join(durations))
        lines.append('')
        for code, _source, _column in LANGUAGES:
            lines.append(f'- {code}：{text_for(row, code)}')
        lines.append('')
    return '\n'.join(lines).rstrip() + '\n'


def export_scripts(rows: list[dict], destination: Path, names: list[str] | None = None) -> list[Path]:
    destination.mkdir(parents=True, exist_ok=True)
    grouped = {name: [] for name in CREW}
    for row in rows:
        if not voiced(row):
            continue
        grouped.setdefault(row['角色'], []).append(row)
    written = []
    for name, group in grouped.items():
        if names and name not in names:
            continue
        if not group:
            continue
        path = destination / f'{name}.md'
        path.write_text(script_for(name, group), encoding='utf-8')
        written.append(path)
    return written


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--csv', type=Path, default=DEFAULT_CSV)
    parser.add_argument('-o', '--output', type=Path, required=True)
    parser.add_argument('--character', action='append', default=[], help='Speaker name, repeatable.')
    args = parser.parse_args(argv)
    written = export_scripts(load_rows(args.csv), args.output, args.character or None)
    for path in written:
        print(path)
    print(f'Wrote {len(written)} scripts to {args.output}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
