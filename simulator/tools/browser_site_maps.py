"""Review the field chart and seabed in the actual viewer at repeatable, fixed inspection poses.

Run on each revision with its own host and ROV_LOOKS_TAG=before or after. The catalogue sheet uses
the same drawMinimap as the live HUD, with unmodified initial states supplied by the simulator.
"""
import base64
import json
import os
from pathlib import Path

from playwright.sync_api import sync_playwright

from _browser import http_base, launch, timeout
from browser_scene_looks import REAL, build_replay
from qysim import scenarios
from qysim.engine import Simulator
from qysim.server import _json_default

OUT = Path(os.environ.get('ROV_LOOKS_OUT') or Path(__file__).resolve().parents[2] / 'docs/design/site-maps')
TAG = os.environ.get('ROV_LOOKS_TAG', 'after')
LIT_SITES = ('wind_shadow', 'monopile_current', 'cable_survey', 'cable_recheck')
VIEWS = {
    'cable_survey': ((8.39, -.38, 24.19), (10.28, 0, 24.89)),
    'cable_recheck': ((8.39, -.38, 24.19), (10.28, 0, 24.89)),
    'wind_shadow': ((14.7, -12.7, 30.9), (11.2, -11.3, 31.79)),
    'monopile_current': ((25.35, -2.94, 26.93), (24.55, -3.86, 27.76)),
    'tutorial_pool': ((0, -1.7, 5.6), (5, -3.1, 7.8)),
    'pool_gear': ((5.0, -4.95, 7.24), (5.12, -6.7, 7.84)),
    'harbor_surface': ((-12, -8, -1.2), (-72, -36, -1.8)),
    'sonar_search_echoes': ((9, 2.5, 12.5), (14, 2, 13.1)),
    'jacket_inspection': ((10.4, 3.5, 29.8), (14, 6, 31.55)),
    'coral_reef': ((1.2, -2.8, 11.6), (5.2, -2.1, 13.7)),
    'seagrass_meadow': ((0, 1.5, 6.9), (5.6, 1.7, 8.9)),
    'harbor_shallows': ((1.9, 0.6, 4.2), (5.2, 1.9, 5.8)),
    'aquaculture_pen_net': ((1.2, 0, 6), (8, 2, 7)),
    'hull_inspection': ((49, 13, 5.6), (49, 7, 6.6)),
    'wreck_survey': ((36.2, 22.12, 28.2), (38.8, 21.6, 29.8)),
    'open_water': ((2.2, 2.2, 23.3), (5.8, 2.5, 24.8)),
}


def photograph(browser, key, pose):
    page = browser.new_page(viewport={'width': 1600, 'height': 900})
    errors = []
    page.on('pageerror', lambda error: errors.append(str(error)))
    page.on('console', lambda msg: errors.append(msg.text) if 'VALIDATE_STATUS' in msg.text else None)
    site = {'pool_gear': 'tutorial_pool', 'harbor_surface': 'harbor_shallows'}.get(key, key)
    replay, meta = build_replay(key, (site, 42), *pose, int(key in LIT_SITES))
    page.route('**/__site.json', lambda route: route.fulfill(body=json.dumps(replay), content_type='application/json'))
    page.goto(f'{http_base()}/?replay=__site.json&nointro&capture&{REAL}')
    page.wait_for_function('typeof window.__advance === "function" && window.__viewer?.S', timeout=timeout(90000))
    page.add_style_tag(content='#replayBar,#rpSub{display:none!important}')
    page.wait_for_load_state('networkidle', timeout=timeout(90000))
    for _ in range(12):
        page.evaluate('window.__advance(1/15)')
    if key in ('aquaculture_pen_net', 'hull_inspection', 'wreck_survey', 'sonar_search_echoes'):
        page.keyboard.down('Digit3')
        for _ in range(4):
            page.evaluate('window.__advance(1/15)')
        page.wait_for_selector('#flightPeek.visible canvas', timeout=timeout(18000))
    page.screenshot(path=str(OUT / f'{key}-{TAG}.jpg'), type='jpeg', quality=88, timeout=timeout(90000))
    assert not errors, (key, errors)
    page.close()
    print(key, meta['eye_ned'], 'PASS', flush=True)


def overview(browser):
    page = browser.new_page(viewport={'width': 1600, 'height': 900})
    page.route('**/boot.js', lambda route: route.fulfill(content_type='text/javascript', body=''))
    page.goto(http_base() + '/?play=1&nointro')
    page.evaluate("""() => {
      document.body.replaceChildren();
      document.body.style.cssText = 'display:grid;grid-template-columns:repeat(5,1fr);' +
        'background:#0b202a;overflow:visible;height:auto;position:static';
    }""")
    keys = [*scenarios.LIBRARY, 'free_dive_wreck', 'random']
    for key in keys:
        sim = Simulator(key, 42)
        world = sim.world_description()
        state = sim.viewer_state()
        data = json.loads(json.dumps([world, state], default=_json_default))
        paints = page.evaluate("""async ([world, state]) => {
          const {drawMinimap} = await import('/hud/minimap.js');
          const cell = document.createElement('div');
          cell.style.cssText = 'color:#d6e6ea;text-align:center;font:16px system-ui;padding:12px';
          const canvas = document.createElement('canvas');
          canvas.style.cssText = 'width:256px;height:256px;display:block;margin:0 auto 6px';
          cell.append(canvas, world.scenario.key);
          document.body.append(cell);
          let paints = 0;
          const ctx = canvas.getContext('2d');
          for (const name of ['fill', 'stroke', 'strokeRect', 'fillRect', 'fillText']) {
            const original = ctx[name].bind(ctx);
            ctx[name] = function count(...args) {
              paints++;
              return original(...args);
            };
          }
          drawMinimap(canvas, state, world, true);
          return paints;
        }""", data)
        assert paints, key
        print(key, paints, 'canvas paint calls', flush=True)
    page.screenshot(path=str(OUT / f'catalogue-{TAG}.png'), full_page=True)
    page.close()
    print(len(keys), 'maps PASS', flush=True)


# Fixed viewpoints relative to the 78 m repair vessel in the story renderer.
SHIP_VIEWS = {
    'ship_overview': ([55, 41, -70], [0, 5, -5], 37),
    'ship_bow': ([38, 25, 58], [0, 8.8, 16], 43),
    'ship_deck': ([4.8, 25.8, -65], [0, 6.8, -10], 47),
    'ship_plan': ([32, 61, 8], [0, 5.6, 1], 50),
    'ship_stern': ([-12, 11.3, -52], [0, 8, -34], 41),
    'ship_work': ([5.6, 7.8, -33.5], [.2, 7, -23.8], 54),
}


def ship_views(browser, selected):
    page = browser.new_page(viewport={'width': 1600, 'height': 900})
    errors = []
    page.on('pageerror', lambda error: errors.append(str(error)))
    page.on('console', lambda msg: errors.append(msg.text) if 'VALIDATE_STATUS' in msg.text else None)
    page.route('**/boot.js', lambda route: route.fulfill(content_type='text/javascript', body=''))
    page.goto(http_base() + '/?play=1&nointro')
    cost = page.evaluate("""async () => {
      const {createFilmStage} = await import('/story/cinematic/stage3d.js');
      const board = await (await fetch('/story/cinematic/harbor.json')).json();
      const crew = board.sets.strait.actors.find(a => a.kind === 'cableShip').crew;
      const actors = [{kind:'cableShip', swell:0, position:[0,0,0], crew}];
      window.film = await createFilmStage({sets:{vessel:{world:'open_water', actors}}});
      const shot = {set:'vessel', camera:{path:[{t:0, position:[0,20,-60],target:[0,5,0]}]}};
      film.render(shot, 0, 0);
      const ship = film.scene.getObjectByName('cable-ship');
      let triangles = 0;
      let meshes = 0;
      ship.traverseVisible(function measure(item) {
        if (!item.isMesh || item.isSkinnedMesh) return;
        const geometry = item.geometry;
        triangles += (geometry.index || geometry.attributes.position).count / 3;
        meshes++;
      });
      return {triangles, meshes};
    }""")
    print('Cable ship, stationary', cost, flush=True)
    page.wait_for_load_state('networkidle', timeout=timeout(90000))
    for key in selected:
        jpeg = page.evaluate("""([position, target, fov]) => {
          const shot = {set:'vessel', camera:{fov, path:[{t:0,position,target}]}};
          for (let frame = 0; frame < 3; frame++) film.render(shot,0,frame / 20);
          return film.render(shot,0,.15).toDataURL('image/jpeg',.93);
        }""", SHIP_VIEWS[key])
        (OUT / f'{key}-{TAG}.jpg').write_bytes(base64.b64decode(jpeg.split(',')[1]))
        print(key, 'PASS', flush=True)
    page.evaluate('window.film.dispose()')
    assert not errors, errors
    page.close()


def ship_news(browser):
    """Include the actual shot with the in-game TV framing and lower third intact."""
    from trailer.cinematic import PAINTER, frame

    page = browser.new_page(viewport={'width': 1600, 'height': 900})
    errors = []
    page.on('pageerror', lambda error: errors.append(str(error)))
    page.route('**/boot.js', lambda route: route.fulfill(content_type='text/javascript', body=''))
    page.goto(http_base() + '/?play=1&nointro')
    page.evaluate(PAINTER, ['harbor', 'medium', None])
    page.wait_for_load_state('networkidle', timeout=timeout(90000))
    frame(page, 16, OUT / f'ship_news-{TAG}.jpg', settle=3)
    page.evaluate('window.stage.dispose()')
    page.close()
    assert not errors, errors
    print('ship_news PASS', flush=True)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    only = os.environ.get('ROV_LOOKS_ONLY', '').split(',')
    with sync_playwright() as playwright:
        browser = launch(playwright, headless=True)
        if only == [''] or 'catalogue' in only:
            overview(browser)
        for key, pose in VIEWS.items():
            if only == [''] or key in only:
                photograph(browser, key, pose)
        ships = [key for key in SHIP_VIEWS if only == [''] or key in only]
        if ships:
            ship_views(browser, ships)
        if only == [''] or 'ship_news' in only:
            ship_news(browser)
        browser.close()


if __name__ == '__main__':
    main()
