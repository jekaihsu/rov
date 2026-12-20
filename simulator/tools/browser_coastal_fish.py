"""Compare real-mode school passes in the viewer. Run from simulator/ with a live viewer server.

    python tools/browser_coastal_fish.py [--before REV] [--only mullet]

A comparison substitutes only the two previous viewer modules. The replay, schools, water and camera stay fixed.
"""
import argparse
import json
import subprocess
from pathlib import Path

from playwright.sync_api import sync_playwright

from _browser import http_base, launch, timeout
from browser_scene_looks import REAL, build_replay
from qysim.engine import Simulator

OUT = Path(__file__).resolve().parents[2] / 'docs/design/cable-operations/fish'
SEED = 42
# Vehicle offset from school-3 in NED metres. The initial track of each school is north.
VIEWS = {
    'mullet': ('seagrass_meadow', (-.15, -2.10, -.15)),
    'bannerfish': ('coral_reef', (-.15, -1.75, -.18)),
    'barracuda': ('open_water', (-.25, -2.68, -.19)),
}


def previous_modules(page, revision):
    for module in ('fish_life.js', 'fish_schools.js'):
        source = subprocess.check_output(['git', 'show', f'{revision}:simulator/viewer/{module}'])
        page.route(f'**/{module}', lambda route, *, body=source: route.fulfill(
            body=body, content_type='text/javascript'))


def photograph(browser, species, replay, revision):
    page = browser.new_page(viewport={'width': 1600, 'height': 900}, device_scale_factor=1)
    errors = []
    page.on('pageerror', lambda error: errors.append(str(error)))
    page.on('console', lambda msg: errors.append(msg.text) if 'VALIDATE_STATUS' in msg.text else None)
    if revision:
        previous_modules(page, revision)
    page.route('**/__fish.json', lambda route: route.fulfill(body=json.dumps(replay), content_type='application/json'))
    page.goto(f'{http_base()}/?replay=__fish.json&nointro&capture&{REAL}')
    page.wait_for_function('typeof window.__advance === "function" && window.__viewer?.S', timeout=timeout(90000))
    page.add_style_tag(content='#replayBar,#rpSub{display:none!important}')
    page.wait_for_load_state('networkidle', timeout=timeout(90000))
    page.evaluate('window.__advance(1/15)')
    page.wait_for_function('''() => {
      const mesh = window.__viewer.scene.getObjectByName('fish-school-3-distance');
      return !!mesh?.material.map;
    }''', timeout=timeout(15000))
    for _ in range(10):
        page.evaluate('window.__advance(1/15)')
    seen = page.evaluate("""() => {
      const v = window.__viewer;
      const school = v.scene.getObjectByName('fish-school-3-group');
      const result = {count: 0, triangles: 0, species: []};
      school.traverseVisible(mesh => {
        if (!mesh.isInstancedMesh || !mesh.material.map) return;
        result.count += mesh.count;
        result.triangles += mesh.count * mesh.geometry.index.count / 3;
        if (mesh.userData.fishLevel !== 'card') result.species.push(mesh.geometry.userData.fishSpecies);
      });
      return result;
    }""")
    expected = next(s for s in replay['clips'][0]['world']['habitat']['fish_schools'] if s['id'] == 'school-3')
    assert seen['count'] == expected['count'] and seen['species'], (species, seen, errors)
    if not revision:
        assert set(seen['species']) == {species}, seen
    path = OUT / f"{species}-{'before' if revision else 'after'}.jpg"
    page.screenshot(path=str(path), type='jpeg', quality=91, timeout=timeout(90000))
    assert not errors, errors
    print(path.name, seen, flush=True)
    page.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--before', help='also capture the two fish modules from this revision')
    parser.add_argument('--only', choices=VIEWS)
    args = parser.parse_args()
    OUT.mkdir(exist_ok=True, parents=True)
    with sync_playwright() as playwright:
        browser = launch(playwright, headless=True)
        for species, (key, offset) in VIEWS.items():
            if args.only and args.only != species:
                continue
            schools = Simulator(key, SEED).world_description()['habitat']['fish_schools']
            target = next(school['pos'] for school in schools if school['id'] == 'school-3')
            eye = [a + b for a, b in zip(target, offset)]
            replay, _ = build_replay(key, (key, SEED), eye, target, 0)
            if args.before:
                photograph(browser, species, replay, args.before)
            photograph(browser, species, replay, None)
        browser.close()


if __name__ == '__main__':
    main()
