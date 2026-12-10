#!/usr/bin/env python3
"""Inventory of radio lines: stable ids, speaker, language, intensity and duration.

Reads docs/story/lines.csv. Existing columns and ids are left as they are.
Missing intensity, language and per-language duration estimates are filled in.
Voice clips stay dry; radio colour is applied at playback. A news broadcast plays with a
broadcast colour instead of the radio chain (see COLOURS).
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import sys
from pathlib import Path

SIMULATOR = Path(__file__).resolve().parents[2]
REPO = SIMULATOR.parent
DEFAULT_CSV = REPO / 'docs' / 'story' / 'lines.csv'
DEFAULT_JSON = SIMULATOR / 'viewer' / 'audio' / 'voice' / 'catalog.json'

EXISTING_COLUMNS = (
    'id', '章節', '關卡', '觸發時機', '角色', '繁中文字', '給配音的情緒指示', '英文', '簡中', '日文',
)
NEW_COLUMNS = (
    '強度', '語言', '時長估計_繁中', '時長估計_英文', '時長估計_簡中', '時長估計_日文',
)
# Clip-folder language, source column, duration column.
LANGUAGES = (
    ('zh-TW', '繁中文字', '時長估計_繁中'),
    ('en', '英文', '時長估計_英文'),
    ('zh-CN', '簡中', '時長估計_簡中'),
    ('ja', '日文', '時長估計_日文'),
)
LANGUAGE_ORDER = tuple(code for code, _source, _duration in LANGUAGES)
# Aliases the viewer may send. The catalog hash uses the folder code.
LANGUAGE_ALIASES = {
    'zh-Hant': 'zh-TW',
    'zh-TW': 'zh-TW',
    'zh-Hans': 'zh-CN',
    'zh-CN': 'zh-CN',
    'en': 'en',
    'ja': 'ja',
}
URGENT_MARKS = ('急', '喊', '厲', '告警', '緊張', '焦', '加壓', '吼', '警戒', '爆')
# A clip longer than this, and longer than the estimate, is rejected on import.
TOO_LONG_FLOOR_S = 8.0
TOO_LONG_FACTOR = 1.75

# Recording directions from docs/story/bible.md §3–§4 and the K1 contacts. Playback applies the colour.
CREW = {
    '林岑': {
        'key': 'supervisor',
        'age': '42–48',
        'pace': '中慢',
        'tone': '沉穩、低壓命令；緊張時更快但不喊叫',
        'radio': '輕壓縮、少呼吸聲',
    },
    '周楷': {
        'key': 'tender',
        'age': '26–32',
        'pace': '偏快',
        'tone': '輕鬆帶砂感；告警時變乾、變短',
        'radio': '可有一點甲板風噪',
    },
    '方晴': {
        'key': 'deck',
        'age': '30–36',
        'pace': '中等、咬字清楚',
        'tone': '務實、微涼；趕工時提高音高但不尖',
        'radio': '甲板環境略開',
    },
    '馬力': {
        'key': 'senior',
        'age': '34–40',
        'pace': '慢、尾音掉',
        'tone': '慵懶自信；緊急時忽然變清楚',
        'radio': '控制室較乾淨',
    },
    '葉理': {
        'key': 'client',
        'age': '33–40',
        'pace': '偏快',
        'tone': '客氣帶焦躁；滿意時忽然變短、變軟',
        'radio': '手機／岸台感',
    },
    '翁慈': {
        'key': 'farm',
        'age': '40–48',
        'pace': '中快',
        'tone': '乾、急、專業；安穩後明顯降速',
        'radio': '海上對講、風噪略重',
    },
    '余禾': {
        'key': 'telecom',
        'age': '28–36',
        'pace': '中等、逐項確認',
        'tone': '值班口吻、有禮但不寒暄；接通時才放鬆',
        'radio': '岸台電話感',
    },
    '谷弦': {
        'key': 'cableship',
        'age': '40–50',
        'pace': '慢、短句',
        'tone': '甲板領班，穩住呼吸；不催人',
        'radio': '甲板對講、風噪略重',
    },
    '播報': {
        'key': 'newsreader',
        'age': '35–50',
        'pace': '中等、播報節奏',
        'tone': '新聞主播，只讀已核實的事實，不帶情緒',
        'radio': '廣播音色：收音機／電視喇叭，不加無線電失真',
        'colour': 'broadcast',
    },
}
# Playback colour per speaker. Anything not listed here plays through the player's radio chain.
COLOURS = ('radio', 'broadcast')


def speaker_colours() -> dict:
    """Speakers whose clips skip the radio chain, keyed by on-screen speaker name."""
    colours = {}
    for name, profile in CREW.items():
        colour = profile.get('colour', 'radio')
        if colour not in COLOURS:
            raise ValueError(f'{name} has unknown colour {colour}')
        if colour != 'radio':
            colours[name] = colour
    return dict(sorted(colours.items()))


def line_hash(language: str, speaker: str, text: str) -> str:
    """Same 20-hex digest as extract_lines.py and viewer/audio/voice_hash.js."""
    material = f'{language}\0{speaker}\0{text}'.encode('utf-8')
    return hashlib.sha256(material).hexdigest()[:20]


def intensity_for(emotion: str) -> str:
    """Map the free-text direction onto 緊急 or 平靜."""
    if any(mark in (emotion or '') for mark in URGENT_MARKS):
        return '緊急'
    return '平靜'


def voiced(row: dict) -> bool:
    """Title cards are on screen but are not radio calls."""
    if row.get('角色') == '字卡':
        return False
    if row.get('給配音的情緒指示') == '無配音':
        return False
    return True


def estimate_seconds(text: str, language: str, intensity: str) -> float:
    """Spoken length for a short radio call. Urgent lines run faster.

    Chinese and Japanese use characters per second. English uses words per second.
    The floor keeps a one-word call from collapsing to nothing.
    """
    stripped = (text or '').strip()
    if not stripped:
        return 0.0
    urgent = intensity == '緊急'
    if language == 'en':
        words = re.findall(r"[A-Za-z0-9]+(?:'[A-Za-z]+)?", stripped)
        count = max(1, len(words))
        rate = 3.2 if urgent else 2.5
        seconds = count / rate + 0.4
    else:
        chars = len(re.sub(r'\s+', '', stripped))
        rate = 6.4 if urgent else 4.6
        seconds = max(1, chars) / rate + 0.4
    seconds = min(12.0, max(0.8, seconds))
    return round(seconds * 10) / 10


def duration_label(language: str) -> str:
    for code, _source, column in LANGUAGES:
        if code == language:
            return column
    raise KeyError(language)


def text_for(row: dict, language: str) -> str:
    for code, source, _column in LANGUAGES:
        if code == language:
            return row.get(source) or ''
    raise KeyError(language)


def language_list(row: dict) -> str:
    present = []
    for code, source, _column in LANGUAGES:
        if (row.get(source) or '').strip():
            present.append(code)
    return ';'.join(present)


def expected_fields(row: dict) -> dict:
    """Computed inventory fields. Does not change id or the existing columns."""
    emotion = row.get('給配音的情緒指示') or ''
    intensity = intensity_for(emotion)
    fields = {
        '強度': intensity,
        '語言': language_list(row),
    }
    if not voiced(row):
        for _code, _source, column in LANGUAGES:
            fields[column] = '0.0'
        return fields
    for code, source, column in LANGUAGES:
        fields[column] = f'{estimate_seconds(row.get(source) or "", code, intensity):.1f}'
    return fields


def too_long(measured_s: float, estimate_s: float) -> bool:
    """True when a take runs past both the estimate and the radio cap."""
    if estimate_s <= 0:
        return measured_s > TOO_LONG_FLOOR_S
    limit = max(TOO_LONG_FLOOR_S, estimate_s * TOO_LONG_FACTOR)
    return measured_s > limit


def load_rows(path: Path = DEFAULT_CSV) -> list[dict]:
    with path.open(encoding='utf-8-sig', newline='') as stream:
        return list(csv.DictReader(stream))


def canonical_language(language: str) -> str:
    return LANGUAGE_ALIASES.get(language, language)


def build_catalog(rows: list[dict]) -> dict:
    by_hash = {code: {} for code in LANGUAGE_ORDER}
    for row in rows:
        if not voiced(row):
            continue
        speaker = row['角色']
        for code, source, _column in LANGUAGES:
            text = (row.get(source) or '').strip()
            if not text:
                continue
            digest = line_hash(code, speaker, text)
            by_hash[code].setdefault(digest, row['id'])
    ordered = {code: dict(sorted(by_hash[code].items())) for code in LANGUAGE_ORDER}
    return {'version': 1, 'byHash': ordered, 'colours': speaker_colours()}


def check_rows(rows: list[dict], catalog: dict | None = None) -> list[str]:
    errors = []
    seen = set()
    for row in rows:
        line_id = row.get('id') or ''
        if not line_id:
            errors.append('row without id')
            continue
        if line_id in seen:
            errors.append(f'duplicate id {line_id}')
        seen.add(line_id)
        for column in EXISTING_COLUMNS:
            if not (row.get(column) or '').strip():
                errors.append(f'{line_id} missing {column}')
        expected = expected_fields(row)
        for column, value in expected.items():
            if row.get(column) != value:
                errors.append(f'{line_id} {column} is {row.get(column)!r}, expected {value!r}')
        if row.get('強度') not in ('緊急', '平靜'):
            errors.append(f'{line_id} intensity {row.get("強度")!r}')
        if voiced(row) and row['角色'] not in CREW:
            errors.append(f'{line_id} unknown speaker {row["角色"]}')
    if catalog is not None:
        built = build_catalog(rows)
        if catalog.get('byHash') != built['byHash']:
            errors.append('catalog.json is out of date with lines.csv')
        if catalog.get('colours') != built['colours']:
            errors.append('catalog.json speaker colours are out of date with catalog.py')
        seen_hash = {}
        for row in rows:
            if not voiced(row):
                continue
            speaker = row['角色']
            for code, source, _column in LANGUAGES:
                text = (row.get(source) or '').strip()
                if not text:
                    continue
                digest = line_hash(code, speaker, text)
                previous = seen_hash.get((code, digest))
                if previous and previous[0] != row['id'] and previous[1] != text:
                    errors.append(
                        f'hash collision {code} {digest}: {previous[0]} and {row["id"]}'
                    )
                if previous is None:
                    seen_hash[(code, digest)] = (row['id'], text)
    return errors


def _format_duration(row: dict) -> str:
    fields = expected_fields(row)
    return ','.join(fields[column] for column in NEW_COLUMNS)


def write_csv(path: Path, rows: list[dict]) -> None:
    """Append inventory columns onto the existing lines, leaving every current cell as written."""
    raw = path.read_text(encoding='utf-8-sig')
    lines = raw.splitlines()
    header = lines[0]
    columns = next(csv.reader([header]))
    if columns != list(EXISTING_COLUMNS):
        raise RuntimeError(f'{path} already has inventory columns or an unexpected header')
    if len(lines) != len(rows) + 1:
        raise RuntimeError(f'{path} has {len(lines) - 1} rows, reader saw {len(rows)}')
    lines[0] = header + ',' + ','.join(NEW_COLUMNS)
    for index, row in enumerate(rows):
        lines[index + 1] = lines[index + 1] + ',' + _format_duration(row)
    payload = '\r\n'.join(lines) + '\r\n'
    path.write_bytes('\ufeff'.encode('utf-8') + payload.encode('utf-8'))


def write_catalog_json(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = build_catalog(rows)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--csv', type=Path, default=DEFAULT_CSV)
    parser.add_argument('--json', type=Path, default=DEFAULT_JSON)
    parser.add_argument('--write', action='store_true', help='Fill missing inventory columns and refresh catalog.json.')
    parser.add_argument('--check', action='store_true', help='Exit 1 if the inventory or catalog.json has drifted.')
    args = parser.parse_args(argv)
    rows = load_rows(args.csv)
    if args.write:
        header = args.csv.read_text(encoding='utf-8-sig').splitlines()[0]
        columns = next(csv.reader([header]))
        if columns == list(EXISTING_COLUMNS):
            write_csv(args.csv, rows)
            rows = load_rows(args.csv)
        elif columns != list(EXISTING_COLUMNS) + list(NEW_COLUMNS):
            raise RuntimeError(f'unexpected columns in {args.csv}')
        write_catalog_json(args.json, rows)
        print(f'Inventory ready: {args.csv.name}, {args.json}')
    if args.check or not args.write:
        catalog = None
        if args.json.is_file():
            catalog = json.loads(args.json.read_text(encoding='utf-8'))
        elif args.check:
            print(f'missing {args.json}', file=sys.stderr)
            return 1
        errors = check_rows(rows, catalog if args.check else None)
        if args.check and errors:
            print('\n'.join(errors), file=sys.stderr)
            return 1
        if args.check:
            voiced_count = sum(1 for row in rows if voiced(row))
            print(f'{len(rows)} lines, {voiced_count} voiced, catalog ok')
    return 0


if __name__ == '__main__':
    sys.exit(main())
