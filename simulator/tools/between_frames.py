"""Render the Y6 between-job fragments' review keyframes through the K2 stage and frame composer.

Each fragment (viewer/story/between_model.js) is built into a storyboard by viewer/story/between_board.js and two
1600 x 900 keyframes are written to docs/design/between-missions-y6/, with a contact sheet that puts them beside
the cold open's establishing shot. Usage: python simulator/tools/between_frames.py [beat ...] [--lang en]
"""
import argparse
import sys
from functools import partial
from http.server import ThreadingHTTPServer
from pathlib import Path
from threading import Thread

from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _browser import launch
from trailer.cinematic import VIEWER, Handler, contact_sheet, frame

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / 'docs/design/between-missions-y6'
PAINTER = """async ([id, quality]) => {
  const {createFilmStage} = await import('/story/cinematic/stage3d.js');
  const {drawFrame} = await import('/story/cinematic/frame.js');
  const {createCinematicLook} = await import('/story/cutscene_look.js');
  const {beatById} = await import('/story/between_model.js');
  const {betweenBoard} = await import('/story/between_board.js');
  const scenes = await (await fetch('/story/between_scenes.json')).json();
  window.look?.release();
  window.look = createCinematicLook();
  window.look.set(true);
  window.stage?.dispose();
  const board = betweenBoard(beatById(id), scenes);
  const stage = await createFilmStage(board, {quality});
  window.stage = stage;
  const canvas = document.createElement('canvas');
  canvas.width = 1600;
  canvas.height = 900;
  const ctx = canvas.getContext('2d');
  const options = {render: stage.render, images: stage.images};
  window.paint = (t, format, settle) => {
    for (let i = settle; i > 0; i--) drawFrame(ctx, board, Math.max(0, t - i / 24), options);
    drawFrame(ctx, board, t, options);
    return canvas.toDataURL(format, 0.9).split(',')[1];
  };
  return board.keyframes;
}"""
BEATS = ['p1', 'p2', 'p3', 'c11', 'c12', 'c13', 'c14', 'c21', 'c22', 'c23', 'k1-news']


def record(page, args):
    stills = []
    for beat in args.beats:
        for key in page.evaluate(PAINTER, [beat, args.quality]):
            suffix = '' if args.lang == 'zh-Hant' else f'-{args.lang}'
            dest = args.out / f"{beat}-{key['name']}{suffix}.jpg"
            frame(page, key['t'], dest, settle=12)
            stills.append(dest)
            print(dest.relative_to(ROOT))
    if args.sheet and stills:
        contact_sheet(stills, args.out / 'contact-sheet.jpg')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('beats', nargs='*', default=BEATS)
    parser.add_argument('--quality', default='medium', choices=['performance', 'low', 'medium', 'high'])
    parser.add_argument('--lang', default='zh-Hant', choices=['zh-Hant', 'en', 'zh-Hans', 'ja'])
    parser.add_argument('--out', type=Path, default=OUT)
    parser.add_argument('--no-sheet', dest='sheet', action='store_false')
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    handler = partial(Handler, directory=str(VIEWER))
    with ThreadingHTTPServer(('127.0.0.1', 0), handler) as server, sync_playwright() as runner:
        Thread(target=server.serve_forever, daemon=True).start()
        browser = launch(runner)
        page = browser.new_page(viewport={'width': 1600, 'height': 900})
        page.set_default_timeout(900000)
        errors = []
        page.on('pageerror', lambda error: errors.append(str(error)))
        page.goto(f'http://127.0.0.1:{server.server_port}/__film.html?lang={args.lang}')
        record(page, args)
        browser.close()
        server.shutdown()
        if errors:
            raise SystemExit('page errors: ' + '; '.join(errors))


if __name__ == '__main__':
    main()
