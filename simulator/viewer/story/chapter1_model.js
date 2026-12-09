// Chapter 1 directed dives (docs/story/chapters/chapter1.md; R0 opening standard): a pure beat director, no DOM.
// Every mission: waiting → black → establish → handover → work ⇄ twist → report (→ paper → chapter for C1-4) → done.
// The presentation (story/chapter1.js) feeds telemetry flags; the director answers with what to show and say.
// Work is never blocked: a 20 s idle nudge, and after 120 s without progress the crew hands the dive in.
import {beatDecision, idleReminder} from './beat_director.js';

export const CHAPTER1_MISSIONS = Object.freeze([
  'c1_pier_level2',
  'c1_hull_fouling',
  'c1_dropped_object',
  'c1_signoff_exam',
]);
// The chapter's last dive: it closes with the K1 paper beats and the chapter card.
export const CHAPTER1_FINALE = 'c1_signoff_exam';

export const TIMING = Object.freeze({
  black: 3.2,
  establish: 8,
  fadeIn: 1.6,
  handover: 1.4,
  nudge: 20,
  limit: 120,
  report: 11,
  paper: 4.6,
  papers: 3,
  chapter: 5.5,
  stickInput: 0.15,
});

// Per mission: radio by beat (line ids from docs/story/lines.csv), the twist, and lines on finished deliverables.
// Twist trigger and end are telemetry flags the presentation computes from the server state.
const MISSIONS = Object.freeze({
  c1_pier_level2: {
    open: ['C11-001'],
    establish: ['C11-002'],
    handover: ['C11-003'],
    reveal: ['depth', 'heading'],
    nudge: 'C11-101',
    limit: 'C11-102',
    contact: 'C11-008',
    tension: 'C11-009',
    progress: {a3_upper: 'C11-105', a3_lower: 'C11-005', a1_lower: 'C11-005', a1_upper: 'C11-006',
      b2_upper: 'C11-005', b2_lower: 'C11-007'},
    twist: {id: 'murk', start: 'murk', end: 'murkDone', lines: ['C11-004'], hint: 'slow', reveal: ['laser'],
      limit: 45},
    end: ['C11-014'],
    medals: {gold: 'C11-015', silver: 'C11-016', bronze: 'C11-017', none: 'C11-018'},
  },
  c1_hull_fouling: {
    open: ['C12-003'],
    establish: ['C12-004'],
    handover: ['C12-005'],
    reveal: ['depth', 'heading'],
    nudge: 'C12-101',
    limit: 'C12-102',
    contact: 'C12-010',
    tension: 'C12-011',
    progress: {keel_starboard: 'C12-006', keel_port: 'C12-007', propeller: 'C12-006', rudder: 'C12-009'},
    twist: {id: 'prop', start: 'atProp', end: 'lotoDone', lines: ['C12-008', 'C12-001', 'C12-105', 'R2-H01'],
      hint: 'hold', reveal: ['drift'], limit: 40, actions: [{at: 12, act: 'loto', line: 'C12-002'}]},
    end: ['C12-015'],
    medals: {gold: 'C12-017', silver: 'C12-018', bronze: 'C12-019', none: 'C12-020'},
  },
  c1_dropped_object: {
    open: ['C13-001'],
    establish: ['C13-003'],
    handover: ['C13-002'],
    reveal: ['depth', 'heading'],
    nudge: 'C13-101',
    limit: 'C13-102',
    contact: 'C13-009',
    tension: 'C13-010',
    progress: {contact: 'C13-006', confirm_photo: 'C13-007', recover: 'C13-008'},
    twist: {id: 'echoes', start: 'sonarUp', end: 'atContact', lines: ['C13-004', 'C13-005', 'C13-013'],
      hint: 'sonar', reveal: ['sonar'], limit: 60},
    end: ['C13-015'],
    medals: {gold: 'C13-016', silver: 'C13-017', bronze: 'C13-018', none: 'C13-019'},
  },
  c1_signoff_exam: {
    open: ['C14-001', 'C14-002'],
    establish: ['C14-004', 'C14-005'],
    handover: ['C14-006'],
    reveal: ['depth', 'heading'],
    nudge: 'C14-101',
    limit: 'C14-102',
    contact: 'C14-029',
    tension: 'C14-030',
    progress: {a2_crack: 'C14-009', lane_north: 'C14-010', b3_spall: 'C14-012', quay_chip: 'C14-016'},
    twist: {id: 'snag', start: 'hooked', end: 'freed', lines: ['C14-105'], hint: 'reverse', reveal: ['tether'],
      limit: 60, after: ['R2-S01']},
    end: ['C14-017', 'C14-018'],
    medals: {gold: 'C14-034', silver: 'C14-035', bronze: 'C14-036', none: 'C14-037'},
    paper: ['K1-H01'],
  },
});

export function missionScript(missionId) {
  const script = MISSIONS[missionId];
  if (!script) throw new Error(`unknown chapter-1 mission: ${missionId}`);
  return script;
}

/** Medal comment line for an outcome: gold / silver / bronze, or the abort line. */
export function medalLine(missionId, outcome) {
  const medals = missionScript(missionId).medals;
  if (!outcome || outcome.success === false) return medals.none;
  return medals[outcome.medal] || medals.bronze;
}

function lines(ids) {
  return (ids || []).map(function entry(id) {
    return {id};
  });
}

/**
 * createChapter1Director(missionId) → {step(time, telemetry), skip(time)}.
 * telemetry: {live, input, done: [ids], contact, tension, settled, plus the mission's twist flags}.
 */
export function createChapter1Director(missionId) {
  const script = missionScript(missionId);
  const finale = missionId === CHAPTER1_FINALE;
  const acts = script.twist.actions || [];
  const beats = {
    black: {limit: TIMING.black, next: 'establish'},
    establish: {limit: TIMING.establish, next: 'handover'},
    handover: {limit: TIMING.handover, next: 'work'},
    report: {limit: TIMING.report, next: finale ? 'paper' : 'done'},
    paper: {limit: TIMING.paper * TIMING.papers, next: 'chapter'},
    chapter: {limit: TIMING.chapter, next: 'done'},
  };
  let beat = 'waiting';
  let since = 0;
  let twistDone = false;
  let twistActs = 0;
  let stepSince = 0;
  let lastInput = 0;
  let nudged = false;
  let handedIn = false;
  let reveal = [];
  let lastDone = new Set();
  let lastContact = false;
  let lastTension = false;

  function enter(next, time, said) {
    beat = next;
    since = time;
    if (next === 'black') said.push(...lines(script.open));
    if (next === 'establish') said.push(...lines(script.establish));
    if (next === 'handover') {
      said.push(...lines(script.handover));
      reveal = [...new Set([...reveal, ...script.reveal])];
    }
    if (next === 'work') {
      stepSince = time;
      lastInput = time;
    }
    if (next === 'twist') {
      said.push(...lines(script.twist.lines));
      reveal = [...new Set([...reveal, ...script.twist.reveal])];
      twistActs = 0;
    }
    if (next === 'report') said.push(...lines(script.end));
    if (next === 'paper') said.push(...lines(script.paper));
  }
  function progress(t, time, said) {
    const done = new Set(t.done || []);
    for (const id of done) {
      if (lastDone.has(id)) continue;
      if (script.progress[id]) said.push({id: script.progress[id]});
      stepSince = time;
      nudged = false;
    }
    lastDone = done;
    if (t.contact && !lastContact) said.push({id: script.contact});
    if (t.tension && !lastTension && beat !== 'twist') said.push({id: script.tension});
    lastContact = !!t.contact;
    lastTension = !!t.tension;
  }
  function work(t, time, said, actions) {
    if ((t.input || 0) > TIMING.stickInput) {
      lastInput = time;
      nudged = false;
    }
    const idle = time - Math.max(lastInput, stepSince);
    const reminder = idleReminder(script.nudge, TIMING.nudge, idle, nudged);
    if (reminder) {
      said.push({id: reminder});
      nudged = true;
    }
    if (!handedIn && time - stepSince >= TIMING.limit) {
      handedIn = true;
      said.push({id: script.limit});
      actions.push('handIn');
    }
  }
  function twist(t, time, said, actions) {
    const elapsed = time - since;
    while (twistActs < acts.length && elapsed >= acts[twistActs].at) {
      said.push({id: acts[twistActs].line});
      actions.push(acts[twistActs].act);
      twistActs += 1;
    }
    if (t[script.twist.end] || elapsed >= script.twist.limit) {
      twistDone = true;
      said.push(...lines(script.twist.after));
      enter('work', time, said);
    }
  }
  function view(time, said, actions) {
    const elapsed = time - since;
    const cinematic = ['waiting', 'black', 'establish', 'report', 'paper', 'chapter'].includes(beat);
    let black = 0;
    if (beat === 'waiting' || beat === 'black' || beat === 'paper' || beat === 'chapter') black = 1;
    if (beat === 'establish') black = Math.max(0, 1 - elapsed / TIMING.fadeIn);
    let hint = null;
    if (beat === 'work' || beat === 'handover') hint = 'move';
    if (beat === 'twist') hint = script.twist.hint;
    return {
      beat,
      elapsed,
      black,
      letterbox: beat === 'establish' || beat === 'report',
      cinematic,
      location: beat === 'establish' && elapsed > 0.8,
      reveal: reveal.slice(),
      hint,
      hideAids: beat !== 'work',
      twist: beat === 'twist' ? script.twist.id : null,
      paper: beat === 'paper' ? Math.min(TIMING.papers - 1, Math.floor(elapsed / TIMING.paper)) : null,
      said,
      actions,
      ended: beat === 'done',
    };
  }
  function step(time, t = {}) {
    const said = [];
    const actions = [];
    if (beat === 'waiting') {
      if (t.live) enter('black', time, said);
      return view(time, said, actions);
    }
    if (beat === 'done') return view(time, said, actions);
    const playing = beat === 'work' || beat === 'twist' || beat === 'handover';
    if (playing && t.settled) {
      enter('report', time, said);
      return view(time, said, actions);
    }
    if (beat === 'work' || beat === 'twist') progress(t, time, said);
    if (beat === 'work') {
      if (!twistDone && t[script.twist.start]) enter('twist', time, said);
      else work(t, time, said, actions);
      return view(time, said, actions);
    }
    if (beat === 'twist') {
      twist(t, time, said, actions);
      return view(time, said, actions);
    }
    const next = beatDecision(beats[beat], time - since, t);
    if (next) enter(next, time, said);
    return view(time, said, actions);
  }
  /** Skip a scripted stretch: the opening to the handover, the closing to its end. */
  function skip(time) {
    const said = [];
    if (beat === 'black' || beat === 'establish') enter('handover', time, said);
    else if (beat === 'report' || beat === 'paper' || beat === 'chapter') enter('done', time, said);
    return view(time, said, []);
  }
  return {step, skip};
}
