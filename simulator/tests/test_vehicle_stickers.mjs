// The two stickers of a hull are a pair: one on each side, mirrored, and the same whichever way the vehicle points when
// they are put on. The normal of a level top is never quite vertical in a packed mesh; it must not turn a sticker.
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {register} from 'node:module';
import test from 'node:test';

register('../tools/three_resolve_hooks.mjs', import.meta.url);
const THREE = await import('three');
const {applyVehicleSticker} = await import('../viewer/vehicle_stickers.js');
const {createVehicleModel} = await import('../viewer/vehicle_models.js');

// Use the viewer's own loader and decoder. A geometry test needs no pixels.
const pen = new Proxy({}, {
  get: function method() { return function draw() {}; },
  set: function property() { return true; },
});
globalThis.document = {
  baseURI: new URL('../viewer/', import.meta.url).href,
  createElement: function canvas() { return {getContext: function context() { return pen; }}; },
};
globalThis.self = globalThis;
globalThis.createImageBitmap = async function image() { return {}; };
const fetchBlob = globalThis.fetch;
globalThis.fetch = async function localFile(url) {
  if (String(url).startsWith('blob:')) return fetchBlob(url);
  return new Response(await readFile(new URL(url, document.baseURI)));
};

// Where the long side of a sticker points on the hull, seen from above, in degrees from port.
function heading(vehicle, sticker) {
  const {position, uv} = sticker.geometry.attributes;
  const toRoot = vehicle.root.matrixWorld.clone().invert().multiply(sticker.matrixWorld);
  const place = new THREE.Vector3();
  const middle = new THREE.Vector3();
  const along = new THREE.Vector3();
  for (let i = 0; i < position.count; i++) middle.add(place.fromBufferAttribute(position, i).applyMatrix4(toRoot));
  middle.divideScalar(position.count);
  for (let i = 0; i < position.count; i++) {
    place.fromBufferAttribute(position, i).applyMatrix4(toRoot).sub(middle);
    along.addScaledVector(place, uv.getX(i) - .5);
  }
  return {side: Math.sign(middle.x), degrees: THREE.MathUtils.radToDeg(Math.atan2(along.z, along.x))};
}

// Angle between two directions of a line that has no front end.
function apart(a, b) {
  const turn = Math.abs(a - b) % 180;
  return Math.min(turn, 180 - turn);
}

for (const {assets, levels} of [{assets: 'generic', levels: [0, 1, 2]}, {assets: 'training', levels: [1, 2]}]) {
  test(`both stickers of the x1 (${assets}) match, however it lies`, async function pair() {
    for (const lod of levels) {
      const vehicle = await createVehicleModel('x1', {assets, lod, coverDistance: 0});
      const seen = [];
      for (const yaw of [0, 50, 140]) {
        vehicle.root.rotation.y = THREE.MathUtils.degToRad(yaw);
        vehicle.root.updateMatrixWorld(true);
        applyVehicleSticker(vehicle, 'none');
        applyVehicleSticker(vehicle, 'hazard');
        vehicle.root.updateMatrixWorld(true);
        const headings = vehicle.stickerGroup.children.map(function onHull(mesh) { return heading(vehicle, mesh); });
        const port = headings.find(function toPort({side}) { return side > 0; });
        const starboard = headings.find(function toStarboard({side}) { return side < 0; });
        assert.ok(port && starboard, `level ${lod}: one on each side`);
        const off = apart(port.degrees, 180 - starboard.degrees);
        assert.ok(off < 8, `level ${lod}, turned ${yaw}: ${off.toFixed(1)} degrees between the pair`);
        seen.push(port.degrees);
      }
      for (const degrees of seen) assert.ok(apart(degrees, seen[0]) < 1, `level ${lod}: ${seen.map(Math.round)}`);
    }
  });
}

// Middle of the triangles of a sticker that show the most from above, in the world.
function largestPlaces(sticker, count) {
  const {position} = sticker.geometry.attributes;
  const triangles = [];
  for (let i = 0; i < position.count; i += 3) {
    const corners = [0, 1, 2].map(function corner(k) {
      return new THREE.Vector3().fromBufferAttribute(position, i + k).applyMatrix4(sticker.matrixWorld);
    });
    const triangle = new THREE.Triangle(...corners);
    const seen = triangle.getArea() * triangle.getNormal(new THREE.Vector3()).y;
    triangles.push({seen, middle: triangle.getMidpoint(new THREE.Vector3())});
  }
  triangles.sort(function largestFirst(a, b) { return b.seen - a.seen; });
  return triangles.slice(0, count).map(function place({middle}) { return middle; });
}

// A dive starts with the second level of the hull; the finest one arrives when a camera comes close. Its surface lies
// up to a millimetre further out.
test('the stickers stay on top when the finest hull of the x1 arrives', async function lateHull() {
  const vehicle = await createVehicleModel('x1', {assets: 'training', coverDistance: 4});
  applyVehicleSticker(vehicle, 'hazard');
  const first = vehicle.stickerGroup;
  applyVehicleSticker(vehicle, 'hazard');
  assert.equal(vehicle.stickerGroup, first, 'nothing new, nothing to do');
  await vehicle.ensureCover(1.2);
  applyVehicleSticker(vehicle, 'hazard');
  vehicle.root.updateMatrixWorld(true);
  const finest = vehicle.model.getObjectByName('LOD0');
  assert.equal(vehicle.stickerGroup.children.length, 2);
  const caster = new THREE.Raycaster();
  for (const sticker of vehicle.stickerGroup.children) {
    for (const place of largestPlaces(sticker, 12)) {
      caster.set(place.clone().setY(place.y + 1), new THREE.Vector3(0, -1, 0));
      const above = 1 - caster.intersectObject(finest, true)[0].distance;
      assert.ok(above < 5e-5, `${(1000 * above).toFixed(2)} mm of hull above the sticker`);
    }
  }
});
