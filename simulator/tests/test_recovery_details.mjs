// Check Blender part identity, exported face winding and fit on the animated ship before batching.
import {register} from 'node:module';
import assert from 'node:assert/strict';
import test from 'node:test';

register('../tools/three_resolve_hooks.mjs', import.meta.url);
const THREE = await import('three');
const {buildCableShip} = await import('../viewer/story/cinematic/cable_ship.js');

function unbatched() {
  const original = globalThis.document;
  const gradient = {addColorStop() {}};
  const ctx = new Proxy({}, {get: () => () => gradient});
  globalThis.document = {createElement: () => ({getContext: () => ctx})};
  try {
    return buildCableShip({working: true, separateParts: true});
  } finally {
    if (original) globalThis.document = original;
    else delete globalThis.document;
  }
}

const ship = unbatched();
const details = [];
ship.group.traverse(function collect(part) {
  if (part.userData.partId?.startsWith('recovery.')) details.push(part);
});

test('both recovery assemblies preserve selectable meshes and Blender corner normals', () => {
  assert.equal(details.length, 216);
  assert.equal(new Set(details.map(part => part.userData.partId)).size, details.length);
  let triangles = 0;
  for (const mesh of details) {
    const data = mesh.userData;
    assert.ok(mesh.isMesh && mesh.material.isMeshStandardMaterial);
    assert.ok(['enamel', 'frame', 'dark', 'steel'].includes(data.material));
    assert.match(data.assembly, /^recovery\.(port|starboard)\.(ram|pin|seat)$/);
    assert.ok(data.function.length > 5);
    assert.deepEqual(mesh.position.toArray(), data.pivot);
    const {index, attributes: {position, normal, uv}} = mesh.geometry;
    assert.equal(position.count, uv.count);
    triangles += index.count / 3;
    for (let i = 0; i < index.count; i += 3) {
      const [a, b, c] = [0, 1, 2].map(j => new THREE.Vector3().fromBufferAttribute(position, index.getX(i + j)));
      const face = b.sub(a).cross(c.sub(a)).normalize();
      for (let j = 0; j < 3; j++) {
        const corner = new THREE.Vector3().fromBufferAttribute(normal, index.getX(i + j));
        assert.ok(face.dot(corner) > .90, data.partId);
      }
    }
  }
  assert.equal(triangles, 16272);
});

test('the keeper stays fixed, the gland follows its ram and both ports have continuous service lines', () => {
  for (const side of ['port', 'starboard']) {
    function part(id) {
      return details.find(mesh => mesh.userData.partId === 'recovery.' + side + '.' + id);
    }
    const gland = part('gland');
    const pin = part('cross-pin');
    const ram = gland.parent;
    const piston = ram.getObjectByName('piston');
    function bounds(id) {
      const mesh = part(id);
      mesh.geometry.computeBoundingBox();
      return mesh.geometry.boundingBox.clone().translate(mesh.position);
    }
    for (const [a, b] of [['barrel', 'head'], ['head', 'gland'], ['gland', 'wiper'],
      ['cap-end', 'cap-elbow'], ['rod-base', 'rod-pipe'], ['rod-pipe', 'rod-end'], ['rod-end', 'rod-elbow']]) {
      assert.ok(Math.abs(bounds(a).max.y - bounds(b).min.y) < .0002, a + ' vs ' + b);
    }
    // Clearance at the narrowest face of the polygonal wiper, including quantisation.
    const {position} = part('wiper').geometry.attributes;
    for (let i = 0; i < position.count; i++) {
      const radius = Math.hypot(position.getX(i), position.getZ(i)) * Math.cos(Math.PI / 20);
      assert.ok(radius > piston.geometry.parameters.radiusTop);
    }
    const hoses = ram.children.filter(mesh => mesh.geometry?.type === 'TubeGeometry');
    assert.equal(hoses.length, 2);
    for (const hose of hoses) {
      const surface = hose.geometry.attributes.position;
      for (let i = 0; i < surface.count; i++) {
        assert.ok(Math.hypot(surface.getY(i), surface.getZ(i)) > .29, 'hose fouled the pivot eye');
      }
    }
    let start;
    for (const time of [0, 4.2, 8.4, 10.2, 0]) {
      ship.rig.update(time);
      ship.group.updateMatrixWorld(true);
      const pivot = pin.getWorldPosition(new THREE.Vector3());
      assert.ok(pivot.distanceTo(ram.getWorldPosition(new THREE.Vector3())) < .0001);
      const centre = gland.getWorldPosition(new THREE.Vector3());
      if (!start) start = centre.clone();
      if (time === 0) assert.ok(centre.distanceTo(start) < 1e-6);
      if (time > 8) assert.ok(centre.distanceTo(start) > .3);
      const local = piston.worldToLocal(centre);
      assert.ok(Math.hypot(local.x, local.z) < .0001 && local.y > -.5 && local.y < .5);
    }
  }
});

test('under load the two ears clear the deck web, each supply remains seated at both ends', () => {
  for (const side of ['port', 'starboard']) {
    function part(id) {
      return details.find(mesh => mesh.userData.partId === 'recovery.' + side + '.' + id);
    }
    const ram = part('barrel').parent;
    const bore = part('cross-pin');
    const web = part('pedestal');
    assert.notEqual(web.parent, ram);
    const cheeks = [part('yoke-a'), part('yoke-b')];
    assert.ok(cheeks.every(obj => obj.parent === ram));
    assert.equal(ram.children.filter(m => m.name.includes('.cap-bolt-')).length, 26);
    const centre = new THREE.Vector3();
    const world = new THREE.Vector3();
    const sample = new THREE.Vector3();
    for (let frame = 0; frame <= 135; frame++) {
      ship.rig.update(frame / 10);
      ship.group.updateMatrixWorld(true);
      bore.getWorldPosition(centre);
      assert.ok(centre.distanceTo(web.getWorldPosition(world)) < 1e-5);
      for (const cheek of cheeks) {
        const vertices = cheek.geometry.attributes.position;
        for (let i = 0; i < vertices.count; i++) {
          world.fromBufferAttribute(vertices, i).applyMatrix4(cheek.matrixWorld).sub(centre);
          if (world.y < .115) assert.ok(Math.abs(world.x) > .056, 'moving fork fouled the central cheek');
        }
      }
      for (const sign of [-1, 1]) {
        const hose = ram.getObjectByName(sign > 0 ? 'rod-hose' : 'blind-hose');
        const {tubularSegments, radialSegments} = hose.geometry.parameters;
        for (const ring of [0, tubularSegments]) {
          const expected = ring === 0
            ? new THREE.Vector3(sign * .245, -.245, .537).add(centre)
            : new THREE.Vector3(sign * .192, sign > 0 ? .87 : .674, .09).applyMatrix4(ram.matrixWorld);
          world.setScalar(0);
          for (let j = 0; j < radialSegments; j++) {
            hose.getVertexPosition(ring * (radialSegments + 1) + j, sample);
            world.add(sample);
          }
          world.divideScalar(radialSegments).applyMatrix4(hose.matrixWorld);
          assert.ok(world.distanceTo(expected) < .0001, 'a hydraulic hose pulled out of its socket');
        }
      }
    }
  }
});
