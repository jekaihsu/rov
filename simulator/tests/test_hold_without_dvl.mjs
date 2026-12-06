// The training hold is on in the real-vehicle preset and rides along in RC packets.
import test from 'node:test';
import assert from 'node:assert/strict';
import {createFidelity, getFidelity} from '../viewer/fidelity.js';
import {HOLD_WITHOUT_DVL, holdWithoutDvlField} from '../viewer/flight/hold_without_dvl.js';

test('real and assisted presets hold position without a DVL bottom lock', function () {
  const real = createFidelity();
  assert.equal(real.preset, 'real');
  assert.equal(real.get(HOLD_WITHOUT_DVL), true);
  assert.equal(real.exceeds(HOLD_WITHOUT_DVL), false);
  const assisted = createFidelity({search: '?fidelity=assisted'});
  assert.equal(assisted.preset, 'assisted');
  assert.equal(assisted.get(HOLD_WITHOUT_DVL), true);
});

test('the RC field is sent only when assist is advertised and the option is on', function () {
  const fidelity = getFidelity();
  fidelity.set(HOLD_WITHOUT_DVL, true);
  assert.deepEqual(holdWithoutDvlField(null), {});
  assert.deepEqual(holdWithoutDvlField({assist: null}), {});
  assert.deepEqual(holdWithoutDvlField({assist: []}), {});
  assert.deepEqual(holdWithoutDvlField({assist: {level: 0}}), {hold_without_dvl: 1});
  fidelity.set(HOLD_WITHOUT_DVL, false);
  assert.deepEqual(holdWithoutDvlField({assist: {level: 2}}), {});
  fidelity.set(HOLD_WITHOUT_DVL, true);
});
