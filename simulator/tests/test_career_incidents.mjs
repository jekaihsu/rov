// The same physical break must survive a direct result, an interrupted chapter and a menu reload exactly once.
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import test from 'node:test';
import { careerDataFrom } from '../viewer/career/data.js';
import { loadDiveSave } from '../viewer/career/dive_save.js';
import { createTracker } from '../viewer/career/deliverables.js';
import { checkpoint, incidentText, previousIncident, tetherIncident } from '../viewer/career/incidents.js';
import { closeAbandonedDive, contractById, contractStatus } from '../viewer/career/rules.js';
import { REPUTATION_ABORT } from '../viewer/career/scoring.js';
import {
  defaultSave, exportCareer, importCareer, loadCareer, normalizeSave, storeCareer,
} from '../viewer/career/save.js';
import { settleDive } from '../viewer/career/settle.js';
import { registerTranslations, setLanguage } from '../viewer/i18n/core.js';

async function json(path) {
  return JSON.parse(await readFile(new URL(`../viewer/${path}.json`, import.meta.url), 'utf8'));
}

const data = careerDataFrom({
  contractsFile: await json('career/contracts'),
  licencesFile: await json('career/licences'),
  equipmentFile: await json('career/equipment'),
});
const exam = contractById(data, 'p2_open_water');
const fracture = { t: 94.12, where: 'chafe', tension_n: 273.7, from_spool_m: 18.37, point: [3, 5, 6] };

function fresh() {
  const save = defaultSave();
  save.money = 40;
  save.reputation = { yx: 8, marine_works: 11 };
  save.contracts.p1_pool_checkout = { completed: 1 };
  return save;
}

function flight(contract, id = 'trip-1') {
  return {
    id, contract: contract.id, title: contract.title, site: contract.scenario, client: contract.client,
    duration_s: 94, real_s: 91, assisted_s: 0, vehicle: contract.vehicles[0], exam: !!contract.exam,
    examValid: true, startedAt: '2026-05-28T08:00:00.000Z',
  };
}

function brokenChecklist(contract) {
  const tracker = createTracker(contract);
  tracker.observe({ tether: { broken: false, warn: true } });
  assert.equal(tracker.snapshot().incident, undefined);
  tracker.observe({ tether: { broken: true, fracture, tension_rov: 0 } });
  tracker.observe({ tether: { broken: true, tension_rov: 0 } });
  tracker.observe({ tether: { broken: false } });
  return tracker.snapshot();
}

function stored(save) {
  const store = new Map();
  const storage = { getItem: key => store.get(key), setItem: (key, value) => store.set(key, value) };
  storeCareer(save, { storage, mirror: false });
  return { storage, mirror: false };
}

function verifyBreak(save, contract) {
  assert.equal(save.money, 40);
  assert.equal(save.licence, 'none');
  assert.equal(save.reputation.yx, 8 + REPUTATION_ABORT);
  assert.equal(save.reputation.marine_works, 11);
  assert.deepEqual(save.hours, { real_s: 91, assisted_s: 0 });
  assert.equal(save.contracts[contract.id].attempts, 1);
  assert.equal(save.contracts[contract.id].completed, 0);
  assert.equal(save.activeDive, null);
  assert.equal(save.logbook.length, 1);
  const [line] = save.logbook;
  assert.equal(line.pay, 0);
  assert.equal(line.outcome, 'aborted');
  assert.equal(line.examPassed, false);
  assert.deepEqual(line.incident, {
    type: 'tether_break', status: 'inspection_pending', where: 'chafe', t: 94.12,
    tension_n: 273.7, from_spool_m: 18.37, reputationDelta: REPUTATION_ABORT,
  });
  assert.deepEqual(previousIncident(save, contract.id), line.incident);
  assert.equal(contractStatus(contract, save, data).available, true);
}

test('the ordinary result and closing a checkpointed dive record the same cost-free incident and reputation', () => {
  const snapshot = brokenChecklist(exam);
  const dive = flight(exam);
  const direct = fresh();
  direct.activeDive = checkpoint(dive, snapshot);
  const result = settleDive(direct, data, exam, { ...dive, snapshot });
  assert.equal(result.summary.reputation.delta, REPUTATION_ABORT);
  verifyBreak(direct, exam);
  const interrupted = fresh();
  interrupted.activeDive = checkpoint(dive, snapshot);
  const reopened = loadCareer(stored(interrupted));
  closeAbandonedDive(reopened);
  verifyBreak(reopened, exam);
  assert.deepEqual(reopened.logbook, direct.logbook);
  verifyBreak(importCareer(exportCareer(reopened)), exam);
});

test('a terminal chapter result cannot erase a break recorded on the last state', () => {
  const chapter = contractById(data, 'p0_induction');
  const save = fresh();
  save.activeDive = checkpoint(flight(chapter), brokenChecklist(chapter));
  const snapshot = { items: [], complete: true, requiredDone: 1, requiredTotal: 1, done: 1, total: 1,
    penalties: [], tetherBroken: false };
  const result = settleDive(save, data, chapter, { ...flight(chapter), snapshot });
  assert.equal(result.summary.pay.outcome, 'aborted');
  verifyBreak(save, chapter);
});

test('duplicate checkpoints and delayed results cannot repeat an incident, while a new dive is a real retry', () => {
  const save = fresh();
  const snapshot = brokenChecklist(exam);
  const dive = flight(exam);
  const stale = checkpoint(dive, snapshot);
  save.activeDive = stale;
  closeAbandonedDive(save);
  assert.equal(closeAbandonedDive(save), null);
  save.activeDive = stale;
  closeAbandonedDive(save);
  settleDive(save, data, exam, { ...dive, snapshot });
  verifyBreak(save, exam);
  save.activeDive = flight(exam, 'trip-2');
  settleDive(save, data, exam, { ...dive, snapshot });
  assert.equal(save.activeDive.id, 'trip-2', 'an old result must not clear the retry');
  const complete = { items: [], complete: true, requiredDone: 1, requiredTotal: 1, done: 1, total: 1,
    penalties: [], tetherBroken: false };
  const retry = settleDive(save, data, exam, { ...save.activeDive, snapshot: complete, examValid: true });
  assert.equal(retry.summary.exam.passed, true);
  assert.equal(save.licence, 'trainee');
  assert.equal(save.logbook.length, 2);
  assert.equal(save.contracts[exam.id].attempts, 2);
  assert.equal(previousIncident(save, exam.id), undefined);
  assert.equal(save.logbook[0].incident.status, 'inspection_pending');
});

test('warnings, safe stand-downs, and old saves with unpriced or unknown damage never invent a charge', () => {
  assert.equal(tetherIncident({ warn: true, fracture }), null);
  const save = fresh();
  const old = normalizeSave({ ...save, activeDive: flight(exam) });
  assert.equal(closeAbandonedDive(old).incident, undefined);
  assert.equal(old.reputation.yx, 8);
  const stop = contractById(data, 'c5_suspend');
  const snapshot = { items: [], complete: false, requiredDone: 3, requiredTotal: 5, done: 3, total: 5,
    penalties: [], tetherBroken: false };
  const result = settleDive(save, data, stop, { ...flight(stop), submitted: true, snapshot });
  assert.equal(result.summary.pay.outcome, 'partial');
  assert.ok(result.summary.pay.net > 0);
  assert.equal(result.summary.line.incident, undefined);
  assert.equal(incidentText(result.summary.line.incident), '');
  const legacy = fresh();
  legacy.reputation.yx = 1;
  legacy.activeDive = checkpoint(flight(exam), { items: [], tetherBroken: true });
  const line = closeAbandonedDive(legacy);
  assert.equal(line.incident.where, 'unknown');
  assert.equal(line.incident.reputationDelta, -1);
  assert.equal(legacy.reputation.yx, 0);
  assert.equal(legacy.money, 40);
  assert.doesNotMatch(incidentText(line.incident), / N| m/);
});

test('only measured break evidence reaches all four localized reports', async () => {
  const incident = tetherIncident({ broken: true, events: [{ ...fracture, type: 'tether_break' }] });
  const uncertain = tetherIncident({ broken: true, fracture: { where: '???', tension_n: -1, from_spool_m: null } });
  assert.deepEqual(uncertain, { type: 'tether_break', status: 'inspection_pending', where: 'unknown' });
  try {
    for (const language of ['zh-Hant', 'zh-Hans', 'en', 'ja']) {
      const copy = await json(`i18n/locales/${language}/career.copy`);
      registerTranslations(language, 'career.copy', copy);
      setLanguage(language);
      const text = incidentText(incident);
      assert.ok(text.includes(copy.tetherIncident.chafe));
      assert.ok(text.includes(copy.tetherIncident.pending));
      assert.ok(text.includes('273.7 N'));
      assert.ok(text.includes('18.4 m'));
      assert.ok(!text.includes('{'));
    }
  } finally {
    setLanguage('zh-Hant');
  }
});

test('direct launch and retry recover a checkpoint once and preserve exam settings until menu return', () => {
  const save = fresh();
  save.fidelityStash = 'saved-settings';
  save.activeDive = checkpoint(flight(exam), brokenChecklist(exam));
  const options = stored(save);
  verifyBreak(loadDiveSave(options), exam);
  verifyBreak(loadDiveSave(options), exam);
  assert.equal(loadCareer(options).fidelityStash, save.fidelityStash);
  save.activeDive = flight(exam);
  const clean = loadDiveSave(stored(save));
  assert.equal(clean.activeDive.id, save.activeDive.id);
  assert.equal(clean.logbook.length, 0);
});
