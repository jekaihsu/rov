"""Capture the in-game watch review, load reconstruction and working stern in the film player."""
import os
from pathlib import Path

from playwright.sync_api import sync_playwright

from _browser import http_base, launch, timeout
from browser_cold_open_smoke import contact_sheet
from trailer.cinematic import PAINTER, frame

OUT = Path(os.environ.get('ROV_LOOKS_OUT') or Path(__file__).resolve().parents[2] / 'docs/design/cable-operations')
SHOTS = {'survey': 35, 'drag': 40.6, 'parted': 42.8, 'call': 46.3, 'ram': 50.7, 'extended': 53.0,
         'haul': 54.8, 'stop': 57.7}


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
        page.evaluate('window.stage.dispose()')
        browser.close()
        assert not errors, errors
        if only == ['']:
            frames = [(OUT / (key + '.jpg'), f'{t:.1f} s') for key, t in SHOTS.items()]
            contact_sheet(frames, OUT / 'contact-sheet.jpg')
        print('browser_cable_operations PASS')


if __name__ == '__main__':
    main()
