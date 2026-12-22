"""Open Lin's envelope on a disposable, replay-eligible career and check the resulting paper trail."""
import argparse
import json
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

from _browser import http_base, launch, timeout, ws_base
from _menu import wait_ready, wait_screen

PROFILE = {
    'version': 1,
    'licence': 'senior',
    'hours': {'real_s': 36000},
    'money': 4160,
    'contracts': {key: {'completed': 1} for key in (
        'c3_window', 'c3_handoff', 'c4_negative', 'c4_perimeter', 'c5_suspend',
    )},
    'logbook': [{
        'id': 'wind-report', 'site': 'wind_shadow', 'contract': 'c3_handoff', 'outcome': 'complete',
        'score': 100, 'pay': 4160,
        'deliverables': [{'id': 'brace', 'done': True, 'capturePose': [11.9, 244, 0]}],
    }],
}


def capture(page, out, name):
    page.mouse.move(1599, 501)
    page.screenshot(path=str(out / f'case-{name}.jpg'), quality=90)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, default=Path(__file__).resolve().parents[1] / 'output/case-notes')
    out = parser.parse_args().out
    out.mkdir(parents=True, exist_ok=True)
    url = (f'{http_base()}/?ws={ws_base()}&room=case{time.time_ns()}&quality=performance'
           '&assets=generic&menu=board&tab=ch5&lang=zh-Hant&nointro=1')
    errors = []
    with sync_playwright() as playwright:
        browser = launch(playwright)
        page = browser.new_page(viewport={'width': 1600, 'height': 900}, reduced_motion='reduce')
        page.set_default_timeout(timeout(30000))
        page.add_init_script(f"""
          localStorage.setItem('rov.career.v1', JSON.stringify({json.dumps(PROFILE)}));
          localStorage.setItem('rov.intro.seen.v1', '1');
        """)

        def report_error(error):
            print(f'Page error: {error}', flush=True)
            errors.append(str(error))

        page.on('pageerror', report_error)
        page.goto(url)
        wait_ready(page)
        wait_screen(page, 'board')
        page.click('#board-tab-ch5')
        page.click('[data-contract="c5_suspend"]')
        wait_screen(page, 'contract')
        wait_ready(page)
        before = page.evaluate('localStorage.getItem("rov.career.v1")')
        pay = page.locator('.career-detail .bp-stat-value').last
        assert '21,000' in pay.inner_text(), pay.inner_text()
        page.click('#contractDetails')
        assert '75%' in page.locator('dialog[open]').inner_text()
        page.keyboard.press('Escape')
        page.locator('dialog[open]').wait_for(state='hidden')
        capture(page, out, 'order')
        page.locator('#contractCaseNotes').press('Enter')
        file = page.locator('#contractCaseFile')
        file.wait_for(state='visible')
        assert 'W-0828' in file.inner_text() and '偷偷' not in file.text_content()
        capture(page, out, 'copy')
        page.locator('#contractCaseCompare').press('Enter')
        page.wait_for_function('document.activeElement?.textContent.includes("風場原件")')
        lines = file.inner_text()
        for text in ['11.9 m', '4,160', '偷偷', '才明白']:
            assert text in lines, lines
        assert file.locator('#contractCaseCompare').count() == 0
        capture(page, out, 'original')
        page.keyboard.press('Escape')
        file.wait_for(state='hidden')
        assert page.evaluate('document.activeElement.id') == 'contractCaseNotes'
        assert page.evaluate('localStorage.getItem("rov.career.v1")') == before
        page.click('#contractBack')
        wait_screen(page, 'board')
        assert '偷偷' not in file.text_content()
        browser.close()
    assert not errors, errors
    print('browser_career_case_notes PASS')


if __name__ == '__main__':
    main()
