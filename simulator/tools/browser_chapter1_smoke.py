"""Chapter 1 (C1-1…C1-4) directed dives flown on the keyboard to a genuine settle.

Each mission opens the career contract the way the board launches it (scenario = the contract's launchScenario),
waits for the director's opening (black, establishing shot with the location super, handover), then a keyboard
pilot flies the required deliverables in order: it yaws, surges, heaves and presses the photo key like a player.
The twist is met the way the crew asks (C1-2 holds astern until LOTO is confirmed; C1-4 backs out of the snag and
goes round between A2 and A3). The script never submits, skips or injects poses: it asserts that the career
tracker settled with every required deliverable done, that the report card showed photos and a medal, and for
C1-4 that the K1 paper beats and the chapter card ran before the results screen.

  python tools/run_browser_checks.py browser_chapter1_smoke
  python tools/browser_chapter1_smoke.py --mission c1_signoff_exam --deck

Frames go to output/chapter1-r2/<mission>/; with --docs, one contact sheet per mission (the --cold frame first).
"""
from __future__ import annotations

import argparse
import json
import math
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

from _browser import http_base, launch, skip_render, timeout, ws_base
from browser_cold_open_smoke import contact_sheet

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'output' / 'chapter1-r2'
CONTRACTS = {entry['id']: entry for entry in
             json.loads((ROOT / 'viewer' / 'career' / 'contracts.json').read_text(encoding='utf-8'))['contracts']}
MISSIONS = ('c1_pier_level2', 'c1_hull_fouling', 'c1_dropped_object', 'c1_signoff_exam')
SAVE = {'version': 1, 'money': 25000, 'licence': 'trainee', 'owned': ['laser_scaler', 'imaging_sonar'],
        'reputation': {'harbor': 40, 'shipping': 10, 'marine_works': 5, 'aquaculture': 0, 'yx': 15}}
# C1-4: after the snag the crew calls the way round, between A2 and A3 (qysim/chapter1.py SIGNOFF_WEST/BETWEEN).
DETOURS = {'snag': [[28.5, -15.0, 10.0], [28.5, -3.0, 10.0]]}
# Way back to the recovery point, astern of the rudder the way the route came (C1-2).
HOMEWARD = {'c1_hull_fouling': [[8.0, 2.0, 5.2], [8.0, 8.0, 5.4]]}
# qysim/chapter1.py PROP_HUB (C1-2).
PROP_HUB = [14.4, 0.0, 5.56]
# qysim/chapter1.py PILE_A3_CENTER (C1-4 snag pile).
SNAG_PILE = [31.0, -10.0]
# Closer than this to the snag pile's axis (0.6 m radius) the vehicle is pressed against it.
PINNED_M = 1.1
# Pulling this hard on a line wrapped round the snag pile (after the twist) is backed off the same way.
PINNED_N = 100
SNAG_NAME = 'Harbor pile A3'
TICK_MS = 120
# A laser reading is taken this far inside the near stand-off limit.
MEASURE_IN_M = 0.9
MISSION_LIMIT_S = 900
STATE = '''() => {
  const S = window.__viewer?.S; const c = window.__chapter1?.debug?.(); const career = window.__career;
  const snap = career?.snapshot?.(); const report = window.__chapter1?.report;
  return {beat: c?.beat || null, twist: c?.twist || null, hint: c?.hint || null, paper: c?.paper ?? null,
    lines: c?.lines || [], pos: S?.pos || null, locked: !!S?.locked,
    lamps: [S?.rc?.right_switch ?? null, S?.power?.lights_on ?? null],
    tether: S?.tether ? [Math.round(S.tether.length), Math.round(S.tether.tension_rov), S.tether.snagged_on] : null,
    heading: S?.euler?.[2] ?? null, vel: S?.vel || [0, 0, 0],
    settled: !!career?.settled, complete: !!snap?.complete, procedure: S?.procedure?.active ? S.procedure : null,
    penalties: (snap?.penalties || []).map(p => p.kind + ':' + p.points),
    items: (snap?.items || []).map(i => ({id: i.id, kind: i.kind, done: i.done, required: i.required})),
    report: report ? {card: report.card, outcome: report.outcome, done: !!report.done, beats: report.beats,
      relocks: report.relocks || []} : null,
    results: !!document.querySelector('#resultsScreen:not([hidden])')};
}'''


def arguments():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--mission', default='all', choices=['all', *MISSIONS])
    parser.add_argument('--shots', type=Path, default=OUT, help='frame directory')
    parser.add_argument('--docs', type=Path, default=None, help='contact-sheet directory (default: none)')
    parser.add_argument('--cold', type=Path, default=None, help='cold-open frame to lead each contact sheet')
    parser.add_argument('--deck', action='store_true', help='also open C1-4 with the deck check (real mode)')
    parser.add_argument('--size', default='1280x720', help='viewport WxH')
    return parser.parse_args()


def mission_url(mission, intro=False):
    contract = CONTRACTS[mission]
    scenario = contract.get('launchScenario') or contract['scenario']
    tail = '' if intro else '&nointro=1'
    # The career board launches a licence exam with exam=1 (career/dive.js); only then does the dive count for it.
    if contract.get('exam'):
        tail += '&exam=1'
    return (f'{http_base()}/?ws={ws_base()}&quality=performance&play=1&contract={mission}&scenario={scenario}'
            f'&mission=free_explore&model=x1&seed=42&room=c1smoke{time.time_ns()}{tail}')


def seed(page):
    page.add_init_script('localStorage.setItem("rov.career.v1", ' + json.dumps(json.dumps(SAVE)) + ');'
                         'localStorage.setItem("rov.coldOpen.v1", JSON.stringify({seen: true, enabled: true}));')


# Page-clock windows (ms) of the smoke's own screenshots. A soft-GL screenshot can stall the page past the input
# heartbeat, so the link failsafe may lock the vehicle then; that lock is the smoke's, not the game's.
STALLS = []
STALL_GRACE_MS = 4000
# The post-opening frame is taken this long after the work beat starts; no relock is allowed before it.
POST_OPENING_S = 3


def capture(page, path, frames, label):
    # A soft-GL screenshot stalls the page for seconds; the dive is paused meanwhile so the stall neither drifts the
    # vehicle nor trips the link failsafe (a real page keeps sending RC).
    # The opening already holds the world; then the chapter, not the capture, lets it go.
    held = page.evaluate('() => !!window.__viewer?.S?.paused')
    if not held:
        page.evaluate('() => window.__viewer.send({type: "pause", value: true})')
        page.wait_for_function('() => window.__viewer?.S?.paused', timeout=timeout(10000))
    began = page.evaluate('() => performance.now()')
    skip_render(page, False)
    page.evaluate('new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done)))')
    page.screenshot(path=str(path), type='jpeg', quality=80)
    skip_render(page)
    STALLS.append((began, page.evaluate('() => performance.now()')))
    if not held:
        page.evaluate('() => window.__viewer.send({type: "pause", value: false})')
        page.wait_for_function('() => !window.__viewer?.S?.paused', timeout=timeout(10000))
    frames.append((path, label))
    print(f'  frame {label} {path.name} at {time.monotonic():.0f}', flush=True)


def wrap(angle):
    return (angle + 180) % 360 - 180


class Pilot:
    """Holds keys like a player: yaw to the target, surge with braking, heave to depth, photo when framed."""

    def __init__(self, page, mission):
        self.page = page
        self.mission = mission
        self.defs = {entry['id']: entry for entry in CONTRACTS[mission]['deliverables']}
        self.keys = page.evaluate('() => window.__chapter1.controls()')
        self.held = set()
        self.detour = []
        self.last_point = None
        self.shutter_at = 0.0
        self.unlock_at = 0.0
        self.light_at = 0.0
        self.spots = {}
        self.framed = False
        self.visited = set()
        self.twist_spot = None
        self.homeward = [list(point) for point in HOMEWARD.get(mission, [])]

    def key(self, axis, index):
        codes = self.keys.get(axis, {}).get('keys') or []
        return codes[index] if len(codes) > index else None

    def press(self, wanted):
        wanted = {code for code in wanted if code}
        for code in self.held - wanted:
            self.page.keyboard.up(code)
        for code in wanted - self.held:
            self.page.keyboard.down(code)
        self.held = wanted

    def release(self):
        self.press(set())

    def target(self, s):
        """Next item in contract order, flown like the route on the hint: every checkpoint is visited in turn (even
        one already ticked off in passing), a blocked item holds the last station, and the climb waits for the rest."""
        done = {item['id'] for item in s['items'] if item['done']}
        others = all(item['done'] or not item['required'] or item['kind'] == 'surface' for item in s['items'])
        for item in s['items']:
            entry = self.defs.get(item['id'], {})
            if not item['required'] or 'point' not in entry:
                continue
            if entry['kind'] == 'checkpoint':
                if item['id'] in self.visited:
                    continue
                gap = math.dist(entry['point'][:2], s['pos'][:2])
                if gap < (entry.get('radius') or 1.5) * 0.7 and item['done']:
                    self.visited.add(item['id'])
                    continue
                return entry
            if item['done']:
                continue
            if entry['kind'] == 'surface':
                if not others:
                    continue
                if self.homeward:
                    return {'kind': 'checkpoint', 'id': 'home', 'point': self.homeward[0]}
            if entry.get('after') and entry['after'] not in done:
                return {'kind': 'hold', 'point': self.last_point or s['pos'], 'look': entry['point']}
            return entry
        return None

    def steer(self, s, spot, look=None, slack=0.15):
        """Keys that fly to spot (body-frame surge/sway, braking on velocity) while the bow faces look."""
        n, e, z = (a - b for a, b in zip(spot, s['pos']))
        dist = math.hypot(n, e)
        surge, sway, heave = (list(s['vel']) + [0, 0, 0])[:3]
        keys = set()
        vertical = z - heave * 1.5
        if abs(vertical) > 0.3:
            keys.add(self.key('heave', int(vertical > 0)))
        aim = look or spot
        bearing = math.degrees(math.atan2(aim[1] - s['pos'][1], aim[0] - s['pos'][0]))
        heading = wrap(bearing - s['heading'])
        if abs(heading) > 5 and (look or dist > 0.8):
            keys.add(self.key('yaw', int(heading < 0)))
        bow = math.radians(s['heading'])
        ahead = n * math.cos(bow) + e * math.sin(bow) - 1.6 * surge
        side = -n * math.sin(bow) + e * math.cos(bow) - 1.6 * sway
        if abs(heading) < 35 or look:
            if abs(ahead) > slack:
                keys.add(self.key('surge', int(ahead < 0)))
            if abs(side) > slack + 0.05:
                keys.add(self.key('sway', int(side < 0)))
        elif abs(surge) > 0.15:
            keys.add(self.key('surge', int(surge > 0)))
        return keys, dist, heading, abs(z)

    def climb_spot(self, goal, s):
        """Recovery like a pilot: stand off 2 m from the work on the side already flown, then climb straight up."""
        if self.spots.get('climb') is None:
            n, e = s['pos'][0] - goal['point'][0], s['pos'][1] - goal['point'][1]
            length = math.hypot(n, e) or 1.0
            self.spots['climb'] = [goal['point'][0] + 2 * n / length, goal['point'][1] + 2 * e / length]
        north, east = self.spots['climb']
        level = math.dist((north, east), s['pos'][:2]) > 0.8
        return [north, east, s['pos'][2] if level else goal['point'][2]]

    def spot_for(self, goal, s):
        """Station for a standoff item, on the side the vehicle came from: the middle of the standoff, or for a
        laser measurement close in (as a pilot reads growth thickness), where the lamps show the growth."""
        standoff = goal.get('standoff') or ([1.0, 1.0] if goal['kind'] == 'inspect' else None)
        if not standoff or goal['kind'] not in ('photo', 'measure', 'inspect'):
            return goal['point'], None
        if self.spots.get(goal['id']) is None:
            stop = (standoff[0] + standoff[1]) / 2
            if goal['kind'] == 'measure':
                stop = min(stop, standoff[0] + MEASURE_IN_M)
            n, e = s['pos'][0] - goal['point'][0], s['pos'][1] - goal['point'][1]
            length = math.hypot(n, e) or 1.0
            self.spots[goal['id']] = [goal['point'][0] + stop * n / length, goal['point'][1] + stop * e / length,
                                      goal['point'][2]]
        return self.spots[goal['id']], goal['point']

    def tick(self, s):
        if s['hint'] == 'unlock':
            # The link failsafe (a page stalled by a screenshot) relocked the vehicle: unlock like a player.
            self.release()
            if time.monotonic() - self.unlock_at > 2:
                self.unlock_at = time.monotonic()
                self.page.keyboard.press(self.keys['lock']['keys'][0], delay=80)
            return
        if s['lamps'][0] is not None and s['lamps'][0] < 2 and time.monotonic() - self.light_at > 1.5:
            # A deck fault can trip the lamps on the way down (qysim/procedure.py): switch them back on like a pilot.
            self.light_at = time.monotonic()
            self.page.keyboard.press(self.keys['light']['keys'][0], delay=80)
        if s['twist'] == 'prop':
            # Told to hold against the flow: stop where the pull was felt and watch the propeller until LOTO.
            self.twist_spot = self.twist_spot or list(s['pos'])
            keys, _, heading, _ = self.steer(s, self.twist_spot, PROP_HUB)
            self.framed = abs(heading) < 10
            self.press(keys)
            return
        hooked = bool(s['tether']) and s['tether'][1] >= PINNED_N and SNAG_NAME in (s['tether'][2] or [])
        near = math.dist(SNAG_PILE, s['pos'][:2]) < PINNED_M
        pinned = self.mission == 'c1_signoff_exam' and (near or hooked)
        if s['twist'] == 'snag' or pinned:
            # Told to back off: reverse, and slip sideways away from the pile the line is hooked on. A vehicle pressed
            # against that pile before the line loads up (pinned) backs off the same way.
            # During the twist the way round is between A2 and A3; a later wrap only needs the open water outside A.
            route = DETOURS['snag'] if s['twist'] == 'snag' else DETOURS['snag'][:1]
            self.detour = [list(point) for point in route]
            n, e = SNAG_PILE[0] - s['pos'][0], SNAG_PILE[1] - s['pos'][1]
            bow = math.radians(s['heading'])
            side = -n * math.sin(bow) + e * math.cos(bow)
            self.press({self.key('surge', 1), self.key('sway', int(side > 0))})
            return
        if self.detour:
            keys, dist, _, _ = self.steer(s, self.detour[0])
            if dist < 1.2:
                self.detour.pop(0)
            self.press(keys)
            return
        goal = self.target(s)
        if goal is None:
            self.release()
            return
        if goal.get('id') == 'home' and math.dist(goal['point'], s['pos']) < 1.5:
            self.homeward.pop(0)
        if goal['kind'] == 'hold':
            # Waiting on the crew (LOTO): keep station and watch the next job.
            self.press(self.steer(s, goal['point'], goal['look'])[0])
            return
        if goal['kind'] == 'surface':
            self.press(self.steer(s, self.climb_spot(goal, s))[0])
            return
        spot, look = self.spot_for(goal, s)
        self.last_point = spot
        keys, dist, heading, vertical = self.steer(s, spot, look)
        framed = look is not None and dist < 0.6 and abs(heading) < 8 and vertical < 0.4
        self.framed = framed
        if framed and goal['kind'] == 'measure':
            # Hold still for the reading: only larger slips are corrected.
            keys = self.steer(s, spot, look, slack=0.45)[0]
        self.press(keys)
        if framed and goal['kind'] == 'photo' and time.monotonic() - self.shutter_at > 2.5:
            self.shutter_at = time.monotonic()
            self.page.keyboard.press(self.keys['photo']['keys'][0], delay=80)


def read(page):
    return page.evaluate(STATE)


def wait_state(page, predicate, seconds, message):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        s = read(page)
        if predicate(s):
            return s
        page.wait_for_timeout(250)
    raise AssertionError(message)


def deck_check(page, shots, frames):
    """C1-4 in real mode: the deck panel lists only the hands-on checks, and the work hint waits for the dive."""
    page.goto(mission_url('c1_signoff_exam', intro=True))
    s = wait_state(page, lambda st: st['procedure'] and st['procedure'].get('order'), timeout(180000) / 1000,
                   'deck check never opened')
    order = s['procedure']['order']
    assert order == ['walkaround', 'trim'], order
    assert s['beat'] == 'waiting' and s['hint'] is None, s
    page.wait_for_timeout(timeout(3000))
    capture(page, shots / 'deck-check.jpg', frames, 'deck check: 2 items')
    return order


seen_at = {}
# Longest wait (s) inside a twist before its frame is taken; the fog waits for the pile station, the snag for the pull.
TWIST_FRAME_S = {'murk': 25, 'prop': 8, 'echoes': 0.3, 'snag': 4}


def frame_beat(page, s, seen, shots, frames, pilot):
    beat = s['beat']
    if beat not in seen:
        seen.add(beat)
        # A soft-GL screenshot runs the director's clock through several beats, so each beat keeps one frame,
        # taken as soon as it starts.
        if beat in ('establish', 'report', 'chapter'):
            page.wait_for_timeout(600 if beat == 'establish' else 1500)
            capture(page, shots / f'{len(frames):02}-{beat}.jpg', frames, beat)
    # The moment the pilot gets the vehicle: armed, no unlock prompt.
    if beat == 'work' and 'post-opening' not in seen:
        began = seen_at.setdefault('work', time.monotonic())
        if time.monotonic() - began >= POST_OPENING_S:
            seen.add('post-opening')
            assert not s['locked'] and s['hint'] != 'unlock', f'relocked after the opening: {s}'
            seen_at['post-opening'] = page.evaluate('() => performance.now()')
            capture(page, shots / f'{len(frames):02}-post-opening.jpg', frames, 'post-opening')
    # The twist is shown where it bites: on station (framed) or, failing that, after a while in it.
    if beat == 'twist' and 'twist-frame' not in seen:
        began = seen_at.setdefault('twist', time.monotonic())
        pulling = s['twist'] == 'snag' and s['tether'] and s['tether'][1] >= 80
        if (pilot and pilot.framed) or pulling or time.monotonic() - began > TWIST_FRAME_S.get(s['twist'], 4):
            seen.add('twist-frame')
            capture(page, shots / f'{len(frames):02}-twist.jpg', frames, f'twist {s["twist"]}')
    paper = f'paper{s["paper"]}'
    if beat == 'paper' and paper not in seen:
        seen.add(paper)
        page.wait_for_timeout(1200)
        capture(page, shots / f'{len(frames):02}-{paper}.jpg', frames, 'K1 paper')


def fly(page, mission, shots, frames):
    page.goto(mission_url(mission))
    page.wait_for_function('() => window.__chapter1?.debug && window.__viewer?.S', timeout=timeout(180000))
    skip_render(page)
    seen = set()
    seen_at.clear()
    STALLS.clear()
    wait_state(page, lambda st: st['beat'] not in (None, 'waiting'), timeout(120000) / 1000, 'opening never started')
    pilot = None
    start = time.monotonic()
    noted = start
    s = read(page)
    while time.monotonic() - start < timeout(MISSION_LIMIT_S * 1000) / 1000:
        s = read(page)
        frame_beat(page, s, seen, shots, frames, pilot)
        if s['beat'] in ('work', 'twist') and not s['settled'] and s['pos']:
            pilot = pilot or Pilot(page, mission)
            pilot.tick(s)
        elif pilot:
            pilot.release()
        if s['report'] and s['report']['done']:
            return s, seen
        if time.monotonic() - noted > 5:
            noted = time.monotonic()
            done = sum(1 for item in s['items'] if item['done'])
            where = [round(v, 1) for v in s['pos']]
            print(f"  {noted - start:4.0f}s {s['beat']} {s['hint']} pos {where} tether {s['tether']} "
                  f"done {done}/{len(s['items'])} penalties {len(s['penalties'])} lamps {s['lamps']}", flush=True)
        page.wait_for_timeout(TICK_MS)
    raise AssertionError(f'{mission}: no settle in time; last {s}')


def check(mission, s, seen):
    required = [item for item in s['items'] if item['required']]
    missing = [item['id'] for item in required if not item['done']]
    assert not missing, f'{mission}: unfinished {missing}; outcome {s["report"]["outcome"]}; pos {s["pos"]}'
    assert s['settled'] and s['complete'], s
    card = s['report']['card']
    assert card and card['photos'] >= 1 and card['medal'] in ('gold', 'silver', 'bronze'), (card, s['penalties'])
    assert s['report']['outcome']['success'], s['report']
    if CONTRACTS[mission].get('exam'):
        # The chapter's cinematic look and hidden aids must not void the exam: the whole dive stays real.
        assert s['report']['outcome']['examPassed'], s['report']['outcome']
    expected = {'black', 'establish', 'handover', 'work', 'twist', 'report'}
    if mission == 'c1_signoff_exam':
        expected |= {'paper', 'chapter'}
    directed = {entry['beat'] for entry in s['report']['beats']}
    assert expected <= directed, f'{mission}: missing beats {expected - directed}; seen {seen}'
    check_relocks(mission, s['report']['relocks'])


def check_relocks(mission, relocks):
    """No lock after the hand-over: none before the post-opening frame, later ones only inside a screenshot stall."""
    opened = seen_at.get('post-opening')
    assert opened is not None, f'{mission}: no post-opening frame'
    early = [entry for entry in relocks if entry['wall'] < opened]
    assert not early, f'{mission}: relocked right after the opening: {early}'
    late = [entry for entry in relocks if not any(start <= entry['wall'] <= end + STALL_GRACE_MS
                                                 for start, end in STALLS)]
    assert not late, f'{mission}: relocked outside a screenshot stall: {late}; stalls {STALLS}'
    if relocks:
        print(f'  {mission}: {len(relocks)} lock(s) inside screenshot stalls', flush=True)


def run_mission(page, mission, args):
    shots = args.shots / mission
    shots.mkdir(parents=True, exist_ok=True)
    for old in shots.glob('*.jpg'):
        old.unlink()
    frames = [(args.cold, 'cold open')] if args.cold else []
    if args.deck and mission == 'c1_signoff_exam':
        deck_check(page, shots, frames)
    began = time.monotonic()
    s, seen = fly(page, mission, shots, frames)
    page.wait_for_function('() => !!document.querySelector("#resultsScreen:not([hidden])")', timeout=timeout(30000))
    capture(page, shots / f'{len(frames):02}-results.jpg', frames, 'results')
    check(mission, s, seen)
    if args.docs:
        args.docs.mkdir(parents=True, exist_ok=True)
        contact_sheet(frames, args.docs / f'{mission}-contact-sheet.jpg')
    medal = s['report']['card']['medal']
    print(f'Chapter 1 mission passed: {mission} in {time.monotonic() - began:.0f}s, medal {medal}', flush=True)


def run():
    args = arguments()
    missions = list(MISSIONS) if args.mission == 'all' else [args.mission]
    width, height = (int(part) for part in args.size.lower().split('x'))
    with sync_playwright() as playwright:
        browser = launch(playwright, headless=True)
        errors = []
        for mission in missions:
            page = browser.new_page(viewport={'width': width, 'height': height})
            page.set_default_timeout(timeout(30000))
            page.on('pageerror', lambda error: errors.append(str(error)))
            seed(page)
            run_mission(page, mission, args)
            page.close()
        assert not errors, errors
        browser.close()
    print('Chapter 1 smoke passed:', ', '.join(missions))


if __name__ == '__main__':
    run()
