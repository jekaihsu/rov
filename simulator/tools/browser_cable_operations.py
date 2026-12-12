"""Capture the in-game watch review, load reconstruction and working stern in the film player."""
import base64
import os
from pathlib import Path

from playwright.sync_api import sync_playwright

from _browser import http_base, launch, timeout
from browser_cold_open_smoke import contact_sheet
from trailer.cinematic import PAINTER, frame

OUT = Path(os.environ.get('ROV_LOOKS_OUT') or Path(__file__).resolve().parents[2] / 'docs/design/cable-operations')
SHOTS = {'survey': 35, 'drag': 40.6, 'parted': 42.8, 'call': 46.3, 'ram': 50.7, 'extended': 53.0,
         'haul': 54.8, 'stop': 57.7}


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


def main():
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
        info = page.evaluate(PAINTER, ['harbor', 'medium', None])
        page.wait_for_load_state('networkidle', timeout=timeout(90000))
        assert sum(shot['duration'] for shot in info['shots']) > max(SHOTS.values())
        for key, t in SHOTS.items():
            if only != [''] and key not in only:
                continue
            path = OUT / (key + '.jpg')
            frame(page, t, path, settle=3)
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
        print('browser_cable_operations PASS')


if __name__ == '__main__':
    main()
