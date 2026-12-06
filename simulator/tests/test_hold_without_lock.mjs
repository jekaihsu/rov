// The training station-keep is on in the default real preset, and the RC flag rides with assist.
import test from 'node:test';
import assert from 'node:assert/strict';
import {createFidelity} from '../viewer/fidelity.js';
import {assistFields} from '../viewer/input/actions.js';
import {assistPill} from '../viewer/hud/assist_pill.js';
import {holdWithoutLockValue} from '../viewer/training/hold_without_lock.js';

test('the real preset holds position without a DVL bottom lock', () => {
  const real = createFidelity();
  assert.equal(real.preset, 'real');
  assert.equal(real.get('holdWithoutLock'), true);
  assert.equal(holdWithoutLockValue(real), 1);
  assert.equal(real.exceeds('holdWithoutLock'), false);
  const assisted = createFidelity({search: '?fidelity=assisted'});
  assert.equal(assisted.get('holdWithoutLock'), true);
  assert.equal(assisted.get('assistLevel'), 2);
  real.set('holdWithoutLock', false);
  assert.equal(real.get('holdWithoutLock'), false);
  assert.equal(real.preset, 'custom');
  assert.equal(holdWithoutLockValue(real), 0);
});

test('the hold flag is sent only after the server advertises assist', () => {
  const controls = {assist: 0, profile: 'normal', hold_without_lock: 1};
  assert.deepEqual(assistFields(null, controls), {});
  assert.deepEqual(assistFields({assist: {level: 0}}, controls), {
    assist: 0,
    profile: 'normal',
    hold_without_lock: 1,
  });
  assert.deepEqual(assistFields({assist: {level: 0}}, {assist: 0, profile: 'normal'}), {
    assist: 0,
    profile: 'normal',
  });
});

test('manual flight names the training hold while it is keeping station', () => {
  const pill = assistPill({
    locked: false,
    assist: {
      level: 0,
      profile: 'normal',
      holding: true,
      limited: false,
      hold_without_lock: true,
    },
  }, {level: 0, profile: 'normal'});
  assert.equal(pill.text, '手動');
  assert.equal(pill.status, '失鎖仍定點');
  assert.equal(pill.tone, 'ok');
});
