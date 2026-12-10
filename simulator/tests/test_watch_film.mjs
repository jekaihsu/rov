// Storyboard beats in the season-end watch: film variant from the run's outcome, hold until the film ends.
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import test from 'node:test';
import {createWatchFilm} from '../viewer/story/watch_film.js';

const {beats} = JSON.parse(readFileSync(new URL('../campaign/wind_return.json', import.meta.url)));
const byId = Object.fromEntries(beats.map(beat => [beat.id, beat]));

function recorder() {
  const calls = [];
  function play(id, options) {
    calls.push({id, ...options});
  }
  return {calls, play};
}

test('the chapter 3 film follows the end card and finishes the watch', () => {
  assert.equal(byId.end.next, 'film');
  assert.equal(byId.film.storyboard, 'ch3');
  assert.equal(byId.film.next, 'done');
});

test('a signed run shows the photo page; the host advances only after the film ends', () => {
  const {calls, play} = recorder();
  const film = createWatchFilm(play);
  for (const id of ['sign', 'licence', 'end', 'film']) film.enter(byId[id]);
  assert.equal(calls.length, 1);
  assert.equal(calls[0].variant, 'photo');
  assert.ok(film.holding(byId.film));
  assert.equal(film.next(byId.film), null);
  calls[0].onEnd();
  assert.ok(!film.holding(byId.film));
  assert.equal(film.next(byId.film), 'done');
});

test('an aborted run shows the unchecked field, and leaving the watch stops the film', () => {
  const {calls, play} = recorder();
  const film = createWatchFilm(play);
  for (const id of ['parted', 'end', 'film']) film.enter(byId[id]);
  assert.equal(calls[0].variant, 'unchecked');
  film.clear();
  assert.ok(calls[0].signal.aborted);
  assert.equal(film.next(byId.film), null);
});
