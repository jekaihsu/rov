// Chapter 1 beat director (story/chapter1_model.js): opening after the vehicle is live, twists, idle nudge and the
// 120 s hand-in, report and the C1-4 close (K1 paper, chapter card), skip, and every line id has copy.
import test from 'node:test';
import assert from 'node:assert/strict';
import {
  CHAPTER1_FINALE, CHAPTER1_MISSIONS, TIMING, createChapter1Director, medalLine, missionScript,
} from '../viewer/story/chapter1_model.js';
import {SPEAKER_OF, STRINGS} from '../viewer/story/chapter1_copy.js';

const OPENING = TIMING.black + TIMING.establish + TIMING.handover;

function run(director, from, to, telemetry) {
  const views = [];
  for (let t = from; t <= to + 1e-9; t += 0.1) {
    const time = Math.round(t * 10) / 10;
    views.push(director.step(time, telemetry(time)));
  }
  return views;
}

function said(views) {
  return views.flatMap(function lines(view) {
    return view.said.map(function id(entry) {
      return entry.id;
    });
  });
}

function beats(views) {
  return [...new Set(views.map(function beat(view) {
    return view.beat;
  }))];
}

function acted(views) {
  return views.flatMap(function names(view) {
    return view.actions;
  });
}

test('the opening waits for a live vehicle, then black, establish, handover and work', () => {
  for (const missionId of CHAPTER1_MISSIONS) {
    const director = createChapter1Director(missionId);
    const waiting = run(director, 0, 5, () => ({live: false}));
    assert.deepEqual(beats(waiting), ['waiting'], missionId);
    const views = run(director, 5.1, 5.1 + OPENING + 0.5, () => ({live: true, input: 1}));
    assert.deepEqual(beats(views), ['black', 'establish', 'handover', 'work'], missionId);
    const script = missionScript(missionId);
    assert.deepEqual(said(views).slice(0, script.open.length), script.open, missionId);
    const establish = views.filter(function shot(view) {
      return view.beat === 'establish';
    });
    assert.ok(establish.every(function scripted(view) {
      return view.cinematic && view.letterbox && view.hideAids;
    }), missionId);
    assert.ok(establish.some(function located(view) {
      return view.location;
    }), missionId);
    const work = views.at(-1);
    assert.equal(work.hint, 'move');
    assert.equal(work.hideAids, false);
    assert.equal(work.cinematic, false);
    assert.ok(work.reveal.includes('depth'));
  }
});

function toWork(missionId) {
  const director = createChapter1Director(missionId);
  run(director, 0, OPENING + 0.5, () => ({live: true, input: 1}));
  return director;
}

test('each twist starts on its physics flag, hides the aids and ends on its own condition', () => {
  const cases = {
    c1_pier_level2: [{murk: true}, {murk: true, murkDone: true}, 'slow', 'laser'],
    c1_hull_fouling: [{atProp: true}, {atProp: true, lotoDone: true}, 'hold', 'drift'],
    c1_dropped_object: [{sonarUp: true}, {sonarUp: true, atContact: true}, 'sonar', 'sonar'],
    c1_signoff_exam: [{hooked: true}, {hooked: false, freed: true}, 'reverse', 'tether'],
  };
  for (const [missionId, [start, end, hint, reveal]] of Object.entries(cases)) {
    const director = toWork(missionId);
    const twist = run(director, 10, 12, () => ({input: 1, ...start}));
    assert.ok(twist.some(function on(view) {
      return view.beat === 'twist' && view.hideAids && view.hint === hint && view.reveal.includes(reveal);
    }), missionId);
    assert.ok(said(twist).includes(missionScript(missionId).twist.lines[0]), missionId);
    const after = run(director, 12.1, 13, () => ({input: 1, ...end}));
    assert.equal(after.at(-1).beat, 'work', missionId);
    const again = run(director, 13.1, 15, () => ({input: 1, ...start}));
    assert.equal(again.at(-1).beat, 'work', `${missionId}: one twist per dive`);
  }
});

test('C1-2: the crew confirms LOTO during the prop twist; C1-4: the way round is called once free', () => {
  const hull = toWork('c1_hull_fouling');
  const views = run(hull, 10, 30, () => ({input: 1, atProp: true}));
  assert.ok(acted(views).includes('loto'));
  assert.ok(said(views).includes('C12-002'));
  const sign = toWork('c1_signoff_exam');
  run(sign, 10, 12, () => ({input: 1, hooked: true}));
  assert.ok(said(run(sign, 12.1, 13, () => ({input: 1, freed: true}))).includes('R2-S01'));
});

test('idle nudge at 20 s, and after 120 s without progress the crew hands the dive in', () => {
  const director = toWork('c1_pier_level2');
  const start = OPENING + 0.6;
  const idle = run(director, start, start + TIMING.nudge + 0.5, () => ({input: 0}));
  assert.ok(said(idle).includes('C11-101'));
  const late = run(director, start + TIMING.nudge + 0.6, start + TIMING.limit + 0.5, () => ({input: 0}));
  assert.ok(acted(late).includes('handIn'));
  assert.ok(said(late).includes('C11-102'));
  const progress = toWork('c1_pier_level2');
  const lines = said(run(progress, start, start + 1, () => ({input: 1, done: ['a3_upper']})));
  assert.ok(lines.includes('C11-105'), 'a finished deliverable gets its crew line');
});

test('settling plays the report; C1-4 closes with the K1 paper beats and the chapter card', () => {
  const routine = toWork('c1_hull_fouling');
  const closing = run(routine, 20, 20 + TIMING.report + 1, () => ({settled: true}));
  assert.deepEqual(beats(closing), ['report', 'done']);
  assert.ok(closing[0].cinematic && closing[0].hideAids);
  const finale = toWork(CHAPTER1_FINALE);
  const end = TIMING.report + TIMING.paper * TIMING.papers + TIMING.chapter + 1;
  const views = run(finale, 20, 20 + end, () => ({settled: true}));
  assert.deepEqual(beats(views), ['report', 'paper', 'chapter', 'done']);
  assert.ok(said(views).includes('K1-H01'));
  const shots = new Set(views.filter(function paper(view) {
    return view.beat === 'paper';
  }).map(function shot(view) {
    return view.paper;
  }));
  assert.deepEqual([...shots], [0, 1, 2]);
});

test('skip jumps over the opening and the closing; unknown missions throw', () => {
  const director = createChapter1Director('c1_dropped_object');
  run(director, 0, 1, () => ({live: true}));
  assert.equal(director.skip(1.1).beat, 'handover');
  run(director, 1.2, 5, () => ({input: 1}));
  director.step(6, {settled: true});
  assert.equal(director.skip(6.1).beat, 'done');
  assert.throws(() => createChapter1Director('c9_nowhere'));
});

test('medal comments and every line id the director can say have copy and a speaker', () => {
  assert.equal(medalLine('c1_pier_level2', {success: true, medal: 'gold'}), 'C11-015');
  assert.equal(medalLine('c1_pier_level2', {success: false, medal: null}), 'C11-018');
  for (const missionId of CHAPTER1_MISSIONS) {
    const script = missionScript(missionId);
    const ids = [...script.open, ...script.establish, ...script.handover, script.nudge, script.limit, script.contact,
      script.tension, ...Object.values(script.progress), ...script.twist.lines, ...(script.twist.after || []),
      ...(script.twist.actions || []).map(function line(action) {
        return action.line;
      }), ...script.end, ...Object.values(script.medals), ...(script.paper || [])];
    for (const id of ids) {
      assert.ok(STRINGS.lines[id], `${missionId}: ${id} has copy`);
      assert.ok(STRINGS.speakers[SPEAKER_OF[id]], `${missionId}: ${id} has a speaker`);
    }
    assert.equal(STRINGS.locations[missionId].length, 2);
  }
});
