"""Render storyboard films through the viewer's own 3D stage and frame composer at fixed timestamps.

Writes each film's review keyframes (1600 x 900 JPEG) and a contact sheet that puts them beside the cold open's
establishing shot; without --stills-only it also encodes the film at a fixed frame rate with its music cues and
filtered sea noise.
"""
import argparse
import base64
import math
import subprocess
import sys
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread

from PIL import Image, ImageDraw
from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _browser import launch
from trailer.encode import encode_sequence

ROOT = Path(__file__).resolve().parents[3]
VIEWER = ROOT / 'simulator/viewer'
COLD_OPEN = ROOT / 'docs/design/cold-open/02-establish-1600x900-none.jpg'
# The viewer's modules import three by its bare name: serve a blank page with the viewer's import map.
PAGE = (b'<!doctype html><html><head><meta charset="utf-8"><script type="importmap">{"imports":'
        b'{"three":"./vendor/three/build/three.module.js","three/addons/":"./vendor/three/examples/jsm/"}}'
        b'</script></head><body style="margin:0;background:#000"></body></html>')
PAINTER = """async ([id, quality, variant]) => {
  const {createFilmStage} = await import('/story/cinematic/stage3d.js');
  const {drawFrame} = await import('/story/cinematic/frame.js');
  const {loadBoard} = await import('/story/cinematic/board.js');
  const {createCinematicLook} = await import('/story/cutscene_look.js');
  const {CINEMATIC_TRACKS} = await import('/audio/music.js');
  window.look?.release();
  window.look = createCinematicLook();
  window.look.set(true);
  window.stage?.dispose();
  const board = await loadBoard(id);
  const stage = await createFilmStage(board, {quality});
  window.stage = stage;
  const canvas = document.createElement('canvas');
  canvas.width = 1600;
  canvas.height = 900;
  const ctx = canvas.getContext('2d');
  const options = {render: stage.render, images: stage.images, variant};
  window.paint = (t, format, settle) => {
    for (let i = settle; i > 0; i--) drawFrame(ctx, board, Math.max(0, t - i / 24), options);
    drawFrame(ctx, board, t, options);
    return canvas.toDataURL(format, 0.92).split(',')[1];
  };
  return {
    keyframes: board.keyframes || [],
    shots: board.shots.map(shot => ({
      duration: shot.duration, ambient: shot.ambient, track: CINEMATIC_TRACKS[shot.cue]?.[0]
    }))
  };
}"""


class Handler(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        if self.path.startswith('/__film.html'):
            self.send_response(200)
            self.send_header('Content-Type', 'text/html; charset=utf-8')
            self.end_headers()
            self.wfile.write(PAGE)
            return
        super().do_GET()


def frame(page, t, dest, settle=0):
    media = 'image/png' if dest.suffix == '.png' else 'image/jpeg'
    data = page.evaluate('args => paint(...args)', [t, media, settle])
    dest.write_bytes(base64.b64decode(data))


def soundtrack(shots, picture, dest):
    """Mix the board's cue files and filtered sea noise against the frame timestamps."""
    command = ['ffmpeg', '-y', '-loglevel', 'error', '-i', str(picture)]
    filters = []
    for i, shot in enumerate(shots):
        seconds = shot['duration']
        track = shot.get('track')
        if track:
            cue = VIEWER / 'audio/music' / track['file']
            command.extend(['-stream_loop', '-1', '-t', str(seconds), '-i', str(cue)])
        else:
            command.extend(['-f', 'lavfi', '-t', str(seconds), '-i', 'anullsrc'])
        level = track['level'] * .325 if track else 0
        fade = min(seconds / 2, .6)
        filters.append(f'[{i + 1}:a]volume={level},afade=in:d={fade},'
                       f'afade=out:st={seconds - fade}:d={fade}[cue{i}]')
        if shot.get('ambient'):
            filters.append(f"anoisesrc=color=brown:seed=1:d={seconds}:a=0.015,lowpass=f={shot['ambient']}[sea{i}]")
            filters.append(f'[cue{i}][sea{i}]amix=normalize=0[a{i}]')
        else:
            filters.append(f'[cue{i}]anull[a{i}]')
    filters.append(''.join(f'[a{i}]' for i in range(len(shots))) + f'concat=n={len(shots)}:v=0:a=1[mix]')
    command.extend(['-filter_complex', ';'.join(filters), '-map', '0:v', '-map', '[mix]',
                    '-c:v', 'copy', '-c:a', 'aac', '-movflags', '+faststart', str(dest)])
    subprocess.run(command, check=True)


def contact_sheet(stills, dest):
    """The cold open's establishing shot first as the reference, then every keyframe, two to a row."""
    tiles = [COLD_OPEN, *stills] if COLD_OPEN.exists() else list(stills)
    sheet = Image.new('RGB', (1600, 480 * math.ceil(len(tiles) / 2)), '#0c1b26')
    for i, path in enumerate(tiles):
        x, y = i % 2 * 800, i // 2 * 480
        with Image.open(path) as image:
            sheet.paste(image.convert('RGB').resize((800, 450), Image.Resampling.LANCZOS), (x, y))
        label = 'cold open / establish (reference)' if path == COLD_OPEN else path.stem
        ImageDraw.Draw(sheet).text((x + 14, y + 456), label, fill='#e3e6da')
    sheet.save(dest, quality=88)


def record(page, args):
    stills = []
    for film in args.films:
        info = page.evaluate(PAINTER, [film, args.quality, args.variant])
        for key in info['keyframes']:
            dest = args.stills / f"{film}-{key['name']}.jpg"
            frame(page, key['t'], dest, settle=12)
            stills.append(dest)
        if args.stills_only:
            continue
        shots = info['shots']
        total = sum(shot['duration'] for shot in shots)
        with TemporaryDirectory() as directory:
            frames = Path(directory)
            for i in range(math.ceil(total * args.fps)):
                frame(page, i / args.fps, frames / f'frame_{i:06}.png')
            picture = encode_sequence(frames, frames / 'picture.mp4', fps=args.fps)
            args.out.mkdir(parents=True, exist_ok=True)
            soundtrack(shots, picture, args.out / f'{film}.mp4')
    if stills and args.sheet:
        contact_sheet(stills, args.stills / 'contact-sheet.jpg')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('films', nargs='*', default=['harbor', 'ch3'])
    parser.add_argument('--fps', type=int, default=24, choices=range(1, 61), metavar='1..60')
    parser.add_argument('--quality', default='high', choices=['performance', 'medium', 'high'])
    parser.add_argument('--variant', default='photo', choices=['photo', 'unchecked'],
                        help='log-book page of the chapter 3 film: the flashback photographed or not')
    parser.add_argument('--lang', default='zh-Hant', choices=['zh-Hant', 'en', 'zh-Hans', 'ja'])
    parser.add_argument('--out', type=Path, default=ROOT / 'output/trailer')
    parser.add_argument('--stills', type=Path, default=ROOT / 'docs/design/cinematics-k2')
    parser.add_argument('--no-sheet', dest='sheet', action='store_false', help='keep the existing contact sheet')
    parser.add_argument('--stills-only', action='store_true')
    args = parser.parse_args()
    args.stills.mkdir(parents=True, exist_ok=True)
    handler = partial(Handler, directory=str(VIEWER))
    with ThreadingHTTPServer(('127.0.0.1', 0), handler) as server, sync_playwright() as runner:
        Thread(target=server.serve_forever, daemon=True).start()
        browser = launch(runner)
        page = browser.new_page(viewport={'width': 1600, 'height': 900})
        page.set_default_timeout(900000)
        page.goto(f'http://127.0.0.1:{server.server_port}/__film.html?lang={args.lang}')
        record(page, args)
        browser.close()
        server.shutdown()


if __name__ == '__main__':
    main()
