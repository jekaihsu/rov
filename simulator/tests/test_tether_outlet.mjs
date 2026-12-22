// The fixed neck ends at the black protector, while the host measures its lever arm at the hull gland.
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {register} from 'node:module';
import test from 'node:test';
import * as lod from '../viewer/model_lod.js';

register('../tools/three_resolve_hooks.mjs', import.meta.url);
const THREE = await import('three');
const {GLTFLoader} = await import('three/addons/loaders/GLTFLoader.js');
const {MeshoptDecoder} = await import('three/addons/libs/meshopt_decoder.module.js');
const {Cable} = await import('../viewer/cable.js');
const {createFracture} = await import('../viewer/tether/fracture.js');
const {createTetherOutlet} = await import('../viewer/tether/outlet.js');
const {fitDeckClamp} = await import('../viewer/tether/deck_clamp.js');

function modelBytes(level) {
  return readFileSync(new URL('../viewer/' + level.url, import.meta.url));
}

function ringCentre(mesh, start, radial) {
  const centre = new THREE.Vector3();
  const p = new THREE.Vector3();
  const positions = mesh.geometry.attributes.position;
  const first = start ? 0 : positions.count - radial - 1;
  for (let i = 0; i < radial; i++) centre.add(p.fromBufferAttribute(positions, first + i));
  return centre.multiplyScalar(1 / radial);
}

test('all three delivered hull levels carry the line and tube on the outer cap through attitude changes', async () => {
  const levels = Object.values(lod).find(rows => Array.isArray(rows) &&
    modelBytes(rows[0]).includes('Tether spring core'));
  assert.equal(levels?.length, 3);
  const loader = new GLTFLoader().setMeshoptDecoder(MeshoptDecoder);
  const cable = new Cable(new THREE.MeshBasicMaterial(), {segments: 96, radial: 5});
  const pin = createTetherOutlet();
  for (const level of levels) {
    const bytes = modelBytes(level);
    const {scene: model} = await loader.parseAsync(bytes.buffer.slice(bytes.byteOffset, bytes.byteOffset +
      bytes.byteLength), '');
    const pose = new THREE.Group();
    pose.add(model);
    const gland = model.getObjectByName('anchor_tether').position;
    const expectedGland = new THREE.Vector3(0, .27, -.25);
    const expectedCap = new THREE.Vector3(0, .49, -.37);
    assert.ok(gland.distanceTo(expectedGland) < 1e-6);
    for (const [pitch, heading, roll] of [[0, 0, 0], [.45, -1.7, .32], [-.24, 2.8, -.4]]) {
      pose.position.set(-4, -10, 2);
      pose.rotation.set(pitch, heading, roll, 'YXZ');
      const points = [new THREE.Vector3(), new THREE.Vector3(-4, -9, 1), pose.localToWorld(gland.clone())];
      const host = points.map(p => p.clone());
      const tip = pin({model}, points, {broken: false}, pose, gland);
      assert.ok(tip.distanceTo(pose.localToWorld(expectedCap.clone())) < .0005);
      assert.ok(Math.abs(host[2].distanceTo(tip) - Math.hypot(.12, .22)) < .0005);
      assert.deepEqual(points.slice(0, -1), host.slice(0, -1));
      assert.deepEqual(points.at(-1), tip);
      assert.ok(gland.distanceTo(expectedGland) < 1e-6);
      cable.update(points);
      assert.ok(ringCentre(cable.mesh, false, 5).distanceTo(tip) < 1e-6);
    }
  }
  cable.dispose();
});

test('a break keeps the free spool end free and attaches only the surviving vehicle tail', () => {
  const scene = new THREE.Scene();
  const hull = new THREE.Group();
  const core = new THREE.Mesh(new THREE.CylinderGeometry(.009, .009, .17));
  core.name = 'Tether_spring_core';
  core.position.set(.1, .4, -.32);
  hull.add(core);
  scene.add(hull);
  const pin = createTetherOutlet();
  const cable = new Cable(new THREE.MeshBasicMaterial());
  const fracture = createFracture(scene, cable);
  const points = [new THREE.Vector3(), new THREE.Vector3(-1, 2, 3)];
  const state = {broken: true, tail_nodes: [[-.25, 0, -.27], [-1, 0, 1]]};
  const before = structuredClone(state);
  const tip = pin({model: hull}, points, state);
  assert.ok(tip.distanceTo(new THREE.Vector3(.1, .485, -.32)) < 1e-6);
  fracture.update(points, state, tip);
  const [outer, inner, tail] = fracture.group.children;
  assert.deepEqual(outer.position.toArray(), [-1, 2, 3]);
  assert.ok(ringCentre(tail, true, 5).distanceTo(tip) < 1e-6);
  assert.ok(inner.position.distanceTo(new THREE.Vector3(0, -1, -1)) < 1e-6);
  assert.deepEqual(state, before);
  fracture.update(points, {broken: true}, tip);
  assert.ok(!inner.visible && !tail.visible);
  fracture.dispose();
  cable.dispose();
});

test('switching to an ordinary hull or placeholder drops the cached protector and preserves peer nodes', () => {
  const pin = createTetherOutlet();
  const pose = new THREE.Group();
  pose.position.set(1, 2, 3);
  const gland = new THREE.Vector3(0, .12, -.23);
  const core = new THREE.Mesh(new THREE.CylinderGeometry(.009, .009, .2));
  core.name = 'Tether_spring_core';
  const points = [new THREE.Vector3(), new THREE.Vector3(5, 1, 3)];
  assert.ok(pin({model: core}, points, {}).distanceTo(new THREE.Vector3(0, .1, 0)) < 1e-6);
  const ordinary = {model: new THREE.Group()};
  assert.equal(pin(ordinary, points, {}, pose, gland).distanceTo(pose.localToWorld(gland.clone())), 0);
  const previous = points.at(-1).clone();
  assert.equal(pin(null, points, {}), null);
  assert.deepEqual(points.at(-1), previous);
});

test('a hull without a sleeve gets a fitting from its deck up to the gland', () => {
  const hull = new THREE.Group();
  hull.position.set(0, -.2, .01);                       // the model may be centred away from its parent's origin
  const body = new THREE.Mesh(new THREE.BoxGeometry(.4, .3, .7));
  body.position.y = .21;                                // deck at .36 in the model, .16 for the vehicle
  hull.add(body);
  const vehicle = new THREE.Group();
  vehicle.add(hull);
  const gland = new THREE.Vector3(0, .2, .02);
  const clamp = fitDeckClamp(hull, gland);
  vehicle.updateMatrixWorld(true);
  const box = new THREE.Box3().setFromObject(clamp);
  assert.ok(Math.abs(box.min.y - .16) < 1e-6);
  assert.ok(box.max.y > gland.y && box.max.y < gland.y + .02);
  assert.ok(clamp.getWorldPosition(new THREE.Vector3()).distanceTo(gland) < 1e-9);
  assert.equal(fitDeckClamp(hull, new THREE.Vector3(0, .15, -.2)), null);
  const sleeve = new THREE.Object3D();
  sleeve.name = 'Tether_spring_core';
  hull.add(sleeve);
  assert.equal(fitDeckClamp(hull, gland), null);
});

test('the clamp the viewer assumes before the host answers is the one the host uses', () => {
  const number = '(-?[\\d.]+)';
  const viewer = readFileSync(new URL('../viewer/vehicle_models.js', import.meta.url), 'utf8')
    .match(new RegExp(`x1: \\{[^\\n]*gland_body: \\[${number}, ${number}, ${number}\\]`));
  const host = readFileSync(new URL('../qysim/vehicles.py', import.meta.url), 'utf8')
    .match(new RegExp(`X1_PARAMETERS[\\s\\S]*?'gland_body': \\{'value': \\(${number}, ${number}, ${number}\\)`));
  assert.deepEqual(viewer.slice(1).map(Number), host.slice(1).map(Number));
});
