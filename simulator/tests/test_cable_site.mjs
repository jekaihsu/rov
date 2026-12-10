// Chapter four's worksite dressing: the floor sampler follows the drawn terrain, other sites get no dressing.
import {register} from 'node:module';
import assert from 'node:assert/strict';
import test from 'node:test';
register('../tools/three_resolve_hooks.mjs', import.meta.url);
const site = await import('../viewer/cable_site.js');

function grid() {
  const depths = [];
  for (let n = 0; n < 3; n++) depths.push([13 + n * 0.1, 13.2 - n * 0.05, 13.05 + n * 0.02]);
  return {origin: [-0.6, -0.6], spacing: 0.6, size: [3, 3], depths};
}

test('floor sampler returns the host depths at grid nodes', () => {
  const terrain = grid();
  const floor = site.terrainFloor({terrain});
  for (let n = 0; n < 3; n++) {
    for (let e = 0; e < 3; e++) {
      const z = terrain.origin[0] + n * terrain.spacing;
      const x = -(terrain.origin[1] + e * terrain.spacing);
      // The far edge is clamped just inside the grid, like the host sampler.
      assert.ok(Math.abs(floor(x, z) + terrain.depths[n][e]) < 1e-5);
    }
  }
});

test('floor sampler is planar inside each drawn triangle', () => {
  const terrain = grid();
  const floor = site.terrainFloor({terrain});
  // Cell (0, 0): triangle a-c-b covers fn + fe <= 1; its centroid is the mean of the three corners.
  const d = terrain.depths;
  const z = terrain.origin[0] + terrain.spacing / 3;
  const x = -(terrain.origin[1] + terrain.spacing / 3);
  assert.ok(Math.abs(floor(x, z) + (d[0][0] + d[0][1] + d[1][0]) / 3) < 1e-9);
  const z2 = terrain.origin[0] + terrain.spacing * 2 / 3;
  const x2 = -(terrain.origin[1] + terrain.spacing * 2 / 3);
  assert.ok(Math.abs(floor(x2, z2) + (d[1][1] + d[0][1] + d[1][0]) / 3) < 1e-9);
});

test('only the cable worksite is dressed', () => {
  assert.equal(site.isCableSite({biome: 'cable_repair'}), true);
  assert.equal(site.isCableSite({scenario: {biome: 'cable_repair'}}), true);
  assert.equal(site.isCableSite({biome: 'harbor'}), false);
  assert.equal(site.dressCableSite({biome: 'harbor', terrain: grid()}), null);
});
