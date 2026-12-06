// The training hold is on in both presets so a default first flight stays still without bottom lock.
import assert from 'node:assert/strict';
import test from 'node:test';
import {createFidelity} from '../viewer/fidelity.js';
import {HOLD_WITHOUT_LOCK} from '../viewer/flight/hold_without_lock.js';

test('the real preset holds position without Doppler bottom lock', function () {
  const real = createFidelity();
  assert.equal(real.preset, 'real');
  assert.equal(real.get(HOLD_WITHOUT_LOCK), true);
  assert.equal(real.exceeds(HOLD_WITHOUT_LOCK), false);
  real.set(HOLD_WITHOUT_LOCK, false);
  assert.equal(real.preset, 'custom');
  real.set(HOLD_WITHOUT_LOCK, true);
  assert.equal(real.preset, 'real');
  const assisted = createFidelity({search: '?fidelity=assisted'});
  assert.equal(assisted.preset, 'assisted');
  assert.equal(assisted.get(HOLD_WITHOUT_LOCK), true);
});
