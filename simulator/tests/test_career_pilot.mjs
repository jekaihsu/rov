// Direct scenario links still run the mission. Only an eligible pilot gets the career qualification.
// Exercise the same clock and settlement functions used by career/dive.js without a browser.
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import test from 'node:test';
import { careerDataFrom } from '../viewer/career/data.js';
import { createPilotClock } from '../viewer/career/pilot_clock.js';
import { contractById, contractStatus, examReasons } from '../viewer/career/rules.js';
import { defaultSave, logDive, normalizeSave } from '../viewer/career/save.js';
import { settleDive } from '../viewer/career/settle.js';

async function json(name) {
  return JSON.parse(await readFile(new URL(`../viewer/career/${name}.json`, import.meta.url), 'utf8'));
}

const data = careerDataFrom({
  contractsFile: await json('contracts'),
  licencesFile: await json('licences'),
  equipmentFile: await json('equipment'),
});

function complete(id, save, extra = {}) {
  const contract = contractById(data, id);
  const items = contract.deliverables.map(item => ({ ...item, done: true }));
  const snapshot = {
    items, done: items.length, total: items.length, requiredDone: items.length, requiredTotal: items.length,
    complete: true, tetherBroken: false, penalties: [],
  };
  const dive = { id: `${id}-${save.logbook.length}`, snapshot, examValid: true,
    duration_s: 120, real_s: 120, assisted_s: 0, ...extra };
  return settleDive(save, data, contract, dive).summary;
}

test('a direct exam link cannot promote a new cadet or grant a specialist endorsement', () => {
  for (const contract of data.contracts.filter(job => job.exam)) {
    const save = defaultSave();
    const result = complete(contract.id, save);
    assert.equal(result.exam.passed, false, contract.id);
    assert.ok(result.exam.reason.length > 0);
    assert.equal(result.line.examPassed, false);
    assert.equal(save.licence, 'none');
    assert.deepEqual(save.endorsements, []);
    assert.ok(result.pay.net > 0, 'accepted work is still paid');
  }
});

test('the board and direct launch agree on grade, prior jobs, real hours and certification', () => {
  const id = 'c3_handoff';
  const job = contractById(data, id);
  const eligible = function eligible() {
    const save = defaultSave();
    save.licence = 'grade1';
    save.hours.real_s = 36000;
    save.contracts.c3_window = { completed: 1 };
    return save;
  };
  for (const rule of ['licence', 'contract', 'hours']) {
    const save = eligible();
    if (rule === 'licence') save.licence = 'grade2';
    if (rule === 'contract') delete save.contracts.c3_window;
    if (rule === 'hours') save.hours.real_s--;
    save.hours.assisted_s = 100000;
    const status = contractStatus(job, save, data);
    assert.equal(status.available, rule !== 'contract', 'only prior jobs close a main work order');
    const expected = [...status.reasons, ...examReasons(job, save, data)];
    assert.equal(expected.length, 1);
    assert.equal(expected[0].kind, rule);
    const result = complete(id, save);
    assert.equal(result.exam.passed, false);
    assert.equal(result.exam.reason, expected[0].text);
    assert.notEqual(save.licence, 'senior');
    if (rule === 'hours') {
      assert.ok(save.hours.real_s >= 36000, 'this dive qualifies the pilot for the next attempt');
      assert.equal(complete(id, save).exam.passed, true);
    }
  }
  assert.equal(complete(id, eligible(), { real_s: 119, assisted_s: 1 }).exam.passed, false);
  const licensed = eligible();
  assert.equal(complete(id, licensed).exam.passed, true);
  assert.equal(licensed.licence, 'senior');
});

test('chapter one requires the two prior operations and half an hour even for a full-score directed run', () => {
  const cadet = defaultSave();
  cadet.licence = 'trainee';
  assert.equal(complete('c1_signoff_exam', cadet).exam.passed, false);
  cadet.contracts.c1_hull_fouling = { completed: 1 };
  cadet.contracts.c1_pier_level2 = { completed: 1 };
  assert.equal(complete('c1_signoff_exam', cadet).exam.passed, false);
  cadet.hours.real_s = 1800;
  assert.equal(complete('c1_signoff_exam', cadet).exam.passed, true);
  assert.equal(cadet.licence, 'grade2');
});

const hold = { locked: false, keep_depth: true, rc: { right_ud: 1500, right_switch: 1 }, vel: [0, 0, 0] };

test('automated spawn hold, current drift and PWM noise never start the logbook pilot clock', () => {
  const clock = createPilotClock();
  const save = defaultSave();
  let real = 0;
  let elapsed = 0;
  for (let t = 0; t <= 3600; t++) {
    const step = clock.advance({ ...hold, t, pos: [0.05 * t, 0, 5], rc: { right_ud: 1509 } });
    real += step.pilot;
    elapsed += step.dt;
  }
  const entry = logDive(save, { real_s: real, duration_s: elapsed });
  assert.equal(entry.duration_s, 3600);
  assert.equal(save.hours.real_s, 0);
  assert.equal(save.hours.assisted_s, 0);
});

test('legitimate stationary observations keep counting after a command, without artificial stick movement', () => {
  const clock = createPilotClock();
  clock.advance({ ...hold, t: 0 });
  clock.advance({ ...hold, t: 1, rc: { left_wave: 1510 } });
  for (let t = 2; t < 602; t++) {
    assert.equal(clock.advance({ ...hold, t }, true).pilot, 1);
  }
  assert.deepEqual(clock.advance({ ...hold, t: 602, paused: true }), { dt: 0, pilot: 0 });
  assert.equal(clock.advance({ ...hold, t: 603 }).pilot, 1);
  assert.equal(clock.advance({ ...hold, t: 0 }).pilot, 0);
  clock.shutter(hold);
  assert.equal(clock.advance({ ...hold, t: 1 }).pilot, 1);
  const previous = normalizeSave({ ...defaultSave(), hours: { real_s: 101, assisted_s: 19 } });
  assert.deepEqual(previous.hours, { real_s: 101, assisted_s: 19 });
});

test('one nudge does not buy hours of neutral sticks, and any command resumes the clock', () => {
  const clock = createPilotClock();
  clock.advance({ ...hold, t: 0 });
  let real = 0;
  for (let t = 1; t <= 36000; t++) {
    real += clock.advance({ ...hold, t, rc: { left_wave: t === 1 ? 1600 : 1500 } }).pilot;
  }
  assert.ok(real <= 200, `credited ${real} s`);
  assert.equal(clock.advance({ ...hold, t: 36001, rc: { left_wave: 1600 } }).pilot, 1);
});

test('the main story never waits for hours: assisted play can reach the last chapter', () => {
  const save = { ...defaultSave(), licence: 'trainee' };
  save.hours.assisted_s = 5000;
  const main = data.contracts.filter(job => /^ch[2-5]$/.test(job.chapter));
  save.contracts.c1_signoff_exam = { completed: 1 };
  save.owned.push('gripper');
  for (const job of main) {
    const { reasons } = contractStatus(job, save, data);
    assert.deepEqual(reasons, [], job.id);
    save.contracts[job.id] = { completed: 1 };
  }
  assert.equal(save.licence, 'trainee');
  const pay = data.contracts.filter(job => /^ch[3-5]$/.test(job.chapter)).map(job => job.pay);
  assert.deepEqual(pay, [...pay].sort((a, b) => a - b));
  assert.ok(pay[0] > 22000, 'later chapters pay more than replaying chapter two');
});

test('deck checks, interlocks, lost control, remote control and a broken tether stop pilot credit', () => {
  const clock = createPilotClock();
  let t = 0;
  clock.advance({ t, ...hold });
  for (const interruption of [
    { procedure: { active: true, phase: 'checks' } }, { locked: true }, { remote_control: true },
    { input_latched: true }, { tether: { broken: true } },
  ]) {
    const active = { ...hold, rc: { left_lr: 1100 } };
    assert.equal(clock.advance({ ...active, t: ++t }).pilot, 1);
    assert.equal(clock.advance({ ...active, ...interruption, t: ++t }).pilot, 0);
    assert.equal(clock.advance({ ...hold, t: ++t }).pilot, 0);
  }
});
