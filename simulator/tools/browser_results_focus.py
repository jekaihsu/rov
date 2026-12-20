"""Real results DOM and input polling without loading the 3D scene or starting a dive."""
from playwright.sync_api import sync_playwright

from _browser import http_base, launch

RIGHT = 15
FAKE_PAD = """
window.__pad = {buttons: Array(17).fill(0)};
const device = {
  id: 'Standard controller', index: 0, connected: true, mapping: 'standard',
  axes: [0, 0, 0, 0],
  get buttons() { return window.__pad.buttons.map(value => ({pressed: value > 0, value})); },
  get timestamp() { return performance.now(); },
};
Object.defineProperty(navigator, 'getGamepads', {value: () => [device]});
"""

SETUP = """async () => {
  const {installResults} = await import('./play/results.js');
  const none = () => null;
  const results = installResults({send: none, getState: none, getWorld: none, getSession: none});
  window.showOrder = () => results.show({
    kind: 'career', id: 'p1_pool_checkout', title: 'Pool', recordKey: 'focus-test',
    score: 95, medal: 'gold', success: true, rows: [], rewards: [], elapsed: 14,
  });
  // First completion while the controller database is still loading.
  window.showOrder();
  const first = document.activeElement.id;
  results.hide();
  return first;
}"""

NAVIGATE = """async button => {
  const current = () => document.activeElement.id;
  const trace = [];
  document.addEventListener('rov-run-result', () => trace.push(current()), {once: true});
  window.showOrder();
  if (button == null) {
    window.dispatchEvent(new KeyboardEvent('keydown', {code: 'ArrowRight', cancelable: true}));
  } else {
    window.__pad.buttons[button] = 1;
  }
  await new Promise(requestAnimationFrame);
  trace.push(current());
  if (button != null) window.__pad.buttons[button] = 0;
  await new Promise(requestAnimationFrame);
  trace.push(current());
  return trace;
}"""


def skip_boot(route):
    route.fulfill(content_type='text/javascript', body='')


def run():
    with sync_playwright() as runtime:
        browser = launch(runtime, headless=True)
        page = browser.new_page(viewport={'width': 1600, 'height': 900})
        page.add_init_script(FAKE_PAD)
        page.route('**/boot.js', skip_boot)
        page.goto(http_base() + '/')
        assert page.evaluate(SETUP) == 'resultsNext'
        page.wait_for_function('document.documentElement.dataset.menuInput')
        for button in (None, RIGHT):
            trace = page.evaluate(NAVIGATE, button)
            assert trace == ['resultsNext', 'resultsRetry', 'resultsRetry'], trace
            page.keyboard.press('ArrowLeft')
            assert page.evaluate('document.activeElement.id') == 'resultsNext'
            page.keyboard.press('Escape')
            assert page.locator('#resultsScreen').is_hidden()
        browser.close()
    print('Results focus passed: initial selection, first keyboard and pad samples, return and close')


if __name__ == '__main__':
    run()
