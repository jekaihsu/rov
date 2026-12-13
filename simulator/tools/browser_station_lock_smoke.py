"""Exercise inspection hold via the viewer's real settings, keyboard, simulated gamepad, transport and simulator telemetry."""
from time import time_ns

from playwright.sync_api import sync_playwright

from _browser import http_base, launch, timeout, ws_base


def run(page):
    page.set_default_timeout(timeout(30000))
    url = f'{http_base(8092)}/?ws={ws_base(8792)}&room=station{time_ns()}'
    page.add_init_script("""const pad = {id:'Training pad', index:0, mapping:'standard', connected:true,
      axes:[0,0,0,0], buttons:Array.from({length:17}, () => ({pressed:false, touched:false, value:0})),
      get timestamp() { return performance.now(); }};
      window.pad = pad;
      Object.defineProperty(navigator, 'getGamepads', {value:() => [pad, null, null, null]});
    """)
    page.goto(url + '&play=1&nointro&fidelity=real&quality=performance&lang=zh-Hant')
    page.wait_for_function('window.__viewer?.S?.assist?.station_lock_supported === true', timeout=timeout(120000))
    page.evaluate('window.__skipRender = true')
    page.wait_for_function('document.querySelector("#flightAssistStatus")')
    box = page.locator('#engineering [data-fidelity-item="stationLock"] input')
    assert not box.is_checked()
    assert page.evaluate('window.__viewer.S.assist.station_lock') == 'off'
    page.keyboard.press('Tab')
    box.check()
    page.locator('#engineering > button').first.click()
    page.wait_for_function('window.__viewer.S.rc.station_lock === true')
    page.wait_for_function('document.querySelector("#flightAssistStatus").title.length > 0')
    assert not page.locator('#recoveryPanel[open]').count()
    print('PASS: operator toggle sent to simulator.', flush=True)
    if page.evaluate('window.__viewer.S.locked'):
        page.keyboard.press('Space')
    page.wait_for_function('!window.__viewer.S.locked')
    print('PASS: unlocked.', flush=True)
    try:
        page.keyboard.down('ArrowUp')
        page.wait_for_function("""() => {
          const {rc, assist} = window.__viewer.S;
          return rc.right_ud > 1500 && assist.level === 0 && assist.station_lock === 'pilot'
              && document.querySelector('#flightAssistStatus').textContent.includes('手動推進');
        }""")
    finally:
        page.keyboard.up('ArrowUp')
    page.wait_for_function("""() => {
      const {rc, assist} = window.__viewer.S;
      return rc.right_ud === 1500 && assist.level === 0 && assist.station_lock === 'holding'
          && document.querySelector('#flightAssistStatus').textContent === 'DVL 定位控制中';
    }""")
    assert page.locator('#flightAssistStatus').is_visible()
    # Move the physical-layout right stick, then release it slightly off center inside the dead zone.
    page.evaluate("window.pad.axes[3] = -0.8")
    page.wait_for_function("""() => {
      const {rc, assist} = window.__viewer.S;
      return rc.right_ud > 1600 && assist.station_lock === 'pilot';
    }""")
    page.evaluate("window.pad.axes[3] = -0.01")
    page.wait_for_function("""() => {
      const {rc, assist} = window.__viewer.S;
      return rc.right_ud === 1500 && assist.station_lock === 'holding';
    }""")
    print('PASS: simulated right stick, dead zone and return to station lock.', flush=True)
    page.keyboard.press('Tab')
    box.uncheck()
    page.wait_for_function("""() => {
      const {rc, assist} = window.__viewer.S;
      return rc.station_lock === false && assist.station_lock === 'off'
          && document.querySelector('#flightAssistStatus').hidden;
    }""")
    print('PASS: manual thrust, horizontal position control on release, explicit disable.')


if __name__ == '__main__':
    with sync_playwright() as playwright:
        browser = launch(playwright)
        page = browser.new_page(viewport={'width': 1600, 'height': 900})
        errors = []
        page.on('pageerror', lambda error: errors.append(str(error)))
        try:
            run(page)
        except Exception:
            print('Page errors:', errors)
            print(page.evaluate('''() => {
              const s = window.__viewer?.S;
              const status = document.querySelector('#flightAssistStatus');
              return {rc: s?.rc, locked: s?.locked, assist: s?.assist, status: status?.textContent,
                dvl: s?.sensors?.dvl, focus: document.activeElement?.id};
            }'''))
            raise
        finally:
            browser.close()
        assert not errors, errors
