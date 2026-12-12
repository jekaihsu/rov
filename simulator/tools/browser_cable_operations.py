"""Capture the in-game watch review, load reconstruction and working stern in the film player."""
import argparse
import base64
import os
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from playwright.sync_api import sync_playwright

from _browser import http_base, launch, timeout
from browser_cold_open_smoke import contact_sheet
from trailer.cinematic import PAINTER, frame

OUT = Path(os.environ.get('ROV_LOOKS_OUT') or Path(__file__).resolve().parents[2] / 'docs/design/cable-operations')
SHOTS = {'survey': 35, 'drag': 40.6, 'parted': 42.8, 'call': 46.3, 'ram': 50.7, 'extended': 53.0,
         'haul': 54.8, 'stop': 57.7}
INSERT = {'approach': .79, 'pinch': 1.80, 'slice': 2.88, 'through': 3.75,
          'free': 3.97, 'recoil': 4.31, 'clear': 5.86, 'section': 7.49}


def hinge(page, path, side=-1):
    # Aim beneath the gland from the outer walkway. Use the production film stage, light and sea state.
    image = page.evaluate("""side => {
      const position = side < 0 ? [-6.44, 6.76, -30.14] : [7.58, 6.73, -31.48];
      const target = [side * 4.85, 5.95, -32.15];
      const shot = {set: 'recovery', camera: {fov: 24, path: [{t: 0, position, target}]}};
      const source = window.stage.render(shot, 0, 50.7);
      return source.toDataURL('image/jpeg', .95).split(',')[1];
    }""", side)
    path.write_bytes(base64.b64decode(image))
    assert 15000 < path.stat().st_size < 2000000


def encode_sample(folder, target):
    """Mux a clean review reel at native cadence, with the same four sound layers as assisted playback."""
    source = Path(__file__).resolve().parents[1] / 'viewer/story/cinematic/shear_audio.js'
    music = Path(folder) / 'review.f32'
    synth = (f"import {{shearAudio}} from '{source.as_uri()}';\n"
             "process.stdout.write(Buffer.from(shearAudio(48000).buffer));")
    with music.open('wb') as pcm:
        subprocess.run(['node', '--input-type=module', '-e', synth], check=True, stdout=pcm)
    target.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run([
        'ffmpeg', '-y', '-v', 'error', '-framerate', '24', '-i', str(Path(folder) / '%04d.jpg'),
        '-f', 'f32le', '-ar', '48000', '-ac', '1', '-i', str(music),
        '-c:v', 'libx264', '-preset', 'medium', '-crf', '16', '-pix_fmt', 'yuv420p',
        '-af', 'volume=5dB', '-c:a', 'aac', '-b:a', '160k', '-movflags', '+faststart', str(target),
    ], check=True)


def sample_reel(page, target):
    """Use the film camera and shader directly, without title overlays or the fade into the menu."""
    page.evaluate("""async () => {
      const {loadBoard} = await import('/story/cinematic/board.js');
      const {createFilmStage} = await import('/story/cinematic/stage3d.js');
      const board = await loadBoard('harbor');
      const shot = board.shots.find(s => s.set === 'shear');
      const stage = await createFilmStage({sets: {shear: board.sets.shear}}, {quality: 'medium'});
      window.stage = stage;
      window.inspectCut = t => stage.render(shot, t, t).toDataURL('image/jpeg', .974).split(',')[1];
    }""")
    with TemporaryDirectory() as folder:
        for i in range(8 * 24):
            data = page.evaluate('t => inspectCut(t)', i / 24)
            (Path(folder) / f'{i:04d}.jpg').write_bytes(base64.b64decode(data))
        page.evaluate('window.stage.dispose()')
        encode_sample(folder, target)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--shear-film', type=Path, help='write a clean MP4 with sample foley instead of stills')
    args = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    only = os.environ.get('ROV_LOOKS_ONLY', '').split(',')
    with sync_playwright() as playwright:
        browser = launch(playwright, headless=True)
        page = browser.new_page(viewport={'width': 1600, 'height': 900})
        errors = []
        page.on('pageerror', lambda error: errors.append(str(error)))
        page.on('console', lambda msg: errors.append(msg.text) if msg.type == 'error' else None)
        page.route('**/boot.js', lambda route: route.fulfill(content_type='text/javascript', body=''))
        page.goto(http_base() + '/?play=1&nointro')
        if args.shear_film:
            sample_reel(page, args.shear_film)
            browser.close()
            assert not errors, errors
            print('browser_cable_operations PASS', args.shear_film)
            return
        info = page.evaluate(PAINTER, ['harbor', 'medium', None])
        page.wait_for_load_state('networkidle', timeout=timeout(90000))
        offset = sum(shot['duration'] for shot in info['shots'][:-1])
        assert offset > max(SHOTS.values())
        assert info['shots'][-1]['duration'] > max(INSERT.values())
        shots = {**SHOTS, **{key: offset + t for key, t in INSERT.items()}}
        for key, t in shots.items():
            if only != [''] and key not in only:
                continue
            path = OUT / (key + '.jpg')
            frame(page, t, path, settle=0 if key in INSERT else 3)
            assert 15000 < path.stat().st_size < 2000000, key
            print(key, t, path.stat().st_size, flush=True)
        if only == [''] or 'hinge' in only:
            hinge(page, OUT / 'hinge.jpg')
        if only == [''] or 'clevis' in only:
            hinge(page, OUT / 'clevis.jpg', 1)
        page.evaluate('window.stage.dispose()')
        browser.close()
        assert not errors, errors
        if only == ['']:
            frames = [(OUT / (key + '.jpg'), f'{t:.1f} s') for key, t in SHOTS.items()]
            contact_sheet(frames, OUT / 'contact-sheet.jpg')
        if only == [''] or all(key in only for key in INSERT):
            frames = [(OUT / (key + '.jpg'), f'{key}  +{t:.2f} s') for key, t in INSERT.items()]
            contact_sheet(frames, OUT / 'shear.jpg')
        print('browser_cable_operations PASS')


if __name__ == '__main__':
    main()
