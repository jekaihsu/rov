// The cable handover must come from submitted evidence, survive reload, and never replace a new photograph.
import assert from 'node:assert/strict';
import test from 'node:test';
import { readFile } from 'node:fs/promises';
import { registerTranslations, setLanguage } from '../viewer/i18n/core.js';
import { careerDataFrom } from '../viewer/career/data.js';
import { createTracker } from '../viewer/career/deliverables.js';
import { linesFor } from '../viewer/career/radio.js';
import { contractById, contractView } from '../viewer/career/rules.js';
import {
  defaultSave, exportCareer, importCareer, loadCareer, logDive, storeCareer,
} from '../viewer/career/save.js';
import { settleDive } from '../viewer/career/settle.js';

async function json(path) {
  return JSON.parse(await readFile(new URL(`../viewer/${path}.json`, import.meta.url), 'utf8'));
}

const data = careerDataFrom({
  contractsFile: await json('career/contracts'),
  licencesFile: await json('career/licences'),
  equipmentFile: await json('career/equipment'),
});
const before = contractById(data, 'c5_suspend');
const after = contractById(data, 'c5_callback');

function fileNearLane(heading = -9.1) {
  const save = defaultSave();
  save.licence = 'senior';
  save.contracts.c4_perimeter = { completed: 1 };
  const tracker = createTracker(before);
  const state = { pos: [7.5, -1, 23.6], t: 63.8, euler: [0, -28.2, heading], vel: [0, 0, 0] };
  tracker.observe(state, 3.1);
  assert.equal(tracker.photo(state).accepted, 'lane');
  assert.equal(tracker.confirm('stop'), true);
  tracker.observe({ pos: [4, -1, 12] });
  tracker.observe({ pos: [1, -2, 0.8] });
  const dive = { id: 'near', snapshot: tracker.snapshot(), real_s: 120, duration_s: 120 };
  assert.equal(settleDive(save, data, before, dive).summary.pay.outcome, 'complete');
  return save;
}

test('the west support is the pre-repair lane reference, with depth and shutter attitude after reload', () => {
  const lane = before.deliverables.find(item => item.id === 'lane');
  const west = after.deliverables.find(item => item.id === 'west');
  assert.deepEqual(west.face, lane.face);
  const save = importCareer(exportCareer(fileNearLane()));
  const contract = contractView(after, save);
  assert.match(contract.brief, /停工覆誦/);
  assert.match(contract.brief, /23.6 m .*351° .*[-]28°/);
  assert.match(linesFor(contract.radio, 'start')[0].text, /351°/);
  const tracker = createTracker(contract);
  const old = tracker.snapshot().items[0];
  assert.equal(old.done, false);
  assert.match(old.handover, /351°/);
  assert.equal(old.reading, '');
  assert.equal(tracker.photo({ pos: [7.85, -1.4, 23.9], t: 32, euler: [0, -26, 0] }).accepted, 'west');
  const fresh = tracker.snapshot().items[0];
  assert.equal(fresh.handover, undefined);
  assert.equal(fresh.done, true);
  assert.match(fresh.reading, /0°/);
  assert.equal(after.deliverables[0].handover, undefined, 'the catalogue remains shared and immutable');
});

test('aborted retries and unrelated sites cannot overwrite the last filed handover', () => {
  const save = fileNearLane();
  const original = contractView(after, save);
  for (const [site, outcome] of [['cable_survey', 'aborted'], ['wind_set', 'complete']]) {
    logDive(save, { contract: before.id, site, outcome, deliverables: [] });
  }
  assert.equal(contractView(after, save).brief, original.brief);
  logDive(save, { contract: 'c4_perimeter', site: 'cable_survey', outcome: 'partial',
    deliverables: [{ id: 'rock', done: true }] });
  assert.match(contractView(after, save).brief, /東側岩面/);
  logDive(save, { contract: before.id, site: 'cable_survey', outcome: 'partial',
    deliverables: [{ id: 'lane', done: true, capturePose: [23.4, 2, -20] }] });
  const amended = contractView(after, save);
  assert.match(amended.brief, /覆誦欄空白/);
  assert.match(amended.brief, /002°/);
  assert.doesNotMatch(amended.brief, /351°/);
});

test('old, truncated or malformed reports cannot invent a pose or a completed inspection', () => {
  const save = defaultSave();
  save.contracts.c5_suspend = { completed: 4 };
  assert.match(contractView(after, save).brief, /找不到/);
  for (const capturePose of [undefined, [20, 500, 10], ['1', 2, 3], [25, 0, 92]]) {
    logDive(save, { contract: before.id, site: 'cable_survey', outcome: 'complete',
      deliverables: [{ id: 'lane', done: true, reading: 'Heading 125°', capturePose }] });
    const view = contractView(after, save);
    assert.match(view.brief, /未記拍攝姿態/);
    assert.doesNotMatch(view.radio.start, /°/);
  }
  logDive(save, { contract: before.id, site: 'cable_survey', outcome: 'complete', deliverables: [] });
  assert.match(contractView(after, save).brief, /找不到/);
  assert.deepEqual(contractView(before, save), contractView(before));
});

test('compact career storage retains the station and re-renders it in the selected language', async () => {
  const save = fileNearLane();
  const readings = Array.from({ length: 22 }, (_, i) => ({ id: `point_${i}`, label: `Pier point ${i}`, done: true }));
  for (let i = 0; i < 399; i++) {
    logDive(save, { contract: 'c1_pier_level1', deliverables: readings });
  }
  const map = new Map();
  const storage = { getItem: key => map.get(key), setItem: (key, value) => map.set(key, value) };
  assert.ok(Buffer.byteLength(JSON.stringify(save)) > 512 * 1024);
  storeCareer(save, { storage, mirror: false });
  const loaded = loadCareer({ storage });
  try {
    for (const language of ['en', 'ja', 'zh-Hans', 'zh-Hant']) {
      const copy = await json(`i18n/locales/${language}/career.copy`);
      registerTranslations(language, 'career.copy', copy);
      setLanguage(language);
      const view = contractView(after, loaded);
      assert.ok(view.brief.includes(copy.cableHandover.readBack));
      assert.equal(view.radio.start, copy.cableHandover.resume.replace('{heading}', '351'));
      assert.equal(view.brief.includes('{'), false);
    }
  } finally {
    setLanguage('zh-Hant');
  }
});
