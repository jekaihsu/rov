// The final watch must arbitrate actual break telemetry before a simultaneous release or timeout.
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import test from 'node:test';
import {beatDecision} from '../viewer/story/beat_director.js';
import {createTensionMeter, tensionCall} from '../viewer/story/beat_stage.js';

const path = new URL('../campaign/wind_return.json', import.meta.url);
const {beats} = JSON.parse(readFileSync(path));
const reverse = beats.find(beat => beat.id === 'reverse');

test('a held hook waits, returning with an intact line clears, staying put times out', () => {
  const held = {tether: {snags: [{held: true}], broken: false}};
  assert.equal(beatDecision(reverse, 10, held), null);
  assert.equal(beatDecision(reverse, 100, held), 'abort');
  assert.equal(beatDecision(reverse, 100, {tether: {snags: [], broken: false}}), 'clear');
});

test('the catch call names the same peak the tension gauge is holding', () => {
  const gauge = {textContent: '', dataset: {}};
  const meter = createTensionMeter(gauge, '纜線張力', 40);
  const opened = meter(10, 26);
  const held = meter(10.4, 39);
  const template = '張力 {n} 牛頓！線折在 C 腿。放開桿。';
  assert.equal(gauge.textContent, '纜線張力 39 N');
  assert.equal(tensionCall(template, held), '張力 39 牛頓！線折在 C 腿。放開桿。');
  assert.notEqual(tensionCall(template, held), tensionCall(template, opened));
});

test('parted line takes priority, even if the hook disappears at the deadline', () => {
  assert.equal(beatDecision(reverse, 100, {tether: {snags: [], broken: true}}), 'parted');
});
