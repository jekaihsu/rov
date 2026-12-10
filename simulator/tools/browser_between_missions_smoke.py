"""Between-job fragments on the K2 deck: people on the boat, a phone, a work log, a bulletin and the season card.

Opens the launch menu, plays fragments through window.__between, skips some and lets others run out, checks that a
fragment plays once per career save, and that a seen fragment can be replayed from the story log (the replay's
closing card may end the film on its own before the skip button is pressed). Screenshots of the log land in
docs/design/between-missions-y6/; the 3D keyframes come from between_frames.py.
"""
import json
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

from _browser import http_base, launch, timeout, ws_base
from _menu import open_main, wait_screen

OUT = Path(__file__).resolve().parents[2] / 'docs' / 'design' / 'between-missions-y6'
OUT.mkdir(parents=True, exist_ok=True)
PLAYER = '#cinematicPlayer'


def shot(page, name):
    page.screenshot(path=str(OUT / f'{name}.jpg'), type='jpeg', quality=80)


def play(page, beat_id):
    # Discard the cancel function. Returning it from evaluate makes the driver call it.
    page.evaluate('(id) => { window.__between.play(id); }', beat_id)
    page.wait_for_selector(f'{PLAYER}[data-beat="{beat_id}"]', timeout=timeout(30000))


def gone(page, wait=10000):
    page.wait_for_selector(PLAYER, state='detached', timeout=timeout(wait))


def skip(page):
    """Press skip if the film is still up. A closing card that runs out first has already closed the film."""
    button = page.locator('#cinematicSkip')
    try:
        button.click(timeout=timeout(3000))
    except Exception:  # noqa: BLE001 - detached between the check and the click: the film ended on its own.
        if page.locator(PLAYER).count():
            raise
    gone(page)


def seen(page):
    return page.evaluate('JSON.parse(localStorage.getItem("rov.between.v1") || "{}").seen || []')


def dataset(page, name):
    return page.locator(PLAYER).get_attribute(f'data-{name}') or ''


def wait_line(page, voice_id, wait=30000):
    page.wait_for_function('id => document.querySelector("#cinematicPlayer")?.dataset.voiceLine === id',
                           arg=voice_id, timeout=timeout(wait))


def check_once_per_save(page):
    """A filed report plays its fragment once; a new career plays it again."""
    script = """async ([contract, expectPlay]) => {
      const {playAfterReport} = await import('./story/between_flow.js');
      return await new Promise(resolve => {
        let shown = false;
        const watch = new MutationObserver(() => { shown ||= !!document.querySelector('#cinematicPlayer'); });
        watch.observe(document.body, {childList: true});
        playAfterReport(contract, 'complete', () => { watch.disconnect(); resolve(shown); });
        if (expectPlay) {
          const poll = setInterval(() => {
            if (!document.querySelector('#cinematicPlayer')) return;
            clearInterval(poll);
            window.__between.skip();
          }, 200);
        }
      });
    }"""
    page.evaluate('() => localStorage.setItem("rov.career.v1", JSON.stringify({createdAt: "2026-12-10T00:00:00Z"}))')
    page.evaluate('() => localStorage.removeItem("rov.between.v1")')
    assert page.evaluate(script, ['c1_pier_level2', True]), 'a filed report plays its fragment'
    assert seen(page) == ['c11'], seen(page)
    assert not page.evaluate(script, ['c1_pier_level2', False]), 'a seen fragment must not replay in the same save'
    assert page.locator(PLAYER).count() == 0
    page.evaluate('() => localStorage.setItem("rov.career.v1", JSON.stringify({createdAt: "2026-12-11T00:00:00Z"}))')
    assert seen(page) == ['c11']  # the stored list still names the old save until the next write
    assert page.evaluate(script, ['c1_pier_level2', True]), 'another save plays it again'
    record = json.loads(page.evaluate('localStorage.getItem("rov.between.v1")'))
    assert record['save'] == '2026-12-11T00:00:00Z' and record['seen'] == ['c11'], record


def run():
    with sync_playwright() as playwright:
        browser = launch(playwright, headless=True)
        page = browser.new_page(viewport={'width': 1600, 'height': 900})
        page.set_default_timeout(timeout(30000))
        errors = []
        page.on('pageerror', lambda error: errors.append(str(error)))
        page.goto(f'{http_base()}/?menu=main&quality=performance&nointro&ws={ws_base()}')
        page.wait_for_function('window.__menu?.ready && window.__between', timeout=timeout(90000))
        open_main(page)
        assert page.locator(PLAYER).count() == 0

        play(page, 'p1')
        wait_line(page, 'P1-103')
        assert '周楷' in dataset(page, 'speaker')
        assert '線從右邊進來' in dataset(page, 'words')
        assert dataset(page, 'scene') == 'deck'
        started = time.monotonic()
        skip(page)
        assert time.monotonic() - started < timeout(5000) / 1000
        assert seen(page) == ['p1'], seen(page)

        play(page, 'p3')
        assert dataset(page, 'scene') == 'phone'
        assert dataset(page, 'voice-filter') == 'dry'
        page.keyboard.press('Escape')
        gone(page)

        play(page, 'c14')
        page.evaluate('() => window.__between.skip()')
        gone(page)

        play(page, 'k1-news')
        wait_line(page, 'K1-N01')
        assert '霧汀邦' in dataset(page, 'words') and '序岬國' in dataset(page, 'words')
        skip(page)

        # One fragment runs out on its own: it closes and is marked seen without a press.
        play(page, 'p2')
        gone(page, wait=60000)
        assert 'p2' in seen(page), seen(page)
        skip(page)  # nothing left to skip: must not fail

        page.click('#entry-story')
        wait_screen(page, 'story')
        page.click('#journal-tab-log')
        page.wait_for_selector('[data-between-replay="p1"]')
        page.wait_for_selector('[data-between-replay="k1-news"]')
        shot(page, 'story-log')
        page.click('[data-between-replay="p1"]')
        page.wait_for_selector(f'{PLAYER}[data-beat="p1"]', timeout=timeout(30000))
        skip(page)

        # The season card ends on "to be continued" by itself; a skip pressed after that must still pass.
        play(page, 'c23')
        page.wait_for_function('document.querySelector("#cinematicPlayer")?.dataset.scene === "card"',
                               timeout=timeout(60000))
        gone(page, wait=30000)
        skip(page)

        check_once_per_save(page)

        page.goto(f'{http_base()}/?menu=main&quality=performance&nointro&lang=en&ws={ws_base()}')
        page.wait_for_function('window.__menu?.ready && window.__between', timeout=timeout(90000))
        open_main(page)
        play(page, 'p1')
        wait_line(page, 'P1-103')
        assert 'Zhou Kai' in dataset(page, 'speaker')
        assert 'Line came in from the right' in dataset(page, 'words')
        skip(page)
        assert not errors, errors
        browser.close()
    print('Between-mission smoke passed:', OUT)


if __name__ == '__main__':
    run()
