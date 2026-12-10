"""Photograph the R6 review set: spawn pose plus 1 m and 3 m close-ups of hull plating and pen netting.

Every shot is a one-frame replay built from the real simulator (browser_scene_looks.build_replay) at
1600 x 900, medium quality, onboard camera, real fidelity, lamps off. The spawn shot uses the scenario's start
position, heading and pitch. The close-ups march the spawn ray (or a fixed inspection ray) through the
authoritative world SDF and stop 1 m or 3 m short of the first surface, so both versions are framed from the same
place whatever their meshes look like.

  python -m qysim.server --http-port 8092 --ws-port 8792
  ROV_HTTP_PORT=8092 python tools/capture_hull_pen_review.py ../docs/design/hull-pen-r6/review-after
"""
import argparse
import math
from pathlib import Path

import numpy as np
from playwright.sync_api import sync_playwright

from _browser import http_base, launch
from browser_scene_looks import REAL, build_replay
from browser_underwater_shots import capture
from qysim.engine import Simulator

# name: scenario, eye (None = scenario start), heading deg, pitch deg (None = scenario), stand-off metres
SHOTS = {
    'hull_inspection-spawn': ('hull_inspection', None, None, None, None),
    'hull_inspection-3m': ('hull_inspection', None, None, -6, 3.0),
    'hull_inspection-1m': ('hull_inspection', None, None, 0, 1.0),
    'hull_inspection-bilge-3m': ('hull_inspection', (49.0, 13.0, 6.9), 262, -8, 3.0),
    'aquaculture_pen-spawn': ('aquaculture_pen', None, None, None, None),
    'aquaculture_pen-3m': ('aquaculture_pen', (3.0, -4.0, 3.0), 0, 0, 3.0),
    'aquaculture_pen-1m': ('aquaculture_pen', (3.0, -4.0, 3.0), 0, 0, 1.0),
    # hole-0 opens at north 6.08 m: the ray would pass through it, so these two eyes are placed directly
    'aquaculture_pen-tear-3m': ('aquaculture_pen', (3.08, 1.17, 7.0), 0, 0, None),
    'aquaculture_pen-tear-2m': ('aquaculture_pen', (4.08, 1.17, 7.0), 0, 0, None),
    # Oblique on hole-0's upper lip (depth 6 m, panel centre 6.08 E 1.17): 2.5 m away, 45 degrees off the panel
    # normal and a little below it, so the rolled lip and the broken mesh ends show instead of the open hole.
    'aquaculture_pen-tear-oblique-2m': ('aquaculture_pen', (4.3, -0.6, 6.9), 45, 20, None),
    'aquaculture_pen-bottom-3m': ('aquaculture_pen', (24.0, 6.0, 12.0), 0, -60, 3.0),
}


def direction(heading, pitch):
    h = math.radians(heading)
    p = math.radians(pitch)
    return np.array([math.cos(h) * math.cos(p), math.sin(h) * math.cos(p), -math.sin(p)])


def first_hit(sim, eye, ray, reach=30.0):
    """Distance along the ray to the first collider surface (world SDF sphere tracing)."""
    travelled = 0.0
    while travelled < reach:
        gap = float(sim.world.sdf(eye + ray * travelled)[0])
        if gap < 0.01:
            return travelled
        travelled += max(gap * 0.9, 0.01)
    raise ValueError(f'no surface within {reach} m of {eye.tolist()}')


def pose(name):
    scenario, eye, heading, pitch, stand_off = SHOTS[name]
    sim = Simulator(scenario, 42, model_id='falcon')
    sc = sim.scenario
    eye = np.array(eye if eye is not None else sc.start_pos, float)
    heading = sc.start_heading_deg if heading is None else heading
    pitch = getattr(sc, 'start_pitch_deg', 0.0) if pitch is None else pitch
    ray = direction(heading, pitch)
    if stand_off is not None:
        eye = eye + ray * (first_hit(sim, eye, ray) - stand_off)
    return scenario, eye.tolist(), (eye + ray * 4.0).tolist()


def lead_tether_away(replay, eye, target):
    """Run the placed tether from the surface behind the vehicle down to its tail (spool end first, as the
    server sends it), so the cable stays out of the onboard view in both versions."""
    ahead = np.array(target) - np.array(eye)
    back = -ahead[:2] / np.linalg.norm(ahead[:2])
    nodes = [[eye[0] + back[0] * (0.3 + 0.4 * i), eye[1] + back[1] * (0.3 + 0.4 * i), eye[2] * (1 - i / 8)]
             for i in reversed(range(9))]
    for frame in replay['clips'][0]['frames']:
        frame['tether']['nodes'] = nodes


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('out', type=Path)
    parser.add_argument('--shot', nargs='+', choices=sorted(SHOTS), default=list(SHOTS))
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as playwright:
        browser = launch(playwright)
        for name in args.shot:
            scenario, eye, target = pose(name)
            page = browser.new_page(viewport={'width': 1600, 'height': 900}, device_scale_factor=1)
            errors = []
            page.on('pageerror', lambda error: errors.append(str(error)))
            page.on('console', lambda msg: errors.append(msg.text) if 'Shader Error' in msg.text else None)
            replay, _ = build_replay(name, (scenario, 42), eye, target, 0)
            lead_tether_away(replay, eye, target)
            info = capture(page, http_base(8092), REAL, name, replay, args.out, 8)
            assert not errors, errors
            print(name, [round(v, 2) for v in eye], info['bytes'], flush=True)
            page.close()
        browser.close()


if __name__ == '__main__':
    main()
