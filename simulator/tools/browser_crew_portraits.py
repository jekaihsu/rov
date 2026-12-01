"""Full-body and working stills of each deck character for docs/design/crew-y7.

Named-only: not part of the default browser tier. One browser, the portrait page, twelve JPEGs.

    python tools/run_browser_checks.py browser_crew_portraits
"""
import io
from pathlib import Path

from PIL import Image
from playwright.sync_api import sync_playwright

from _browser import http_base, launch, timeout

OUT = Path(__file__).resolve().parents[2] / 'docs' / 'design' / 'crew-y7'
PEOPLE = ('lin_cen', 'zhou_kai', 'fang_qing', 'ma_li', 'yeh_li', 'weng_ci')
SHOTS = ('full', 'work')
VIEW = {'width': 960, 'height': 1280}


def save(page, name):
    image = Image.open(io.BytesIO(page.screenshot())).convert('RGB')
    image.save(OUT / f'{name}.jpg', 'JPEG', quality=82, optimize=True, progressive=True)
    print('saved', name, (OUT / f'{name}.jpg').stat().st_size // 1024, 'KB', flush=True)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as playwright:
        browser = launch(playwright)
        page = browser.new_page(viewport=VIEW)
        for person in PEOPLE:
            for shot in SHOTS:
                page.goto(f'{http_base()}/crew_portrait.html?id={person}&shot={shot}')
                page.wait_for_function(
                    'window.__crewReady || window.__crewError', timeout=timeout(60000))
                error = page.evaluate('window.__crewError || ""')
                if error:
                    raise RuntimeError(f'{person} {shot}: {error}')
                info = page.evaluate('window.__crewReady')
                if info['triangles'] > 15000:
                    raise RuntimeError(f'{person} {shot} drew {info["triangles"]} triangles')
                if info['textured'] < 1:
                    raise RuntimeError(f'{person} {shot} has no shared clothing texture')
                print(person, shot, 'tris', info['triangles'], 'textured', info['textured'], flush=True)
                save(page, f'{person}-{shot}')
        browser.close()


if __name__ == '__main__':
    main()
