"""Observe the real wave-driven workboat, deck lead and wet cable in one live viewer."""
from time import time_ns

from playwright.sync_api import sync_playwright

from _browser import http_base, launch, timeout, ws_base


def run(page):
    query = f'?ws={ws_base(8792)}&play=1&nointro&quality=performance&room=ph2{time_ns()}'
    page.goto(f'{http_base(8092)}/{query}&scenario=jacket_inspection')
    page.wait_for_function("""() => {
      const viewer = window.__viewer;
      return viewer?.W?.scenario?.key === 'jacket_inspection' && viewer.S?.vessel
        && viewer.scene.getObjectByName('deck-tether')?.visible;
    }""", timeout=timeout(120000))
    # Compare the two displayed ends in world metres, independently of the newer incoming packet.
    page.evaluate("""() => {
      const {THREE, scene} = window.__viewer;
      const boat = scene.getObjectByName('spool-station-boat');
      const lead = boat.getObjectByName('deck-tether');
      const line = scene.getObjectByName('tether-line');
      const tube = scene.getObjectByName('tether-tube');
      function ringCenter(mesh, atEnd) {
        const p = mesh.geometry.attributes.position;
        const ring = new THREE.Vector3();
        const sides = mesh.geometry.index.getX(2) - 1;
        const start = atEnd ? p.count - sides - 1 : 0;
        for (let i = 0; i < sides; i++) {
          ring.add(new THREE.Vector3().fromBufferAttribute(p, start + i));
        }
        return mesh.localToWorld(ring.divideScalar(sides));
      }
      window.checkStern = function checkStern() {
        const wet = new THREE.Vector3().fromBufferAttribute(line.geometry.attributes.position, 0);
        const guide = boat.localToWorld(new THREE.Vector3(0, 0, -5.95));
        const {vessel, tether} = window.__viewer.S;
        const raw = new THREE.Vector3(...vessel.spool).distanceTo(new THREE.Vector3(...tether.nodes[0]));
        const angles = new THREE.Euler().setFromQuaternion(boat.quaternion, 'YXZ');
        const gap = Math.max(wet.distanceTo(ringCenter(lead, true)), wet.distanceTo(ringCenter(tube, false)));
        return {gap, arm: wet.distanceTo(guide), raw,
          heave: boat.position.y, roll: angles.z, pitch: angles.x};
      };
    }""")
    first = page.evaluate('window.checkStern()')
    page.wait_for_function("""first => {
      const next = window.checkStern();
      return ['heave', 'roll', 'pitch'].every(key => Math.abs(first[key] - next[key]) > .0001);
    }""", arg=first, timeout=timeout(60000))
    last = page.evaluate('window.checkStern()')
    for sample in (first, last):
        assert sample['gap'] < .0001 and sample['arm'] < .001 and sample['raw'] < .001, sample
    print('Moving stern and tether endpoints (metres and radians)', first, last, flush=True)


if __name__ == '__main__':
    with sync_playwright() as playwright:
        browser = launch(playwright)
        page = browser.new_page(viewport={'width': 960, 'height': 540})
        errors = []
        page.on('pageerror', lambda error: errors.append(str(error)))
        run(page)
        assert not errors, errors
        browser.close()
