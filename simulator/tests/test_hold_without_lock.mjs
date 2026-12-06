// The training hold defaults on, and the viewer only attaches it once assistance is advertised.
import test from 'node:test';
import assert from 'node:assert/strict';
import { createFidelity } from '../viewer/fidelity.js';
import { holdWithoutLockField, HOLD_WITHOUT_LOCK } from '../viewer/training/hold_without_lock.js';

test('the real preset holds position without bottom lock', () => {
  const fidelity = createFidelity();
  assert.equal(fidelity.preset, 'real');
  assert.equal(fidelity.get(HOLD_WITHOUT_LOCK), true);
  assert.equal(fidelity.exceeds(HOLD_WITHOUT_LOCK), false);
  assert.equal(createFidelity({ search: '?fidelity=assisted' }).get(HOLD_WITHOUT_LOCK), true);
});

test('turning the hold off leaves the real preset', () => {
  const fidelity = createFidelity();
  fidelity.set(HOLD_WITHOUT_LOCK, false);
  assert.equal(fidelity.preset, 'custom');
  assert.equal(fidelity.get(HOLD_WITHOUT_LOCK), false);
});

test('the RC field is omitted until the server advertises assistance', () => {
  const fidelity = createFidelity();
  for (const state of [null, {}, { assist: null }, { assist: 2 }, { assist: [] }]) {
    assert.deepEqual(holdWithoutLockField(state, fidelity), {});
  }
  assert.deepEqual(holdWithoutLockField({ assist: { level: 0 } }, fidelity), { hold_without_dvl: 1 });
  fidelity.set(HOLD_WITHOUT_LOCK, false);
  assert.deepEqual(holdWithoutLockField({ assist: { level: 0 } }, fidelity), { hold_without_dvl: 0 });
});
