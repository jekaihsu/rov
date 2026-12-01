"""Same-angle screenshots of the menu and every dive site, this server beside another.

  ROV_HTTP_PORT=... ROV_BEFORE_HTTP_PORT=... python tools/capture_side_by_side.py OUT

The left half is the comparison server (main). The right half is this server. Both use
quality=medium, seed=1 and the chase camera, which is where a LOD change would show.
Writes one PNG per scene plus a contact sheet. Does not commit the images.
"""
import sys
from pathlib import Path

from PIL import Image
from playwright.sync_api import sync_playwright

from _browser import host, launch, timeout

SITES = (
    'jacket_inspection', 'monopile_current', 'tether_untangle', 'hull_inspection', 'wreck_survey',
    'korean_castle', 'harbor_inspection', 'tutorial_pool', 'coral_reef', 'seagrass_meadow', 'open_water',
    'aquaculture_pen', 'cold_open_jacket',
)


def endpoint(http_env, ws_env, http_default, ws_default):
    import os
    from urllib.parse import quote
    http_port = os.environ.get(http_env) or str(http_default)
    ws_port = os.environ.get(ws_env) or str(ws_default)
    http = f'http://{host()}:{http_port}'
    ws = quote(f'ws://{host()}:{ws_port}', safe='')
    return http, ws


def shoot(page, url, path):
    page.goto(url, wait_until='domcontentloaded', timeout=timeout(90000))
    if 'play=1' in url:
        page.wait_for_function(
            'window.__viewer?.W && window.__modelLoaded === true',
            timeout=timeout(120000),
        )
        page.evaluate('window.__viewer.setCam("chase")')
    else:
        page.wait_for_function('window.__menu?.ready', timeout=timeout(120000))
    page.wait_for_timeout(timeout(2500))
    page.screenshot(path=str(path))


def main():
    out = Path(sys.argv[1] if len(sys.argv) > 1 else 'output/y4-compare')
    out.mkdir(parents=True, exist_ok=True)
    after, after_ws = endpoint('ROV_HTTP_PORT', 'ROV_WS_PORT', 8080, 8765)
    before, before_ws = endpoint('ROV_BEFORE_HTTP_PORT', 'ROV_BEFORE_WS_PORT', 8081, 8766)
    shots = [('menu', '/?quality=medium&nointro')]
    for site in SITES:
        query = (f'/?play=1&nointro&nopip&scenario={site}&seed=1'
                 f'&quality=medium&cam=chase&thirdPerson=1')
        shots.append((site, query))
    with sync_playwright() as playwright:
        browser = launch(playwright, headless=True, args=['--no-sandbox', '--disable-dev-shm-usage'])
        page = browser.new_page(viewport={'width': 1280, 'height': 720})
        pairs = []
        for name, query in shots:
            left = out / f'{name}-main.png'
            right = out / f'{name}-y4.png'
            shoot(page, f'{before}{query}&ws={before_ws}', left)
            shoot(page, f'{after}{query}&ws={after_ws}', right)
            both = Image.new('RGB', (1280 * 2 + 8, 720), (20, 24, 28))
            both.paste(Image.open(left), (0, 0))
            both.paste(Image.open(right), (1280 + 8, 0))
            stacked = out / f'{name}.png'
            both.save(stacked)
            pairs.append(stacked)
            print(name, flush=True)
        browser.close()
    sheet = Image.new('RGB', (1280 * 2 + 8, 720 * len(pairs)), (12, 14, 16))
    for index, path in enumerate(pairs):
        sheet.paste(Image.open(path), (0, 720 * index))
    sheet_path = out / 'sheet.png'
    sheet.save(sheet_path)
    print(sheet_path)


if __name__ == '__main__':
    main()
