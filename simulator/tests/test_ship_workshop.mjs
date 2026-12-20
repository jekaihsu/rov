// Check parity between the game's assembled hull and the editable Blender source, in metres.
import test from 'node:test';
import assert from 'node:assert/strict';
import {execFileSync} from 'node:child_process';
import {fileURLToPath} from 'node:url';
import {tmpdir} from 'node:os';
import {mkdtempSync, readFileSync, rmSync} from 'node:fs';
import {join} from 'node:path';
import {register} from 'node:module';

register('../tools/three_resolve_hooks.mjs', import.meta.url);
const THREE = await import('three');
const {buildCableShip} = await import('../viewer/story/cinematic/cable_ship.js');

function bounds(ship) {
  const result = new THREE.Box3();
  let count = 0;
  let triangles = 0;
  ship.group.updateMatrixWorld(true);
  ship.group.traverseVisible(function visit(obj) {
    if (!obj.isMesh || obj.renderOrder === 10) return;
    count++;
    const {index, attributes} = obj.geometry;
    triangles += (index || attributes.position).count * (obj.isInstancedMesh ? obj.count : 1) / 3;
    result.expandByObject(obj, true);
  });
  return {count, result, triangles};
}

test('editing mode separates the same loaded assembly without increasing gaming draw cost', t => {
  const original = globalThis.document;
  t.after(() => {
    if (original) globalThis.document = original;
    else delete globalThis.document;
  });
  const gradient = {addColorStop() {}};
  const ctx = new Proxy({}, {get: () => () => gradient});
  globalThis.document = {createElement: () => ({getContext: () => ctx})};
  const game = buildCableShip({working: true});
  const edit = buildCableShip({working: true, separateParts: true});
  for (const time of [0, 5.7, 10.6, 13.5]) {
    game.rig.update(time);
    edit.rig.update(time);
    const batch = bounds(game);
    const parts = bounds(edit);
    assert.ok(parts.count > 1000 && batch.count <= 80);
    assert.equal(parts.triangles, batch.triangles);
    assert.ok(parts.result.min.distanceTo(batch.result.min) < .00001);
    assert.ok(parts.result.max.distanceTo(batch.result.max) < .00001);
  }
});

test('the Blender export includes independent pivots, moving rig and the loaded shot at sea', t => {
  const dir = mkdtempSync(join(tmpdir(), 'ship-'));
  t.after(() => rmSync(dir, {recursive: true, force: true}));
  const script = fileURLToPath(new URL('../../cad/export_cable_ship.mjs', import.meta.url));
  const output = join(dir, 'ship.json');
  execFileSync(process.execPath, [script, output]);
  const {nodes, styles, geometry, motion, samples, duration, fps} = JSON.parse(readFileSync(output));
  assert.equal(new Set(nodes.map(n => n.id)).size, nodes.length);
  for (const [i, part] of nodes.entries()) {
    assert.ok(part.parent < i && part.parent >= -1);
    assert.ok(part.pose.every(Number.isFinite));
    if (part.geo !== null) {
      assert.ok(styles[part.style].paint);
      assert.ok(geometry[part.geo].xyz.every(Number.isFinite));
    }
    if (!part.keys) continue;
    assert.equal(part.keys.length % 11, 0);
    assert.ok(part.keys.every(Number.isFinite));
    for (let k = 11; k < part.keys.length; k += 11) assert.ok(part.keys[k] > part.keys[k - 11]);
  }
  assert.equal(nodes.filter(p => p.id.startsWith('recovery.')).length, 216);
  assert.equal(nodes.filter(p => p.role === 'piston' && p.keys).length, 2);
  assert.equal(nodes.filter(p => p.section === 'grip-tyres' && p.keys).length, 18);
  assert.equal(motion.length, duration * fps + 1);
  assert.equal(samples.length, motion.length);
  assert.notEqual(motion[0][1], motion.at(-1)[1]);
  assert.ok(samples.every(([port, starboard, haul, load]) => port > starboard && haul >= 0 && load > 0));
  assert.ok(samples.at(-1)[2] > 1.8);
});
