"""Fly the first repeatable paid job with keyboard input and the host simulation, starting with an empty save."""
import math
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

from _browser import http_base, launch, skip_render, timeout, ws_base
from _campaign_drive import unlock_again
from _menu import wait_screen, wait_title_card_gone
from browser_career_smoke import INIT, to_board
from browser_prologue_smoke import capture, flight_keys, release

OUT = Path(__file__).resolve().parents[1] / 'output' / 'paid-practice'
STATE = """() => {
  const s = window.__viewer.S;
  const items = window.__career.snapshot()?.items || [];
  return {pos: s.pos, t: s.t, locked: s.locked, depth: s.keep_depth, paused: s.paused, vel: s.vel,
          work: items.some(item => item.id === 'trim' && item.done), done: !!window.__results?.outcome?.career};
}"""


def shot(page, name):
    page.wait_for_timeout(1200)
    page.screenshot(path=str(OUT / f'{name}.jpg'), type='jpeg', quality=87)


def fly(page):
    keys = flight_keys(page)
    skip_render(page)
    page.wait_for_function('!window.__viewer.S.paused', timeout=timeout(30000))
    if page.evaluate(STATE)['locked']:
        unlock_again(page, keys['lock'])
    if not page.evaluate(STATE)['depth']:
        page.keyboard.press(keys['depth'])
        page.wait_for_function('window.__viewer.S.keep_depth')
    held = set()
    home = False
    state = page.evaluate(STATE)
    start = state['t']
    print('Initial state', state, flush=True)
    deadline = time.monotonic() + timeout(140000) / 1000
    report = start
    try:
        while time.monotonic() < deadline:
            state = page.evaluate(STATE)
            if state['done']:
                return
            if state['t'] - start > 85:
                break
            if state['locked']:
                held = release(page, held)
                unlock_again(page, keys['lock'])
                continue
            if state['work'] and not home:
                held = release(page, held)
                capture(page, OUT / 'trim.jpg')
                home = True
                continue
            if state['t'] >= report:
                print('Flying', state, flush=True)
                report = state['t'] + 3
            north, east, depth = state['pos']
            # Approach on the starting heading. Coast for the last metre, then back along the same track.
            yaw = math.radians(-28)
            along = north * math.cos(yaw) + east * math.sin(yaw)
            distance = (0.3 if home else 6.8) - along
            want = set()
            if abs(distance) > 1.08:
                want.add(keys['surge'][int(distance < 0)])
            if home and along < 3 and depth > 1:
                want.add(keys['heave'][0])
            for key in held - want:
                page.keyboard.up(key)
            for key in want - held:
                page.keyboard.down(key)
            held = want
            page.wait_for_timeout(65)
    finally:
        release(page, held)
        skip_render(page, False)
    raise AssertionError(state)


def run():
    OUT.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as playwright:
        browser = launch(playwright)
        page = browser.new_page(viewport={'width': 1600, 'height': 900})
        page.set_default_timeout(timeout(30000))
        page.add_init_script(INIT)
        errors = []
        page.on('pageerror', lambda error: errors.append(str(error)))
        page.goto(f'{http_base()}/?ws={ws_base()}&room=shift{time.time_ns()}&quality=performance&fidelity=assisted')
        page.wait_for_function('window.__menu?.ready', timeout=timeout(90000))
        to_board(page)
        print('Board open', flush=True)
        shot(page, 'board')
        page.locator('#boardPractice').press('Enter')
        page.wait_for_function('document.activeElement?.dataset.contract === "shift_pool_trim"')
        assert '1,000' in page.locator('#boardHero').inner_text()
        shot(page, 'shifts')
        page.keyboard.press('Enter')
        wait_screen(page, 'contract')
        shot(page, 'brief')
        page.click('#contractAccept')
        page.wait_for_function('window.__viewer?.S && window.__career?.contract?.id === "shift_pool_trim" && '
                               'window.__career.snapshot()', timeout=timeout(90000))
        wait_title_card_gone(page)
        fly(page)
        page.wait_for_selector('#resultsScreen:not([hidden])')
        result = page.evaluate('window.__results.outcome.career')
        assert result['pay']['outcome'] == 'complete' and result['pay']['net'] > 0, result['pay']
        assert result['hours']['real_s'] == 0 and result['hours']['assisted_s'] > 5, result['hours']
        shot(page, 'paid')
        page.click('#resultsNext')
        page.wait_for_function('window.__menu?.ready && window.__menu.screen === "board"', timeout=timeout(90000))
        saved = page.evaluate('window.__menu.career')
        assert saved['money'] == result['pay']['net'] and len(saved['logbook']) == 1
        page.click('#board-tab-shifts')
        page.locator('[data-contract="shift_pool_trim"]').focus()
        assert '750' in page.locator('#boardHero .bp-stats').inner_text()
        assert '上次實領' in page.locator('#boardHero').inner_text()
        reading = saved['logbook'][0]['deliverables'][1]['reading']
        assert '最大水平偏差' in reading and '最大深度偏差' in reading, reading
        print('Position accuracy', reading, flush=True)
        page.wait_for_timeout(1800)
        shot(page, 'repeat')
        assert not errors, errors
        print('Paid practice PASS', result['pay'], result['hours'], flush=True)
        browser.close()


if __name__ == '__main__':
    run()
