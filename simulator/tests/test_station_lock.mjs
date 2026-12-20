// Operator preference, backward-compatible RC requests, and server-confirmed station keeping.
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { createFidelity, fidelityText, STORAGE_KEY } from '../viewer/fidelity.js';
import { registerTranslations, setLanguage } from '../viewer/i18n/core.js';
import { assistFields } from '../viewer/input/actions.js';
import { stationLockStatus, stationMoveHint } from '../viewer/input/station_lock.js';

const controls = {assist: 0, profile: 'normal', station_lock: true};
const capable = {assist: {station_lock_supported: true}};

test('station keeping is an opt-in manual mode and both presets clear it', () => {
  const store = createFidelity();
  assert.equal(store.get('stationLock'), false);
  assert.equal(store.set('stationLock', true), true);
  assert.equal(store.get('assistLevel'), 0);
  assert.equal(store.preset, 'custom');
  assert.equal(store.exceeds('stationLock'), false);
  for (const name of ['assisted', 'real']) {
    store.setPreset(name);
    assert.equal(store.get('stationLock'), false);
  }
  store.dispose();
});

test('exam launches suppress a saved inspection mode and refuse changes throughout the dive', () => {
  const saved = JSON.stringify({version: 1, base: 'real', overrides: {stationLock: true}});
  const storage = {getItem: key => key === STORAGE_KEY ? saved : null};
  const inspection = createFidelity({storage});
  assert.equal(inspection.get('stationLock'), true);
  inspection.dispose();
  for (const search of ['?exam=1', '?fidelity=real&exam=1']) {
    const exam = createFidelity({storage, search});
    assert.equal(exam.get('stationLock'), false);
    assert.equal(exam.disabled('stationLock'), true);
    assert.equal(exam.set('stationLock', true), false);
    exam.setPreset('real');
    assert.equal(exam.setSession('stationLock', true), false);
    assert.equal(exam.preset, 'real');
    assert.equal(exam.snapshot().values.stationLock, false);
    exam.dispose();
  }
});

test('manual lock metadata follows server capability, including when USB owns the axes', () => {
  const oldFields = {assist: 0, profile: 'normal'};
  assert.deepEqual(assistFields({}, controls), {});
  for (const flag of [false, undefined, 1, 'true']) {
    assert.deepEqual(assistFields({assist: {station_lock_supported: flag}}, controls), oldFields);
  }
  assert.deepEqual(assistFields(capable, controls), controls);
  assert.deepEqual(assistFields({...capable, controller: {connected: true}}, controls), controls);
  assert.equal(assistFields({...capable, remote_control: true}, controls).station_lock, false);
  assert.equal(assistFields(capable, {...controls, station_lock: false}).station_lock, false);
  for (const assist of [1, 2]) {
    assert.deepEqual(assistFields(capable, {...controls, assist}), {...oldFields, assist, station_lock: false});
  }
});

test('the status follows actual DVL control, never a checked box alone', () => {
  const report = station_lock => ({assist: {...capable.assist, station_lock}});
  assert.equal(stationLockStatus(report('off'), false), null);
  assert.equal(stationLockStatus(report('off'), true).tone, 'pending');
  assert.equal(stationLockStatus(report('pilot'), true).status, '手動推進 · 回中定點');
  assert.equal(stationLockStatus(report('holding'), true).status, 'DVL 定位控制中');
  assert.equal(stationLockStatus(report('limited'), true).tone, 'warn');
  for (const condition of ['waiting', 'lost']) {
    const status = stationLockStatus(report(condition), true);
    assert.equal(status.tone, 'warn');
    assert.match(status.status, /手動/);
  }
  assert.match(stationLockStatus({...report('holding'), locked: true}, true).status, /解鎖/);
  assert.match(stationLockStatus({...report('holding'), remote_control: true}, true).status, /SDK/);
  assert.match(stationLockStatus({}, true).status, /不支援/);
});

test('the operator setting and fallback warning are translated together', async () => {
  const path = '../viewer/i18n/locales/en/input.station_lock.json';
  registerTranslations('en', 'input.station_lock', JSON.parse(await readFile(new URL(path, import.meta.url))));
  setLanguage('en');
  try {
    assert.match(fidelityText('stationLock'), /station keeping/);
    const state = {assist: {...capable.assist, station_lock: 'lost'}};
    assert.match(stationLockStatus(state, true).status, /Manual control/);
  } finally {
    setLanguage('zh-Hant');
  }
});

test('move tutorial differentiates active braking from manual drift and lost position', () => {
  const report = station_lock => ({assist: {...capable.assist, station_lock}});
  for (const state of ['pilot', 'holding', 'limited']) assert.match(stationMoveHint(report(state)), /煞停/);
  for (const state of ['waiting', 'lost']) assert.match(stationMoveHint(report(state)), /手動/);
  assert.equal(stationMoveHint(report('off')), null);
  assert.equal(stationMoveHint({rc: {station_lock: true}}), null);
  assert.equal(stationMoveHint({...report('pilot'), remote_control: true}), null);
});
