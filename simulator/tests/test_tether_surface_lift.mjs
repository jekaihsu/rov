// Where a joint is drawn thicker than it collides, the drawn cable lies on what is drawn: outside the sleeve all along
// its length, unchanged elsewhere, without a kink where the sleeve begins, and with both its ends where they were.
import assert from 'node:assert/strict';
import {register} from 'node:module';
import test from 'node:test';

register('../tools/three_resolve_hooks.mjs', import.meta.url);
const THREE = await import('three');
const {buildStructures} = await import('../viewer/structures.js');
const {DrawnPath} = await import('../viewer/tether/drawn_path.js');
const {CABLE_RADIUS_M} = await import('../viewer/tether/jacket.js');
const {SurfaceLift} = await import('../viewer/tether/surface_lift.js');

const LEG_M = 0.6;
const NODE_M = 0.03;                        // height at which the solver carries the cable's centre line
const sleeve = {a: new THREE.Vector3(0, -0.7, 0), b: new THREE.Vector3(0, 0.7, 0), radius: LEG_M + 0.04};

// One and a half turns round a vertical leg, climbing through the sleeve and well past both its ends.
function helix(climb = 3.6, turns = 1.5, nodes = 36) {
  return Array.from({length: nodes + 1}, function node(_, i) {
    const angle = 2 * Math.PI * turns * i / nodes;
    return new THREE.Vector3(Math.cos(angle) * (LEG_M + NODE_M), climb * (i / nodes - 0.5),
      Math.sin(angle) * (LEG_M + NODE_M));
  });
}

function drawn(points, lift, count = 721) {
  const rings = Array.from({length: count}, () => new THREE.Vector3());
  new DrawnPath().set(points, {pull: () => 60, lift}).place(rings);
  return rings;
}

function sharpestTurn(rings) {
  let worst = 0;
  for (let i = 1; i < rings.length - 1; i++) {
    const before = rings[i].clone().sub(rings[i - 1]);
    const after = rings[i + 1].clone().sub(rings[i]);
    if (before.length() > 1e-6 && after.length() > 1e-6) worst = Math.max(worst, before.angleTo(after));
  }
  return THREE.MathUtils.radToDeg(worst);
}

test('a cable wound round a joint is drawn on its sleeve, and elsewhere where it was', () => {
  const points = helix();
  const bare = drawn(points, null);
  const lifted = drawn(points, new SurfaceLift([sleeve]));
  const hidden = bare.filter(p => Math.abs(p.y) < 0.7 && Math.hypot(p.x, p.z) < sleeve.radius + CABLE_RADIUS_M);
  assert.ok(hidden.length > 200, 'without the lift it runs inside the sleeve');
  lifted.forEach(function check(p, i) {
    const from = Math.hypot(p.x, p.z);
    if (Math.abs(p.y) <= 0.7) {
      assert.ok(from > sleeve.radius + CABLE_RADIUS_M && from < sleeve.radius + 0.02, `${from} at ${p.y}`);
    }
    if (Math.abs(p.y) > 0.86) assert.ok(p.distanceTo(bare[i]) < 1e-9);
  });
  assert.ok(sharpestTurn(lifted) < sharpestTurn(bare) + 3);
});

test('the lift changes gradually with the place', () => {
  const lift = new SurfaceLift([sleeve]).watch([new THREE.Vector3(-1, -2, -1), new THREE.Vector3(1, 2, 1)]);
  function moved(from, y) {
    return lift.apply(new THREE.Vector3(from, y, 0)).x - from;
  }
  for (let mm = 0; mm < 300; mm++) {
    const from = LEG_M - 0.05 + mm / 1000;
    const step = moved(from + 0.001, 0) - moved(from, 0);
    assert.ok(step <= 1e-9 && step > -0.001, 'points keep their order away from the leg');
    const past = 0.6 + mm / 1000;
    assert.ok(Math.abs(moved(LEG_M + NODE_M, past + 0.001) - moved(LEG_M + NODE_M, past)) < 0.0004);
  }
  assert.equal(moved(sleeve.radius + 0.1, 0), 0);
  assert.equal(moved(LEG_M + NODE_M, 0.86), 0);
});

test('both ends of the cable stay on the spool and on the vehicle', () => {
  const points = helix(0.8, 1, 24);
  const rings = drawn(points, new SurfaceLift([sleeve]), 300);
  assert.ok(rings[0].distanceTo(points[0]) < 1e-12);
  assert.ok(rings.at(-1).distanceTo(points.at(-1)) < 1e-12);
});

test('the sleeves are the ones the jacket draws, and there are none at low detail', () => {
  const world = {seabed_depth: 30, obstacles: [
    {type: 'cylinder', name: 'leg', kind: 'jacket_leg', p0: [2, 3, -4], p1: [2, 3, 20], radius: LEG_M},
    {type: 'cylinder', name: 'brace', kind: 'brace', p0: [2, 3, 8], p1: [12, 3, 8], radius: 0.25},
  ]};
  const options = {makeMaterial: () => new THREE.MeshBasicMaterial()};
  const set = buildStructures(world, {...options, detail: 'high'});
  assert.equal(set.sleeves.length, 1);
  const [{a, b, radius}] = set.sleeves;
  assert.ok(Math.abs(radius - 0.64) < 1e-9);
  assert.ok(a.clone().lerp(b, 0.5).distanceTo(new THREE.Vector3(-3, -8, 2)) < 1e-6);
  assert.ok(Math.abs(a.distanceTo(b) - 1.4) < 1e-9);
  assert.equal(buildStructures(world, {...options, detail: 'low'}).sleeves.length, 0);
});
