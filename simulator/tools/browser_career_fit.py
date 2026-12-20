"""Compare the three fitting choices on a disposable profile and verify that the dive uses the selected tool."""
import json
from pathlib import Path
import time

from playwright.sync_api import sync_playwright

from _browser import http_base, launch, timeout, ws_base
from _menu import wait_ready, wait_screen, wait_title_card_gone

OUT = Path(__file__).resolve().parents[2] / 'docs/design/cable-operations/gear'
PROFILE = {
    'version': 1, 'licence': 'grade2', 'money': 2399, 'contracts': {'p0_induction': {'completed': 1}},
    'owned': ['cp_probe', 'laser_scaler', 'ut_gauge', 'imaging_sonar', 'gripper'],
}


def capture(page, name):
    page.wait_for_timeout(1350)
    page.mouse.move(1599, 501)
    page.screenshot(path=str(OUT / f'{name}.jpg'), quality=92, timeout=timeout(90000))
    print('Captured', name, flush=True)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    url = (f'{http_base()}/?ws={ws_base()}&room=fit{time.time_ns()}&quality=performance&fidelity=assisted'
           '&assets=generic&menu=board&tab=prologue&nointro=1')
    errors = []
    with sync_playwright() as playwright:
        browser = launch(playwright, headless=True)
        page = browser.new_page(viewport={'width': 1600, 'height': 900}, reduced_motion='reduce')
        page.set_default_timeout(timeout(90000))
        profile = json.dumps(PROFILE)
        page.add_init_script(f"""
          if (!localStorage.getItem('rov.career.v1')) localStorage.setItem('rov.career.v1', JSON.stringify({profile}));
          localStorage.setItem('rov.intro.seen.v1', '1');
        """)
        page.on('pageerror', lambda error: errors.append(str(error)))
        page.on('response', lambda r: errors.append((r.status, r.url)) if r.status >= 400 else None)
        page.goto(url)
        wait_ready(page)
        wait_screen(page, 'board')
        page.click('#board-tab-prologue')
        page.click('[data-contract="p1_pool_checkout"]')
        wait_screen(page, 'contract')
        wait_ready(page)
        capture(page, 'bare')
        page.click('#contractTool')
        page.click('#contractMarking')
        capture(page, 'lasers')
        page.click('#contractTool')
        capture(page, 'sonar')
        page.click('#contractAccept')
        page.wait_for_function('window.__career?.contract?.id==="p1_pool_checkout" && window.__viewer?.S')
        page.wait_for_function('!!window.__viewer.scene.getObjectByName("Inspection tools")')
        kit = page.evaluate('JSON.parse(localStorage.getItem("rov.career.v1")).activeDive.equipment')
        assert kit == ['imaging_sonar'], kit
        wait_title_card_gone(page)
        page.wait_for_function('document.querySelector("#scoreState").textContent.includes(__career.contract.title)')
        page.evaluate('window.__viewer.setCam("chase")')
        capture(page, 'dive')
        browser.close()
    assert not errors, errors
    print('browser_career_fit PASS')


if __name__ == '__main__':
    main()
