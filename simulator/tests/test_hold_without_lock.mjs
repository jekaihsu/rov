// The real preset turns the training hold on, and the client sends it only once the server advertises the field.
import assert from 'node:assert/strict';
import test from 'node:test';
import {assistFields} from '../viewer/input/actions.js';
import {createFidelity} from '../viewer/fidelity.js';
import {HOLD_WITHOUT_LOCK} from '../viewer/input/hold_without_lock.js';

test('the real preset holds position without DVL bottom lock', function () {
  const fidelity = createFidelity();
  assert.equal(fidelity.preset, 'real');
  assert.equal(fidelity.get(HOLD_WITHOUT_LOCK), true);
  assert.equal(fidelity.exceeds(HOLD_WITHOUT_LOCK), false);
  const assisted = createFidelity({search: '?fidelity=assisted'});
  assert.equal(assisted.get(HOLD_WITHOUT_LOCK), true);
});

test('hold_without_lock is sent only after the server advertises it', function () {
  const controls = {assist: 0, profile: 'normal', holdWithoutLock: true};
  assert.deepEqual(assistFields({assist: {level: 0}}, controls), {assist: 0, profile: 'normal'});
  assert.deepEqual(
    assistFields({assist: {level: 0}, rc: {hold_without_lock: 0}}, controls),
    {assist: 0, profile: 'normal', hold_without_lock: 1},
  );
  const off = {assist: 0, profile: 'normal', holdWithoutLock: false};
  assert.equal(assistFields({assist: {}, rc: {hold_without_lock: 1}}, off).hold_without_lock, 0);
});
