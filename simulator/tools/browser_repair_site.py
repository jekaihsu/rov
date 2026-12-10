"""Capture chapter four's cable worksites in the real onboard renderer from repeatable survey poses.

Writes docs/design/chapter4-k4/<pose>.jpg (onboard HUD, 1600x900, medium, real) and the two clean title-card
sources docs/design/scenes/plates/cable_repair.jpg and cable_perimeter.jpg (?trailer=1: no HUD, labels or aids);
`python tools/build_chapter_plates.py cable_repair cable_perimeter` cuts the card plates from those.
Pass pose names to capture only those.
"""
import os
from pathlib import Path

from playwright.sync_api import sync_playwright

from _browser import http_base, launch
from browser_underwater_shots import build_replay, capture, look_pose
from qysim.cable_repair import RepairBed, perimeter_site, repair_site

DOCS = Path(__file__).resolve().parents[2] / 'docs/design'
OUT = DOCS / 'chapter4-k4'
PLATES = DOCS / 'scenes/plates'


def aim(eye, target):
    return (eye, *look_pose(eye, target))


def handover(scenario, seconds=5.0):
    """Pose after the opening beat: the vehicle left neutral from the scenario's start pose (C4-2 drifts)."""
    import math
    from qysim.engine import Simulator
    sim = Simulator(scenario, seed=42)
    for _ in range(int(seconds / 0.01)):
        sim.step(0.01)
    heading = math.degrees(float(sim.vehicle.euler[2]))
    pitch = math.degrees(float(sim.vehicle.euler[1]))
    return [float(v) for v in sim.vehicle.s.pos], heading, pitch


def poses():
    """name -> (scenario key, (eye NED, heading, pitch), lamp level, clean plate)."""
    bed = RepairBed()
    repair = repair_site()
    perimeter = perimeter_site()
    shore_tip = bed.point(0, -.72, .29)
    housing = bed.point(1.3, 2.1, .2)
    return {
        'deployment': (repair.key, (repair.start_pos, repair.start_heading_deg, repair.start_pitch_deg), 0, False),
        'perimeter': (perimeter.key, handover(perimeter.key), 0, False),
        'fracture': (repair.key, aim(bed.point(-1.55, -.2, .95), shore_tip), 1, False),
        'furrow': (repair.key, aim(bed.point(-4.2, -2.1, 1.6), bed.point(0, 0, 0)), 1, False),
        'housing': (perimeter.key, aim(bed.point(-.4, 2.3, .95), housing), 1, False),
        'recovery': (repair.key, aim((-1, 2, 7), (4, 5, 3.2)), 0, False),
        'cable_repair': (repair.key, aim(bed.point(-2.1, -.55, 1.05), bed.point(0, 0, 0)), 1, True),
        'cable_perimeter': (perimeter.key, aim(bed.point(-.6, 1.9, .85), housing), 1, True),
    }


def main():
    only = set(os.environ.get('ROV_REPAIR_POSES', '').split())
    errors = []
    OUT.mkdir(parents=True, exist_ok=True)
    PLATES.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as playwright:
        browser = launch(playwright)
        for name, (scenario, pose, lamp, clean) in poses().items():
            if only and name not in only:
                continue
            page = browser.new_page(viewport={'width': 1600, 'height': 900})
            page.on('pageerror', lambda error: errors.append(str(error)))
            replay, _ = build_replay(name, scenario, None, lamp, pose)
            query = 'quality=medium&fidelity=real&cam=onboard' + ('&trailer=1' if clean else '')
            capture(page, http_base(), query, name, replay, PLATES if clean else OUT, 12)
            page.close()
        browser.close()
    assert not errors, errors


if __name__ == '__main__':
    main()
