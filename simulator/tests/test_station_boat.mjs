// The work boat that stays at the launch point joins its far level by finish (viewer/spool_station.js). Joining must
// leave every part where it is: packed positions are small integers and used to fold the A-frame, winch, mast and
// rails into a two metre clump inside the hull.
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {register} from 'node:module';
import test from 'node:test';

register('../tools/three_resolve_hooks.mjs', import.meta.url);
const THREE = await import('three');
const {placeWorkBoat} = await import('../viewer/deploy_intro.js');
const {loadGLTF} = await import('../viewer/glb.js');
const {SpoolStation} = await import('../viewer/spool_station.js');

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
globalThis.Image = class {
  // The loader asks once whether WebP pictures can be shown.
  set src(value) {
    this.height = value ? 1 : 0;
    queueMicrotask(() => this.onload());
  }
};
const fetchBlob = globalThis.fetch;
globalThis.fetch = async function localFile(url) {
  if (String(url).startsWith('blob:')) return fetchBlob(url);
  return new Response(await readFile(new URL(url, document.baseURI)));
};

const SPOOL = [-4, 0, 0];
const START = [14.8, 10, 6];
const TOLERANCE = .002;

// Box of every finish of the farthest level, in the boat's frame, and the number of meshes that draw it.
function farDeck(boat) {
  boat.updateMatrixWorld(true);
  const toBoat = boat.matrixWorld.clone().invert();
  const place = new THREE.Vector3();
  const finishes = new Map();
  let meshes = 0;
  boat.userData.lod.levels[2].object.traverse(function measure(mesh) {
    if (!mesh.isMesh) return;
    meshes++;
    const {name} = mesh.material;
    if (!finishes.has(name)) finishes.set(name, new THREE.Box3());
    const toFrame = toBoat.clone().multiply(mesh.matrixWorld);
    const {position} = mesh.geometry.attributes;
    for (let i = 0; i < position.count; i++) {
      finishes.get(name).expandByPoint(place.fromBufferAttribute(position, i).applyMatrix4(toFrame));
    }
  });
  return {finishes, meshes};
}

test('the far level of the moored boat keeps every fitting in its place', async () => {
  const model = (await loadGLTF('models/workboat.glb')).scene;
  const authored = farDeck(placeWorkBoat({boat: model}, SPOOL, START));
  const station = new SpoolStation(new THREE.Scene(), async function assets() { return {boat: model}; });
  await station.build({scenario: {key: 'jacket_inspection'}, spool: SPOOL}, START);
  const shown = farDeck(station.boat);
  assert.ok(shown.meshes < authored.meshes, 'finishes are joined');
  assert.deepEqual([...shown.finishes.keys()].sort(), [...authored.finishes.keys()].sort());
  for (const [name, box] of authored.finishes) {
    const joined = shown.finishes.get(name);
    const moved = Math.max(box.min.distanceTo(joined.min), box.max.distanceTo(joined.max));
    assert.ok(moved < TOLERANCE, `${name} is ${moved.toFixed(3)} m off`);
  }
  // The A-frame stands well above the bulwark and reaches out over the stern.
  const frame = shown.finishes.get('EquipmentYellow');
  assert.ok(frame.max.y > 2.5 && frame.min.z < -5.8, 'A-frame stands at the stern');
  station.clear();
});
