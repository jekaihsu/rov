"""Fly the harbour shallows prologue with real keyboard bindings. Capture the watch and its three survey photos."""
import math
import time
from pathlib import Path

from playwright.sync_api import sync_playwright
from _browser import http_base, launch, skip_render, timeout, ws_base
from browser_cold_open_smoke import contact_sheet

OUT = Path(__file__).resolve().parents[1] / 'output' / 'prologue-harbor'
DOCS = Path(__file__).resolve().parents[2] / 'docs' / 'design' / 'prologue-harbor'
STATE = """() => {
  const s = window.__viewer.S;
  return {beat:s.campaign.node?.id, status:s.campaign.status, p:s.pos, yaw:s.euler[2],
          locked:s.locked, hold:s.keep_depth, target:s.campaign.node?.target};
}"""

RECORD_BEATS = """() => {
  const root = document.querySelector('#prologue');
  window.__prologueBeats = [root.dataset.beat];
  new MutationObserver(function record() {
    const beats = window.__prologueBeats;
    if (beats[beats.length - 1] !== root.dataset.beat) beats.push(root.dataset.beat);
  }).observe(root, {attributes: true, attributeFilter: ['data-beat']});
}"""


def capture(page, path):
    skip_render(page, False)
    page.evaluate('new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done)))')
    page.screenshot(path=str(path), type='jpeg', quality=82, timeout=timeout(30000))
    skip_render(page)


def release(page, held):
    for key in held:
        page.keyboard.up(key)
    return set()


def flight_keys(page):
    return page.evaluate("""async () => {
      const {currentKeyRows, currentOperationMode} = await import('/input/keyboard_layout.js');
      const {axisChannel} = await import('/input/bindings.js');
      const rows = currentKeyRows();
      const pairs = {};
      for (const axis of ['surge','yaw','heave']) {
        const d = axisChannel(axis,currentOperationMode());
        const own = rows.find(r => r.action === axis && r.keys.length === 2);
        const pair = [...(own || rows.find(r => r.action === d.channel)).keys];
        pairs[axis] = !own && d.sign < 0 ? pair.reverse() : pair;
      }
      for (const id of ['lock','depth','photo']) pairs[id] = rows.find(r => r.action === id).keys[0];
      return pairs;
    }""")

EXPECTED = tuple('black establish unlock descend approach coast hold trim A B C report ais licence harbor'.split())
FLIGHT_BEATS = ('descend', 'approach', 'coast', 'hold', 'trim', 'A', 'B', 'C')
# Depth hold is taught in the hold beat. From then on the pilot keeps it on.
HOLD_BEATS = ('hold', 'trim', 'A', 'B', 'C')
# Photo stations sit this far short of each landmark, facing it (qysim/harbor_shallows.py), so the landmark is
# centred. The shutter only counts from at least 2 m short along the launch-lane bearing (campaign/beats.py).
STATION_M = 2.6
# Hold the camera half a metre over the crab pot lid rather than at the bed.
FLOOR_DEPTH = 5.1


def station_keys(state, keys):
    """Fly to the photo station on the launch-lane bearing, face the landmark, match depth, press the shutter."""
    target = state['target']
    pos = state['p']
    radial = math.hypot(target[0], target[1])
    station = [target[0] - STATION_M * target[0] / radial, target[1] - STATION_M * target[1] / radial]
    to_north = station[0] - pos[0]
    to_east = station[1] - pos[1]
    north = target[0] - pos[0]
    east = target[1] - pos[1]
    down = min(target[2], FLOOR_DEPTH) - pos[2]
    stand_off = (north * target[0] + east * target[1]) / radial
    # The host only asks for a radial stand-off and a centred landmark, not the exact station. Once in that band,
    # stop flying and just face the landmark, so a current cannot keep the bot chasing the station point.
    in_band = 2.1 <= stand_off <= 5 and math.hypot(north, east) < 5.5
    travel = not in_band and math.hypot(to_north, to_east) > .55
    bearing = math.atan2(to_east, to_north) if travel else math.atan2(east, north)
    error = (math.degrees(bearing) - state['yaw'] + 540) % 360 - 180
    want = set()
    if abs(error) > 8:
        want.add(keys['yaw'][int(error < 0)])
    if travel and abs(error) < 25:
        want.add(keys['surge'][0])
    if abs(down) > .35:
        want.add(keys['heave'][int(down > 0)])
    framed = not travel and abs(error) < 9 and stand_off >= 2.1 and abs(down) < .5
    return want, 'photo' if framed else None


def play_prologue(page, shots=None, keys=None):
    keys = keys or flight_keys(page)
    page.wait_for_function('document.querySelector("#prologue")?.dataset.beat', polling=30, timeout=timeout(90000))
    page.evaluate(RECORD_BEATS)
    skip_render(page)
    frames = []
    seen = []
    held = set()
    last_press = 0
    last_report = 0
    deadline = time.monotonic() + timeout(420000) / 1000
    while time.monotonic() < deadline:
        state = page.evaluate(STATE)
        if state['status'] == 'completed':
            break
        beat = state['beat']
        want = set()
        tap = None
        if beat not in seen:
            seen.append(beat)
            print(beat, state['p'], flush=True)
            if beat == 'unlock' and state['locked']:
                # Arm first: the vehicle is slightly buoyant and should not rise while the frame is captured.
                page.keyboard.press(keys['lock'])
                last_press = time.monotonic()
            if shots and beat not in ('A', 'B', 'C'):
                # A slow capture must not leave a stick held: the vehicle would spin or run on while the page waits.
                held = release(page, held)
                path = shots / f'{EXPECTED.index(beat) + 1:02}-{beat}.jpg'
                if beat == 'black':
                    # The black card is DOM over the canvas: no frame needs drawing, and the short establishing
                    # shot that follows must not be lost to a slow capture.
                    page.screenshot(path=str(path), type='jpeg', quality=82, timeout=timeout(30000))
                elif beat in ('establish', 'ais'):
                    # Live frames so the scripted shot and the letterbox settle.
                    skip_render(page, False)
                    page.wait_for_timeout(800)
                    capture(page, path)
                    skip_render(page)
                else:
                    page.wait_for_timeout(450)
                    capture(page, path)
                frames.append((path, beat))
            if beat == 'report':
                assert '3/3' in page.locator('#prologue .cold-open-words').inner_text()
        if time.monotonic() - last_report > 5:
            last_report = time.monotonic()
            print('  ', beat, [round(v, 2) for v in state['p']], 'locked' if state['locked'] else 'armed',
                  'hold' if state['hold'] else '', flush=True)
        # A captured or stalled page can outlast the RC worker's hold, and the failsafe locks the motors. Re-arm.
        if beat == 'unlock' or beat in FLIGHT_BEATS and state['locked']:
            if state['locked']:
                tap = 'lock'
        elif beat in HOLD_BEATS and not state['hold']:
            tap = 'depth'
        elif beat == 'descend':
            want.add(keys['heave'][1])
        elif beat == 'approach':
            want.add(keys['surge'][0])
            if state['p'][2] < 3.8:
                want.add(keys['heave'][1])
        elif state['target']:
            want, tap = station_keys(state, keys)
        for key in held - want:
            page.keyboard.up(key)
        for key in want - held:
            page.keyboard.down(key)
        held = want
        if tap and time.monotonic() - last_press > 1:
            # The shutter records the pose first. The slower documentation frame follows with the sticks released.
            page.keyboard.press(keys[tap])
            last_press = time.monotonic()
            if shots and tap == 'photo' and not any(name == beat for _, name in frames):
                held = release(page, held)
                path = shots / f'{EXPECTED.index(beat) + 1:02}-{beat}.jpg'
                capture(page, path)
                frames.append((path, beat))
        page.wait_for_timeout(110)
    skip_render(page, False)
    assert state['status'] == 'completed', state
    expected = list(EXPECTED)
    # Polling can miss a short card on a loaded machine. The page records every beat it presents.
    seen = page.evaluate('window.__prologueBeats') or seen
    # The results smoke attaches after menu navigation. Only the dedicated capture must witness the first frame.
    if not shots:
        assert seen[0] in expected[:3], seen
        expected = expected[expected.index(seen[0]):]
    assert seen == expected, seen
    if shots:
        contact_sheet(frames, shots / 'contact-sheet.jpg')


def run():
    if OUT.exists():
        for stale in OUT.glob('*.jpg'):
            stale.unlink()
    OUT.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as pw:
        browser = launch(pw)
        page = browser.new_page(viewport={'width': 1600, 'height': 900})
        errors = []
        page.on('pageerror', lambda err: (errors.append(str(err)), print(err, flush=True)))
        page.goto(f'{http_base()}/?play=1&scenario=harbor_shallows&nointro&control=UAV_CHN'
                  f'&room=harbor{time.time_ns()}&quality=medium&ws={ws_base()}', wait_until='commit')
        page.wait_for_function('window.__viewer?.S?.campaign?.status === "idle"', timeout=timeout(90000))
        keys = flight_keys(page)
        skip_render(page)
        page.locator('.story-menu button').filter(has_text='序章｜見習之前').evaluate('button => button.click()')
        play_prologue(page, OUT, keys)
        assert not errors, errors
        DOCS.mkdir(parents=True, exist_ok=True)
        for path in OUT.glob('*.jpg'):
            target = DOCS / path.name
            target.write_bytes(path.read_bytes())
        browser.close()


if __name__ == '__main__':
    run()
