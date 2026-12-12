// Hit-test both sides of each mechanical joint against the shipped vehicle meshes at all LODs.
// The camera and bracket are expressed in the vehicle's CG frame, before pitch, yaw and roll.
import {register} from 'node:module';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import test from 'node:test';
import {FLEET} from '../viewer/career/save.js';

register('../tools/three_resolve_hooks.mjs', import.meta.url);
const THREE = await import('three');
const {createVehicleModel} = await import('../viewer/vehicle_models.js');
const {applyVehicleTools} = await import('../viewer/career/tool_models.js');

// Use the viewer's own loader and decoder. No image pixels are needed for a geometry test.
globalThis.document = {baseURI: new URL('../viewer/', import.meta.url).href};
globalThis.self = globalThis;
globalThis.createImageBitmap = async function image() { return {}; };
const fetchBlob = globalThis.fetch;
globalThis.fetch = async function localFile(url) {
  if (String(url).startsWith('blob:')) return fetchBlob(url);
  const data = await readFile(new URL(url, document.baseURI));
  return new Response(data);
};

function rayDepth(root, x, y, direction) {
  const ray = new THREE.Raycaster(new THREE.Vector3(x, y, direction < 0 ? 1.5 : 0),
    new THREE.Vector3(0, 0, direction));
  const hit = ray.intersectObject(root, true)[0];
  return hit?.point.z;
}

function checkMount(vehicle, tool, feet, label) {
  vehicle.root.updateMatrixWorld(true);
  const surface = feet.map(([x, y]) => rayDepth(vehicle.model, x, y, -1));
  applyVehicleTools(vehicle, [tool]);
  vehicle.root.updateMatrixWorld(true);
  const kit = vehicle.toolKit;
  const near = kit.levels[0].object;
  assert.equal(near.children.length, 1);
  assert.equal(kit.levels[1].object.children.length, 0);
  assert.equal(kit.levels[1].distance, 12);
  vehicle.model.visible = false;
  let visibleKit = false;
  vehicle.root.traverseVisible(function detect(node) {
    if (node === kit) visibleKit = true;
  });
  assert.equal(visibleKit, false, label + ' onboard draw');
  vehicle.model.visible = true;
  for (const [index, [x, y]] of feet.entries()) {
    const foot = rayDepth(near, x, y, 1);
    const engagement = 1000 * (surface[index] - foot);
    assert.ok(engagement > 0 && engagement < 6, label + ' ' + tool + ' engagement: ' + engagement + ' mm');
  }
  const local = near.children[0].getWorldPosition(new THREE.Vector3());
  vehicle.root.rotation.set(.38, -.9, .55);
  vehicle.root.position.set(22, -13, 5);
  vehicle.root.updateMatrixWorld(true);
  const after = near.children[0].getWorldPosition(new THREE.Vector3());
  assert.ok(local.distanceTo(vehicle.root.worldToLocal(after)) < 1e-8, label + ' CG drift');
  vehicle.root.rotation.set(0, 0, 0);
  vehicle.root.position.set(0, 0, 0);
  applyVehicleTools(vehicle, []);
}

test('inspection feet and recovery basket contact the frame at every authored level', async function allHulls() {
  const [observation, compact, large] = FLEET;
  for (const [id, assets, spread, y] of [
    [observation, 'training', .032, -.06], [observation, 'generic', .032, -.06],
    [compact, 'training', .175, -.075], [large, 'training', .064, .055],
  ]) {
    for (const lod of [0, 1, 2]) {
      const vehicle = await createVehicleModel(id, {assets, lod, coverDistance: 0});
      assert.ifError(vehicle.loadError);
      const label = [id, assets, lod].join(' ');
      checkMount(vehicle, 'imaging_sonar', [[-spread, y], [spread, y]], label);
      if (vehicle.arm) checkMount(vehicle, 'gripper', [[-.245, -.226], [-.105, -.226]], label);
      vehicle.dispose();
    }
  }
});

test('exported sockets retain their surface normals, contact reach and optical baseline', async function bake() {
  const {LASER_BASELINE_M} = await import('../viewer/career/laser_scaler.js');
  const vehicle = {model: new THREE.Group(), cameraAnchor: new THREE.Vector3(0, .03, .39)};
  for (const id of ['laser_scaler', 'cp_probe', 'ut_gauge', 'imaging_sonar']) {
    applyVehicleTools(vehicle, [id]);
    const mesh = vehicle.toolKit.getObjectByName(id);
    const {position, normal, color} = mesh.geometry.attributes;
    assert.equal(normal.normalized, true);
    assert.equal(color.normalized, true);
    assert.equal(position.count, normal.count);
    assert.equal(position.count, color.count);
    for (const index of mesh.geometry.index.array) assert.ok(index < position.count);
    const apertures = [[], []];
    const axis = new THREE.Vector3();
    mesh.geometry.computeBoundingBox();
    const reach = mesh.geometry.boundingBox.max.z;
    for (let i = 0; i < position.count; i++) {
      assert.ok(Math.abs(axis.fromBufferAttribute(normal, i).length() - 1) < .01, id + ' unit normals');
      if (position.getZ(i) === reach && id === 'laser_scaler') {
        const x = position.getX(i);
        apertures[x < 0 ? 0 : 1].push(x);
      }
    }
    if (id === 'laser_scaler') {
      const centres = apertures.map(xs => (Math.min(...xs) + Math.max(...xs)) / 2);
      assert.ok(Math.abs(centres[1] - centres[0] - LASER_BASELINE_M) < .00001);
    }
    if (id === 'cp_probe') assert.ok(Math.abs(reach - .1665) < .00001);
    if (id === 'ut_gauge') assert.ok(Math.abs(reach - .169) < .00001);
  }
  applyVehicleTools(vehicle, []);
});
