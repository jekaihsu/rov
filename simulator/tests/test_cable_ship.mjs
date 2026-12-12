// Check rigging, painted walkways, draw cost and the route through the roller train in ship space.
import {register} from 'node:module';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import test from 'node:test';

register('../tools/three_resolve_hooks.mjs', import.meta.url);
const THREE = await import('three');
const {buildCableShip} = await import('../viewer/story/cinematic/cable_ship.js');
const {cableRun} = await import('../viewer/story/cinematic/ship_equipment.js');
const {HULL, deckHeight} = await import('../viewer/story/cinematic/cable_ship_hull.js');

test('the line clears the tank coaming and follows the tensioner over the stern roller', () => {
  const points = cableRun();
  const path = new THREE.CatmullRomCurve3(points.map(p => new THREE.Vector3(...p)));
  const top = HULL.freeboard;
  const samples = path.getSpacedPoints(900);
  const tip = samples.at(-1);
  assert.ok(tip.z < -HULL.length / 2 && tip.y > top);
  for (const {x, y, z} of samples) {
    if (Math.abs(Math.hypot(x, z + 14.8) - 4.6) < .16) assert.ok(y > top + 1.45);
    if (z < -23 && z > -30) {
      assert.ok(Math.abs(x) < .017, 'tensioner throat');
      assert.ok(Math.abs(y - top - 1.8) < .015);
    }
    if (z < -39) assert.ok(Math.hypot(y - top - 1.93, z + 39) >= 1.725, 'clear sheave');
  }
});

test('crew assignments stay in side lanes clear of winches and the cable run', () => {
  const url = new URL('../viewer/story/cinematic/harbor.json', import.meta.url);
  const {crew} = JSON.parse(readFileSync(url)).sets.strait.actors.find(a => a.kind === 'cableShip');
  assert.equal(crew.length, 2);
  for (const {x, z} of crew) assert.ok(Math.abs(x) > 5.9 && Math.abs(x) < 6.8 && z > -36 && z < 1);
});

test('the complete static ship batches hardware, leaves both walking lanes clear and switches its wake', t => {
  // Texture drawing is exercised by browser_site_maps. Node only needs the dimensions and drawing calls.
  const gradient = {addColorStop() {}};
  const ctx = new Proxy({}, {get: () => () => gradient});
  const original = globalThis.document;
  t.after(() => {
    if (original) globalThis.document = original;
    else delete globalThis.document;
  });
  globalThis.document = {createElement: () => ({getContext: () => ctx})};
  const ship = buildCableShip();
  let triangles = 0;
  let meshes = 0;
  ship.group.traverseVisible(function verify(mesh) {
    if (!mesh.isMesh) return;
    meshes++;
    const {position, normal, uv} = mesh.geometry.attributes;
    for (const attribute of [position, normal, uv]) assert.ok(attribute.array.every(Number.isFinite));
    triangles += (mesh.geometry.index || position).count / 3;
    if (!mesh.name.startsWith('outfit-')) return;
    for (let i = 0; i < position.count; i++) {
      const x = Math.abs(position.getX(i));
      const z = position.getZ(i);
      if (x < 5.95 || x > 6.8 || z > 1 || z < -38) continue;
      const y = position.getY(i) - deckHeight(z);
      assert.ok(y < .04 || y > 2.1, `${mesh.name}: lane blocked at ${x}, ${y}, ${z}`);
    }
  });
  assert.ok(triangles < 75000 && meshes <= 30, `${triangles} triangles, ${meshes} meshes`);
  const awake = [];
  ship.setSpeed(3);
  ship.group.traverseVisible(function count(mesh) {
    if (mesh.material?.alphaMap) awake.push(mesh);
  });
  assert.ok(awake.length && awake.every(mesh => mesh.material.opacity === 1));
  ship.setSpeed(0);
  assert.ok(awake.every(mesh => !mesh.visible));
  ship.setLights(.6);
  assert.equal(ship.navigation.length, 6);
  assert.ok(ship.navigation.every(light => light.parent === ship.group && light.visible));
});
