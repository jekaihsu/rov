// The drawn sea is the sea that moves the vehicle (viewer/fx/sea_waves.js against qysim/sea.py and qysim/flow.py).
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {register} from 'node:module';
import {test} from 'node:test';
register('../tools/three_resolve_hooks.mjs', import.meta.url);
const {MAX_WAVES, seaHeight, seaUniforms, seaWaves, setSea, waveNumber} = await import('../viewer/fx/sea_waves.js');

// World descriptions as the host sends them, with the host's own surface height at a few places and times.
// Written and kept up to date by tests/test_sea.py (HostDescriptionTests).
const HOST = JSON.parse(readFileSync(new URL('./fixtures/sea_waves.json', import.meta.url), 'utf8'));

test('physical waves are drawn where and when the host has them', () => {
  assert.equal(HOST.length, 2);
  for (const {world, spots, rows} of HOST) {
    const sea = seaWaves(world);
    assert.equal(sea.physical, true);
    assert.ok(sea.waves.length <= MAX_WAVES);
    for (const [t, heights] of rows) {
      spots.forEach(([north, east], i) => {
        const drawn = seaHeight(sea, -east, north, t);
        assert.ok(Math.abs(drawn - heights[i]) < 0.002, `${t} s: drawn ${drawn}, host ${heights[i]}`);
      });
    }
  }
});

test('the uniforms carry the same sum as the CPU', () => {
  const world = {seabed_depth: 20, current: {wave: {height_m: 1, period_s: 6, direction_deg: 200}}};
  const sea = seaWaves(world);
  const uniforms = seaUniforms();
  setSea(uniforms, sea, 12345.6);
  assert.equal(uniforms.uSeaCount.value, 1);
  assert.equal(uniforms.uWave.value, 0.5);
  const {x, y, z, w} = uniforms.uSeaWaves.value[0];
  assert.ok(Math.abs(z) <= 2 * Math.PI);
  assert.ok(Math.abs(w * Math.cos(x * 7 + y * 9 + z) - seaHeight(sea, 7, 9, 12345.6)) < 1e-6);
});

test('weather without physical waves keeps its two waves, at the speed of their length', () => {
  const site = {seabed_depth: 200, scenario: {weather: {sea_state: 5}}};
  const sea = seaWaves(site);
  assert.equal(sea.physical, false);
  assert.equal(sea.scale, 1);
  assert.equal(sea.waves.length, 2);
  for (const [kx, kz, , , omega] of sea.waves) {
    const length = 2 * Math.PI / Math.hypot(kx, kz);
    assert.ok(Math.abs(length / (2 * Math.PI / omega) - Math.sqrt(9.80665 * length / (2 * Math.PI))) < 1e-6);
  }
  const shallow = seaWaves({...site, seabed_depth: 1.5});
  assert.ok(shallow.waves[0][4] < sea.waves[0][4]);
  assert.deepEqual(seaWaves({seabed_depth: 20, scenario: {}}).waves, []);
  assert.deepEqual(seaWaves(null).waves, []);
  const uniforms = seaUniforms();
  setSea(uniforms, seaWaves(null), 3);
  assert.equal(uniforms.uWave.value, 0);
});

test('wave numbers follow the dispersion relation at any depth', () => {
  for (const period of [2, 4, 8, 14]) {
    for (const depth of [2, 10, 50, 1000]) {
      const omega = 2 * Math.PI / period;
      const k = waveNumber(omega, depth);
      assert.ok(Math.abs(9.80665 * k * Math.tanh(k * depth) / omega ** 2 - 1) < 1e-9, `${period} s, ${depth} m`);
    }
  }
});
