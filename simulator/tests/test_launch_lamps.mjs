// Launch lamps: the viewer sets the scenario's LED switch once per control generation, then leaves it to the pilot.
import test from 'node:test';
import assert from 'node:assert/strict';
import {installLaunchLamps} from '../viewer/launch_lamps.js';

const world = {scenario: {start_lamps: 2}};

test('sets the switch until the host echoes it, then leaves it to the pilot', () => {
  const rc = {right_switch: 0};
  const lamps = installLaunchLamps({rc});
  lamps.update({control_generation: 1, rc: {right_switch: 0}}, world);
  assert.equal(rc.right_switch, 2);
  lamps.update({control_generation: 1, rc: {right_switch: 2}}, world);
  rc.right_switch = 0;
  lamps.update({control_generation: 1, rc: {right_switch: 0}}, world);
  assert.equal(rc.right_switch, 0);
});

test('a new launch sets the switch again', () => {
  const rc = {right_switch: 0};
  const lamps = installLaunchLamps({rc});
  lamps.update({control_generation: 1, rc: {right_switch: 2}}, world);
  lamps.update({control_generation: 2, rc: {right_switch: 0}}, world);
  assert.equal(rc.right_switch, 2);
});

test('scenarios without start_lamps and replays leave the switch alone', () => {
  const rc = {right_switch: 1};
  installLaunchLamps({rc}).update({control_generation: 1, rc: {right_switch: 1}}, {scenario: {}});
  installLaunchLamps({rc, readOnly: true}).update({control_generation: 1, rc: {right_switch: 1}}, world);
  assert.equal(rc.right_switch, 1);
});
