"""Between-job fragments: deck, message, log, blank identification, outage and bulletin.

Opens the launch menu, plays the stills through window.__between, skips each one, and checks
that a seen fragment can be replayed from the story log. Screenshots land in
docs/design/between-missions-y6/.
"""
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

from _browser import http_base, launch, timeout, ws_base
from _menu import open_main, wait_screen

OUT = Path(__file__).resolve().parents[2] / 'docs' / 'design' / 'between-missions-y6'
OUT.mkdir(parents=True, exist_ok=True)


def shot(page, name):
    page.screenshot(path=str(OUT / f'{name}.jpg'), type='jpeg', quality=80)


def play(page, beat_id):
    # Discard the cancel function. Returning it from evaluate makes the driver call it.
    page.evaluate('(id) => { window.__between.play(id); }', beat_id)
    page.wait_for_selector(f'#betweenMission[data-beat="{beat_id}"]', timeout=timeout(10000))


def skip(page):
    page.locator('#betweenSkip').click()
    page.wait_for_selector('#betweenMission', state='detached', timeout=timeout(5000))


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
        assert page.locator('#betweenMission').count() == 0

        play(page, 'p1')
        page.wait_for_selector('[data-voice-line="P1-103"]')
        assert '周楷' in page.locator('.cold-open-speaker').inner_text()
        assert '線從右邊進來' in page.locator('.cold-open-words').inner_text()
        assert page.locator('#betweenMission').get_attribute('data-scene') == 'deck'
        shot(page, 'deck-dialogue')
        started = time.monotonic()
        skip(page)
        assert time.monotonic() - started < 3
        assert page.evaluate('window.__between && true')
        seen = page.evaluate('JSON.parse(localStorage.getItem("rov.between.v1")).seen')
        assert seen == ['p1'], seen

        play(page, 'p3')
        page.wait_for_selector('#betweenMission[data-scene="phone"]')
        assert page.locator('#betweenMission').get_attribute('data-voice-filter') == 'dry'
        shot(page, 'sms')
        page.wait_for_selector('#betweenMission[data-scene="ais"]', timeout=timeout(20000))
        assert '（空白）' in page.locator('.between-form-value').inner_text()
        shot(page, 'unknown-vessel')
        skip(page)

        play(page, 'c12')
        page.wait_for_selector('#betweenMission[data-scene="log"]')
        shot(page, 'work-log')
        page.keyboard.press('Escape')
        page.wait_for_selector('#betweenMission', state='detached', timeout=timeout(5000))

        play(page, 'c14')
        page.wait_for_selector('#betweenMission[data-scene="news"]', timeout=timeout(25000))
        assert '港裡又斷線了' in page.locator('.between-news-line').inner_text()
        shot(page, 'outage')
        skip(page)

        play(page, 'k1-news')
        page.wait_for_selector('[data-voice-line="K1-N01"]', timeout=timeout(12000))
        assert '汐頁台' in page.locator('.between-station').inner_text()
        assert '序岬國' in page.locator('.between-news-line').inner_text()
        assert '霧汀邦' in page.locator('.between-news-line').inner_text()
        shot(page, 'news')
        skip(page)

        play(page, 'c23')
        page.wait_for_selector('#betweenMission[data-scene="card"]', timeout=timeout(25000))
        shot(page, 'season-card')
        skip(page)

        page.click('#entry-story')
        wait_screen(page, 'story')
        page.click('#journal-tab-log')
        page.wait_for_selector('[data-between-replay="p1"]')
        page.wait_for_selector('[data-between-replay="k1-news"]')
        shot(page, 'story-log')
        page.click('[data-between-replay="p1"]')
        page.wait_for_selector('[data-voice-line="P1-103"]')
        assert '周楷' in page.locator('.cold-open-speaker').inner_text()
        shot(page, 'log-replay')
        skip(page)

        page.goto(f'{http_base()}/?menu=main&quality=performance&nointro&lang=en&ws={ws_base()}')
        page.wait_for_function('window.__menu?.ready && window.__between', timeout=timeout(90000))
        open_main(page)
        play(page, 'p1')
        page.wait_for_selector('[data-voice-line="P1-103"]')
        assert 'Zhou Kai' in page.locator('.cold-open-speaker').inner_text()
        assert 'Line came in from the right' in page.locator('.cold-open-words').inner_text()
        shot(page, 'deck-dialogue-en')
        skip(page)
        assert not errors, errors
        browser.close()
    print('Between-mission smoke passed:', OUT)


if __name__ == '__main__':
    run()
