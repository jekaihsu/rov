// The player's receipt must remain distinct from Lin's narrative props, even on a replay or an old save.
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import test from 'node:test';
import { caseNotesFor } from '../viewer/career/case_notes.js';
import { careerDataFrom } from '../viewer/career/data.js';
import { contractById, contractStatus } from '../viewer/career/rules.js';
import { defaultSave, exportCareer, importCareer, logDive } from '../viewer/career/save.js';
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

function fileReport(save, id, depth) {
  const contract = contractById(data, 'c3_handoff');
  const items = contract.deliverables.map(function delivered(item) {
    return { ...item, done: true, capturePose: item.id === 'brace' ? [depth, 244, 0] : undefined };
  });
  const snapshot = {
    items, done: items.length, total: items.length, requiredDone: items.length, requiredTotal: items.length,
    complete: true, tetherBroken: false, penalties: [],
  };
  return settleDive(save, data, contract, { id, snapshot, examValid: true, real_s: 120, duration_s: 120 }).summary;
}

function pageFor(id, save) {
  return caseNotesFor(id, save, contractStatus(contractById(data, id), save, data).available);
}

test('no locked spoilers, and earlier pages have only the blank receipt and a missing attachment', () => {
  const save = defaultSave();
  for (const id of ['c3_handoff', 'c4_negative', 'c5_suspend', 'c5_callback']) {
    assert.equal(pageFor(id, save), null);
  }
  assert.equal(caseNotesFor('c4_perimeter', save, true), null);
  save.licence = 'grade1';
  save.hours.real_s = 36000;
  save.contracts.c3_window = { completed: 1 };
  const august = pageFor('c3_handoff', save);
  assert.match(august.pages.flat().join(' '), /W-0828.*收件人＿/);
  assert.equal(fileReport(save, 'first', 12.1).exam.passed, true);
  const september = pageFor('c4_negative', save);
  assert.match(september.pages.flat().join(' '), /W-0828.*缺頁/);
  for (const page of [august, september]) {
    assert.equal(page.sealed, undefined);
    assert.doesNotMatch(JSON.stringify(page), /偷偷|診所|廢纜/);
  }
  assert.equal(pageFor('c5_suspend', save), null);
});

test('the original keeps net pay and depth through replay and backup without mutating the save', () => {
  const save = defaultSave();
  const first = fileReport(save, 'first', 11.9);
  logDive(save, { contract: 'c4_negative', site: 'cable_survey', outcome: 'complete' });
  const replay = fileReport(save, 'again', 12.4);
  assert.notEqual(first.pay.net, replay.pay.net);
  save.licence = 'senior';
  save.contracts.c4_perimeter = { completed: 1 };
  save.contracts.c5_suspend = { completed: 1 };
  const restored = importCareer(exportCareer(save));
  const before = structuredClone(restored);
  const october = pageFor('c5_suspend', restored);
  assert.deepEqual(pageFor('c5_callback', restored), october);
  assert.match(october.pages.flat().join(' '), /W-0828.*診所/);
  assert.doesNotMatch(october.pages.flat().join(' '), /偷偷|廢纜/);
  const comparison = october.sealed.flat().join(' ');
  assert.ok(comparison.includes(first.pay.net.toLocaleString('en-US')));
  assert.match(comparison, /11\.9 m.*偷偷.*才明白.*可能/);
  assert.doesNotMatch(comparison, /12\.4 m/);
  assert.deepEqual(restored, before);
});

test('unfiled, missing or late photos never become evidence, and a missing depth stays missing', () => {
  const base = { contract: 'c3_handoff', site: 'wind_shadow', outcome: 'complete', pay: 740,
    deliverables: [{ id: 'brace', done: true }] };
  const report = save => caseNotesFor('c5_suspend', save, true).sealed[0].join(' ');
  for (const change of [
    { site: 'cable_survey' }, { outcome: 'aborted' }, { outcome: 'partial' }, { legacy: true },
    { pay: 0 }, { deliverables: [] }, { deliverables: [{ id: 'brace', done: false }] },
  ]) {
    const save = defaultSave();
    logDive(save, { ...base, ...change });
    assert.match(report(save), /找不到/);
  }
  const save = defaultSave();
  assert.match(report(save), /找不到/);
  logDive(save, { contract: 'c4_negative', site: 'cable_survey', outcome: 'complete' });
  logDive(save, base);
  assert.match(report(save), /找不到/);
  const old = defaultSave();
  logDive(old, { contract: 'c4_negative', site: 'cable_survey', outcome: 'aborted' });
  logDive(old, base);
  assert.match(report(old), /740/);
  assert.doesNotMatch(report(old), /深度/);
  old.contracts.c3_handoff = { completed: 2 };
  assert.match(report(old), /找不到/, 'a repeat left after the first receipt rolled off cannot stand in for it');
});

test('the receipt, conversation and action follow the selected language', async () => {
  const save = defaultSave();
  fileReport(save, 'first', 12.2);
  const base = await json('i18n/locales/zh-Hant/career.case_notes');
  try {
    for (const lang of ['zh-Hant', 'zh-Hans', 'ja', 'en']) {
      const copy = await json(`i18n/locales/${lang}/career.case_notes`);
      assert.deepEqual(Object.keys(copy).sort(), Object.keys(base).sort());
      registerTranslations(lang, 'career.case_notes', copy);
      setLanguage(lang);
      const file = caseNotesFor('c5_suspend', save, true);
      assert.equal(file.action, copy.compare);
      assert.equal(file.sealed[1][2], copy.realize);
      assert.match(file.sealed[0][2], /12\.2 m/);
      assert.doesNotMatch(file.sealed[0][2], /[{}]/);
    }
  } finally {
    setLanguage('zh-Hant');
  }
});
