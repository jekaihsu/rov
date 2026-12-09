// K2 storyboards: every shot names a known set and a keyed camera, keyframes fall inside the film, and every
// text key a film shows exists in all four locales.
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import test from 'node:test';

const FILMS = ['harbor', 'ch3'];
const LOCALES = ['zh-Hant', 'en', 'zh-Hans', 'ja'];
const ACTORS = new Set(['cableShip', 'workBoat', 'vehicle', 'seabedCable', 'scar']);

function read(path) {
  return JSON.parse(readFileSync(new URL(path, import.meta.url)));
}

function textKeys(shot) {
  const keys = [shot.card?.location, shot.card?.date, shot.subtitle?.speaker, shot.subtitle?.line, shot.map?.title,
    shot.logbook?.title, shot.files?.title];
  if (shot.news) keys.push(...['station', 'programme', 'tag', 'headline', 'tickerLabel'].map(k => shot.news[k]));
  keys.push(...(shot.news?.ticker || []), ...(shot.files?.rows || []).map(row => row[0]));
  keys.push(...(shot.map?.markers || []).map(marker => marker.label));
  return keys.filter(Boolean);
}

for (const id of FILMS) {
  const board = read(`../viewer/story/cinematic/${id}.json`);

  test(`${id}: shots use known sets, actors and keyed cameras`, () => {
    for (const shot of board.shots) {
      assert.ok(shot.duration > 0);
      assert.ok(Object.hasOwn(board.sets, shot.set), shot.set);
      assert.ok(shot.camera.path.length > 0);
      for (const key of shot.camera.path) assert.equal(key.position.length, 3);
    }
    for (const set of Object.values(board.sets)) {
      for (const actor of set.actors) assert.ok(ACTORS.has(actor.kind), actor.kind);
    }
  });

  test(`${id}: three keyframes inside the film`, () => {
    const length = board.shots.reduce((sum, shot) => sum + shot.duration, 0);
    assert.equal(board.keyframes.length, 3);
    for (const frame of board.keyframes) assert.ok(frame.t >= 0 && frame.t < length, frame.name);
  });

  test(`${id}: every text key exists in all four locales`, () => {
    for (const locale of LOCALES) {
      const strings = read(`../viewer/i18n/locales/${locale}/story.cinematic.json`);
      for (const shot of board.shots) {
        for (const key of textKeys(shot)) assert.ok(strings[key], `${locale} ${key}`);
      }
      assert.ok(strings[id], `${locale} ${id}`);
    }
  });
}
