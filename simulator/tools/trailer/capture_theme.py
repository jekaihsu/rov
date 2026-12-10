#!/usr/bin/env python3
"""Record theme-film shots through the existing fixed-step replay with original generic ROV visuals."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sys
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
SIM = TOOLS.parents[1]
ROOT = SIM.parent
sys.path.insert(0, str(TOOLS.parent))
sys.path.insert(0, str(SIM))

from playwright.sync_api import sync_playwright  # noqa: E402
from _browser import http_base, launch, timeout, ws_base  # noqa: E402
from trailer.bake import write_clip  # noqa: E402
from trailer.encode import encode_sequence  # noqa: E402
from trailer.hero import write_hero_jpeg  # noqa: E402
from trailer.run import start_server, stop_server  # noqa: E402
from trailer.storyboard import load_storyboard, validate_storyboard  # noqa: E402


def load_shots(directory: Path) -> dict:
    """Validate every one-shot document and reject duplicate ids across files."""
    shots = []
    paths = sorted(directory.glob('*.json'))
    if not paths:
        raise ValueError(f'no shot JSON files in {directory}')
    for path in paths:
        board = load_storyboard(path)
        if len(board['shots']) != 1:
            raise ValueError(f'{path}: expected exactly one shot')
        shots.extend(board['shots'])
    return validate_storyboard({'format': 'rov-trailer-1', 'shots': shots})


def capture_shot(clip_path: Path, shot: dict, directory: Path, ports: dict, *,
                 width: int, height: int, fps: int) -> dict:
    """Capture all frames; require generic model loading and retain diagnostics outside the repository docs."""
    served_dir = SIM / 'viewer' / '_trailer_clips'
    served_dir.mkdir(parents=True, exist_ok=True)
    served = served_dir / f'{shot["id"]}.json'
    shutil.copyfile(clip_path, served)
    base = http_base(ports['http'])
    ws = ws_base(ports['ws'])
    url = (f'{base}/?ws={ws}&replay=_trailer_clips/{served.name}'
           '&capture&trailer=1&nointro&nopip&quality=ultra&assets=generic')
    frames_dir = directory / 'frames'
    frames_dir.mkdir(parents=True, exist_ok=True)
    for stale_frame in frames_dir.glob('frame_*.png'):
        stale_frame.unlink()
    count = round(shot['duration'] * fps)
    hero_index = max(0, min(count - 1, round(shot['hero_at'] * fps)))
    errors = []
    with sync_playwright() as playwright:
        browser = launch(playwright, headless=True)
        try:
            context = browser.new_context(viewport={'width': width, 'height': height}, device_scale_factor=1)
            context.set_default_timeout(timeout(120000))
            page = context.new_page()
            page.on('pageerror', lambda error: errors.append(str(error)))
            page.goto(url, wait_until='domcontentloaded', timeout=timeout(120000))
            page.wait_for_function(
                'window.__advance && window.__trailer && window.__viewer && window.__replay',
                timeout=timeout(180000),
            )
            page.wait_for_function(
                'window.__replay()?.dur > 0 && window.__modelLoaded === true',
                timeout=timeout(180000),
            )
            # The optional existing load instrument is a presentation aid, disabled in the real preset.
            # Enable it for telemetry shots in this recording session only; the baked physics stays untouched.
            if shot['hud'] is True or 'telemetry' in (shot['hud'] or []):
                page.evaluate(
                    """async () => {
                      const {getFidelity} = await import('/fidelity.js');
                      getFidelity().setSession('loadReadout', true);
                    }"""
                )
            page.evaluate(
                """([camera, hud]) => {
                  window.__trailer.setPath(camera);
                  window.__trailer.setHud(hud);
                  if (camera.mode === 'onboard') window.__viewer.setCam('onboard');
                }""",
                [shot['camera'], shot['hud']],
            )
            for _ in range(3):
                page.evaluate('(dt) => window.__advance(dt)', 1 / fps)
            page.evaluate(
                """() => {
                  const rep = window.__viewer.rep;
                  rep.t = 0;
                  rep.endHold = 0;
                  rep.playing = true;
                  window.__trailer.setTime(0);
                }"""
            )
            for index in range(count):
                page.evaluate('(dt) => window.__advance(dt)', 1 / fps)
                frame = frames_dir / f'frame_{index:06d}.png'
                page.screenshot(path=str(frame), type='png', timeout=timeout(120000))
                if index == hero_index:
                    shutil.copyfile(frame, directory / 'hero.png')
                if index % fps == 0:
                    print(f'  {shot["id"]}: frame {index}/{count}', flush=True)
            diagnostics = page.evaluate(
                """() => ({
                  assets: new URLSearchParams(location.search).get('assets'),
                  modelLoaded: window.__modelLoaded,
                  replayTime: window.__viewer.rep.t,
                  performance: window.__viewer.performance()
                })"""
            )
        finally:
            browser.close()
            served.unlink(missing_ok=True)
    if errors:
        raise RuntimeError(f'{shot["id"]}: browser errors: {errors}')
    return {'frames': count, 'duration': shot['duration'], 'width': width, 'height': height,
            'fps': fps, 'hero_frame': hero_index, 'diagnostics': diagnostics}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--shots-dir', type=Path, default=TOOLS / 'shots' / 'theme')
    parser.add_argument('--out', type=Path, default=ROOT / 'output' / 'theme-capture')
    parser.add_argument('--preview-dir', type=Path, default=ROOT / 'docs/design/theme-film/preview')
    parser.add_argument('--draft', action='store_true', help='full-duration 640x360 at 10 fps')
    parser.add_argument('--shots', default='', help='comma-separated ids; default every shot')
    parser.add_argument('--keep-frames', action='store_true')
    parser.add_argument('--bake-only', action='store_true')
    parser.add_argument('--lossless', action='store_true')
    args = parser.parse_args()
    board = load_shots(args.shots_dir)
    requested = set(filter(None, args.shots.split(',')))
    known = {shot['id'] for shot in board['shots']}
    if requested - known:
        parser.error(f'unknown shot ids: {sorted(requested - known)}')
    shots = [shot for shot in board['shots'] if not requested or shot['id'] in requested]
    width, height, fps = (640, 360, 10) if args.draft else (1920, 1080, 60)
    args.out.mkdir(parents=True, exist_ok=True)
    manifest = {'format': 'rov-theme-capture-1', 'width': width, 'height': height, 'fps': fps,
                'assets': 'generic', 'bake_only': args.bake_only, 'shots': []}
    manifest_path = args.out / 'manifest.json'
    if manifest_path.exists():
        previous = json.loads(manifest_path.read_text(encoding='utf-8'))
        for key in ('format', 'width', 'height', 'fps', 'assets', 'bake_only'):
            if previous.get(key) != manifest[key]:
                parser.error('output directory contains a different capture mode; choose another --out')
        manifest['shots'] = previous['shots']
    process = log = None
    try:
        ports = None
        if not args.bake_only:
            process, log, ports = start_server(args.out / 'server.log')
            os.environ['ROV_HTTP_PORT'] = str(ports['http'])
            os.environ['ROV_WS_PORT'] = str(ports['ws'])
        for shot in shots:
            manifest['shots'] = [item for item in manifest['shots'] if item['id'] != shot['id']]
            manifest['in_progress'] = shot['id']
            manifest_path.write_text(json.dumps(manifest, indent=2), encoding='utf-8')
            print(f'{shot["id"]}: baking {shot["duration"]} s', flush=True)
            directory = args.out / shot['id']
            clip = write_clip(shot, directory / 'clip.json', fps=fps)
            fingerprint = hashlib.sha256(json.dumps(shot, sort_keys=True).encode('utf-8')).hexdigest()
            entry = {'id': shot['id'], 'clip': str(clip), 'shot_sha256': fingerprint}
            if not args.bake_only:
                entry.update(capture_shot(clip, shot, directory, ports, width=width, height=height, fps=fps))
                video = directory / f'{shot["id"]}.mp4'
                encode_sequence(directory / 'frames', video, fps=fps, lossless=args.lossless)
                preview = args.preview_dir / f'{shot["id"]}.jpg'
                write_hero_jpeg(directory / 'hero.png', preview, limit=200_000)
                if preview.stat().st_size > 200_000:
                    raise RuntimeError(f'preview exceeds 200 KB: {preview}')
                entry.update({'video': str(video), 'preview': str(preview),
                              'preview_bytes': preview.stat().st_size})
                if not args.keep_frames:
                    for frame in (directory / 'frames').glob('frame_*.png'):
                        frame.unlink()
                    if not any((directory / 'frames').iterdir()):
                        (directory / 'frames').rmdir()
            manifest['shots'] = [item for item in manifest['shots'] if item['id'] != shot['id']]
            manifest['shots'].append(entry)
            manifest['shots'].sort(key=lambda item: item['id'])
            manifest.pop('in_progress', None)
            manifest_path.write_text(json.dumps(manifest, indent=2), encoding='utf-8')
            print(f'{shot["id"]}: complete', flush=True)
    finally:
        stop_server(process, log)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
