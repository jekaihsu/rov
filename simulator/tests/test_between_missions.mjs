// Between-job fragments: order, length, seen-log, and the stage/K2 handoff.
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import {
  BEATS, STRINGS, beatAfter, beatBefore, beatSeconds, hasSeen, inRange, loadSeen, markSeen,
  pendingBefore, reportFiled, shouldPlayAfter,
} from '../viewer/story/between_model.js';
import {
  currentBetweenEngine, engineFor, registerBetweenEngine, resetBetweenEngines, runEngine,
  useBetweenEngine,
} from '../viewer/story/between_engine.js';
import { setLanguage } from '../viewer/i18n/core.js';

setLanguage('zh-Hant');

const LOCALES = new URL('../viewer/i18n/locales/', import.meta.url);
const BANNED = ['中國', '美国', '美國', '日本', '台灣', '台湾', '韓國', '俄罗斯', '俄羅斯'];

test('every fragment lasts between 10 and 30 seconds and follows the work-order order', () => {
  const chain = [
    ['p1', 'p1_pool_checkout', 'p2_open_water'],
    ['p2', 'p2_open_water', 'c1_pier_level1'],
    ['p3', 'c1_pier_level1', 'c1_pier_level2'],
    ['c11', 'c1_pier_level2', 'c1_hull_fouling'],
    ['c12', 'c1_hull_fouling', 'c1_dropped_object'],
    ['c13', 'c1_dropped_object', 'c1_signoff_exam'],
    ['c14', 'c1_signoff_exam', 'c2_net_inspection'],
    ['c21', 'c2_net_inspection', 'c2_mort_recovery'],
    ['c22', 'c2_mort_recovery', 'c2_mooring_exam'],
    ['c23', 'c2_mooring_exam', ''],
  ];
  assert.equal(BEATS.length, chain.length + 1);
  for (const [id, after, before] of chain) {
    const beat = BEATS.find(function match(entry) {
      return entry.id === id;
    });
    assert.equal(beat.after, after);
    assert.equal(beat.before, before);
    assert.equal(inRange(beat), true, id + ' ' + beatSeconds(beat));
    assert.equal(beatAfter(after).id, id);
    if (before) assert.equal(beatBefore(before).id, id);
  }
});

test('cable-crisis stills sit on the jobs the storyboard names', () => {
  assert.equal(beatAfter('c1_pier_level1').anomaly, 'vessel');
  assert.equal(beatAfter('c1_signoff_exam').anomaly, 'outage');
  assert.equal(beatAfter('c2_mooring_exam').anomaly, 'anchor');
  const news = BEATS.find(function bulletin(beat) {
    return beat.anomaly === 'news';
  });
  assert.equal(news.after, 'c5_shore_bulletin');
  assert.equal(news.shots.some(function line(shot) {
    return shot.voiceId === 'K1-N01';
  }), true);
  const joined = JSON.stringify(STRINGS);
  for (const word of BANNED) assert.equal(joined.includes(word), false, word);
  assert.equal(STRINGS.lineK1N01.includes('序岬國'), true);
  assert.equal(STRINGS.lineK1N01.includes('霧汀邦'), true);
});

test('a filed report plays once; a replay stays in the log', () => {
  const storage = memory();
  assert.equal(shouldPlayAfter('p1_pool_checkout', 'complete', storage).id, 'p1');
  assert.equal(shouldPlayAfter('p1_pool_checkout', 'partial', storage).id, 'p1');
  assert.equal(shouldPlayAfter('p1_pool_checkout', 'aborted', storage), null);
  markSeen('p1', storage);
  assert.equal(hasSeen('p1', storage), true);
  assert.equal(shouldPlayAfter('p1_pool_checkout', 'complete', storage), null);
  assert.deepEqual(loadSeen(storage), ['p1']);
  const save = { contracts: { p1_pool_checkout: { completed: 1, best: 80, medal: 'silver' } }, logbook: [] };
  assert.equal(reportFiled(save, 'p1_pool_checkout'), true);
  assert.equal(pendingBefore('p2_open_water', save, storage), null);
  const fresh = memory();
  assert.equal(pendingBefore('p2_open_water', save, fresh).id, 'p1');
  const partial = { contracts: {}, logbook: [{ contract: 'p2_open_water', outcome: 'partial' }] };
  assert.equal(reportFiled(partial, 'p2_open_water'), true);
  assert.equal(pendingBefore('c1_pier_level1', partial, fresh).id, 'p2');
});

test('messages are dry and the deck lines keep a voice id', () => {
  const messages = ['P3-103', 'P3-106', 'C13-103', 'C14-106', 'C21-106'];
  for (const beat of BEATS) {
    for (const shot of beat.shots) {
      if (!shot.voiceId) continue;
      assert.equal(typeof shot.lineKey, 'string');
      if (messages.includes(shot.voiceId)) assert.equal(shot.filter, 'dry');
      else if (shot.voiceId.startsWith('K1-N') || shot.voiceId === 'K1-H01') assert.equal(shot.filter, 'broadcast');
      else if (shot.scene !== 'card') assert.equal(shot.filter, 'deck');
    }
  }
});

test('the four locales cover every source string', async () => {
  const source = JSON.parse(await readFile(new URL('zh-Hant/story.between_model.json', LOCALES), 'utf8'));
  assert.deepEqual(Object.keys(source).sort(), Object.keys(STRINGS).sort());
  for (const key of Object.keys(STRINGS)) assert.equal(source[key], STRINGS[key]);
  for (const language of ['en', 'zh-Hans', 'ja']) {
    const table = JSON.parse(await readFile(new URL(`${language}/story.between_model.json`, LOCALES), 'utf8'));
    assert.deepEqual(Object.keys(table).sort(), Object.keys(source).sort(), language);
    for (const value of Object.values(table)) assert.equal(typeof value, 'string');
    assert.notEqual(table.lineP1103, source.lineP1103);
  }
});

test('a K2 engine plays only beats that name a storyboard', () => {
  resetBetweenEngines();
  const played = [];
  registerBetweenEngine('k2', function play(beat) {
    played.push(beat.id);
    return true;
  });
  assert.equal(useBetweenEngine('k2'), true);
  assert.equal(currentBetweenEngine(), 'k2');
  const deck = beatAfter('p1_pool_checkout');
  assert.equal(engineFor(deck), 'stage');
  assert.equal(runEngine(deck), false);
  const board = { ...deck, boardId: 'harbor' };
  assert.equal(engineFor(board), 'k2');
  assert.equal(runEngine(board), true);
  assert.deepEqual(played, ['p1']);
  useBetweenEngine('stage');
  assert.equal(engineFor(board), 'stage');
  resetBetweenEngines();
});

function memory() {
  const data = {};
  return {
    getItem(key) {
      return Object.prototype.hasOwnProperty.call(data, key) ? data[key] : null;
    },
    setItem(key, value) {
      data[key] = String(value);
    },
  };
}
