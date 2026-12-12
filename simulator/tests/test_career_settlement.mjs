// A launch can send a final frame, checkpoint and report in any order. Each can settle the dive only once.
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import test from 'node:test';
import { careerDataFrom } from '../viewer/career/data.js';
import { closeAbandonedDive, contractById } from '../viewer/career/rules.js';
import { defaultSave, loadCareer, logDive, storeCareer } from '../viewer/career/save.js';
import { REPEAT_RATE } from '../viewer/career/scoring.js';
import { settleDive } from '../viewer/career/settle.js';

async function json(name) {
  return JSON.parse(await readFile(new URL(`../viewer/career/${name}.json`, import.meta.url), 'utf8'));
}

const data = careerDataFrom({
  contractsFile: await json('contracts'),
  licencesFile: await json('licences'),
  equipmentFile: await json('equipment'),
});
const job = contractById(data, 'p1_pool_checkout');
const exam = contractById(data, 'c1_signoff_exam');

function flight(id, contract = job) {
  const items = contract.deliverables.map(item => ({ ...item, done: true }));
  const count = items.length;
  return {
    id, contract: contract.id, client: contract.client, vehicle: contract.vehicles[0], block: 1,
    real_s: 90, assisted_s: 30, duration_s: 125,
    snapshot: { items, done: count, total: count, requiredDone: count, requiredTotal: count,
      complete: true, penalties: [] },
  };
}

function reload(save) {
  const records = new Map();
  const storage = { getItem: key => records.get(key), setItem: (key, value) => records.set(key, value) };
  storeCareer(save, { storage, mirror: false });
  return loadCareer({ storage });
}

test('a delayed report keeps the original receipt and leaves a fresh paid retry untouched', () => {
  const save = defaultSave();
  const dive = flight('first');
  const first = settleDive(save, data, job, dive).summary;
  assert.ok(first.pay.net > 0);
  assert.equal(first.pay.repeat, false);
  const retry = flight('retry');
  save.activeDive = retry;
  const loaded = reload(save);
  const before = structuredClone(loaded);
  const stale = { ...dive, real_s: 6000, snapshot: { ...dive.snapshot, tetherBroken: true } };
  const result = settleDive(loaded, data, job, stale);
  assert.equal(result.duplicate, true);
  assert.equal(result.summary, null, 'never present a second award');
  assert.deepEqual(result.line, first.line);
  assert.deepEqual(loaded, before);
  const second = settleDive(loaded, data, job, retry).summary;
  assert.equal(second.pay.rate, REPEAT_RATE);
  assert.equal(loaded.money, first.pay.net + second.pay.net);
  assert.equal(loaded.contracts[job.id].attempts, 2);
  assert.equal(loaded.contracts[job.id].completed, 2);
  assert.deepEqual(loaded.hours, { real_s: 180, assisted_s: 60 });
  assert.equal(loaded.activeDive, null);
});

test('a paid practice that crossed the hours threshold cannot certify itself on replay', () => {
  const save = defaultSave();
  save.licence = 'trainee';
  save.contracts.c1_hull_fouling = { completed: 1 };
  save.contracts.c1_pier_level2 = { completed: 1 };
  save.hours.real_s = 1799;
  const practice = { ...flight('practice', exam), examValid: true, assisted_s: 0 };
  const first = settleDive(save, data, exam, practice).summary;
  assert.ok(first.pay.net > 0);
  assert.equal(first.exam.passed, false);
  assert.ok(save.hours.real_s >= 1800);
  const loaded = reload(save);
  const repeat = settleDive(loaded, data, exam, practice);
  assert.equal(repeat.line.examPassed, false);
  assert.equal(loaded.licence, 'trainee');
  assert.equal(loaded.money, first.pay.net);
  const retake = settleDive(loaded, data, exam, { ...practice, id: 'retake' });
  assert.equal(retake.summary.exam.passed, true);
  assert.equal(loaded.licence, 'grade2');
});

test('checkpoint recovery and settlement share the same receipt in either order', () => {
  const save = defaultSave();
  const finished = flight('finished');
  const original = settleDive(save, data, job, finished).summary.line;
  const before = structuredClone(save);
  save.activeDive = { ...finished, incident: { type: 'tether_break' } };
  assert.equal(closeAbandonedDive(save), original);
  assert.deepEqual(save, before);
  const abandoned = flight('abandoned');
  save.activeDive = abandoned;
  const abort = closeAbandonedDive(save);
  assert.equal(abort.outcome, 'aborted');
  const closed = structuredClone(save);
  assert.equal(settleDive(save, data, job, abandoned).line, abort);
  assert.deepEqual(save, closed);
});

test('a partial submission cannot become a completion through a late frame or a different order', () => {
  const save = defaultSave();
  const dive = flight('early');
  const first = settleDive(save, data, job, { ...dive, submitted: true }).summary;
  assert.equal(first.pay.outcome, 'partial');
  assert.ok(first.pay.net > 0);
  const before = structuredClone(save);
  save.activeDive = dive;
  assert.equal(settleDive(save, data, job, dive).line, first.line);
  assert.equal(settleDive(save, data, exam, flight(dive.id, exam)).line, first.line);
  assert.deepEqual(save, before);
});

test('legacy dives without IDs remain independent and stored IDs survive normalization', () => {
  const save = defaultSave();
  const legacy = flight(undefined);
  settleDive(save, data, job, legacy);
  settleDive(save, data, job, legacy);
  assert.equal(save.contracts[job.id].completed, 2);
  const long = flight('a'.repeat(110));
  const receipt = logDive(save, long);
  assert.equal(logDive(save, long), receipt);
  assert.equal(settleDive(save, data, job, long).line, receipt);
  assert.equal(save.logbook.length, 3);
  assert.equal(save.hours.real_s, 270);
});
