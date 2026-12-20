"""Record a controlled worn-line release in the commissioning pool and inspect both ends in the replay viewer.

The imposed wear and the retrieval command are the fixture inputs. Motion, break point, segment tensions,
vehicle pose and recovery of the spool side come from the normal host. No replay nodes are replaced.
"""
import argparse
import json
from pathlib import Path

import numpy as np
from playwright.sync_api import sync_playwright

import browser_scene_looks as looks
from _browser import launch
from qysim.debrief import extract_events_from_frames
from qysim.engine import Simulator
from qysim.server import _json_default
from qysim.tether import Tether, TetherParams

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT.parent / 'docs' / 'design' / 'cable-operations'
RECORDING = ROOT / 'output' / 'line-release.json'


def record():
    sim = Simulator('tutorial_pool', 42)
    state = sim.vehicle.s
    initial = sim.tether
    params = TetherParams(chafe_failure=True, reel_mode='hold')
    line = Tether(sim.world, initial.spool, initial.x[-1], 6.7, params, initial.gland_body)
    line.settle(2., state.pos, state.q)
    sim.tether = line
    frames = []
    world = sim.world_description()
    for tick in range(451):
        if tick == 60:
            line.chafe[int(len(line.l0) * .79)] = params.chafe_limit_j * 1.01
        if tick == 85:
            line.reel_command('haul_in')
        if tick == 340:
            line.reel_command('hold')
        sim.step(.01)
        if tick % 5 == 0:
            frames.append(json.loads(json.dumps(sim.viewer_state(), default=_json_default)))
    events = [e for e in extract_events_from_frames(frames) if e['kind'] == 'tether_break']
    assert len(events) == 1 and events[0]['where'] == 'chafe'
    assert not frames[10]['tether']['broken']
    after = frames[12]['tether']
    assert after['nodes'][-1] == after['tail_nodes'][-1]
    end = frames[-1]['tether']
    gap = np.linalg.norm(np.subtract(end['nodes'][-1], end['tail_nodes'][-1]))
    assert gap > .35 and after['length'] > end['length']
    assert after['tail_length'] == end['tail_length']
    print('test-pool release', after['fracture'], 'end separation', round(gap, 3), flush=True)
    print('last tips', end['nodes'][-1], end['tail_nodes'][-1], 'ROV', frames[-1]['pos'], flush=True)
    clip = {'key': 'tutorial_pool', 'title': world['scenario']['name'], 'world': world, 'frames': frames, 'script': []}
    data = {'format': 1, 'hz': 20, 'clips': [clip]}
    RECORDING.parent.mkdir(parents=True, exist_ok=True)
    RECORDING.write_text(json.dumps(data, default=_json_default, ensure_ascii=False), encoding='utf8')
    return json.loads(RECORDING.read_text(encoding='utf8'))


def review(recording):
    looks.OUT = OUT
    clip = recording['clips'][0]
    view = [[1.55, 1.25, 2.9], [.8, -1.21, 3.75]]
    with sync_playwright() as playwright:
        browser = launch(playwright, headless=True)
        for label, offset in [('held', 0), ('released', 69)]:
            page = browser.new_page(viewport={'width': 1600, 'height': 900})
            errors = []
            page.on('pageerror', lambda err: errors.append(str(err)))
            selected = clip['frames'][offset]
            still = [{**selected, 't': i * .5} for i in range(3)]
            replay = {**recording, 'clips': [{**clip, 'frames': still}]}
            looks.capture(page, looks.THIRD, label, replay, view)
            assert not errors, errors
            page.close()
        browser.close()
    print('browser_line_release PASS', flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--record-only', action='store_true')
    args = parser.parse_args()
    result = record()
    if not args.record_only:
        review(result)
