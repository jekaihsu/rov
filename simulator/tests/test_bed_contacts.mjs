// Check field anchoring, determinism and bounded allocation without requiring a WebGL context.
import assert from 'node:assert/strict';
import test from 'node:test';
import {bedContacts} from '../viewer/bed_contacts.js';

function sample({data, size, east, north, span}, n, e) {
  const u = Math.floor((e - east) * size / span);
  const v = Math.floor((n - north) * size / span);
  return data[v * size + u];
}

test('only roots and grounded fixtures shade the bed, never hanging growth, hulls or suspended chain', () => {
  const world = {seabed_depth: 20, habitat: {entities: [{kind: 'kelp', scale: .8, pos: [2, 4, 7]}]},
    obstacles: [{kind: 'hull', center: [1, 1, 3], half: [2, 3, 4]},
      {kind: 'mooring_chain', radius: .06, p0: [1, 1, 8], p1: [6, 8, 11]}]};
  assert.equal(bedContacts(world), null);
  world.habitat.entities.push({kind: 'coral', pos: [2, 7, 20], scale: 1});
  world.obstacles.push({kind: 'pile', p0: [6, 2, 0], p1: [6, 2, 20], radius: .6});
  const map = bedContacts(world);
  assert.equal(map.data.byteLength, 256 * 1024);
  assert.deepEqual(map, bedContacts(world));
  assert.ok(sample(map, 2, 7) > 210);
  assert.ok(sample(map, 6, 2) > 210);
  assert.equal(sample(map, 2, 4), 0);
  assert.ok(sample(map, 2, 7.7) < sample(map, 2, 7.4));
  for (let i = 0; i < map.size; i++) {
    assert.equal(map.data[i] + map.data[map.data.length - 1 - i], 0);
    assert.equal(map.data[i * map.size] + map.data[(i + 1) * map.size - 1], 0);
  }
});

test('an angled plate and grounded chain follow their own axes on the terrain', () => {
  const world = {seabed_depth: 30, terrain: {origin: [0, 0], spacing: 20, size: [2, 2], depths: [[6, 6], [6, 6]]},
    obstacles: [{kind: 'mudmat', center: [4, 6, 5.8], half: [3, .3, .2], yaw_deg: 90},
      {kind: 'mooring_chain', radius: .1, p0: [1, 2, 5.9], p1: [7, 8, 5.9]}]};
  const map = bedContacts(world);
  assert.ok(sample(map, 4, 8.5) > 200);
  assert.equal(sample(map, 6.5, 6), 0);
  assert.ok(sample(map, 2, 3) > 190);
});

test('the export cable darkens the sand at touchdown and fades up to the bellmouth', () => {
  const cable = {kind: 'cable_protection', radius: .15, p0: [9, -9, 31.6], p1: [14, -14, 32]};
  const map = bedContacts({seabed_depth: 32, obstacles: [cable]});
  assert.ok(sample(map, 13, -13) > 200);
  assert.ok(sample(map, 11, -11) < sample(map, 12, -12));
  assert.ok(sample(map, 11, -11) > 0);
  assert.equal(sample(map, 13, -12), 0);
  assert.equal(bedContacts({seabed_depth: 34, obstacles: [cable]}), null);
});
