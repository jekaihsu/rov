"""Chapter 2 smoke: a scripted pilot flies C2-1 / C2-2 / C2-3 from the career board to the results sheet.

Real fidelity, the full deck pre-dive check, and a virtual standard gamepad: every stick command goes through the
player's input path (input layer, RC worker, server RC packet); photos are the pad's shutter, the hole report is
typed into the report sheet, fish are taken with the arm panel's joint sliders and grip buttons. Nothing calls the
career tracker directly. Each order must settle as a complete job with a medal.

Screenshots of every beat go to simulator/output/chapter2-r3/<order>/; one contact sheet per order goes to
docs/design/chapter2-r3/ (--sheets). Usage: browser_chapter2_smoke.py [--mission c21|c22|c23] [--sheets]
"""
import argparse
import json
import math
import shutil
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

import _chapter2_pilot as pilot
from _browser import http_base, launch, timeout, ws_base
from _menu import open_internal, wait_screen

OUT = Path(__file__).resolve().parents[1] / 'output' / 'chapter2-r3'
DOCS = Path(__file__).resolve().parents[2] / 'docs' / 'design' / 'chapter2-r3'
MIN_SCORE = 70
MEDALS = ('bronze', 'silver', 'gold')

INIT_CAREER = {
    'version': 1,
    'createdAt': '2026-11-17T00:00:00.000Z',
    'updatedAt': '2026-11-17T00:00:00.000Z',
    'money': 50000,
    'licence': 'grade2',
    'endorsements': [],
    'reputation': {'aquaculture': 5, 'harbor': 10},
    'owned': ['laser_scaler', 'gripper'],
    'vehicles': {'x1': {'block': 2}, 'bluerov2_heavy': {'block': 1}, 'falcon': {'block': 1}},
    'contracts': {
        'p1_pool_checkout': {'completed': 1, 'attempts': 1, 'best': 90},
        'p2_open_water': {'completed': 1, 'attempts': 1, 'best': 90},
        'c1_pier_level1': {'completed': 1, 'attempts': 1, 'best': 85},
        'c1_pier_level2': {'completed': 1, 'attempts': 1, 'best': 85},
        'c1_hull_fouling': {'completed': 1, 'attempts': 1, 'best': 85},
        'c1_signoff_exam': {'completed': 1, 'attempts': 1, 'best': 88},
    },
    'logbook': [],
    'hours': {'real_s': 3600, 'assisted_s': 0},
    'activeDive': None,
    'fidelityStash': None,
    'migration': None,
}

PAD_INIT = """
window.__c2pad = null;
Object.defineProperty(navigator, 'getGamepads', {value: () => window.__c2pad ? [window.__c2pad] : []});
"""

# One round trip per pilot tick: put the pad in the state the pilot asked for, return what it needs to see.
TICK = """({axes, buttons}) => {
  const pressed = buttons.map((value) => ({value, pressed: value > 0.5, touched: value > 0}));
  window.__c2pad = {id: 'Xbox Wireless Controller (STANDARD GAMEPAD Vendor: 045e Product: 0b13)',
    mapping: 'standard', index: 0, connected: true, timestamp: performance.now(), axes, buttons: pressed};
  const v = window.__viewer;
  const s = v?.S;
  if (!s) return null;
  const snap = window.__career?.snapshot?.();
  const results = document.querySelector('#resultsScreen');
  const report = document.querySelector('.hole-report');
  const ops = s.operations || {};
  return {
    t: s.t, pos: s.pos, euler: s.euler, vel: s.vel, locked: s.locked, rc: s.rc,
    beat: s.__chapter2Beat || null, procedure: s.procedure ? {phase: s.procedure.phase} : null,
    hint: document.body.dataset.coldHint || '',
    held: ops.arm?.held || null, grip: ops.arm?.grip, armStatus: ops.arm?.status, joints: ops.arm?.joints,
    fish: (ops.objects || []).filter((o) => o.kind === 'dead_fish').map((o) => ({id: o.id, pos: o.pos})),
    items: (snap?.items || []).map((i) => ({id: i.id, kind: i.kind, done: i.done, progress: i.progress,
      required: i.required, note: i.note})),
    complete: !!snap?.complete, settled: !!window.__career?.settled,
    report: !!report && !report.hidden && report.offsetParent !== null,
    results: !!results && !results.hidden,
    cam: document.querySelector('#camBtn')?.dataset?.mode || null,
    snags: s.tether?.snags?.length || 0,
    tether: {length: s.tether?.length, reel: s.tether?.reel?.mode, tension: s.tether?.tension_rov,
             on: (s.tether?.snags || []).map((hook) => hook?.name || hook?.on || JSON.stringify(hook)).slice(0, 3)},
    visibility: s.turbidity?.visibility_m ?? null,
    card: !!document.querySelector('.brand-card-overlay'),
    cardPlate: document.querySelector('.brand-card-overlay .brand-card-photo img')?.currentSrc || null,
    aidsShown: (v.aids || []).filter((o) => o?.visible).map((o) => o.name || o.type),
  };
}"""

PROCEDURE = 'window.__viewer.S.procedure'
PAUSE = """(value) => {
  window.__viewer.send({type: 'pause', value});
  const badge = document.querySelector('#hPaused');
  if (badge) badge.style.visibility = value ? 'hidden' : '';
}"""
# Beats that are a black frame; their radio line is captured on the next beat's shot.
BLANK_BEATS = ('black', 'fade', 'done')


def init_script(career):
    return (
        "localStorage.setItem('rov.intro.seen.v1', '1');"
        "localStorage.setItem('rov.coldOpen.v1', JSON.stringify({seen:true,enabled:true}));"
        f"localStorage.setItem('rov.career.v1', {json.dumps(json.dumps(career))});"
        + PAD_INIT
    )


def career_for(mission):
    career = json.loads(json.dumps(INIT_CAREER))
    done = {'completed': 1, 'attempts': 1, 'best': 85}
    if mission in ('c22', 'c23'):
        career['contracts']['c2_net_inspection'] = dict(done)
    if mission == 'c23':
        career['contracts']['c2_mort_recovery'] = dict(done)
    return career


def clock_bearing(pos, center=pilot.PEN_CENTER):
    degrees = math.degrees(math.atan2(pos[1] - center[1], pos[0] - center[0])) % 360
    return degrees / 30


# Beats whose key moment comes after the beat starts: the K1 anchor rumour on the boat, then the 待續 card.
TEXT_SHOTS = {
    'boat': (('歪掉的錨', 'boat-anchor'),),
    'cards': (('待續', 'cards-continue'),),
}


class Pilot:
    """Ticks the pad, keeps the latest state, records every beat (with one screenshot each) and its sim time."""

    def __init__(self, page, prefix):
        self.page = page
        self.prefix = prefix
        self.state = None
        self.beats = []
        self.paths = []
        self.sticks = {'surge': 0.0, 'sway': 0.0, 'heave': 0.0, 'yaw': 0.0}
        self.taps = {}
        self.folder = OUT / prefix
        if self.folder.exists():
            shutil.rmtree(self.folder)
        self.folder.mkdir(parents=True)
        self.extra = {}

    def pad(self):
        s = self.sticks
        axes = [s['yaw'], 0.0, 0.0, -s['surge']]
        buttons = [0.0] * 17
        buttons[4] = max(0.0, -s['sway'])
        buttons[5] = max(0.0, s['sway'])
        buttons[6] = max(0.0, -s['heave'])
        buttons[7] = max(0.0, s['heave'])
        for index in self.taps:
            buttons[index] = 1.0
        return {'axes': axes, 'buttons': buttons}

    def tick(self, pause_ms=90):
        state = self.page.evaluate(TICK, self.pad())
        if state is None:
            raise AssertionError('viewer state disappeared')
        self.state = state
        beat = state.get('beat')
        if beat and (not self.beats or self.beats[-1][0] != beat):
            first = beat not in [name for name, _ in self.beats]
            self.beats.append((beat, state['t']))
            print(f'  beat {beat} at t={state["t"]}', flush=True)
            if first and beat not in BLANK_BEATS:
                self.shot(f'beat-{beat}', settle_ms=900 if beat in ('establish', 'cards', 'boat') else 300)
        if beat in TEXT_SHOTS:
            self.text_shot(TEXT_SHOTS[beat])
        if state.get('card'):
            # A chapter or continue card is a clean plate: no markers, guide line, wrap rings or contact dots.
            if state['aidsShown']:
                raise AssertionError(f'aids visible under the title card: {state["aidsShown"]}')
            self.extra.setdefault('card-plates', set()).add(state.get('cardPlate'))
        if pause_ms:
            self.page.wait_for_timeout(pause_ms)
        return state

    def text_shot(self, wanted):
        """One picture the first time a line or card (by its zh-Hant text) is on screen within a beat."""
        for text, name in wanted:
            if name in self.extra.setdefault('text-shots', set()):
                continue
            if self.page.evaluate('(text) => document.body.innerText.includes(text)', text):
                self.extra['text-shots'].add(name)
                self.shot(name, settle_ms=300)

    def shot(self, name, settle_ms=250):
        """Freeze the simulation (host pause) while the software-rendered page draws and is captured, so a slow
        screenshot does not eat a beat. The pause badge is the test's own doing and is kept out of the picture."""
        page = self.page
        page.evaluate(PAUSE, True)
        page.wait_for_function('window.__viewer.S.paused === true', timeout=timeout(30000))
        page.evaluate('window.__skipRender = false')
        page.wait_for_timeout(settle_ms)
        path = self.folder / f'{len(self.paths) + 1:02d}-{name}.jpg'
        page.screenshot(path=str(path), type='jpeg', quality=80)
        page.evaluate('window.__skipRender = true')
        page.evaluate(PAUSE, False)
        page.wait_for_function('!window.__viewer.S.paused', timeout=timeout(30000))
        self.paths.append(path)
        return path

    def stop(self):
        self.sticks = {'surge': 0.0, 'sway': 0.0, 'heave': 0.0, 'yaw': 0.0}

    def tap(self, index, ticks=3):
        self.taps[index] = True
        for _ in range(ticks):
            self.tick()
        self.taps.pop(index, None)
        for _ in range(2):
            self.tick()

    def item(self, item_id):
        for entry in self.state['items']:
            if entry['id'] == item_id:
                return entry
        raise AssertionError(f'no deliverable {item_id}: {self.state["items"]}')

    def done(self, item_id):
        return bool(self.item(item_id)['done'])

    def unlock(self):
        for _ in range(4):
            if not self.tick()['locked']:
                return
            self.stop()
            self.tap(3)
            for _ in range(10):
                if not self.tick()['locked']:
                    return
        raise AssertionError(f'vehicle stayed locked: {self.state}')

    def fly(self, goal, until=None, hold=0.0, still=None, limit=240.0, label=''):
        """Steer toward goal until arrived (held for `hold` sim s) or until(state) is true. Raises past limit."""
        start = self.tick()['t']
        since = None
        while True:
            state = self.state
            if state['locked']:
                self.unlock()
                continue
            self.sticks = pilot.steer(state, goal)
            if goal.get('press'):
                self.sticks['heave'] = min(self.sticks['heave'], -goal['press'])
            if until is not None and until(state):
                return state
            if until is None and pilot.arrived(state, goal, still=still):
                since = state['t'] if since is None else since
                if state['t'] - since >= hold:
                    return state
            else:
                since = None
            if state['t'] - start > limit:
                raise AssertionError(f'{label or goal} not reached in {limit} sim s: pos={state["pos"]} '
                                     f'hdg={state["euler"][2]} tether={state["tether"]} items={state["items"]}')
            self.tick()

    def hold_still(self, point, heading, seconds):
        goal = {'point': point, 'heading': heading, 'tol': 0.6, 'speed': 0.4}
        end = self.tick()['t'] + seconds
        return self.fly(goal, until=lambda s: s['t'] >= end, limit=seconds + 5)

    def wait(self, until, limit=120.0, hold_at=None, label=''):
        """Wait for until(state), holding station at hold_at (point, heading) or with the sticks centred."""
        start = self.tick()['t']
        wall = time.time() + timeout(int(limit * 4000)) / 1000
        while not until(self.state):
            if hold_at is not None and not self.state['locked']:
                self.sticks = pilot.steer(self.state, {'point': hold_at[0], 'heading': hold_at[1], 'tol': 0.6})
            else:
                self.stop()
            if self.state['t'] - start > limit or time.time() > wall:
                raise AssertionError(f'{label}: condition not met in {limit} sim s: {self.state}')
            self.tick()
        return self.state

    def photo(self, item_id, point, heading, standoff=3.0):
        """Fly to standoff in front of the target, settle, press the pad shutter until the item is done."""
        h = math.radians(heading)
        spot = [point[0] - standoff * math.cos(h), point[1] - standoff * math.sin(h), point[2]]
        goal = {'point': spot, 'heading': heading, 'tol': 0.7, 'speed': 0.5}
        for attempt in range(6):
            self.fly(goal, hold=1.0, still=0.25, label=f'photo stand-off {item_id}')
            if attempt == 0:
                self.shot(f'frame-{item_id}', settle_ms=500)
            self.tap(0)
            for _ in range(4):
                self.sticks = pilot.steer(self.tick(), goal)
            if self.done(item_id):
                print(f'  photo {item_id} done at t={self.state["t"]}', flush=True)
                return
        raise AssertionError(f'photo {item_id} never accepted: {self.state}')

    def report(self, item_id, hold_at):
        """Read the clock bearing and depth off the vehicle's own position, type them into the report sheet."""
        self.wait(lambda s: s['report'], limit=30, hold_at=hold_at, label=f'report sheet {item_id}')
        pos = self.state['pos']
        clock = round(clock_bearing(pos)) % 12 or 12
        depth = round(pos[2] * 2) / 2
        self.shot(f'report-{item_id}', settle_ms=300)
        self.page.select_option('#holeReportClock', str(clock))
        self.page.fill('#holeReportDepth', str(depth))
        self.page.click('.hole-report button[type=button]')
        self.wait(lambda s: self.done(item_id), limit=20, hold_at=hold_at, label=f'report accepted {item_id}')
        print(f'  report {item_id}: clock {clock}, depth {depth}', flush=True)

    def arm(self, joints=None, grip=None):
        """The engineering drawer's arm panel: joint sliders (change event) and the grip buttons."""
        self.page.evaluate('''({joints, grip}) => {
          if (joints) joints.forEach((value, index) => {
            const input = document.querySelector(`#armJoint${index}`);
            input.value = String(value);
            if (index === joints.length - 1) input.dispatchEvent(new Event('change'));
          });
          if (grip === 0) document.querySelector('#gripClose').click();
          if (grip === 1) document.querySelector('#gripOpen').click();
        }''', {'joints': list(joints) if joints else None, 'grip': grip})

    def descend(self, depth):
        """Leave the surface straight down first, clear of ropes and the collar, as a pilot does after the splash."""
        pos = list(self.tick()['pos'])
        self.fly({'point': [pos[0], pos[1], depth], 'tol': 1.5, 'speed': 0.3}, label='descend')

    def surface(self, point, limit=240):
        goal = {'point': [point[0], point[1], 0.4], 'tol': 2.0, 'speed': 0.55}
        return self.fly(goal, until=lambda s: s['complete'] or s['settled'], limit=limit, label='recover')


def run_predive(page, run, limit_s=600):
    """Walk the deck checklist the way the procedure smoke does: report a planted defect, pick the trim kit the
    gear list calls for, run the thruster pulses and lamp test, lower, and confirm the entry."""
    deadline = time.time() + timeout(limit_s * 1000) / 1000
    titles = set()
    while time.time() < deadline:
        run.tick(pause_ms=0)
        info = page.evaluate(f'''() => {{
          const p = {PROCEDURE};
          const panel = document.querySelector('#procedurePanel');
          const usable = (sel) => {{ const n = panel?.querySelector(sel); return !!n && n.offsetParent !== null
            && !n.disabled; }};
          const skip = document.querySelector('#skipIntro');
          return {{phase: p?.phase, defect: p?.defect, seen: p?.seen, trim: p?.trim || null,
            primary: usable('#procedurePrimary'), report: usable('#procedureReport'),
            plans: [...(panel?.querySelectorAll('[data-plan]') || [])].map((n) => n.dataset.plan),
            skip: !!skip && skip.offsetParent !== null,
            title: panel?.querySelector('.pp-title')?.textContent || ''}};
        }}''')
        if info['phase'] == 'diving' or info['phase'] is None:
            return info
        if info['title'] and info['title'] not in titles and len(titles) < 2:
            titles.add(info['title'])
            run.shot(f'deck-{len(titles)}', settle_ms=400)
        defect = info.get('defect') or {}
        if info['skip']:
            page.click('#skipIntro')
        elif info['plans']:
            gear = json.dumps((info.get('trim') or {}).get('gear') or [], ensure_ascii=False)
            plan = 'block' if '夾爪：已' in gear or 'gripper' in gear else 'keel'
            if plan not in info['plans']:
                plan = info['plans'][0]
            page.click(f'#procedurePanel [data-plan={plan}]')
        elif defect and not defect.get('found') and defect.get('station') in (info.get('seen') or []) \
                and info['report']:
            page.click('#procedurePanel #procedureReport')
        elif info['primary']:
            page.click('#procedurePanel #procedurePrimary')
        page.wait_for_timeout(600)
    raise AssertionError(f'pre-dive check did not reach the dive: {page.evaluate(PROCEDURE)}')


def open_contract(page, contract_id, vehicle):
    open_internal(page)
    page.click('#entry-contracts')
    wait_screen(page, 'board')
    page.click('#board-tab-ch2')
    page.wait_for_timeout(400)
    page.click(f'[data-contract="{contract_id}"]')
    wait_screen(page, 'contract')
    page.wait_for_timeout(300)
    picker = page.locator(f'#screen-contract [data-vehicle="{vehicle}"]')
    if picker.count():
        picker.first.click()
    page.click('#contractAccept')
    # Exam work orders ask for a second, explicit confirmation (it forces the real fidelity preset).
    try:
        page.wait_for_function('document.querySelector("#contractAccept")?.dataset?.confirming === "true"',
                               timeout=timeout(2500))
        page.click('#contractAccept')
    except Exception:
        pass
    page.wait_for_function(f'window.__career?.contract?.id === "{contract_id}" && window.__viewer?.S',
                           timeout=timeout(90000))


LAP_RADIUS = 20.2
LEE_RADIUS = 21.8
LEE_ARC = (25, 155)
# The billow picture: at the first lap waypoint near the peak of the belly (clock 3, due east of the pen centre),
# on the wide line (about 3 m off the net). The pilot only stops and turns there: standing further out lays the
# tether toward the east mooring line.
FRAME_ARC = (80, 100)


def lap_leg(run, angles, depth=9.0):
    """Waypoints round the pen about 2 m off the net. Once the lee belly has been called (the billow beat), the
    pilot keeps the wider line on the downstream arc, as told. A waypoint that makes no headway means the tether has
    caught (a bridle or the net): the pilot retraces to the last waypoint at the same depth to free it, then goes on."""
    previous = None
    for angle in angles:
        if run.state['beat'] == 'billow':
            run.extra['lee'] = True
        wide = run.extra.get('lee') and LEE_ARC[0] <= angle % 360 <= LEE_ARC[1]
        radius = LEE_RADIUS if wide else LAP_RADIUS
        goal = {'point': pilot.ring_point(angle, radius, depth), 'tol': 2.0, 'speed': 0.3, 'near': 0}
        try:
            run.fly(goal, limit=45, label=f'lap waypoint {angle}')
        except AssertionError as error:
            print(f'  {error}', flush=True)
            if previous is not None:
                back = {'point': pilot.ring_point(previous, radius, depth), 'tol': 1.5, 'speed': 0.3, 'near': 0}
                run.fly(back, limit=45, label=f'retrace to {previous}')
            run.fly(goal, limit=60, label=f'lap waypoint {angle} (retry)')
        previous = angle
        if run.extra.get('lee') and 'lee-shot' not in run.extra and FRAME_ARC[0] <= angle % 360 <= FRAME_ARC[1]:
            run.extra['lee-shot'] = True
            frame_billow(run, angle, depth)


def frame_billow(run, angle, depth):
    """The C2-1 twist picture: at the waypoint off the top of the lee belly, turn square to the net and put the lamps
    on it so the bulge reads (bright, close middle; darker, curving edges), then lamps off and on round. Kept short in
    sim time: while the vehicle sits still the current lays the slack tether over the south-east bridle."""
    spot = pilot.ring_point(angle, LEE_RADIUS, depth)
    face = pilot.bearing(spot, pilot.PEN_CENTER)
    goal = {'point': spot, 'heading': face, 'tol': 1.2, 'speed': 0.3}
    try:
        run.fly(goal, limit=15, label='billow framing')
    except AssertionError as error:
        print(f'  {error}', flush=True)
    while (run.state['rc'] or {}).get('right_switch', 0) != 2:
        run.tap(9, ticks=2)
    # The host pause stops the sim; the page keeps rendering, so the camera exposure settles on the lit net.
    run.shot('billow-net', settle_ms=1500)
    run.tap(9, ticks=2)


def fly_net(run):
    """C2-1: both holes photographed and reported from outside the south face, then the downstream half of the
    net (south, round the bellied east face, to the north) and back the same way, so the tether is never laid
    on the upstream face, and home."""
    run.unlock()
    run.descend(6.0)
    run.photo('hole_upper', [6.08, 1.17, 7], 0)
    run.report('hole_upper_report', ([3.08, 1.17, 7], 0))
    run.photo('hole_lower', [6.08, -1.17, 13], 0)
    run.report('hole_lower_report', ([3.08, -1.17, 13], 0))
    # Deep (12 m) on the way round: the tether then passes the south-east bridle (0–3 m) well below it.
    lap_leg(run, pilot.lap_angles(185, 0, 15) + [355], depth=12.0)
    assert run.done('lap'), run.item('lap')
    lap_leg(run, pilot.lap_angles(0, 180, 15), depth=10.0)
    run.surface([1.2, 0.0])


def pick_fish(run, fish_id, basket):
    """Stowed arm, jaws open: set the skids down beside the fish so the jaws close on it, then take off at full
    up. Close to the fluff floor that take-off clouds the water, which is C2-2's turn."""
    fish = next(entry for entry in run.state['fish'] if entry['id'] == fish_id)
    target = list(fish['pos'])
    heading = pilot.bearing(run.state['pos'], target)
    above = pilot.hover_for_tip([target[0], target[1], target[2] - 0.9], heading)
    run.fly({'point': above, 'heading': heading, 'tol': 0.4, 'speed': 0.35}, hold=1.0, still=0.15, limit=150,
            label=f'above {fish_id}')
    run.arm(grip=0)
    goal = {'point': pilot.hover_for_tip(target, heading), 'heading': heading, 'tol': 0.15, 'speed': 0.25,
            'press': 0.35}
    try:
        run.fly(goal, until=lambda s: s['held'] == fish_id, limit=30, label=f'set down by {fish_id}')
    except AssertionError as error:
        print(f'  {error}', flush=True)
    if run.state['held'] != fish_id:
        run.arm(grip=1)
        print(f'  missed {fish_id}: {run.state["armStatus"]}', flush=True)
        return False
    run.shot(f'held-{fish_id}', settle_ms=300)
    floor = run.state['pos'][2]
    start = run.state['t']
    while run.state['pos'][2] > floor - 1.2 and run.state['t'] - start < 8:
        run.sticks = {'surge': 0.0, 'sway': 0.0, 'heave': 0.9, 'yaw': 0.0}
        run.tick()
    heading = pilot.bearing(run.state['pos'], basket)
    drop = pilot.hover_for_tip([basket[0], basket[1], basket[2] - 1.3], heading)
    run.fly({'point': drop, 'heading': heading, 'tol': 0.3, 'speed': 0.35}, hold=1.0, still=0.15, limit=120,
            label='over basket')
    run.arm(grip=1)
    run.wait(lambda s: s['held'] is None, limit=15, hold_at=(drop, heading), label='release')
    run.hold_still(drop, heading, 3.0)
    return True


def fly_mort(run):
    """C2-2: three morts carried to the basket, lamps on in the stirred water, then home."""
    run.unlock()
    run.descend(8.0)
    run.tap(9)
    run.arm(grip=1)
    basket = [16.0, 0.0, 15.5]
    attempts = {}
    while not (run.done('basket_fish') and run.done('lift_fish')):
        left = [entry for entry in run.state['fish'] if attempts.get(entry['id'], 0) < 2
                and math.dist(entry['pos'], basket) > 1.2]
        assert left, f'no fish left to pick: {run.state["items"]}'
        here = run.state['pos']
        fish = min(left, key=lambda entry: math.dist(entry['pos'], here))
        attempts[fish['id']] = attempts.get(fish['id'], 0) + 1
        pick_fish(run, fish['id'], basket)
    run.surface([16.0, 0.0])


def watch_done(state):
    return any(item['id'] == 'watch' and item['done'] for item in state['items'])


def fly_escape(run):
    """C2-3: from the tender in front of the south face to the breach, photo and report,
    the small tear below, the watch in front of the breach in the cross-current, then back to the tender."""
    run.unlock()
    run.descend(6.0)
    run.fly({'point': [2.5, -2.5, 7.0], 'tol': 1.5, 'speed': 0.33, 'near': 0}, limit=120, label='to the breach')
    run.photo('priority_hole', [6.08, 1.17, 7], 0)
    run.report('priority_report', ([3.08, 1.17, 7], 0))
    run.photo('secondary_hole', [6.08, -1.17, 13], 0)
    watch = [3.8, 1.2, 7.0]
    run.fly({'point': watch, 'heading': 0, 'tol': 0.6, 'speed': 0.5}, hold=1.0, still=0.2, label='watch spot')
    run.shot('watch', settle_ms=400)
    run.fly({'point': watch, 'heading': 0, 'tol': 0.6, 'speed': 0.4}, until=watch_done, limit=90, label='watch')
    run.fly({'point': [2.0, -3.0, 5.0], 'tol': 1.5, 'speed': 0.33, 'near': 0}, limit=120, label='back')
    run.surface([1.5, -3.0])


MISSIONS = {
    'c21': ('c2_net_inspection', 'x1', fly_net, ('establish', 'billow', 'wrap')),
    'c22': ('c2_mort_recovery', 'falcon', fly_mort, ('establish', 'silt', 'wrap')),
    'c23': ('c2_escape_event', 'x1', fly_escape, ('establish', 'found', 'watch', 'relief', 'boat', 'cards')),
}


def contact_sheet(paths, name, sheets):
    from PIL import Image
    tile = (640, 360)
    images = [Image.open(path).convert('RGB').resize(tile) for path in paths if path.exists()]
    cols = 4
    rows = max(1, math.ceil(len(images) / cols))
    sheet = Image.new('RGB', (tile[0] * cols, tile[1] * rows), (8, 16, 24))
    for index, image in enumerate(images):
        sheet.paste(image, ((index % cols) * tile[0], (index // cols) * tile[1]))
    out = OUT / f'{name}.jpg'
    sheet.save(out, quality=78)
    if sheets:
        DOCS.mkdir(parents=True, exist_ok=True)
        shutil.copy2(out, DOCS / f'{name}.jpg')
    return out


def run_mission(browser, mission, sheets):
    contract_id, vehicle, fly, required_beats = MISSIONS[mission]
    page = browser.new_page(viewport={'width': 1600, 'height': 900})
    page.set_default_timeout(timeout(30000))
    errors = []
    page.on('pageerror', lambda error: errors.append(str(error)))
    page.add_init_script(init_script(career_for(mission)))
    page.goto(f'{http_base(8092)}/?ws={ws_base(8792)}&room=c2{mission}{time.time_ns()}&quality=performance'
              '&fidelity=real')
    page.wait_for_function('window.__menu?.ready', timeout=timeout(90000))
    print(f'{mission}: {contract_id} on {vehicle}', flush=True)
    open_contract(page, contract_id, vehicle)
    run = Pilot(page, mission)
    run.tick()
    run.wait(lambda s: s['beat'] == 'deck' or (s['procedure'] or {}).get('phase') == 'diving', limit=60,
             label='opening shot')
    page.evaluate('window.__skipRender = true')
    run_predive(page, run)
    run.wait(lambda s: s['beat'] not in ('deck', 'handover', None), limit=30, label='handover')
    run.shot('first-view', settle_ms=500)
    fly(run)
    run.stop()
    run.wait(lambda s: s['results'], limit=120, label='wrap-up and results')
    run.shot('results', settle_ms=800)
    outcome = page.evaluate('window.__results.outcome')
    page.close()
    sheet = contact_sheet(run.paths, f'contact-sheet-{mission}', sheets)
    seen = [name for name, _ in run.beats]
    pay = outcome.get('career', {}).get('pay', {})
    print(f'{mission}: outcome={pay.get("outcome")} score={outcome.get("score")} medal={outcome.get("medal")} '
          f'beats={seen} sheet={sheet}', flush=True)
    assert not errors, errors
    assert outcome.get('kind') == 'career' and outcome.get('id') == contract_id, outcome
    assert pay.get('outcome') == 'complete', (pay, [(i['id'], i['done'], i['note']) for i in run.state['items']])
    assert outcome.get('success') is True, outcome
    assert outcome.get('medal') in MEDALS, outcome.get('medal')
    assert (outcome.get('score') or 0) >= MIN_SCORE, outcome.get('score')
    for name in required_beats:
        assert name in seen, f'{mission}: beat {name} never played: {seen}'
    if 'cards' in required_beats:
        plates = run.extra.get('card-plates', set())
        print(f'{mission}: card plates {sorted(str(p) for p in plates)}', flush=True)
        assert any(plate and '/brand/plates/' in plate for plate in plates), plates
    if mission == 'c21':
        assert any(path.name.endswith('-billow-net.jpg') for path in run.paths), 'no billow framing picture'
    return outcome


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--mission', choices=sorted(MISSIONS), action='append')
    parser.add_argument('--sheets', action='store_true', help='copy the contact sheets to docs/design/chapter2-r3')
    args = parser.parse_args()
    with sync_playwright() as playwright:
        browser = launch(playwright, headless=True)
        for mission in args.mission or sorted(MISSIONS):
            run_mission(browser, mission, args.sheets)
        browser.close()
    print('chapter2 smoke OK', flush=True)


if __name__ == '__main__':
    sys.exit(main())
