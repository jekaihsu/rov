"""New game: the cold open from a fresh profile, flown with real inputs, into the prologue.

Fresh browser profile (no stored cold-open record), launch menu, the title's 開始: a new game goes straight into the
cold open (viewer/story/cold_open.js) instead of the main menu. Checks every beat with the player's own controls:
black opening with the first radio line, the establishing shot, the handover with only depth and heading on the
HUD and one hint, flying to leg C's anode and taking the photo (stamp and praise), heading north for leg B until
the tether really snags on the anode (server physics), the tension read-out and the back-out call, backing out the
way it came until the snag lets go, the 三個月前 title card, and the prologue starting in the same tab (the YX
prologue work order). Afterwards the title's 開始 opens the main menu: the cold open plays once.

  python tools/run_browser_checks.py browser_cold_open_smoke         # keyboard, then the pad-only variant
  python tools/browser_cold_open_smoke.py --pad playstation --size 1366x768 --shots DIR

The default run does both variants (keyboard; PlayStation pad only). Screenshots of each beat go to
output/cold-open/ (or --shots), plus a contact sheet of frames taken through the run when Pillow is available.
"""
import argparse
import json
import math
import time
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from playwright.sync_api import sync_playwright

from _browser import http_base, launch, timeout, without_render, ws_base
from _menu import wait_ready

OUT = Path(__file__).resolve().parents[1] / 'output' / 'cold-open'
PADS = {
    'xbox': 'Xbox 360 Controller (STANDARD GAMEPAD Vendor: 045e Product: 028e)',
    'playstation': 'Wireless Controller (STANDARD GAMEPAD Vendor: 054c Product: 09cc)',
}
FAKE_PAD = """
window.__pad = {buttons: Array(17).fill(0), axes: [0, 0, 0, 0]};
const fakePad = {
  id: %r, index: 0, connected: true, mapping: 'standard', vibrationActuator: null,
  get axes() { return window.__pad.axes.slice(); },
  get buttons() { return window.__pad.buttons.map(value => ({pressed: value > 0.5, touched: value > 0, value})); },
  get timestamp() { return performance.now(); },
};
Object.defineProperty(navigator, 'getGamepads', {value: () => [fakePad, null, null, null], configurable: true});
"""
BEAT = '(window.__coldOpen?.debug?.().beat || "")'
STATE = '''() => {
  const s = window.__viewer?.S || {};
  const d = window.__coldOpen?.debug?.() || {};
  return {pos: s.pos, velocity: s.vel, sim_time: s.t, heading: (s.euler || [0, 0, 0])[2], locked: s.locked, latched: s.input_latched,
          tension: s.tether?.tension_rov || 0, snags: (s.tether?.snags || []).map(h => h.name),
          photos: s.photos || 0, length: s.tether?.length || 0, reel: s.tether?.reel?.mode || '',
          touching: s.tether?.snagged_on || [],
          beat: d.beat, hint: d.hint, lines: d.lines || []};
}'''
STEER_DT = 0.25
DEPTH = 12.0                 # m, the anodes' depth at the cold-open jacket (qysim/cold_open.py)
# How the pilot keeps a depth: (target m, band m it may wander before tapping the vertical control, lead s).
# With a lead the pilot lets go early, at the depth it will reach that much later (the vertical control is all or
# nothing on the keyboard and the pad's triggers: about 0.25 and 0.5 m/s, and it coasts on for about a second).
KEEP_DEPTH = (DEPTH, 0.6, 0.0)
# Leg C's 12 m anode bar spans about 11.1 to 12.8 m, its lower strap is at 12.7 m. The tether rises slowly while the
# vehicle waits (its slack lifts off), so after a long approach and payoff (a slow host) it reaches leg C from above
# the anode, and a vehicle that heads north at 11.5 m (12 m less the band) drags it over the anode's top: no snag,
# straight on to leg B. Just under the anode the tether still crosses the bar. Server physics, holding 0-150 s by the
# anode before heading north, seeds 1-3: 11.5 m missed from 60 s, 12-12.5 m at 150 s, 12.8-14 m always caught the
# bar. In the browser, transit starting at sim t = 65 s instead of the usual 30 s: 11.5 m missed with both devices,
# 13 m caught the bar with both. From about 100 s the slack lies over the C-D brace at 8 m and no depth is reliable.
# Bobbing through 12.7-13.4 m (no lead) once caught the lower strap instead, hence the lead and the tight band.
KEEP_TRANSIT = (13.0, 0.1, 1.0)
CRUISE = 0.6                 # stick deflection past the structure: 慢慢飛 (also the keyboard's default deflection)
SNAG_ANODE = 'J leg C anode 12m'
HANDS_OFF_S = 6.0            # s the snag is watched with the sticks centred before backing out
LEAD_S = 1.5                 # s of the vehicle's own way the pilot allows for when easing onto a spot


def arguments():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--shots', type=Path, default=OUT, help='screenshot directory')
    parser.add_argument('--size', default='1600x900', help='viewport WxH')
    parser.add_argument('--quality', default='performance', help='render tier of the dive (performance, medium…)')
    parser.add_argument('--pad', choices=['xbox', 'playstation', 'none', 'both'], default='both',
                        help='device to fly with; both runs the keyboard and then the PlayStation pad')
    return parser.parse_args()


class Pilot:
    """Holds the player's controls: keys from the bindings the game reports, or a fake standard pad."""

    def __init__(self, page, pad):
        self.page = page
        self.pad = pad
        self.controls = page.evaluate('window.__coldOpen.controls()')
        self.held = {}

    def axis(self, name, value):
        """value in -1..1 along the pilot axis (surge forward, yaw right)."""
        control = self.controls[name]
        if self.pad == 'none':
            keys = control['keys']
            want = keys[0] if value > 0 else keys[1] if value < 0 else None
            before = self.held.get(name)
            if before == want:
                return
            if before:
                self.page.keyboard.up(before)
            if want:
                self.page.keyboard.down(want)
            self.held[name] = want
            return
        source = control['pad']
        if isinstance(source, list):
            # A pair of buttons (heave on the triggers): [positive, negative].
            positive, negative = (int(str(entry).lstrip('b')) for entry in source)
            self.page.evaluate('([p, n, v]) => { window.__pad.buttons[p] = v > 0 ? 1 : 0; '
                               'window.__pad.buttons[n] = v < 0 ? 1 : 0; }', [positive, negative, value])
            return
        index = int(source.lstrip('+-a').rstrip('~'))
        flip = -1 if source.startswith('-') else 1
        self.page.evaluate('([i, v]) => { window.__pad.axes[i] = v; }', [index, flip * value])

    def stop(self):
        for axis in ('surge', 'yaw', 'heave', 'sway'):
            self.axis(axis, 0)

    def hold_depth(self, state, depth, band, lead=0.0):
        """Correct the depth like a pilot taps the vertical control (a stalled page can leave it off the anode)."""
        error = depth - state['pos'][2] - lead * state['velocity'][2]
        self.axis('heave', 0 if abs(error) < band else (-1 if error > 0 else 1))

    def photo(self):
        if self.pad == 'none':
            self.page.keyboard.press(self.controls['photo']['keys'][0])
            return
        # Held until the dive has the photo: a pad is polled once a frame, and a slow frame can miss a short tap.
        index = int(str(self.controls['photo']['pad']).lstrip('b'))
        before = self.page.evaluate(STATE)['photos']
        self.page.evaluate('i => { window.__pad.buttons[i] = 1; }', index)
        deadline = time.monotonic() + timeout(5000) / 1000
        time.sleep(0.3)
        while self.page.evaluate(STATE)['photos'] <= before and time.monotonic() < deadline:
            time.sleep(0.1)
        self.page.evaluate('i => { window.__pad.buttons[i] = 0; }', index)


class Run:
    def __init__(self, page, pad, shots, suffix):
        self.page = page
        self.pad = pad
        self.shots = shots
        self.suffix = suffix
        self.frames = []
        self.last_frame = 0.0
        self.trace = None
        self.started = 0.0

    def shot(self, name):
        path = self.shots / f'{name}-{self.suffix}.jpg'
        self.page.screenshot(path=str(path), type='jpeg', quality=82)
        print('shot', path.name, flush=True)

    def frame(self, every=6.0):
        """A small frame for the contact sheet, at most one every `every` seconds of wall time."""
        if time.monotonic() - self.last_frame < every:
            return
        self.last_frame = time.monotonic()
        path = self.shots / 'frames' / f'{self.suffix}-{len(self.frames):03d}.jpg'
        path.parent.mkdir(parents=True, exist_ok=True)
        self.page.screenshot(path=str(path), type='jpeg', quality=60)
        self.frames.append((path, self.state()['beat']))

    def state(self):
        """The dive and the director as the page sees them; every sample also goes to the run's trace file."""
        state = self.page.evaluate(STATE)
        if self.trace is None:
            self.trace = (self.shots / f'trace-{self.suffix}.jsonl').open('w', encoding='utf-8')
            self.started = time.monotonic()
        sample = {'t': round(time.monotonic() - self.started, 2), 'pos': state['pos'], 'heading': state['heading'],
                  'sim_time': state['sim_time'], 'velocity': state['velocity'],
                  'tension': state['tension'], 'snags': state['snags'], 'beat': state['beat'],
                  'locked': state['locked'], 'length': state['length'], 'reel': state['reel'],
                  'touching': state['touching']}
        self.trace.write(json.dumps(sample, ensure_ascii=False) + '\n')
        self.trace.flush()
        return state

    def wait_beat(self, names, wait=180000):
        names = [names] if isinstance(names, str) else names
        self.page.wait_for_function(f'{json.dumps(names)}.includes({BEAT})', timeout=timeout(wait))


def bearing_error(state, target):
    north = target[0] - state['pos'][0]
    east = target[1] - state['pos'][1]
    bearing = math.degrees(math.atan2(east, north))
    return (bearing - state['heading'] + 540) % 360 - 180, math.hypot(north, east)


def ensure_unlocked(run, pilot):
    """A page starved past the heartbeat hold is relocked by the server failsafe (AGENTS.md); unlock like a pilot."""
    state = run.state()
    if not state['locked'] and not state['latched']:
        return
    pilot.stop()
    if pilot.pad == 'none':
        run.page.keyboard.press('Space')
    else:
        run.page.evaluate('() => { window.__pad.buttons[3] = 1; }')
        time.sleep(0.3)
        run.page.evaluate('() => { window.__pad.buttons[3] = 0; }')
    run.page.wait_for_timeout(600)


def steer(run, pilot, target, done, limit_s, radius=0.8, reverse=False, top=1.0):
    """Fly to `target` (north, east) until done(state) or the radius; returns the last state.

    `top` caps the surge deflection (a pad's stick; the keyboard's own deflection setting already does)."""
    deadline = time.monotonic() + timeout(int(limit_s * 1000)) / 1000
    state = run.state()
    while time.monotonic() < deadline:
        state = run.state()
        if done(state):
            break
        ensure_unlocked(run, pilot)
        error, distance = bearing_error(state, target)
        if reverse:
            error = (error + 360) % 360 - 180
        if distance < radius:
            pilot.stop()
            break
        pilot.hold_depth(state, *KEEP_DEPTH)
        turn = max(-1.0, min(1.0, error / 35.0))
        pilot.axis('yaw', turn if abs(error) > 8 else 0)
        drive = 0.0 if abs(error) > 35 else min(top, 0.35 + distance / 4)
        pilot.axis('surge', -drive if reverse else drive)
        run.frame()
        run.page.wait_for_timeout(int(STEER_DT * 1000))
    pilot.stop()
    return state


def face(run, pilot, heading, limit_s=20, done=None):
    deadline = time.monotonic() + timeout(int(limit_s * 1000)) / 1000
    while time.monotonic() < deadline:
        state = run.state()
        error = (heading - state['heading'] + 540) % 360 - 180
        if (abs(error) < 6 and abs(DEPTH - state['pos'][2]) < 0.6) or (done and done(state)):
            break
        ensure_unlocked(run, pilot)
        pilot.hold_depth(state, *KEEP_DEPTH)
        pilot.axis('yaw', max(-0.6, min(0.6, error / 40.0)))
        run.page.wait_for_timeout(int(STEER_DT * 1000))
    pilot.stop()


def start_new_game(run, quality):
    page = run.page
    page.goto(f'{http_base(8092)}/?ws={ws_base(8792)}&room=coldopen{time.time_ns()}&quality={quality}')
    wait_ready(page)
    assert page.evaluate('window.__menu.screen') == 'title'
    assert page.evaluate("localStorage.getItem('rov.coldOpen.v1')") is None, 'a fresh profile'
    if run.pad == 'none':
        page.click('#titleStart')
    else:
        page.wait_for_timeout(800)
        page.evaluate('() => { window.__pad.buttons[0] = 1; }')
        # The pad is polled per frame. The new document initializes its own neutral pad.
    page.wait_for_url('**coldOpen=1**', wait_until='commit', timeout=timeout(60000))
    query = parse_qs(urlparse(page.url).query)
    assert query['chapter'] == ['cold_open'] and query['scenario'] == ['cold_open_jacket'], query
    follow = parse_qs(urlparse(query['next'][0]).query)
    assert follow.get('contract') == ['p0_induction'] and follow.get('chapter') == ['prologue'], follow
    page.wait_for_function('window.__coldOpen && window.__viewer?.S', timeout=timeout(120000))


LOOK = '''() => {
  const look = window.__coldOpen.debug().look;
  return {cinematic: look.cinematic, beautify: look.beautify, fidelity: JSON.stringify(look.fidelity),
          stored: localStorage.getItem('rov.fidelity.v1')};
}'''


def opening(run):
    page = run.page
    # One look for the whole beat (it lasts five seconds, and a busy host can take that long between two looks).
    before = page.wait_for_function(f'''{BEAT} === "black" && !!document.querySelector(".cold-open-radio.speaking")
      && getComputedStyle(document.querySelector(".cold-open-black")).opacity === "1" && ({LOOK})()''',
                                    timeout=timeout(180000)).json_value()
    run.shot('01-black')
    # The scripted beats hold the beautified picture on (owner-approved cutscene exception) without touching the
    # player's fidelity settings; `before` is what those settings must still be once the player has control.
    assert before['cinematic'] and before['beautify'], before
    assert before['stored'] is None, ('a fresh profile has no stored fidelity', before)
    page.wait_for_function(f'{BEAT} === "establish" && document.querySelector(".cold-open-super.visible") && '
                           'Number(getComputedStyle(document.querySelector(".cold-open-black")).opacity) < 0.05',
                           timeout=timeout(60000))
    run.shot('02-establish')
    run.wait_beat('approach')
    page.wait_for_selector('#coldOpenHint.visible[data-hint="move"]', timeout=timeout(30000))
    page.wait_for_timeout(800)
    caps = page.locator('#coldOpenHint .ob-caps').inner_html()
    assert '<svg' in caps or 'ob-cap-name' in caps, caps
    if run.pad != 'none':
        assert 'ob-cap-name' in caps, 'the pad hint names the stick'
    hud = page.evaluate('''() => ({
      depth: getComputedStyle(document.querySelector('#flightOsd .osd-tl')).visibility,
      heading: getComputedStyle(document.querySelector('#flightOsd .osd-heading')).visibility,
      tether: getComputedStyle(document.querySelector('#flightOsd .osd-br')).display,
      map: getComputedStyle(document.querySelector('#flightMapBox')).display,
      card: getComputedStyle(document.querySelector('#objectiveCard')).display,
    })''')
    assert hud == {'depth': 'visible', 'heading': 'visible', 'tether': 'none', 'map': 'none', 'card': 'none'}, hud
    run.shot('03-first-hint')
    after = page.evaluate(LOOK)
    assert not after['cinematic'], after
    assert after['fidelity'] == before['fidelity'] and after['stored'] == before['stored'], (before, after)
    assert after['beautify'] is json.loads(after['fidelity'])['values']['waterBeautify'] is False, after


def photo(run, pilot):
    page = run.page
    spot = page.evaluate('window.__viewer.W.objectives[0].point')
    # A little further out than the objective, as a pilot frames a whole anode: the jacket stands at (0, 0).
    out = math.hypot(spot[0], spot[1])
    stand = [spot[0] * (1 + 0.8 / out), spot[1] * (1 + 0.8 / out)]
    facing = math.degrees(math.atan2(-spot[1], -spot[0])) % 360
    flown = lambda s: s['beat'] != 'approach'  # noqa: E731
    with without_render(page):
        # Off the throttle a couple of metres short (a key is all or nothing and the vehicle coasts), then ease
        # onto the spot facing the anode, so the photo is framed from where a pilot would take it.
        steer(run, pilot, stand, flown, 120, radius=2.5, top=CRUISE)
        face(run, pilot, facing, done=flown)
        crab(run, pilot, stand, flown, 30, radius=0.5, top=CRUISE, heading=facing, lead=LEAD_S, settle=True)
        face(run, pilot, facing, done=flown)
        # Keep the input loop running through the shutter/readback. The photo itself renders
        # the camera; queueing full-screen software draws here can starve RC for the whole payoff.
        page.wait_for_selector('#coldOpenHint.visible[data-hint="photo"]', timeout=timeout(60000))
        pilot.photo()
        run.wait_beat('payoff', 60000)
        page.wait_for_selector('.cold-open-stamp.visible', timeout=timeout(30000))
        page.wait_for_timeout(600)
        page.evaluate('''() => {
          const {renderer, scene, camera} = window.__viewer;
          renderer.render(scene, camera);
        }''')
        run.shot('04-photo-payoff')
    return stand, facing


def snag(run, pilot, stand, facing):
    page = run.page
    # While the crew talks the pilot holds station off the anode (the slack-water current sets north-north-west).
    waiting = lambda s: s['beat'] != 'payoff'  # noqa: E731
    with without_render(page):
        while run.state()['beat'] == 'payoff':
            crab(run, pilot, stand, waiting, 5, radius=0.6, top=CRUISE, heading=facing, lead=LEAD_S, settle=True)
            page.wait_for_timeout(int(STEER_DT * 1000))
    run.wait_beat('transit', 60000)
    # Server time when the transit starts: about 30 s on a normal run. The longer the dive took to get here, the
    # more the current has moved the tether's slack (see KEEP_TRANSIT); a miss after a very late start says so.
    began = run.state()['sim_time']
    leg_b = page.evaluate('window.__viewer.W.objectives[1].point')
    # 轉向／前進: turn north on the spot, then straight along the outside of the west face for leg B. Holding the
    # heading and side-stepping keeps the track off the steel even when a busy host delays the controls.
    moved_on = lambda s: s['beat'] != 'transit'  # noqa: E731
    with without_render(page):
        # Turn onto the west-face track where the vehicle actually is. Returning south
        # to the old photo position can unbend a tether that already brushed the anode.
        turn_at = [run.state()['pos'][0], leg_b[1]]
        crab(run, pilot, turn_at, moved_on, 40, radius=0.6, top=CRUISE, heading=0, lead=LEAD_S, settle=True,
             keep=KEEP_TRANSIT)
        level(run, pilot, KEEP_TRANSIT, moved_on)
        # Short legs along the line due south of leg B's photo spot (about 1.6 m outside the west face), so the
        # track does not wander out to sea: the further out the vehicle flies, the less the tether bends round
        # leg C.
        state = run.state()
        track = leg_b[1]
        north = state['pos'][0]
        while state['beat'] == 'transit' and north < leg_b[0] - 3:
            north += 3
            state = crab(run, pilot, [north, track], moved_on, 40, radius=0.8, top=CRUISE, heading=0,
                         keep=KEEP_TRANSIT)
        if state['beat'] == 'transit':
            state = crab(run, pilot, leg_b, moved_on, 60, radius=0.5, top=CRUISE, heading=0,
                         keep=KEEP_TRANSIT)
        if state['beat'] == 'transit':
            # Abeam of leg B without a snag yet: keep going north as a pilot would.
            crab(run, pilot, [leg_b[0] + 6, leg_b[1]], moved_on, 60, radius=0.3, top=CRUISE, heading=0,
                 keep=KEEP_TRANSIT)
    # 先停: a pilot who keeps pulling at full thrust can part the tether at its termination (tether.py).
    pilot.stop()
    state = run.state()
    # The trace file (trace-*.jsonl) has the whole track, depth and tether contacts for a miss.
    assert state['beat'] == 'incident', ('no snag on the way to leg B; transit began at sim t =', began, state)
    assert state['snags'] == [SNAG_ANODE], state
    assert state['pos'][0] < leg_b[0] - 3, ('the snag stops the vehicle short of leg B', state)
    page.wait_for_selector('#coldOpenTension.visible', timeout=timeout(30000))
    page.wait_for_timeout(600)
    run.shot('05-snag-incident')
    with without_render(page):
        page.wait_for_function('window.__coldOpen.debug().lines.includes("backOut")', timeout=timeout(90000))
        # Hands off the sticks: the snag does not let go by itself (the server's physics runs in real time).
        held = time.monotonic()
        while time.monotonic() - held < HANDS_OFF_S:
            page.wait_for_timeout(500)
            state = run.state()
            assert state['beat'] == 'incident' and state['snags'] == [SNAG_ANODE], ('freed by itself', state)
    return state


def level(run, pilot, keep, done, limit_s=30):
    """Settle at the `keep` depth (within its band, stopped) before moving on, as a pilot would."""
    depth, band = keep[:2]
    deadline = time.monotonic() + timeout(int(limit_s * 1000)) / 1000

    def levelled(state):
        return abs(depth - state['pos'][2]) < band and abs(state['velocity'][2]) < 0.05

    while time.monotonic() < deadline:
        state = run.state()
        if done(state) or levelled(state):
            break
        ensure_unlocked(run, pilot)
        pilot.hold_depth(state, *keep)
        run.page.wait_for_timeout(int(STEER_DT * 1000))
    pilot.axis('heave', 0)
    state = run.state()
    assert done(state) or abs(depth - state['pos'][2]) < 2 * band, ('could not level off at', depth, state)
    return state


def crab(run, pilot, target, done, limit_s, radius=0.6, top=1.0, heading=None, lead=0.0, settle=False,
         keep=KEEP_DEPTH):
    """Slide to `target` (north, east) without turning: surge and side-step, capped at `top` deflection.

    This is how the radio asks the pilot to back out. With `heading` (deg) the bow is also kept on that bearing.
    With `lead` (s) the pilot aims at where the vehicle will be that much later, so it comes off the sticks (or
    brakes) in time instead of coasting past the target (the vehicle carries a lot of way); with `settle` it is
    only there once it has also stopped. `keep` is how the pilot keeps its depth (KEEP_DEPTH)."""
    deadline = time.monotonic() + timeout(int(limit_s * 1000)) / 1000
    state = run.state()
    while time.monotonic() < deadline:
        state = run.state()
        if done(state):
            break
        ensure_unlocked(run, pilot)
        # Position and body velocity come from the same server tick. Two page reads may see
        # the very same tick even while the ROV is coasting past the photo station.
        surge_speed, sway_speed = state['velocity'][:2]
        north = target[0] - state['pos'][0]
        east = target[1] - state['pos'][1]
        error = 0.0 if heading is None else (heading - state['heading'] + 540) % 360 - 180
        settled = math.hypot(surge_speed, sway_speed) < 0.25 and abs(error) <= 8
        if math.hypot(north, east) < radius and (not settle or settled):
            break
        bow = math.radians(state['heading'])
        ahead = math.cos(bow) * north + math.sin(bow) * east - lead * surge_speed
        right = -math.sin(bow) * north + math.cos(bow) * east - lead * sway_speed
        # One scale for both axes, so a capped stick still points at the target; a quarter of the cap is a dead
        # band (a key is all or nothing, and would otherwise zigzag across the track).
        scale = min(1.0, top / max(abs(ahead) / 2, abs(right) / 2, 1e-6))
        surge = ahead / 2 * scale
        sway = right / 2 * scale
        pilot.hold_depth(state, *keep)
        pilot.axis('yaw', 0 if abs(error) < 8 else max(-0.5, min(0.5, error / 40.0)))
        pilot.axis('surge', 0 if abs(ahead) < 0.4 or abs(surge) < top / 4 else surge)
        pilot.axis('sway', 0 if abs(right) < 0.4 or abs(sway) < top / 4 else sway)
        run.frame()
        run.page.wait_for_timeout(int(STEER_DT * 1000))
    pilot.stop()
    return state


def back_out(run, pilot, caught):
    """Back out the way the vehicle came; `caught` is the state while it hung on the snag."""
    page = run.page
    anode = page.evaluate('window.__viewer.W.objectives[0].point')
    out = math.hypot(anode[0], anode[1])
    beside = [anode[0] * (1 + 1.2 / out), anode[1] * (1 + 1.2 / out)]
    start = [-12.0, -9.0]
    free = lambda s: s['beat'] != 'incident'  # noqa: E731
    with without_render(page):
        crab(run, pilot, beside, free, 15, radius=1.5, top=CRUISE, keep=KEEP_TRANSIT)
    run.shot('06-backing-out')
    with without_render(page):
        # At the depth it was caught at: the way it came, in three dimensions too.
        state = crab(run, pilot, beside, free, 90, top=CRUISE, keep=KEEP_TRANSIT)
        if state['beat'] == 'incident':
            crab(run, pilot, start, free, 90, top=CRUISE, keep=KEEP_TRANSIT)
    run.wait_beat(['relief', 'fade', 'card'], 120000)
    outcome = page.evaluate('window.__coldOpen.debug().outcome')
    assert outcome['released'] and not outcome['broken'], outcome
    state = run.state()
    assert not state['snags'] and state['pos'][0] < caught['pos'][0] - 2, ('it freed on the way back', caught, state)
    # Freed by the pilot backing out after the call, not by a hook that slipped off by itself: the tether hand
    # says which (the line is logged once the radio gets to it, after any call still on the air).
    page.wait_for_function('window.__coldOpen.debug().lines.some(id => id === "free" || id === "slipped")',
                           timeout=timeout(60000))
    lines = page.evaluate('window.__coldOpen.debug().lines')
    assert 'free' in lines and 'slipped' not in lines and lines.index('backOut') < lines.index('free'), lines
    run.shot('07-relief')


def ending(run):
    page = run.page
    # The card and the run's report in one look: the card is up for a few seconds, then the page moves on to the
    # prologue, and a busy host must not find the next page where it expected this one.
    report = page.wait_for_function('''() => {
      const card = document.querySelector('.brand-card-overlay');
      if (!card || !card.innerText.includes('三個月前') || !window.__coldOpen?.report?.outcome) return null;
      return JSON.parse(JSON.stringify(window.__coldOpen.report));
    }''', timeout=timeout(120000)).json_value()
    page.wait_for_timeout(600)
    run.shot('08-title-card')
    page.wait_for_url('**contract=p0_induction**', timeout=timeout(90000))
    page.wait_for_function('window.__viewer?.S?.campaign?.chapter === "prologue"', timeout=timeout(120000))
    page.wait_for_timeout(2500)
    run.shot('09-prologue-start')
    record = json.loads(page.evaluate("localStorage.getItem('rov.coldOpen.v1')") or '{}')
    assert record.get('seen') is True, record
    return report


def once_only(run):
    page = run.page
    page.goto(f'{http_base(8092)}/?ws={ws_base(8792)}&room=coldagain{time.time_ns()}&quality=performance')
    wait_ready(page)
    page.click('#titleStart')
    page.wait_for_function('window.__menu.screen === "main"', timeout=timeout(30000))
    assert 'coldOpen' not in page.url


def replay(run):
    """重玩開場 from the story list: the cold open again, skippable with Esc, back to the main menu."""
    page = run.page
    page.goto(f'{http_base(8092)}/?ws={ws_base(8792)}&room=coldreplay{time.time_ns()}&quality=performance&menu=main')
    wait_ready(page)
    page.click('#entry-story')
    page.click('#journalReplay')
    page.wait_for_url('**coldOpen=replay**', wait_until='commit', timeout=timeout(60000))
    page.wait_for_function('window.__coldOpen && window.__viewer?.S', timeout=timeout(120000))
    run.wait_beat(['black', 'establish'], 120000)
    page.wait_for_selector('#skipIntro:not([hidden])', timeout=timeout(30000))
    assert '跳過開場' in (page.get_attribute('#skipIntro', 'aria-label') or ''), 'the skip prompt names the opening'
    # Observe the short closing card in its own document. Adopting an element handle
    # after the intended return navigation can miss a card Playwright already saw.
    page.evaluate('''() => {
      sessionStorage.removeItem('smoke.replayCard');
      const observer = new MutationObserver(() => {
        const card = document.querySelector('.brand-card-overlay[data-card="cold_open_flashback"]');
        if (!card || !card.checkVisibility({visibilityProperty: true})) return;
        const bounds = card.getBoundingClientRect();
        if (bounds.width <= 0 || bounds.height <= 0) return;
        sessionStorage.setItem('smoke.replayCard', window.__coldOpen.report.skipped);
        observer.disconnect();
      });
      observer.observe(document.body, {childList: true, subtree: true});
    }''')
    page.keyboard.press('Escape')
    page.wait_for_url('**menu=main**', timeout=timeout(90000))
    assert page.evaluate("sessionStorage.getItem('smoke.replayCard')") == 'key'
    wait_ready(page)
    page.wait_for_function('window.__menu.screen === "main"', timeout=timeout(30000))


def contact_sheet(frames, path):
    try:
        from PIL import Image, ImageDraw
    except ImportError:
        print('SKIP contact sheet: Pillow is not installed', flush=True)
        return
    if not frames:
        return
    columns = 4
    width = 400
    height = None
    tiles = []
    for frame, beat in frames:
        image = Image.open(frame)
        height = height or round(image.height * width / image.width)
        tile = image.resize((width, height))
        ImageDraw.Draw(tile).text((8, 6), beat or '', fill=(255, 255, 255))
        tiles.append(tile)
    rows = math.ceil(len(tiles) / columns)
    sheet = Image.new('RGB', (columns * width, rows * height), (0, 0, 0))
    for index, tile in enumerate(tiles):
        sheet.paste(tile, ((index % columns) * width, (index // columns) * height))
    sheet.save(path, quality=80)
    print('contact sheet', path, flush=True)


def fly(browser, pad, shots, size, quality):
    width, height = (int(value) for value in size.split('x'))
    page = browser.new_page(viewport={'width': width, 'height': height}, cold_open=True)
    page.set_default_timeout(timeout(30000))
    if pad != 'none':
        page.add_init_script(FAKE_PAD % PADS[pad])
    errors = []
    page.on('pageerror', lambda error: errors.append(str(error)))
    documents = []

    def navigation(request):
        if request.is_navigation_request() and request.frame == page.main_frame:
            documents.append(request.url)

    page.on('request', navigation)
    run = Run(page, pad, shots, f'{size}-{pad}')
    start_new_game(run, quality)
    opening(run)
    pilot = Pilot(page, pad)
    stand, facing = photo(run, pilot)
    caught = snag(run, pilot, stand, facing)
    back_out(run, pilot, caught)
    report = ending(run)
    routes = [parse_qs(urlparse(url).query) for url in documents]
    assert len(routes) == 3, documents
    assert routes[1].get('coldOpen') == ['1'] and routes[2].get('contract') == ['p0_induction'], documents
    print(pad, 'document requests: title -> cold open -> prologue', flush=True)
    contact_sheet(run.frames, shots / f'contact-sheet-{run.suffix}.jpg')
    once_only(run)
    if pad == 'none':
        replay(run)
    assert not errors, errors
    page.close()
    return report


def main():
    args = arguments()
    args.shots.mkdir(parents=True, exist_ok=True)
    pads = ['none', 'playstation'] if args.pad == 'both' else [args.pad]
    results = {}
    with sync_playwright() as playwright:
        browser = launch(playwright, headless=True)
        for pad in pads:
            results[pad] = fly(browser, pad, args.shots, args.size, args.quality)
            print(pad, 'beats', [(entry['beat'], entry['at']) for entry in results[pad]['beats']], flush=True)
        browser.close()
    (args.shots / f'report-{args.size}.json').write_text(json.dumps(results, ensure_ascii=False, indent=2),
                                                           encoding='utf-8')
    print('Cold open browser check passed:', ', '.join(pads))


if __name__ == '__main__':
    main()
