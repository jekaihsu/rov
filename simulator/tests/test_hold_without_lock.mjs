// The training hold is on in both stock presets, and the HUD names it while a manual request is held.
import test from 'node:test';
import assert from 'node:assert/strict';
import { createFidelity } from '../viewer/fidelity.js';
import { assistFields } from '../viewer/input/actions.js';
import { assistPill } from '../viewer/hud/assist_pill.js';
import '../viewer/flight/hold_without_lock.js';

test('the real preset holds position without bottom lock', () => {
  const real = createFidelity();
  assert.equal(real.preset, 'real');
  assert.equal(real.get('holdWithoutLock'), true);
  assert.equal(real.exceeds('holdWithoutLock'), false);
  assert.equal(createFidelity({ search: 'fidelity=assisted' }).get('holdWithoutLock'), true);
});

test('the training flag is sent only after the host advertises assist', () => {
  const controls = { assist: 0, profile: 'normal', hold_without_lock: true };
  assert.deepEqual(assistFields(null, controls), {});
  assert.deepEqual(assistFields({ assist: { level: 0 } }, controls), controls);
  const off = { assist: 0, profile: 'normal', hold_without_lock: false };
  assert.equal(assistFields({ assist: {} }, off).hold_without_lock, false);
});

test('manual flight names the training hold while the vehicle is being held', () => {
  const pill = assistPill({
    locked: false,
    assist: { level: 0, profile: 'normal', holding: true, limited: false, training_hold: true },
  }, { level: 0, profile: 'normal' });
  assert.equal(pill.text, '手動');
  assert.equal(pill.status, '訓練定點');
  assert.equal(pill.tone, 'ok');
  assert.match(pill.help, /DVL/);
});
