// The training hold is on in the default real-vehicle mode, and the RC field is sent only
// after the server advertises flight assistance.
import assert from 'node:assert/strict';
import test from 'node:test';

import { assistFields } from '../viewer/input/actions.js';
import { createFidelity } from '../viewer/fidelity.js';
import { HOLD_WITHOUT_LOCK } from '../viewer/training/hold_without_lock.js';

test('the real preset holds position without bottom lock', function () {
  const real = createFidelity();
  assert.equal(real.preset, 'real');
  assert.equal(real.get(HOLD_WITHOUT_LOCK), true);
  assert.equal(real.exceeds(HOLD_WITHOUT_LOCK), false);
  const assisted = createFidelity({ search: '?fidelity=assisted' });
  assert.equal(assisted.get(HOLD_WITHOUT_LOCK), true);
  real.set(HOLD_WITHOUT_LOCK, false);
  assert.equal(real.preset, 'custom');
  assert.equal(real.get(HOLD_WITHOUT_LOCK), false);
  const fromUrl = createFidelity({ search: '?holdWithoutLock=0' });
  assert.equal(fromUrl.get(HOLD_WITHOUT_LOCK), false);
});

test('hold_without_lock rides with assist and is omitted until the server allows it', function () {
  const controls = { assist: 0, profile: 'normal', holdWithoutLock: true };
  assert.deepEqual(assistFields(null, controls), {});
  assert.deepEqual(assistFields({ assist: { level: 0 } }, controls), {
    assist: 0,
    profile: 'normal',
    hold_without_lock: 1,
  });
  const legacy = { assist: 0, profile: 'normal' };
  assert.deepEqual(assistFields({ assist: {} }, legacy), legacy);
});
