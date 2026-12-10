// Between-job fragments: order, length, seen-log per career save, and the K2 deck boards they play as.
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import {
  BEATS, STRINGS, beatAfter, beatBefore, beatSeconds, hasSeen, inRange, loadSeen, markSeen,
  pendingBefore, reportFiled, shouldPlayAfter,
} from '../viewer/story/between_model.js';
import {
  betweenBoard, boardTextKeys, castHeads, keyframes, shotCamera,
} from '../viewer/story/between_board.js';
import { avoidFaceCloseup } from '../viewer/crew/storyboard.js';
import { ROSTER } from '../viewer/crew/roster.js';
import { CREW_ACTIONS } from '../viewer/crew/actions.js';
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

const SCENES = JSON.parse(await readFile(new URL('../viewer/story/between_scenes.json', import.meta.url), 'utf8'));
const HEIGHTS = Object.fromEntries(ROSTER.map(function height(person) {
  return [person.id, person.height];
}));
const DOCUMENTS = new Set(['phone', 'log', 'ais', 'news']);

test('every fragment plays on the 3D deck with Y7 crew, and only documents are flat', () => {
  for (const beat of BEATS) {
    const board = betweenBoard(beat, SCENES);
    const set = board.sets.deck;
    const boat = set.actors.find(function workBoat(actor) {
      return actor.kind === 'workBoat';
    });
    assert.ok(boat, beat.id);
    assert.ok(boat.crew.length >= 2, beat.id + ' needs people on deck');
    for (const member of boat.crew) {
      assert.ok(HEIGHTS[member.id], member.id);
      assert.ok(CREW_ACTIONS.includes(member.action), member.action);
    }
    assert.equal(board.shots.length, beat.shots.length);
    board.shots.forEach(function check(shot, index) {
      const entry = beat.shots[index];
      assert.equal(shot.set, 'deck');
      assert.equal(shot.duration, entry.seconds);
      assert.equal(shot.camera.path.length, 2);
      const flat = !!(shot.phone || shot.sheet || shot.news);
      assert.equal(flat, DOCUMENTS.has(entry.scene), beat.id + ' ' + entry.scene);
      assert.equal(shot.map, undefined);
      assert.equal(shot.logbook, undefined);
    });
  }
});

test('people on deck are speakers of the deck lines, and the deck lines are spoken on deck', () => {
  const crewOf = {
    speakerZhou: 'zhou_kai', speakerFang: 'fang_qing', speakerMa: 'ma_li', speakerWeng: 'weng_ci',
  };
  for (const beat of BEATS) {
    const cast = new Set(SCENES.beats[beat.id].cast.map(function id(member) {
      return member.id;
    }));
    for (const entry of beat.shots) {
      if (entry.scene !== 'deck' || !entry.speakerKey) continue;
      assert.ok(cast.has(crewOf[entry.speakerKey]), beat.id + ' ' + entry.speakerKey);
    }
  }
});

test('deck cameras stay at mid-shot: no face fills the frame at either end of a move', () => {
  for (const beat of BEATS) {
    const scene = { ...SCENES.beats[beat.id], deckY: 0.62, sternZ: -4.6 };
    const heads = castHeads(scene, HEIGHTS);
    for (const entry of beat.shots) {
      const camera = shotCamera(scene, entry.camera, entry.seconds);
      for (const key of camera.path) {
        const check = avoidFaceCloseup(key.position, key.target, heads, camera.fov);
        assert.equal(check.moved, false, beat.id + ' ' + entry.camera);
        for (const head of heads) {
          const distance = Math.hypot(head[0] - key.position[0], head[1] - key.position[1], head[2] - key.position[2]);
          assert.ok(distance >= 2.5, beat.id + ' camera ' + distance.toFixed(2) + ' m from a face');
        }
      }
    }
  }
});

test('deck weather is the U5 chapter weather and every set names a known site', async () => {
  const previews = JSON.parse(await readFile(new URL('../viewer/scene_previews.json', import.meta.url), 'utf8'));
  const sites = new Set(previews.map(function key(scene) {
    return scene.key;
  }));
  for (const beat of BEATS) {
    const scene = SCENES.beats[beat.id];
    assert.ok(sites.has(scene.world), scene.world);
    assert.equal(typeof scene.weatherFrom, 'string');
    assert.deepEqual(Object.keys(scene.weather).sort(), ['cloud_cover', 'rain', 'sea_state', 'time_of_day']);
    assert.deepEqual(betweenBoard(beat, SCENES).sets.deck.weather, scene.weather);
  }
});

test('two review keyframes per fragment, inside the film, and every board text exists in four locales', async () => {
  const cinematic = {};
  const between = {};
  for (const language of ['zh-Hant', 'en', 'zh-Hans', 'ja']) {
    cinematic[language] = JSON.parse(await readFile(new URL(`${language}/story.cinematic.json`, LOCALES), 'utf8'));
    between[language] = JSON.parse(await readFile(new URL(`${language}/story.between_model.json`, LOCALES), 'utf8'));
  }
  for (const beat of BEATS) {
    const frames = keyframes(beat);
    assert.equal(frames.length, 2);
    for (const frame of frames) assert.ok(frame.t > 0 && frame.t < beatSeconds(beat), beat.id + ' ' + frame.t);
    const board = betweenBoard(beat, SCENES);
    for (const key of boardTextKeys(board)) {
      for (const language of Object.keys(between)) {
        const value = key.startsWith('b.') ? between[language][key.slice(2)] : cinematic[language][key];
        assert.equal(typeof value, 'string', `${language} ${key}`);
        assert.ok(value.length > 0, `${language} ${key}`);
      }
    }
  }
});

test('the country is Wuting in every language, never an older spelling', async () => {
  const expected = { 'zh-Hant': '霧汀邦', 'zh-Hans': '雾汀邦', en: 'Wuting', ja: 'ウーティン邦' };
  for (const [language, name] of Object.entries(expected)) {
    const table = JSON.parse(await readFile(new URL(`${language}/story.between_model.json`, LOCALES), 'utf8'));
    assert.ok(table.lineK1N01.includes(name), language);
    for (const old of ['Vutin', 'ヴティン', 'ブティン']) assert.equal(JSON.stringify(table).includes(old), false, old);
  }
});

test('a fragment plays once per career save; another save sees it again', () => {
  const storage = memory();
  storage.setItem('rov.career.v1', JSON.stringify({ createdAt: '2026-12-01T00:00:00.000Z' }));
  markSeen('p2', storage);
  assert.equal(hasSeen('p2', storage), true);
  assert.equal(shouldPlayAfter('p2_open_water', 'complete', storage), null);
  storage.setItem('rov.career.v1', JSON.stringify({ createdAt: '2026-12-09T00:00:00.000Z' }));
  assert.equal(hasSeen('p2', storage), false);
  assert.equal(shouldPlayAfter('p2_open_water', 'complete', storage).id, 'p2');
  assert.deepEqual(loadSeen(storage), []);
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
