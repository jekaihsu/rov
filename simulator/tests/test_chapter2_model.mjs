// Node tests for Chapter 2 beat directors (viewer/story/chapter2_model.js).
import {describe, it} from 'node:test';
import assert from 'node:assert/strict';
import {pathToFileURL} from 'node:url';
import path from 'node:path';

const root = path.resolve(path.dirname(new URL(import.meta.url).pathname), '..');
const modelUrl = pathToFileURL(path.join(root, 'viewer/story/chapter2_model.js')).href;
const {createChapter2Director, CHAPTER2_CONTRACTS, TIMING} = await import(modelUrl);

function advanceTo(director, target, telemetry = {}) {
  let now = 0;
  let view = director.step(now, telemetry);
  for (let i = 0; i < 40 && view.beat !== target; i += 1) {
    now += 0.5;
    view = director.step(now, telemetry);
  }
  assert.equal(view.beat, target);
  return {view, now};
}

describe('chapter2_model', () => {
  it('lists the three aquaculture contracts', () => {
    assert.deepEqual([...CHAPTER2_CONTRACTS], [
      'c2_net_inspection',
      'c2_mort_recovery',
      'c2_escape_event',
    ]);
  });

  it('C2-1 opens through establish then reacts to billow', () => {
    const d = createChapter2Director('c2_net_inspection');
    const {now} = advanceTo(d, 'search');
    const view = d.step(now + 1, {billow: true, input: 0.2});
    assert.equal(view.beat, 'billow');
    assert.equal(view.outcome.billow, true);
    assert.ok(view.said.some((line) => line.id === 'c21Billow'));
  });

  it('C2-1 idle nudge and timeout advance the story', () => {
    const d = createChapter2Director('c2_net_inspection');
    const {now} = advanceTo(d, 'search');
    let view = d.step(now + TIMING.idleNudge + 1, {input: 0});
    assert.ok(view.said.some((line) => line.id === 'c21Idle'));
    view = d.step(now + TIMING.playerLimit + 1, {input: 0});
    assert.equal(view.beat, 'wrap');
  });

  it('C2-2 enters silt when visibility collapses', () => {
    const d = createChapter2Director('c2_mort_recovery');
    const {now} = advanceTo(d, 'approach');
    const view = d.step(now + 1, {visibility: 1.2, silted: true, input: 0.3});
    assert.equal(view.beat, 'silt');
    assert.equal(view.outcome.silt, true);
  });

  it('C2-3 found → watch → relief with time pressure', () => {
    const d = createChapter2Director('c2_escape_event');
    const {now} = advanceTo(d, 'search');
    let view = d.step(now + 1, {nearHole: true, input: 0.4});
    assert.equal(view.beat, 'found');
    view = d.step(now + 2, {reports: 1, input: 0.2});
    assert.equal(view.beat, 'watch');
    view = d.step(now + 30, {complete: true});
    assert.equal(view.beat, 'relief');
  });

  it('holds the deck beat while the pre-dive check runs, then hands over', () => {
    const d = createChapter2Director('c2_net_inspection');
    let {now} = advanceTo(d, 'deck', {deck: true});
    let view = d.step(now + 60, {deck: true});
    assert.equal(view.beat, 'deck');
    assert.equal(view.hint, null, 'no flight hint over the checklist');
    view = d.step(now + 61, {deck: false});
    assert.equal(view.beat, 'handover');
  });

  it('shows one hint at a time from the current goal', () => {
    const d = createChapter2Director('c2_net_inspection');
    const {now} = advanceTo(d, 'search');
    let view = d.step(now + 1, {goal: {kind: 'photo', distance: 12}, input: 0.3});
    assert.equal(view.hint, 'move');
    view = d.step(now + 2, {goal: {kind: 'photo', distance: 3}, input: 0.3});
    assert.equal(view.hint, 'photo');
    view = d.step(now + 3, {goal: {kind: 'report'}, input: 0.3});
    assert.equal(view.hint, 'report');
    assert.equal(typeof view.hint, 'string');
  });

  it('plays the wrap-up before the results sheet and speaks the medal verdict', () => {
    const d = createChapter2Director('c2_mort_recovery');
    const {now} = advanceTo(d, 'approach');
    let view = d.step(now + 1, {complete: true});
    assert.equal(view.beat, 'wrap');
    assert.equal(view.showResults, false);
    const said = [];
    let t = now + 1;
    for (let i = 0; i < 60 && !view.showResults; i += 1) {
      t += 0.5;
      view = d.step(t, {complete: true, settled: true, medal: 'silver'});
      said.push(...view.said.map((line) => line.id));
    }
    assert.equal(view.showResults, true);
    assert.equal(view.beat, 'done');
    assert.ok(said.includes('c22Done'), said);
    assert.ok(said.includes('c22Silver'), said);
  });

  it('hands the order in after the stall limit instead of trapping the player', () => {
    const d = createChapter2Director('c2_escape_event');
    const {now} = advanceTo(d, 'search');
    const view = d.step(now + TIMING.playerLimit + 1, {progress: 0, input: 0.5});
    assert.equal(view.handIn, true);
    assert.equal(view.beat, 'relief');
  });

  it('closing on the goal point keeps the stall limit away; standing off does not', () => {
    const d = createChapter2Director('c2_net_inspection');
    let {now} = advanceTo(d, 'search');
    let distance = 40;
    let view = null;
    for (let i = 0; i < 6; i += 1) {
      now += TIMING.playerLimit * 0.6;
      distance -= 5;
      view = d.step(now, {progress: 5, input: 0.5, goal: {id: 'recover', kind: 'surface', distance}});
      assert.equal(view.handIn, false, `still heading home at ${distance} m`);
    }
    view = d.step(now + TIMING.playerLimit + 1, {progress: 5, input: 0.5,
      goal: {id: 'recover', kind: 'surface', distance}});
    assert.equal(view.handIn, true);
  });

  it('C2-3 ends on the boat with the bent-anchor rumour and the chapter cards', () => {
    const d = createChapter2Director('c2_escape_event');
    const {now} = advanceTo(d, 'search');
    let view = d.step(now + 1, {complete: true});
    assert.equal(view.beat, 'relief');
    const said = [];
    let t = now + 1;
    const settled = {complete: true, settled: true, medal: 'gold'};
    for (let i = 0; i < 200 && view.beat !== 'cards'; i += 1) {
      t += 0.5;
      view = d.step(t, settled);
      said.push(...view.said.map((line) => line.id));
    }
    assert.equal(view.beat, 'cards');
    assert.equal(view.card, 'chapter');
    assert.equal(view.showResults, false, 'results wait for the cards');
    for (const id of ['c23Relief', 'c23Gold', 'c23Coffee', 'c23Anchor', 'c23Sign']) {
      assert.ok(said.includes(id), `${id} in ${said}`);
    }
    view = d.step(t + 1, {...settled, cardsDone: true});
    assert.equal(view.showResults, true);
    assert.equal(view.beat, 'done');
  });

  it('keeps the escape opening on a black, urgent cold open', () => {
    const d = createChapter2Director('c2_escape_event');
    let view = d.step(0, {});
    assert.equal(view.beat, 'black');
    assert.equal(view.black, 1);
    assert.equal(view.music, 'openingTension');
    assert.ok(view.said.some((line) => line.id === 'c23Open'));
  });
});

