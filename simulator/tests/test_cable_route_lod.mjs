// Measure the cable actually sent to the renderer, without using its adaptive station list.
import {register} from 'node:module';
import assert from 'node:assert/strict';
import test from 'node:test';

register('../tools/three_resolve_hooks.mjs', import.meta.url);
const THREE = await import('three');
const {buildCableShip} = await import('../viewer/story/cinematic/cable_ship.js');
const {cableRun} = await import('../viewer/story/cinematic/ship_equipment.js');
const {gripStations, wheelY, pitchRadius} = await import('../viewer/story/cinematic/ship_hydraulics.js');
const {HULL} = await import('../viewer/story/cinematic/cable_ship_hull.js');
const aft = -HULL.length / 2;

function installedTube(working) {
  const original = globalThis.document;
  const gradient = {addColorStop() {}};
  const ctx = new Proxy({}, {get: () => () => gradient});
  globalThis.document = {createElement: () => ({getContext: () => ctx})};
  try {
    const ship = buildCableShip({working, separateParts: true});
    return ship.group.getObjectByName('stern-cable-run').geometry;
  } finally {
    if (original) globalThis.document = original;
    else delete globalThis.document;
  }
}

function checkRings(tube, sides) {
  const {position, normal} = tube.attributes;
  const centres = [];
  const stride = sides + 1;
  for (let start = 0; start < position.count; start += stride) {
    const centre = new THREE.Vector3();
    // Skip the UV seam's duplicate vertex when recovering each centre.
    for (let i = start; i < start + sides; i++) centre.add(new THREE.Vector3().fromBufferAttribute(position, i));
    centres.push(centre.divideScalar(sides));
    let innerRadius = Infinity;
    for (let i = start; i <= start + sides; i++) {
      const p = new THREE.Vector3().fromBufferAttribute(position, i);
      const n = new THREE.Vector3().fromBufferAttribute(normal, i);
      innerRadius = Math.min(innerRadius, Math.hypot(p.y - wheelY, p.z - aft));
      const radial = p.sub(centre);
      assert.ok(Math.abs(radial.length() - .084) < .000003);
      assert.ok(radial.normalize().dot(n) > .99999);
      if (start) assert.ok(new THREE.Vector3().fromBufferAttribute(normal, i - stride).dot(n) > .95);
    }
    if (centre.z < aft + .5 && centre.y > wheelY) {
      assert.ok(Math.abs(innerRadius - (pitchRadius - .084)) < .001, 'jacket meets wheel');
    }
  }
  for (const z of gripStations) {
    const i = centres.findIndex(p => p.z < z);
    const f = (z - centres[i - 1].z) / (centres[i].z - centres[i - 1].z);
    const x = [];
    for (let j = 0; j < sides; j++) {
      const k = i * stride + j;
      x.push(THREE.MathUtils.lerp(position.getX(k - stride), position.getX(k), f));
    }
    assert.ok(Math.min(...x) < -.0839 && Math.max(...x) > .0839, 'both jaws touch the jacket');
  }
  return centres;
}

for (const working of [false, true]) {
  const variant = working ? 'working' : 'parked';
  test(`${variant} stern cable respects the mesh budget and follows the original spline`, t => {
    const tube = installedTube(working);
    const faces = tube.index.count / 3;
    assert.ok(faces <= (working ? 3500 : 1400));
    assert.equal(tube.parameters.radialSegments, working ? 12 : 6);
    const centres = checkRings(tube, tube.parameters.radialSegments);
    const chords = centres.slice(1).map((p, i) => new THREE.Line3(centres[i], p));
    const spline = new THREE.CatmullRomCurve3(cableRun(working).map(p => new THREE.Vector3(...p)));
    assert.ok(centres[0].distanceTo(spline.getPoint(0)) < .000003);
    assert.ok(centres.at(-1).distanceTo(spline.getPoint(1)) < .000003);
    const worst = {jaws: 0, wheel: 0, guides: 0, elsewhere: 0};
    const target = new THREE.Vector3();
    for (const p of spline.getPoints(18000)) {
      let nearest = Infinity;
      for (const line of chords) {
        nearest = Math.min(nearest, p.distanceToSquared(line.closestPointToPoint(p, true, target)));
      }
      let zone = 'elsewhere';
      if (p.z <= aft + 1 && p.y >= wheelY - .25) zone = 'wheel';
      else if (p.z < -26.5 && p.z > -30.5) zone = 'jaws';
      else if (p.z < -22 && p.z > aft + 1) zone = 'guides';
      worst[zone] = Math.max(worst[zone], 1000 * Math.sqrt(nearest));
    }
    t.diagnostic(`${faces} triangles, peak centreline error in mm ${JSON.stringify(worst)}`);
    assert.ok(worst.jaws < 1 && worst.wheel < 1 && worst.guides < 1 && worst.elsewhere < 2.5);
  });
}
