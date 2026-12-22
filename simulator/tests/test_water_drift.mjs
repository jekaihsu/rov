// What the pilot sees of the current: the grids around the vehicle and the marine snow they carry.
import assert from 'node:assert/strict';
import {test} from 'node:test';
import {LocalFlow, withoutFineFlow} from '../viewer/flow_field.js';
import {BOX, LIFE_S, ParticleDrift} from '../viewer/fx/drift.js';

function grid(seq, origin, step, size, flow) {
  const cm_s = [];
  for (let i = 0; i < size[0]; i++) {
    for (let j = 0; j < size[1]; j++) {
      for (let k = 0; k < size[2]; k++) {
        const v = flow(origin[0] + i * step[0], origin[1] + j * step[1], origin[2] + k * step[2]);
        cm_s.push(...v.map((value) => Math.round(value * 100)));
      }
    }
  }
  return {seq, t: seq, origin, step, size, cm_s};
}

const far = (seq, flow) => grid(seq, [-12, -12, 2], [6, 6, 6], [5, 5, 2], flow);
const near = (seq, flow) => grid(seq, [-2.4, -2.8, 3], [0.8, 0.8, 0.8], [8, 8, 6], flow);
const close = (a, b, tolerance = 1e-6) => assert.ok(Math.abs(a - b) <= tolerance, `${a} is not ${b}`);

function seeds(count) {
  let state = 7;
  return Float32Array.from({length: count * 3}, () => {
    state = (state * 48271) % 2147483647;
    return state / 2147483647;
  });
}

test('the fine grid replaces the coarse one inside and fades out at its edge', () => {
  const flow = new LocalFlow(0);
  flow.ingest({flow_field: far(1, () => [0.5, 0, 0]), flow_near: near(1, () => [0.1, 0, 0])}, 0);
  close(flow.sample(2, 0, 5, 10)[0], 0.1);
  close(flow.sample(-9, 0, 5, 10)[0], 0.5);
  let before = flow.sample(-4, 0, 5, 10)[0];
  for (let n = -4; n < 8; n += 0.05) {
    const now = flow.sample(n, 0, 5, 10)[0];
    assert.ok(Math.abs(now - before) < 0.041, `jump at ${n}`);       // 0.4 m/s spread over half a metre
    before = now;
  }
  assert.deepEqual(flow.horizontalBox(), [-12, -12, 6, 6, 5, 5]);
  flow.ingest({flow_field: far(2, () => [0.5, 0, 0])}, 20);          // a host or replay without the fine grid
  close(flow.sample(2, 0, 5, 30)[0], 0.5);
});

test('the eddies of the fine grid travel on while it is shown', () => {
  const drift = [0.8, -0.3];
  const eddies = (n, e, d) => [0.5 + 0.3 * Math.sin(1.1 * n + 0.6 * e), 0.2 * Math.cos(0.9 * e - 0.7 * d), 0];
  const at = (t) => (n, e, d) => eddies(n - drift[0] * t, e - drift[1] * t, d);
  const state = (seq, t) => ({t, flow_field: far(seq, at(t)), flow_near: {...near(seq, at(t)), t, drift}});
  const flow = new LocalFlow();
  const still = new LocalFlow();
  let shown = 0;
  let old = 0;
  let count = 0;
  for (let frame = 0; frame <= 60; frame++) {                          // three seconds, a new grid twice a second
    const t = 10 + frame / 20;
    const host = state(1 + Math.floor(frame / 10), 10 + Math.floor(frame / 10) / 2);
    flow.ingest(host, t * 1000);
    still.ingest(host, t * 1000);
    flow.anchor({t}, t * 1000);
    if (frame < 20) continue;
    for (const [n, e, d] of [[0, 0, 5], [1, -1, 4.4], [-1, 1, 5.5], [1.5, 0.5, 5]]) {
      const true_ = at(t)(n, e, d);
      const error = (v) => (v[0] - true_[0]) ** 2 + (v[1] - true_[1]) ** 2;
      shown += error(flow.sample(n, e, d, t * 1000));
      old += error(still.sample(n, e, d, t * 1000));
      count++;
    }
  }
  const [carried, held] = [shown, old].map((sum) => Math.sqrt(sum / count));
  assert.ok(carried < 0.03 && carried < held / 2.5, `error ${carried} m/s, ${held} without the drift`);
});

test('without the fine grid the coarse one follows the reading at the vehicle', () => {
  const flow = new LocalFlow(0);
  const rising = far(1, (n) => [0.4 + 0.02 * n, 0, 0]);
  flow.ingest({flow_field: rising}, 0);
  flow.anchor({pos: [0, 0, 5], current_here: [0.7, -0.1, 0.05]}, 10);
  const here = flow.sample(0, 0, 5, 10);
  [0.7, -0.1, 0.05].forEach((value, c) => close(here[c], value));
  close(flow.sample(1, 0, 5, 10)[0] - here[0], 0.02 - 0.3 * (1 - Math.exp(-1 / 36)), 1e-6);   // spatial pattern kept
  close(flow.sample(-12, 12, 5, 10)[0], 0.16, 0.01);                                        // far away: the grid
  flow.anchor({pos: [0, 0, 5]}, 10);
  close(flow.sample(0, 0, 5, 10)[0], 0.4);
  flow.ingest({flow_field: rising, flow_near: near(1, () => [0.1, 0, 0])}, 10);             // fine grid: as it is
  flow.anchor({pos: [0, 0, 5], current_here: [0.7, -0.1, 0.05]}, 10);
  close(flow.sample(0, 0, 5, 10)[0], 0.1);
});

test('a change of the current changes the speed of the particles, never their place', () => {
  const drift = new ParticleDrift(seeds(300));
  const eye = {x: 3, y: -8, z: 1};
  const step = 1 / 60;
  let t = 5000;                                                      // long after the page was opened
  let returned = 0;
  drift.update(t, eye, 300, {current: [0.4, 0.1, 0]});
  t += step;
  drift.update(t, eye, 300, {current: [0.4, 0.1, 0]});               // places the box around the camera
  for (let frame = 0; frame < 240; frame++) {
    const before = drift.place.slice();
    t += step;
    const north = frame < 120 ? 0.4 : 0.55;
    drift.update(t, eye, 300, {current: [north, 0.1, 0]});
    for (let p = 0; p < 900; p += 3) {
      if (Math.floor(t / LIFE_S + drift.seeds[p]) !== Math.floor((t - step) / LIFE_S + drift.seeds[p])) continue;
      const moved = [0, 1, 2].map((c) => {
        return drift.place[p + c] - before[p + c];
      });
      if (Math.max(...moved.map(Math.abs)) > 0.1) {                 // left the box and came back where water flows in
        returned++;
        continue;
      }
      close(moved[0], -0.1 * step, 2e-6);
      close(moved[1], -0.01 * step, 2e-6);
      close(moved[2], north * step, 2e-6);
    }
  }
  // 0.475 m/s north, 0.1 east and 0.01 down through a box of 4 m for 4 s: 300 x 0.585 = 176 particles.
  assert.ok(returned > 140 && returned < 210, `${returned} came back`);
});

test('particles stop with the simulation and survive a jump of its clock', () => {
  const drift = new ParticleDrift(seeds(50));
  const eye = {x: 0, y: -5, z: 0};
  drift.update(10, eye, 50, {current: [1, 0, 0]});
  const before = drift.place.slice();
  assert.equal(drift.update(10, eye, 50, {current: [1, 0, 0]}), false);
  assert.equal(drift.update(2, eye, 50, {current: [1, 0, 0]}), false);
  assert.deepEqual(drift.place, before);
  assert.equal(drift.update(900, eye, 50, {current: [1, 0, 0]}), true);
  assert.ok(drift.place.every(Number.isFinite));
});

test('an eddy carries the particles round', () => {
  const spin = 0.5;                                                  // rad/s about the vertical through the eye
  const eddy = {sample: (n, e, d, now, out) => { out[0] = -spin * e; out[1] = spin * n; out[2] = 0; return out; }};
  const drift = new ParticleDrift(Float32Array.from([0.1, 0.5, 0.5]));
  drift.place.set([1, -5, 0]);
  const eye = {x: 0, y: -5, z: 0};
  drift.update(0, eye, 1, {field: eddy});
  let turned = 0;
  let angle = Math.PI;                                               // north 0, east -1
  for (let frame = 1; frame <= 60 * 12; frame++) {                   // one turn takes 12.6 s
    drift.update(frame / 60, eye, 1, {field: eddy});
    const now = Math.atan2(drift.place[2], -drift.place[0]);
    turned += Math.atan2(Math.sin(now - angle), Math.cos(now - angle));
    angle = now;
  }
  close(Math.hypot(drift.place[0], drift.place[2]), 1, 0.05);
  close(Math.abs(turned), spin * 12, 0.1);
});

test('the snow stays even where the current changes across the picture', () => {
  // A strong wake edge: 0.1 m/s on one side, 0.7 m/s on the other, with the matching inflow from the side.
  const wake = {sample: (n, e, d, now, out) => {
    out[0] = 0.4 + 0.15 * n; out[1] = -0.15 * e; out[2] = 0; return out;
  }};
  const count = 2048;
  const drift = new ParticleDrift(seeds(count));
  const eye = {x: 0, y: -6, z: 0};
  for (let frame = 0; frame < 30 * 180; frame++) drift.update(frame / 30, eye, count, {field: wake});
  const bins = new Array(4).fill(0);
  for (let p = 0; p < count * 3; p += 3) {
    const z = drift.place[p + 2] + BOX / 2;
    bins[Math.min(3, Math.max(0, Math.floor(z - BOX * Math.floor(z / BOX))))]++;
  }
  for (const bin of bins) assert.ok(bin > count / 4 * 0.6 && bin < count / 4 * 1.6, bins.join(' '));
});

test('mission recordings leave the fine grid out', () => {
  const state = {t: 1, flow_field: {seq: 1}, flow_near: {seq: 4}};
  assert.deepEqual(withoutFineFlow(state), {t: 1, flow_field: {seq: 1}});
  assert.equal(state.flow_near.seq, 4);
  const plain = {t: 1};
  assert.equal(withoutFineFlow(plain), plain);
});
