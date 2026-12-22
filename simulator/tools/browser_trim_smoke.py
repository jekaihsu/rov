"""Deck trim: the wrong kit drifts, the matching kit stays level.

Fresh water plus a gripper (tutorial_pool, ?trim_gear=gripper). Keel is too heavy and nose-down;
the other kit restores the published residual. Shots go to docs/design/trim-y1/.
Browser and server come from _browser.py.
"""
import io
from pathlib import Path

from playwright.sync_api import sync_playwright

from _browser import http_base, launch, timeout, ws_base

SHOTS = Path(__file__).resolve().parents[2] / 'docs' / 'design' / 'trim-y1'
P = 'window.__viewer.S.procedure'
VIEW = {'width': 1600, 'height': 900}


def save_jpeg(page, path):
    from PIL import Image
    image = Image.open(io.BytesIO(page.screenshot())).convert('RGB')
    path.parent.mkdir(parents=True, exist_ok=True)
    image.save(path, quality=85, optimize=True)


def contact_sheet(paths):
    from PIL import Image, ImageDraw
    tiles = []
    width = 400
    height = None
    for path in paths:
        image = Image.open(path).convert('RGB')
        height = height or round(image.height * width / image.width)
        tile = image.resize((width, height))
        ImageDraw.Draw(tile).text((8, 8), path.stem, fill=(255, 255, 255))
        tiles.append(tile)
    sheet = Image.new('RGB', (width * len(tiles), height), (0, 0, 0))
    for index, tile in enumerate(tiles):
        sheet.paste(tile, (index * width, 0))
    sheet.save(SHOTS / 'contact-sheet.jpg', quality=85, optimize=True)


def title(panel, text):
    panel.locator('.pp-title', has_text=text).wait_for(state='visible', timeout=timeout(30000))


def walk(page, panel):
    title(panel, '繞機目視檢查')
    page.keyboard.press('Space')
    for station in range(5):
        page.wait_for_function(f'{P}.seen.includes({station})', timeout=timeout(20000))
        panel.locator('#procedurePrimary').click()
    page.wait_for_function(f'{P}.checked.includes("walkaround")')


def lower_first(page, panel):
    panel.locator('.pp-link[data-focus=skip]').click()
    page.wait_for_function(f'{P}.confirmed === true', timeout=timeout(30000))
    panel.locator('#procedurePrimary').click()
    # A pool launch has no boat, so the launch film may never start. The host phase is the common signal.
    page.wait_for_function(f'{P}.phase === "water_check" && !window.__intro?.()?.held', timeout=timeout(90000))
    page.evaluate('document.querySelector("#skipIntro")?.click()')
    page.wait_for_function('!window.__intro?.() || window.__intro().playing === false',
                           timeout=timeout(60000))
    title(panel, '入水確認')


def watch(page, panel, names):
    page.locator('[data-action=trim_test]').click()
    page.wait_for_function(f'{P}.phase === "trim_test"')
    start = page.evaluate('window.__viewer.S.pos[2]')
    wanted = ', '.join(f'"{name}"' for name in names)
    page.wait_for_function(f'[{wanted}].includes({P}.trim.verdict)', timeout=timeout(30000))
    pose = page.evaluate('({z: window.__viewer.S.pos[2], e: window.__viewer.S.euler})')
    return start, pose


def main():
    with sync_playwright() as playwright:
        browser = launch(playwright)
        page = browser.new_page(viewport=VIEW)
        page.set_default_timeout(timeout(30000))
        page.goto(f'{http_base()}/?play=1&fidelity=real&scenario=tutorial_pool&trim_gear=gripper'
                  f'&room=trim-y1&quality=performance&ws={ws_base()}')
        panel = page.locator('#procedurePanel')
        panel.wait_for(state='visible', timeout=timeout(90000))
        # The page may open the host default, then switch. Wait until this pool's fresh water is on the step.
        page.wait_for_function(f'{P}?.trim?.water === "fresh"', timeout=timeout(90000))
        walk(page, panel)
        title(panel, '配平')
        page.wait_for_timeout(800)
        save_jpeg(page, SHOTS / '01-deck-choice.jpg')
        panel.locator('[data-plan=keel]').click()
        page.wait_for_function(f'{P}.trim.selected === "keel"')
        lower_first(page, panel)
        start, pose = watch(page, panel, ('heavy', 'sink', 'list'))
        drifted = pose['z'] - start > 0.15 or abs(pose['e'][0]) > 6 or abs(pose['e'][1]) > 6
        assert drifted, ('wrong kit should sink or lean', start, pose)
        page.wait_for_function(
            '["往下沉", "又沉", "機身歪了"].some((line) => window.__procedure().radio.text.includes(line))',
            timeout=timeout(45000))
        save_jpeg(page, SHOTS / '02-wrong-drift.jpg')
        page.locator('[data-action=return_deck]').click()
        page.wait_for_function(f'{P}.phase === "trim_adjust"')
        panel.locator('[data-plan=block]').click()
        page.wait_for_function(f'{P}.trim.selected === "block"')
        page.wait_for_function('document.querySelector("#procedurePrimary")?.textContent === "再緩放入水"')
        panel.locator('#procedurePrimary').click()
        page.wait_for_function(f'{P}.phase === "water_check"', timeout=timeout(30000))
        start, pose = watch(page, panel, ('ok',))
        assert pose['z'] <= start + 0.05, ('matching kit should not sink', start, pose)
        assert abs(pose['e'][0]) < 6 and abs(pose['e'][1]) < 6, pose
        page.wait_for_function('window.__procedure().radio.text.includes("微微上浮")',
                               timeout=timeout(45000))
        save_jpeg(page, SHOTS / '03-correct-stable.jpg')
        browser.close()
    contact_sheet([SHOTS / '01-deck-choice.jpg', SHOTS / '02-wrong-drift.jpg',
                   SHOTS / '03-correct-stable.jpg'])
    print('trim smoke passed', flush=True)


if __name__ == '__main__':
    main()
