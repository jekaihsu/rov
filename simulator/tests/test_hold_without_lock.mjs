// The training hold is on in the real preset so a centred first flight stays still.
import assert from 'node:assert/strict';
import test from 'node:test';
import {createFidelity} from '../viewer/fidelity.js';
import {HOLD_WITHOUT_LOCK} from '../viewer/training/hold_without_lock.js';
import {assistFields} from '../viewer/input/actions.js';
import {assistPill} from '../viewer/hud/assist_pill.js';

test('the real preset holds position without Doppler bottom lock', () => {
  const real = createFidelity();
  assert.equal(real.preset, 'real');
  assert.equal(real.get(HOLD_WITHOUT_LOCK), true);
  assert.equal(real.exceeds(HOLD_WITHOUT_LOCK), false);
  const assisted = createFidelity({search: '?fidelity=assisted'});
  assert.equal(assisted.get(HOLD_WITHOUT_LOCK), true);
  assert.equal(createFidelity({search: '?holdWithoutBottomLock=0'}).get(HOLD_WITHOUT_LOCK), false);
  assert.equal(createFidelity({search: '?holdWithoutBottomLock=1'}).get(HOLD_WITHOUT_LOCK), true);
});

test('the training flag is sent only after the server advertises assistance', () => {
  const controls = {assist: 0, profile: 'normal', holdWithoutBottomLock: true};
  assert.deepEqual(assistFields(null, controls), {});
  assert.deepEqual(assistFields({assist: {}}, controls), {
    assist: 0,
    profile: 'normal',
    hold_without_dvl: 1,
  });
  const off = {assist: 2, profile: 'sport', holdWithoutBottomLock: false};
  assert.equal(assistFields({assist: {level: 2}}, off).hold_without_dvl, 0);
  assert.deepEqual(assistFields({assist: {level: 1}}, {assist: 1, profile: 'normal'}), {
    assist: 1,
    profile: 'normal',
  });
});

test('manual flight shows the training hold while it is keeping station', () => {
  const pill = assistPill({
    locked: false,
    assist: {level: 0, profile: 'normal', holding: true, limited: false, hold_without_dvl: true},
  }, {level: 0, profile: 'normal'});
  assert.equal(pill.text, '手動');
  assert.equal(pill.status, '定點中');
  assert.equal(pill.tone, 'ok');
});
