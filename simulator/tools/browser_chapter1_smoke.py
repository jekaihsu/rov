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
TICK_MS = 120
MISSION_LIMIT_S = 900
STATE = '''() => {
  const S = window.__viewer?.S; const c = window.__chapter1?.debug?.(); const career = window.__career;
  const snap = career?.snapshot?.(); const report = window.__chapter1?.report;
  return {beat: c?.beat || null, twist: c?.twist || null, hint: c?.hint || null, paper: c?.paper ?? null,
    lines: c?.lines || [], pos: S?.pos || null, heading: S?.euler?.[2] ?? null, vel: S?.vel || [0, 0, 0],
    settled: !!career?.settled, complete: !!snap?.complete, procedure: S?.procedure?.active ? S.procedure : null,
    items: (snap?.items || []).map(i => ({id: i.id, kind: i.kind, done: i.done, required: i.required})),
    report: report ? {card: report.card, outcome: report.outcome, done: !!report.done} : null,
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
    return (f'{http_base()}/?ws={ws_base()}&quality=performance&play=1&contract={mission}&scenario={scenario}'
            f'&mission=free_explore&model=x1&seed=42&room=c1smoke{time.time_ns()}{tail}')


def seed(page):
    page.add_init_script('localStorage.setItem("rov.career.v1", ' + json.dumps(json.dumps(SAVE)) + ');'
                         'localStorage.setItem("rov.coldOpen.v1", JSON.stringify({seen: true, enabled: true}));')


def capture(page, path, frames, label):
    skip_render(page, False)
    page.evaluate('new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done)))')
    page.screenshot(path=str(path), type='jpeg', quality=80)
    skip_render(page)
    frames.append((path, label))
    print('  frame', label, path.name, flush=True)


def wrap(angle):
    return (angle + 180) % 360 - 180


class Pilot:
    """Holds keys like a player: yaw to the target, surge with braking, heave to depth, photo when framed."""

    def __init__(self, page, mission):
        self.page = page
        self.defs = {entry['id']: entry for entry in CONTRACTS[mission]['deliverables']}
        self.keys = page.evaluate('() => window.__chapter1.controls()')
        self.held = set()
        self.detour = []
        self.last_point = None
        self.shutter_at = 0.0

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
        """Next required, workable deliverable in contract order; a blocked one holds the last station."""
        done = {item['id'] for item in s['items'] if item['done']}
        others = all(item['done'] or not item['required'] or item['kind'] == 'surface' for item in s['items'])
        for item in s['items']:
            entry = self.defs.get(item['id'], {})
            if item['done'] or not item['required'] or 'point' not in entry:
                continue
            if entry['kind'] == 'surface' and not others:
                continue
            if entry.get('after') and entry['after'] not in done:
                return {'kind': 'hold', 'point': self.last_point or s['pos']}
            return entry
        return None

    def steer(self, s, point, stop):
        n, e, z = (a - b for a, b in zip(point, s['pos']))
        dist = math.hypot(n, e)
        surge, sway, heave = (list(s['vel']) + [0, 0, 0])[:3]
        keys = set()
        vertical = z - heave * 1.5
        if abs(vertical) > 0.3:
            keys.add(self.key('heave', int(vertical > 0)))
        heading = wrap(math.degrees(math.atan2(e, n)) - s['heading'])
        if abs(heading) > 6 and dist > 0.5:
            keys.add(self.key('yaw', int(heading < 0)))
        if abs(heading) < 30:
            forward = dist - stop - 1.6 * surge
            if forward > 0.15:
                keys.add(self.key('surge', 0))
            elif forward < -0.15:
                keys.add(self.key('surge', 1))
        elif abs(surge) > 0.15:
            keys.add(self.key('surge', int(surge > 0)))
        if dist < stop + 1.5:
            bow = math.radians(s['heading'])
            side = (0 if stop else e * math.cos(bow) - n * math.sin(bow)) - 1.6 * sway
            if abs(side) > 0.2:
                keys.add(self.key('sway', int(side < 0)))
        return keys, dist, heading, abs(z)

    def tick(self, s):
        if s['twist'] == 'snag':
            self.detour = [list(point) for point in DETOURS['snag']]
            self.press({self.key('surge', 1)})
            return
        if self.detour:
            keys, dist, _, _ = self.steer(s, self.detour[0], 0)
            if dist < 1.2:
                self.detour.pop(0)
            self.press(keys)
            return
        goal = self.target(s)
        if goal is None:
            self.release()
            return
        if goal['kind'] == 'hold':
            self.press(self.steer(s, goal['point'], 0)[0])
            return
        standoff = goal.get('standoff')
        stop = (standoff[0] + standoff[1]) / 2 if standoff and goal['kind'] in ('photo', 'measure') else 0
        keys, dist, heading, vertical = self.steer(s, goal['point'], stop)
        self.last_point = goal['point']
        framed = bool(stop) and abs(dist - stop) < 0.6 and abs(heading) < 8 and vertical < 0.4
        if framed and goal['kind'] == 'measure':
            yaw = set(self.keys['yaw']['keys'] or [])
            keys = {code for code in keys if code in yaw}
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


def frame_beat(page, s, seen, shots, frames):
    beat = s['beat']
    if beat not in seen:
        seen.add(beat)
        if beat == 'establish':
            page.wait_for_timeout(timeout(3500))
        if beat in ('black', 'establish', 'handover', 'report', 'chapter'):
            capture(page, shots / f'{len(frames):02}-{beat}.jpg', frames, beat)
        if beat == 'twist':
            page.wait_for_timeout(timeout(2500))
            capture(page, shots / f'{len(frames):02}-twist.jpg', frames, f'twist {s["twist"]}')
    paper = f'paper{s["paper"]}'
    if beat == 'paper' and paper not in seen:
        seen.add(paper)
        page.wait_for_timeout(timeout(1800))
        capture(page, shots / f'{len(frames):02}-{paper}.jpg', frames, 'K1 paper')


def fly(page, mission, shots, frames):
    page.goto(mission_url(mission))
    page.wait_for_function('() => window.__chapter1?.debug && window.__viewer?.S', timeout=timeout(180000))
    skip_render(page)
    seen = set()
    wait_state(page, lambda st: st['beat'] not in (None, 'waiting'), timeout(120000) / 1000, 'opening never started')
    pilot = None
    start = time.monotonic()
    s = read(page)
    while time.monotonic() - start < timeout(MISSION_LIMIT_S * 1000) / 1000:
        s = read(page)
        frame_beat(page, s, seen, shots, frames)
        if s['beat'] in ('work', 'twist') and not s['settled'] and s['pos']:
            pilot = pilot or Pilot(page, mission)
            pilot.tick(s)
        elif pilot:
            pilot.release()
        if s['report'] and s['report']['done']:
            return s, seen
        page.wait_for_timeout(TICK_MS)
    raise AssertionError(f'{mission}: no settle in time; last {s}')


def check(mission, s, seen):
    required = [item for item in s['items'] if item['required']]
    assert all(item['done'] for item in required), [item['id'] for item in required if not item['done']]
    assert s['settled'] and s['complete'], s
    card = s['report']['card']
    assert card and card['photos'] >= 1 and card['medal'] in ('gold', 'silver', 'bronze'), card
    assert s['report']['outcome']['success'], s['report']
    expected = {'black', 'establish', 'handover', 'work', 'twist', 'report'}
    if mission == 'c1_signoff_exam':
        expected |= {'paper', 'chapter'}
    assert expected <= seen, f'{mission}: missing beats {expected - seen}'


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
