"""Open paid jobs from the retail story journal with a gamepad, without access to internal tools."""
import json
from pathlib import Path

from playwright.sync_api import sync_playwright

from _browser import http_base, launch, timeout, ws_base
from _menu import open_main, wait_screen
from browser_main_menu_r8 import choose_entry
from browser_playstation_smoke import CROSS, DOWN, FAKE_PAD, L1, LEFT, PROFILES, press, wait_focus

OUT = Path(__file__).resolve().parents[1] / 'output' / 'paid-practice'
SAVE = {
    'version': 1,
    'money': 1300,
    'contracts': {'shift_pool_trim': {'completed': 1, 'best': 100, 'attempts': 1, 'medal': 'gold'}},
    'logbook': [{'id': 'pool', 'contract': 'shift_pool_trim', 'pay': 1300, 'outcome': 'complete'}],
}


def run():
    OUT.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as playwright:
        browser = launch(playwright)
        page = browser.new_page(viewport={'width': 1600, 'height': 900})
        page.set_default_timeout(timeout(30000))
        errors = []
        page.on('pageerror', lambda error: errors.append(str(error)))
        page.add_init_script('window.rovDesktop = {edition: "steam", rememberModel() {}}')
        page.add_init_script(f"localStorage.setItem('rov.career.v1', JSON.stringify({json.dumps(SAVE)}))")
        page.add_init_script(FAKE_PAD + '\nwindow.__setPs(' + json.dumps(PROFILES['dualsense_standard']) + ');')
        page.goto(f'{http_base()}/?ws={ws_base()}&quality=performance&menu=main&assets=generic')
        open_main(page)
        assert page.locator('#boardPractice').count() == 0
        choose_entry(page, 'story')
        wait_screen(page, 'story')
        page.wait_for_function('document.activeElement?.dataset?.order === "p0_induction"')
        press(page, L1)
        wait_focus(page, 'journal-tab-log')
        press(page, L1)
        wait_focus(page, 'journal-tab-shifts')
        tab = page.locator('[data-pane="shifts"]')
        assert tab.locator('.field-order').count() == 4
        assert tab.locator('[aria-disabled=true]').count() == 2
        assert '750' in tab.locator('[data-order=shift_pool_trim]').inner_text()
        assert '1,400' in tab.locator('[data-order=shift_pile_plate]').inner_text()
        assert tab.locator('[data-autofocus]').get_attribute('data-order') == 'shift_pile_plate'
        page.wait_for_timeout(900)
        page.screenshot(path=str(OUT / 'journal.jpg'), type='jpeg', quality=87)
        press(page, DOWN)
        assert page.evaluate('document.activeElement.dataset.order') == 'shift_pile_plate'
        press(page, LEFT)
        assert page.evaluate('document.activeElement.dataset.order') == 'shift_pool_trim'
        press(page, CROSS)
        wait_screen(page, 'contract')
        assert '750' in page.locator('.career-detail .bp-stats').inner_text()
        assert not errors, errors
        browser.close()
    print('Retail journal PASS')


if __name__ == '__main__':
    run()
