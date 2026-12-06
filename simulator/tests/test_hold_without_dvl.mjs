// The training hold is on in the default real preset, and the RC field is sent only
// after the host advertises hold_without_dvl.
import assert from 'node:assert/strict';
import {test} from 'node:test';
import {createFidelity} from '../viewer/fidelity.js';
import {assistFields} from '../viewer/input/actions.js';
import '../viewer/assist/hold_without_dvl.js';

test('real mode holds position without a DVL bottom lock', function () {
  const real = createFidelity();
  assert.equal(real.preset, 'real');
  assert.equal(real.get('holdWithoutDvl'), true);
  assert.equal(real.exceeds('holdWithoutDvl'), true);
  const assisted = createFidelity({search: '?fidelity=assisted'});
  assert.equal(assisted.get('holdWithoutDvl'), true);
  assert.equal(assisted.exceeds('holdWithoutDvl'), true);
});

test('hold_without_dvl rides with assist only when the host advertises it', function () {
  const controls = {assist: 0, profile: 'normal', holdWithoutDvl: true};
  assert.deepEqual(assistFields({assist: {level: 0}}, controls), {
    assist: 0,
    profile: 'normal',
  });
  assert.deepEqual(assistFields({assist: {level: 0, hold_without_dvl: false}}, controls), {
    assist: 0,
    profile: 'normal',
    hold_without_dvl: 1,
  });
  const off = {assist: 2, profile: 'sport', holdWithoutDvl: false};
  assert.deepEqual(assistFields({assist: {hold_without_dvl: true}}, off), {
    assist: 2,
    profile: 'sport',
    hold_without_dvl: 0,
  });
});
