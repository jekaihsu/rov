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
  return {beat:s.campaign.node?.id, status:s.campaign.status, t:s.t, p:s.pos, yaw:s.euler[2],
          locked:s.locked, hold:s.keep_depth, target:s.campaign.node?.target, photos:s.photos,
          accepted:s.campaign.accepted};
}"""

RECORD_BEATS = """() => {
  const root = document.querySelector('#prologue');
  window.__prologueBeats = [root.dataset.beat];
  new MutationObserver(function record() {
    const beats = window.__prologueBeats;
    if (beats[beats.length - 1] !== root.dataset.beat) beats.push(root.dataset.beat);
    // The report card is short. Keep its words: the radio line is set in the same step as the beat.
    if (root.dataset.beat === 'report') window.__prologueReport = root.querySelector('.cold-open-words').textContent;
  }).observe(root, {attributes: true, attributeFilter: ['data-beat']});
  // The licence award and the chapter card are DOM overlays: record each one that reaches the page.
  window.__prologueCards = [];
  new MutationObserver(function cards(changes) {
    for (const change of changes) {
      for (const node of change.addedNodes) {
        if (node.classList?.contains('brand-licence-award')) window.__prologueCards.push('licence');
        if (node.classList?.contains('brand-card-overlay')) window.__prologueCards.push(node.dataset.card || 'card');
      }
    }
  }).observe(document.body, {childList: true});
}"""


def assert_not_dark(path):
    """A card frame must show the card: not a black or nearly black page."""
    from PIL import Image, ImageStat
    stats = ImageStat.Stat(Image.open(path).convert('L'))
    mean, spread = stats.mean[0], stats.stddev[0]
    assert mean > CARD_MIN_MEAN and spread > CARD_MIN_SPREAD, (path.name, round(mean, 1), round(spread, 1))


def pause(page, paused):
    """Hold the host's clock (vehicle and beat timers) while a slow software render is captured."""
    page.evaluate('''(value) => {
      window.__viewer.send({type: "pause", value});
      // The pause is the smoke's, not the story's: keep its badge out of the frame.
      document.getElementById('hPaused')?.style.setProperty('visibility', value ? 'hidden' : '');
    }''', paused)


def capture(page, path):
    start = time.monotonic()
    # One software frame at 1600x900 can take over a second on a loaded machine; without the pause a short beat
    # ends, or the vehicle drifts, before its own frame is drawn.
    pause(page, True)
    skip_render(page, False)
    page.evaluate('new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done)))')
    page.screenshot(path=str(path), type='jpeg', quality=82, timeout=timeout(30000))
    skip_render(page)
    pause(page, False)
    print(f'   captured {path.name} in {time.monotonic() - start:.1f} s', flush=True)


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

# Card beats and the overlay each must show. A captured card frame must have a mean grey above CARD_MIN_MEAN and a
# spread above CARD_MIN_SPREAD (0-255): a black or fading-in card fails.
CARDS = {'licence': '.brand-licence-award:not(.leaving)', 'harbor': '.brand-card-overlay:not(.leaving)'}
CARD_MIN_MEAN = 30
CARD_MIN_SPREAD = 20
# Time the underwater part of the establishing shot settles after the cut before it is captured.
UNDER_SETTLE_MS = 1200
UNDER_AT_S = 6.2
ESTABLISH_AGE = """() => {
  const s = window.__viewer.S;
  return s.campaign.node?.id === 'establish' ? s.t - s.campaign.beat_since : -1;
}"""
EXPECTED = tuple('black establish unlock descend approach coast hold trim A B C report ais licence harbor'.split())
FLIGHT_BEATS = ('descend', 'approach', 'coast', 'hold', 'trim', 'A', 'B', 'C')
# Depth hold is taught in the hold beat. From then on the pilot keeps it on.
HOLD_BEATS = ('hold', 'trim', 'A', 'B', 'C')
# Photo stations sit this far short of each landmark, facing it (qysim/harbor_shallows.py), so the landmark is
# centred. The shutter only counts from at least 2 m short along the launch-lane bearing (campaign/beats.py).
STATION_M = 2.6
# Number plate on pile 2 (qysim/harbor_shallows.py PILE_2_FACE): the hold and trim beats keep it centred.
PILE_2_FACE = (5.3, 0.0, 2.8)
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
    # The host only asks for a radial stand-off and a centred landmark. Near the station, stop flying and just face
    # the landmark, so a current cannot keep the bot chasing the exact point.
    in_band = 2.1 <= stand_off <= 3.4 and math.hypot(to_north, to_east) < 1.1
    travel = not in_band and math.hypot(to_north, to_east) > .55
    face = math.atan2(east, north)
    # A station behind the landmark-facing heading is reached in reverse, keeping the landmark in view.
    back = travel and math.cos(math.atan2(to_east, to_north) - face) < -.5
    bearing = math.atan2(to_east, to_north) if travel and not back else face
    error = (math.degrees(bearing) - state['yaw'] + 540) % 360 - 180
    # Lead the turn by the measured yaw rate. A held key at every sample overshoots by tens of degrees.
    rate = state.get('rate', 0)
    lead = error - rate * .8
    want = set()
    if abs(lead) > 6:
        want.add(keys['yaw'][int(lead < 0)])
    if travel and abs(error) < 25:
        want.add(keys['surge'][int(back)])
    if abs(down) > .35:
        want.add(keys['heave'][int(down > 0)])
    framed = not travel and abs(error) < 9 and abs(rate) < 5 and stand_off >= 2.1 and abs(down) < .5
    return want, 'photo' if framed else None


def yaw_rate(previous, state):
    """Degrees per second of host time between two samples; zero across a gap or a paused host."""
    if not previous or not 0 < state['t'] - previous['t'] < 1.5:
        return previous.get('rate', 0) if previous else 0
    turn = (state['yaw'] - previous['yaw'] + 540) % 360 - 180
    return turn / (state['t'] - previous['t'])


def pile_keys(state, keys):
    """Keys that hold the pile 2 station at the current depth, facing the number plate."""
    return station_keys({**state, 'target': [*PILE_2_FACE[:2], state['p'][2]]}, keys)[0]


def speed(previous, state):
    """Horizontal ground speed in m/s between two samples; the last value across a gap."""
    if not previous or not 0 < state['t'] - previous['t'] < 1.5:
        return previous.get('speed', 0) if previous else 0
    moved = math.hypot(state['p'][0] - previous['p'][0], state['p'][1] - previous['p'][1])
    return moved / (state['t'] - previous['t'])


def play_prologue(page, shots=None, keys=None):
    keys = keys or flight_keys(page)
    page.wait_for_function('document.querySelector("#prologue")?.dataset.beat', polling=30, timeout=timeout(90000))
    page.evaluate(RECORD_BEATS)
    skip_render(page)
    frames = []
    seen = []
    held = set()
    previous = None
    entered = time.monotonic()
    last_press = 0
    last_report = 0
    under = None
    report_frame = None
    deadline = time.monotonic() + timeout(420000) / 1000
    while time.monotonic() < deadline:
        state = page.evaluate(STATE)
        state['rate'] = yaw_rate(previous, state)
        state['speed'] = speed(previous, state)
        previous = state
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
                if beat in CARDS:
                    # The licence award and the chapter card leave on the page clock (8 s and 3.5 s), which a slow
                    # canvas render can outlast. Take the DOM card as soon as it is up, its entry animation finished.
                    page.wait_for_selector(CARDS[beat], state='visible', timeout=timeout(5000))
                    page.screenshot(path=str(path), type='jpeg', quality=82, animations='disabled',
                                    timeout=timeout(30000))
                    assert_not_dark(path)
                elif beat == 'black':
                    # The black card is DOM over the canvas: no frame needs drawing, and the establishing shot after it
                    # is short.
                    page.screenshot(path=str(path), type='jpeg', quality=82, timeout=timeout(30000))
                elif beat in ('establish', 'ais'):
                    # Live frames so the scripted shot and the letterbox settle, but not so many that a slow machine
                    # misses the shot.
                    skip_render(page, False)
                    page.wait_for_timeout(300)
                    capture(page, path)
                    skip_render(page)
                else:
                    page.wait_for_timeout(450)
                    capture(page, path)
                frames.append((path, beat))
            entered = time.monotonic()
        if shots and beat == 'establish' and not under and page.evaluate(ESTABLISH_AGE) >= UNDER_AT_S:
            # The establishing shot cuts below the surface at 55 % of its 10 s. Hold the host (and so the shot, which
            # never runs ahead of it) just after the cut, then draw it.
            pause(page, True)
            page.wait_for_timeout(UNDER_SETTLE_MS)
            under = shots / '02b-establish-under.jpg'
            capture(page, under)
            frames.append((under, 'establish (under)'))
        if time.monotonic() - last_report > 5:
            last_report = time.monotonic()
            print('  ', beat, [round(v, 2) for v in state['p']], 'locked' if state['locked'] else 'armed',
                  'hold' if state['hold'] else '', 'photos', state['photos'], 'accepted', state['accepted'], flush=True)
        # A captured or stalled page can outlast the RC worker's hold, and the failsafe locks the motors. Re-arm.
        if beat == 'unlock' or beat in FLIGHT_BEATS and state['locked']:
            if state['locked']:
                tap = 'lock'
        elif beat == 'hold' and not state['hold'] and time.monotonic() - entered < 8 and pile_keys(state, keys):
            # Back off the drift toward pile 2 first, then engage depth hold.
            want = pile_keys(state, keys)
        elif beat in HOLD_BEATS and not state['hold']:
            tap = 'depth'
        elif beat == 'descend':
            want.add(keys['heave'][1])
        elif beat == 'approach':
            # Creep in. A fast run would carry the vehicle onto the pile once the pilot lets go in the coast beat.
            if state['speed'] < .2:
                want.add(keys['surge'][0])
            if state['p'][2] < 3.8:
                want.add(keys['heave'][1])
        elif beat in ('hold', 'trim'):
            # With depth hold on, trim back off the drift with small pushes and keep pile 2 centred.
            want = pile_keys(state, keys)
        elif state['target']:
            want, tap = station_keys(state, keys)
        for key in held - want:
            page.keyboard.up(key)
        for key in want - held:
            page.keyboard.down(key)
        held = want
        if tap and time.monotonic() - last_press > 1:
            if tap == 'photo':
                # Taking the picture stalls the page, and the RC worker repeats the last packet meanwhile. Centre
                # the sticks first, or a held turn key keeps turning the vehicle off the landmark.
                held = release(page, held)
                page.wait_for_timeout(200)
            if tap:
                # Hold the key like a person would, so the press reaches the RC worker as a held button.
                page.keyboard.press(keys[tap], delay=250 if tap == 'photo' else 0)
                last_press = time.monotonic()
                if tap == 'photo':
                    # The viewer renders the picture before the host records the pose. Hold still until it lands.
                    before = state['photos']
                    settle = time.monotonic() + timeout(8000) / 1000
                    while state['photos'] == before and state['beat'] == beat and time.monotonic() < settle:
                        page.wait_for_timeout(150)
                        state = page.evaluate(STATE)
                    print('   shutter', beat, [round(v, 2) for v in state['p']], round(state['yaw']),
                          'photos', state['photos'], 'accepted', state['accepted'], flush=True)
                    if shots and state['photos'] > before and state['beat'] == 'report':
                        # The last photo moves straight on to the short report beat. Its card is DOM over the last
                        # frame, so take it before the slow documentation render below can outlast it.
                        report = shots / f'{EXPECTED.index("report") + 1:02}-report.jpg'
                        page.screenshot(path=str(report), type='jpeg', quality=82, timeout=timeout(30000))
                        seen.append('report')
                        report_frame = (report, 'report')
                    if shots and state['photos'] > before:
                        # Document what the shutter saw: the sticks are still centred. A retry overwrites the frame.
                        path = shots / f'{EXPECTED.index(beat) + 1:02}-{beat}.jpg'
                        capture(page, path)
                        if not any(name == beat for _, name in frames):
                            frames.append((path, beat))
                    if report_frame and not any(name == 'report' for _, name in frames):
                        frames.append(report_frame)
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
    words = page.evaluate('window.__prologueReport')
    assert '3/3' in words, words
    cards = page.evaluate('window.__prologueCards')
    assert 'licence' in cards and 'harbor' in cards, cards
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
