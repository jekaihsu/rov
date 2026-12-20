// Inspect the watch-review span solver and its rendered jackets at and between recorded frames.
import {register} from 'node:module';
import assert from 'node:assert/strict';
import test from 'node:test';
import {simulateDrag} from '../viewer/story/cinematic/drag_model.js';

register('../tools/three_resolve_hooks.mjs', import.meta.url);
const THREE = await import('three');
const {dragScene} = await import('../viewer/story/cinematic/drag_scene.js');
const model = simulateDrag();
const radius = .048;
const dragAt = 38;

test('sub-frame sampling preserves the common tow velocity and the exact fracture instant', () => {
  const dt = .0001;
  const cut = model.at(model.cut);
  const before = model.at(model.cut - dt);
  assert.equal(before.parted, false);
  assert.equal(cut.parted, true);
  assert.deepEqual(cut.points[0], cut.opposite[0]);
  assert.ok(cut.tension >= 485);
  const advance = cut.points[0][0] - before.points[0][0];
  assert.ok(Math.abs(advance / dt - model.release.vx) < .001);
  assert.deepEqual(model.at(model.cut - dt, model.at(6.73)), before);
  for (let i = 0; i < 100; i++) {
    const t = 1.721 + i * .001;
    const {points, opposite} = model.at(t);
    assert.deepEqual(points[0], opposite[0]);
    const exact = .86 * 3.8 / Math.PI * (1 - Math.cos(Math.PI * (t - .6) / 3.8));
    assert.ok(Math.abs(points[0][0] - exact) < 1e-9);
  }
});

test('both spans unload without crossing, folding into themselves or bouncing off the floor', () => {
  let previous = model.at(model.cut);
  for (let i = 1; i <= 480; i++) {
    const next = model.at(model.cut + i / 480);
    for (const key of ['points', 'opposite']) {
      const nodes = next[key];
      const side = key === 'points' ? 1 : -1;
      assert.deepEqual(nodes.at(-1), [0, 0, side * 5]);
      const velocity = nodes[0].map((v, j) => 480 * (v - previous[key][0][j]));
      assert.ok(Math.hypot(...velocity) < 1.6);
      if (i > 60) assert.ok(velocity[1] < .001);
      if (i > 300) assert.ok(Math.hypot(...velocity) < .001);
      for (let j = 0; j < nodes.length; j++) {
        const [x, y, z] = nodes[j];
        assert.ok(y >= 0 && side * z > 0);
        if (!j) continue;
        const [px, py, pz] = nodes[j - 1];
        const distance = Math.hypot(x - px, y - py, z - pz);
        assert.ok(distance > .244 && distance < .264);
      }
    }
    previous = next;
  }
  const {points, opposite} = previous;
  assert.ok(Math.abs(points[0][2] + opposite[0][2]) > .02, 'separate bed resistance on each side');
  assert.ok(points[0][2] - opposite[0][2] > .45);
});

function makeScene(t) {
  const original = globalThis.document;
  t.after(() => {
    if (original) globalThis.document = original;
    else delete globalThis.document;
  });
  const gradient = {addColorStop() {}};
  const ctx = new Proxy({}, {get: () => () => gradient});
  globalThis.document = {createElement: () => ({getContext: () => ctx})};
  const armour = new THREE.MeshStandardMaterial({map: new THREE.Texture()});
  function markCore(group, tip, axis, r) {
    // Witness point at the furthest permitted strand, in the end fitting's local frame.
    const marker = new THREE.Object3D();
    marker.position.copy(tip).addScaledVector(axis, 1.12 * r);
    group.add(marker);
  }
  return dragScene({radius, dragAt}, () => -25, armour, markCore, new THREE.MeshStandardMaterial());
}

function ringCentre(position, start) {
  const sum = new THREE.Vector3();
  for (let i = 0; i < 12; i++) sum.add(new THREE.Vector3().fromBufferAttribute(position, start + i));
  return sum.divideScalar(12);
}

test('the jacket remains outside the grapnel, and full-sized tips follow the first rendered ring', t => {
  const scene = makeScene(t);
  const eye = scene.object.getObjectByName('drag-grapnel');
  const jaw = eye.children[0];
  function tip(side) {
    return scene.object.getObjectByName('drag-end-' + side);
  }
  const triangle = new THREE.Triangle();
  const point = new THREE.Vector3();
  const normal = new THREE.Vector3();
  const cut = dragAt + model.cut;
  for (let frame = -120; frame <= 240; frame++) {
    scene.update(cut + frame / 480);
    scene.object.updateMatrixWorld(true);
    const centre = jaw.getWorldPosition(new THREE.Vector3());
    if (frame < 0) assert.deepEqual(tip(1).position, tip(-1).position);
    for (const side of [-1, 1]) {
      const end = tip(side);
      const tube = scene.object.getObjectByName('drag-jacket-' + side);
      const {index, attributes: {position, normal: normals}} = tube.geometry;
      assert.equal(end.visible, frame >= 0);
      assert.deepEqual(end.scale.toArray(), [1, 1, 1]);
      const origin = ringCentre(position, 0);
      assert.ok(origin.distanceTo(end.position) < .000002);
      if (frame >= 0) {
        const axis = origin.sub(ringCentre(position, 13)).normalize();
        const forward = new THREE.Vector3(0, 0, -side).applyQuaternion(end.quaternion);
        assert.ok(axis.dot(forward) > .99999);
        assert.ok(end.children[0].getWorldPosition(point).z * side > 0);
      }
      // Sweep the actual throat rings against even the closed portion of the torus.
      for (let i = 0; i < 13 * 12; i++) {
        const p = point.fromBufferAttribute(position, i).sub(centre);
        const d = Math.hypot(Math.hypot(p.x, p.y) - jaw.geometry.parameters.radius, p.z);
        assert.ok(d + 1e-5 >= jaw.geometry.parameters.tube);
      }
      for (let i = 0; i < 12 * 16 * 6; i += 3) {
        triangle.setFromAttributeAndIndices(position, index.getX(i), index.getX(i + 1), index.getX(i + 2));
        const direction = point.fromBufferAttribute(normals, index.getX(i));
        assert.ok(triangle.getNormal(normal).dot(direction) > .9, 'no inverted throat triangles');
      }
    }
  }
  scene.update(cut - .0001);
  assert.ok(!tip(-1).visible && !tip(1).visible);
  assert.deepEqual(tip(1).position, tip(-1).position);
});

test('the disturbed strip advances with the tool and stops exactly at release on every seek', t => {
  const scene = makeScene(t);
  const trail = scene.object.getObjectByName('drag-furrow').geometry;
  for (const time of [2.734, 1.75, 6.5, 1.27, 2.734, model.cut, .1]) {
    scene.update(dragAt + time);
    const {position} = trail.attributes;
    const expected = model.at(Math.min(time, model.cut)).points[0][0];
    let edge = 0;
    for (let i = 0; i < trail.drawRange.count; i++) {
      edge = Math.max(edge, position.getX(trail.index.getX(i)));
    }
    assert.ok(Math.abs(edge - expected) < .000001);
  }
});
