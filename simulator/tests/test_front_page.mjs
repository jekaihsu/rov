// Field journal helpers: continue assignment and the live backdrop stay on the same site.
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';

import { careerDataFrom } from '../viewer/career/data.js';
import { contractStatus, recommendedContract } from '../viewer/career/rules.js';
import { defaultSave } from '../viewer/career/save.js';
import { backdropChapter, backdropLocation, backdropScene, journalCard } from '../viewer/menu/journal_backdrop.js';

const CAREER = new URL('../viewer/career/', import.meta.url);
const LOCATIONS = {
  tutorial_pool: '清晨 · 室內水池',
  open_water: '日間 · 港外',
  harbor_inspection: '日間 · 港口',
  aquaculture_pen: '陰天 · 養殖場外海',
  prologue: '清晨 · 室內水池',
  ch1: '日間 · 港口',
  ch2: '陰天 · 養殖場外海',
};

async function careerData() {
  const json = async (name) => JSON.parse(await readFile(new URL(name, CAREER), 'utf8'));
  return careerDataFrom({
    contractsFile: await json('contracts.json'),
    licencesFile: await json('licences.json'),
    equipmentFile: await json('equipment.json'),
  });
}

async function sceneKeys() {
  const scenes = JSON.parse(await readFile(new URL('../viewer/scene_previews.json', import.meta.url), 'utf8'));
  return new Set(scenes.map((scene) => scene.key));
}

function wrap(data, save, keys) {
  return {data, save, sceneKeys: keys};
}

test('a fresh career continues into the pool dive with a matching pool backdrop', async () => {
  const data = await careerData();
  const save = defaultSave();
  const keys = await sceneKeys();
  const ctx = wrap(data, save, keys);
  const next = recommendedContract(data, save, keys);
  assert.equal(next.id, 'p1_pool_checkout');
  assert.equal(backdropChapter(ctx, next), 'prologue');
  assert.equal(backdropScene(ctx, next), 'tutorial_pool');
  assert.match(backdropLocation(LOCATIONS, ctx, next), /水池/);
});

test('the continue site and the place line stay with the recommended work order', async () => {
  const data = await careerData();
  const save = defaultSave();
  save.contracts.p1_pool_checkout = {completed: 1, medal: 'bronze'};
  const keys = await sceneKeys();
  const ctx = wrap(data, save, keys);
  const next = recommendedContract(data, save, keys);
  assert.equal(next.id, 'p2_open_water');
  assert.equal(backdropScene(ctx, next), 'open_water');
  assert.equal(backdropChapter(ctx, next), 'prologue');
  assert.match(backdropLocation(LOCATIONS, ctx, next), /港外/);
});

test('a harbour work order frames the harbour piles', async () => {
  const data = await careerData();
  const save = defaultSave();
  const next = data.contracts.find((entry) => entry.id === 'c1_pier_level1')
    || data.contracts.find((entry) => entry.scenario === 'harbor_inspection');
  assert.ok(next, 'a harbour work order exists');
  const ctx = wrap(data, save, await sceneKeys());
  assert.equal(backdropScene(ctx, next), 'harbor_inspection');
  assert.match(backdropLocation(LOCATIONS, ctx, next), /港口/);
});

test('wind and both cable visits show their actual sites in every journal locale', async () => {
  const data = await careerData();
  const ctx = wrap(data, defaultSave(), await sceneKeys());
  const checks = [
    ['c3_window', 'ch3', 'wind_set', 'ch3'],
    ['c3_handoff', 'ch3', 'wind_shadow', 'ch3'],
    ['c4_negative', 'ch4', 'cable_survey', 'cable_survey'],
    ['c5_suspend', 'ch5', 'cable_survey', 'cable_survey'],
    ['c5_callback', 'ch5', 'cable_recheck', 'cable_recheck'],
  ];
  for (const lang of ['zh-Hant', 'zh-Hans', 'en', 'ja']) {
    const url = new URL(`../viewer/i18n/locales/${lang}/menu.front_page.json`, import.meta.url);
    const { locations } = JSON.parse(await readFile(url, 'utf8'));
    for (const [id, chapter, scene, label] of checks) {
      const next = data.contracts.find(entry => entry.id === id);
      assert.equal(backdropChapter(ctx, next), chapter);
      assert.equal(backdropScene(ctx, next), scene);
      assert.ok(locations[label]);
      assert.equal(backdropLocation(locations, ctx, next), locations[label]);
      const card = journalCard(next, {available: true, reasons: []}, 'medal');
      assert.equal(card.sub, 'medal');
      assert.equal(card.symbol, chapter === 'ch3' ? 'offshore' : 'incident');
      if (scene.startsWith('cable_')) assert.ok(card.image.endsWith('/previews/' + scene + '.jpg'));
    }
  }
  ctx.save.contracts.c5_callback = {completed: 1};
  assert.equal(backdropScene(ctx, null), 'cable_recheck');
});

test('locked journal cards print the actual outstanding condition including real hours', async () => {
  const data = await careerData();
  const save = defaultSave();
  const contract = data.contracts.find(entry => entry.id === 'c3_handoff');
  save.licence = 'grade1';
  save.hours.real_s = 3 * 3600;
  save.owned = [...(contract.equipment || [])];
  save.contracts.c3_window = {completed: 1};
  const status = contractStatus(contract, save, data);
  assert.deepEqual(status.reasons.map(reason => reason.kind), ['hours']);
  const card = journalCard(contract, status, 'medal', 'fallback');
  assert.equal(card.sub, status.reasons[0].text);
  assert.match(card.sub, /10/);
  assert.match(card.sub, /3/);
  assert.equal(card.image, '');
  assert.equal(card.scenario, '');
});
