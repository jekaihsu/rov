// The host lays the cable on a rounded slab. Where the drawn hull stands out of it, the drawn cable goes round the
// hull as drawn: over the shoulder of a float instead of through it, smoothly, and unchanged away from the hull.
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {register} from 'node:module';
import test from 'node:test';

register('../tools/three_resolve_hooks.mjs', import.meta.url);
const THREE = await import('three');
const {DrawnPath} = await import('../viewer/tether/drawn_path.js');
const {HullLift} = await import('../viewer/tether/hull_lift.js');
const {CABLE_RADIUS_M} = await import('../viewer/tether/jacket.js');
const {SurfaceLift} = await import('../viewer/tether/surface_lift.js');

const SLAB = {width: .1144, radius: .1716};             // qysim.tether_hull.hull_slab of the x1

function hull(file) {
  const bytes = readFileSync(new URL('../viewer/models/' + file, import.meta.url));
  const {nodes} = JSON.parse(bytes.subarray(20, 20 + bytes.readUInt32LE(12)).toString());
  const {translation, extras} = nodes.find(node => node.name === 'tether_outlet');
  const pose = new THREE.Group();
  const outlet = new THREE.Object3D();
  outlet.position.fromArray(translation);
  outlet.userData = extras;
  pose.add(outlet);
  pose.position.set(4, -8, 2);
  pose.rotation.set(.2, 1.1, -.3);
  pose.updateMatrixWorld(true);
  return {pose, outlet};
}

// Across the back and over the side at a given station, on the slab the host collides with.
function overTheSide(station, nodes = 18) {
  const from = SLAB.radius + CABLE_RADIUS_M;
  return Array.from({length: nodes + 1}, function node(_, i) {
    const s = i / nodes * .9;
    if (s < SLAB.width) return new THREE.Vector3(s, from, station);
    const turn = Math.min(Math.PI / 2, (s - SLAB.width) / from);
    const down = Math.max(0, s - SLAB.width - from * Math.PI / 2);
    return new THREE.Vector3(SLAB.width + from * Math.sin(turn), from * Math.cos(turn) - down, station);
  });
}

function drawn(points, pose, lift) {
  const world = points.map(p => pose.localToWorld(p.clone()));
  const rings = Array.from({length: 401}, () => new THREE.Vector3());
  new DrawnPath().set(world, {pull: () => 5, lift}).place(rings);
  return rings.map(p => pose.worldToLocal(p));
}

test('a cable over the side goes round the shoulder of the float', () => {
  const {pose, outlet} = hull('observation_rov.glb');
  const [half, top] = outlet.userData.cable_rest[0];
  const back = outlet.position.y + top;
  const inside = p => Math.min(half - Math.abs(p.x), back - p.y);
  const points = overTheSide(0);
  const bare = drawn(points, pose, null);
  assert.ok(Math.max(...bare.map(inside)) > .035, 'without the lift it runs through the float');
  const lifted = drawn(points, pose, HullLift.of(outlet));
  const middle = lifted.slice(1, -1);
  assert.ok(Math.max(...middle.map(inside)) < .003);
  assert.ok(Math.max(...middle.filter(p => p.y > 0).map(p => -inside(p))) < .02, 'and stays close to it');
  lifted.forEach((p, i) => {
    if (bare[i].y < outlet.position.y + top - .35) assert.ok(p.distanceTo(bare[i]) < 1e-9);
  });
});

test('the lift changes gradually along the hull and ends past the float', () => {
  const {pose, outlet} = hull('observation_rov.glb');
  const lift = HullLift.of(outlet).watch();
  const moved = (x, y, z) => pose.worldToLocal(lift.apply(pose.localToWorld(new THREE.Vector3(x, y, z)))).y - y;
  for (let mm = 0; mm < 500; mm++) {
    const z = .1 + mm / 1000;
    assert.ok(Math.abs(moved(.2, .15, z + .001) - moved(.2, .15, z)) < .0011, `at ${z}`);
  }
  assert.ok(moved(.2, .15, 0) > .05);
  assert.ok(Math.abs(moved(.2, .15, .6)) < 1e-9);
  assert.ok(Math.abs(moved(0, .5, 0)) < 1e-9);
  assert.ok(Math.abs(moved(.2, -.4, 0)) < 1e-9);
});

test('it works together with the sleeves of the site, and a hull that fits the slab needs none', () => {
  const {pose, outlet} = hull('observation_rov.glb');
  const both = new SurfaceLift([]);
  both.hull = HullLift.of(outlet);
  const alone = drawn(overTheSide(0), pose, HullLift.of(outlet));
  drawn(overTheSide(0), pose, both).forEach((p, i) => assert.ok(p.distanceTo(alone[i]) < 1e-12));
  assert.equal(HullLift.of(new THREE.Object3D()), null);
  assert.equal(HullLift.of(undefined), null);
});
