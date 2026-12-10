#!/usr/bin/env python3
"""Owner-run optional theme-film TTS adapter; never changes the game's voice library.

Uses the existing voice tool's request implementation. Dry runs require no API key;
actual synthesis is an explicit owner-side command and may incur provider charges.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile

TOOLS = Path(__file__).resolve().parent
sys.path.insert(0, str(TOOLS.parent))
from voice.synthesize import request_speech  # noqa: E402


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--manifest', type=Path, default=TOOLS / 'theme_narration.json')
    parser.add_argument('--output-dir', type=Path, default=Path('output/theme-voice'))
    parser.add_argument('--language', choices=['zh-Hant', 'en', 'zh-Hans', 'ja'], default='zh-Hant')
    parser.add_argument('--model', default='gpt-4o-mini-tts')
    parser.add_argument('--voice', default='onyx')
    parser.add_argument('--dry-run', action='store_true')
    parser.add_argument('--force', action='store_true')
    args = parser.parse_args(argv)
    data = json.loads(args.manifest.read_text(encoding='utf-8'))
    entries = data['entries'] + data.get('social_entries', [])
    rows = [row for row in entries if row['language'] == args.language]
    if not rows:
        parser.error('No narration entries for this language')
    key = os.environ.get('OPENAI_API_KEY', '').strip()
    if not args.dry_run and not key:
        parser.error('Set OPENAI_API_KEY in the environment on the owner computer; never commit it')
    for row in rows:
        line_id = row['id']
        if not line_id or any(char not in 'abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_'
                              for char in line_id):
            parser.error('Unsafe narration id')
        instructions = (
            f"Read in {args.language}. A seasoned civilian ROV pilot recalling a work log. "
            "Restrained documentary delivery, no shouting, no impersonation. "
            f"Tone: {row['tone']}. Aim to fit within {row['end'] - row['start']:.1f} seconds."
        )
        request = {'model': args.model, 'voice': args.voice, 'text': row['text'], 'instructions': instructions}
        fingerprint = hashlib.sha256(json.dumps(request, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
        destination = args.output_dir / args.language / f'{line_id}.wav'
        receipt = destination.with_suffix('.json')
        print(f'{line_id} {args.language} {row["start"]}–{row["end"]} -> {destination}')
        if args.dry_run:
            continue
        if destination.exists() and not args.force:
            if not receipt.exists() or json.loads(receipt.read_text(encoding='utf-8'))['request_sha256'] != fingerprint:
                parser.error(f'{destination}: existing audio differs or has no receipt; review then use --force')
            continue
        destination.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix='theme-voice-') as temporary:
            raw = Path(temporary) / 'voice.wav'
            request_speech(key, args.model, args.voice, instructions, row['text'], raw)
            destination.write_bytes(raw.read_bytes())
        receipt.write_text(json.dumps({
            'request_sha256': fingerprint,
            'audio_sha256': hashlib.sha256(destination.read_bytes()).hexdigest(),
            'model': args.model,
            'voice': args.voice,
            'synthetic_voice': True,
        }, indent=2) + '\n', encoding='utf-8')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
