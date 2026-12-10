// Chapter 2 beat machines (C2-1 net / C2-2 morts / C2-3 escape). Pure functions, no DOM — node tests step
// them with made-up telemetry. Each work order opens black → establish (location super) → the deck checklist
// when the real launch procedure runs → handover, then one player beat that carries the turning point
// (bowed lee net / stirred silt / escape window). When the career tracker settles the order, the wrap-up
// plays (crew radio, the character's verdict; for C2-3 relief, the boat and the chapter-end cards) and only
// then does the results sheet open. Never touches the vehicle; physics stay on the server.
//
// Telemetry: {deck, goal: {id, kind, distance, progress}, progress, photos, reports, deposits, complete,
// billow, snagged, tension, visibility, silted, nearHole, input, holding, lamps, speed, windowLeft, settled,
// medal, cardsDone}.

import {beatDecision, idleReminder} from './beat_director.js';

export const CHAPTER2_CONTRACTS = Object.freeze([
  'c2_net_inspection',
  'c2_mort_recovery',
  'c2_escape_event',
]);

export const TIMING = Object.freeze({
  black: 3.2,
  establish: 7.5,
  fadeIn: 2.2,
  handover: 2.5,
  idleNudge: 20,
  playerLimit: 120,
  wrap: 7.0,
  relief: 9.0,
  fade: 2.0,
  boat: 9.0,
  stickInput: 0.15,
  siltVis: 2.5,
  snagConfirm: 0.6,
  lineGap: 3.2,
  windowWarn: 480,
  windowLow: 180,
  fishSpeed: 1.1,
});
// Metres closer to the current goal point that count as progress for the stall limit.
const GOAL_GAIN_M = 2;

const NET = {
  black: {limit: TIMING.black, next: 'establish', cinematic: true, radio: 'c21Open'},
  establish: {limit: TIMING.establish, next: 'deck', cinematic: true, location: true, radio: 'c21Crew',
    music: 'cinematic'},
  deck: {},
  handover: {limit: TIMING.handover, next: 'search', hud: ['depth', 'heading'], radio: 'c21Task'},
  search: {hud: ['depth']},
  billow: {hud: ['depth', 'heading']},
  report: {hud: ['photo']},
  wrap: {letterbox: true, scripted: true},
  done: {scripted: true},
};

const MORT = {
  black: {limit: TIMING.black, next: 'establish', cinematic: true, radio: 'c22Open'},
  establish: {limit: TIMING.establish, next: 'deck', cinematic: true, location: true, radio: 'c22Crew',
    music: 'cinematic'},
  deck: {},
  handover: {limit: TIMING.handover, next: 'approach', hud: ['depth'], radio: 'c22Task'},
  approach: {hud: ['depth']},
  silt: {hud: ['depth']},
  recover: {hud: ['depth']},
  wrap: {letterbox: true, scripted: true},
  done: {scripted: true},
};

const ESCAPE = {
  black: {limit: TIMING.black, next: 'establish', cinematic: true, radio: 'c23Open', music: 'openingTension'},
  establish: {limit: TIMING.establish + 3.5, next: 'deck', cinematic: true, location: true, radio: 'c23Hold',
    lines: ['c23Standby', 'c23Crew'], music: 'openingTension'},
  deck: {},
  handover: {limit: TIMING.handover, next: 'search', hud: ['depth', 'heading'], radio: 'c23Task'},
  search: {hud: ['depth', 'heading']},
  found: {hud: ['depth', 'heading', 'photo']},
  watch: {hud: ['depth', 'heading']},
  relief: {letterbox: true, scripted: true, music: 'relief'},
  fade: {limit: TIMING.fade, next: 'boat', scripted: true, music: 'relief'},
  boat: {limit: TIMING.boat, next: 'cards', scripted: true, music: 'relief'},
  cards: {scripted: true, music: 'relief'},
  done: {scripted: true},
};

const SCRIPTS = Object.freeze({
  c2_net_inspection: NET,
  c2_mort_recovery: MORT,
  c2_escape_event: ESCAPE,
});

// The character's verdict on the results tier (docs/story/chapters/chapter2.md 結算評語).
const VERDICT = Object.freeze({
  c2_net_inspection: {gold: 'c21Gold', silver: 'c21Silver', bronze: 'c21Bronze', none: 'c21Abort'},
  c2_mort_recovery: {gold: 'c22Gold', silver: 'c22Silver', bronze: 'c22Bronze', none: 'c22Abort'},
  c2_escape_event: {gold: 'c23Gold', silver: 'c23Silver', bronze: 'c23Bronze', none: 'c23AbortVerdict'},
});

// Wrap-up radio, in order. Escape has a full branch (A) and a safe-abort branch (B).
const WRAP_LINES = Object.freeze({
  c2_net_inspection: {complete: ['c21Done'], partial: ['c21Timeout']},
  c2_mort_recovery: {complete: ['c22Done'], partial: ['c22Timeout']},
  c2_escape_event: {complete: ['c23Relief', 'c23Nice', 'c23Right'], partial: ['c23Abort1', 'c23Abort2', 'c23Back']},
});
// Back on the boat: coffee, the K1 rumour of a bent anchor (no photo), and the schedule handover.
const BOAT_LINES = Object.freeze(['c23Coffee', 'c23Anchor', 'c23Sign']);

// What the one on-screen hint asks for while a deliverable kind is the current goal.
const GOAL_HINT = Object.freeze({
  photo: 'photo',
  report: 'report',
  lap: 'move',
  surface: 'surface',
  lift: 'grip',
  deposit: 'basket',
  station_keep: 'hold',
  checkpoint: 'move',
});

// Beats during which the player is not flying: the stage owns the camera and the sticks are ignored.
export const SCRIPT_BEATS = Object.freeze(['black', 'establish', 'wrap', 'relief', 'fade', 'boat', 'cards']);

function inert() {
  return {
    step() {
      return {beat: 'done', hint: null, reveal: [], black: 0, letterbox: false, cinematic: false, music: null,
        said: [], ended: true, outcome: {}, readout: null, handIn: false, card: null, showResults: false};
    },
    skip() {
      return this.step();
    },
    finish() {},
    get beat() {
      return 'done';
    },
    get clock() {
      return 0;
    },
  };
}

/** Returns {step(now, telemetry), skip(now), finish(now), beat, clock}. */
export function createChapter2Director(contractId) {
  const beats = SCRIPTS[contractId];
  if (!beats) return inert();

  let beat = 'black';
  let since = null;
  let clock = 0;
  let lastMoved = 0;
  let lastProgress = 0;
  let progressMark = 0;
  let closest = null;
  let snagSince = null;
  let nudged = new Set();
  let said = [];
  let queue = [];
  let lastLine = -99;
  let handIn = false;
  let showResults = false;
  let wrapping = false;
  const spoken = new Set();
  const reveal = new Set();
  const outcome = {
    billow: false,
    snag: false,
    silt: false,
    hole: false,
    complete: false,
    skipped: false,
    timedOut: false,
    medal: null,
  };

  function say(id) {
    spoken.add(id);
    said.push({id});
  }

  // A story line that lands while another is still up waits for the gap; urgent ones cut in.
  function once(id, now, urgent = false) {
    if (spoken.has(id) || queue.includes(id)) return;
    if (urgent || now - lastLine >= TIMING.lineGap) {
      say(id);
      lastLine = now;
    } else {
      queue.push(id);
    }
  }

  function flush(now) {
    if (!queue.length || now - lastLine < TIMING.lineGap) return;
    say(queue.shift());
    lastLine = now;
  }

  function enter(next, now) {
    beat = next;
    since = now;
    nudged = new Set();
    const data = beats[next] || {};
    if (data.radio) {
      say(data.radio);
      lastLine = now;
    }
    for (const line of data.lines || []) queue.push(line);
    for (const instrument of data.hud || []) reveal.add(instrument);
    if (!data.scripted && !data.cinematic) {
      lastMoved = now;
      lastProgress = now;
    }
    if (next === 'billow') outcome.billow = true;
    if (next === 'silt') outcome.silt = true;
    if (next === 'found') outcome.hole = true;
  }

  function elapsed(now) {
    return now - since;
  }

  function nudge(id, now) {
    if (!idleReminder(id, TIMING.idleNudge, now - lastMoved, nudged.has(id))) return;
    nudged.add(id);
    say(id);
    lastLine = now;
  }

  // A new closest approach (by GOAL_GAIN_M) to the current goal point.
  function headingIn(goal) {
    const distance = Number(goal?.distance);
    if (!goal || goal.distance == null || !Number.isFinite(distance)) return false;
    if (!closest || closest.id !== goal.id) {
      closest = {id: goal.id, distance};
      return false;
    }
    if (distance > closest.distance - GOAL_GAIN_M) return false;
    closest.distance = distance;
    return true;
  }

  // 不卡關: a player beat that makes no progress for the hard limit hands the order in as it stands, and the
  // escape window closing does the same.
  function stalled(now, t, timeoutLine) {
    const mark = Number(t.progress) || 0;
    if (mark > progressMark) {
      progressMark = mark;
      lastProgress = now;
    }
    // Closing on the current goal counts too: the C2-1 run home after the half lap scores nothing until recovery.
    if (headingIn(t.goal)) lastProgress = now;
    const windowShut = t.windowLeft != null && Number(t.windowLeft) <= 0;
    if (now - lastProgress <= TIMING.playerLimit && !windowShut) return false;
    outcome.timedOut = true;
    handIn = true;
    say(timeoutLine);
    lastLine = now;
    return true;
  }

  function wrapBeat() {
    return contractId === 'c2_escape_event' ? 'relief' : 'wrap';
  }

  function photosDone(t) {
    return Number(t.photos) || 0;
  }

  function netWork(now, t) {
    if (t.snagged) snagSince ??= now;
    else snagSince = null;
    if (snagSince !== null && now - snagSince >= TIMING.snagConfirm) {
      outcome.snag = true;
      once('c21Snag', now, true);
    }
    if (t.billow && beat !== 'billow') {
      enter('billow', now);
      once('c21Billow', now, true);
    } else if (!t.billow && beat === 'billow') {
      beat = 'search';
    }
    if (beat === 'search' && t.goal?.kind === 'report') beat = 'report';
    if (beat === 'report' && t.goal?.kind !== 'report') beat = 'search';
    if (photosDone(t) >= 1) once('c21Report', now);
    if ((Number(t.reports) || 0) >= 1) once('c21Logged', now);
    if (photosDone(t) >= 2) once('c21Second', now);
    if (t.goal?.kind === 'lap') once('c21Lap', now);
    if (t.goal?.kind === 'surface') once('c21Home', now);
    if ((Number(t.speed) || 0) > TIMING.fishSpeed) once('c21Fast', now, true);
    nudge('c21Idle', now);
    return stalled(now, t, 'c21Timeout');
  }

  function mortWork(now, t) {
    const vis = Number(t.visibility);
    const murky = t.silted || (Number.isFinite(vis) && vis < TIMING.siltVis);
    if (murky && beat !== 'silt') {
      enter('silt', now);
      once('c22Silt', now, true);
    } else if (!murky && beat === 'silt') {
      beat = t.holding ? 'recover' : 'approach';
    }
    if (t.holding && beat === 'approach') {
      beat = 'recover';
      once('c22Lift', now);
    }
    if (!t.holding && beat === 'recover') beat = 'approach';
    const deposits = Number(t.deposits) || 0;
    if (deposits >= 1) once('c22Basket', now);
    if (deposits >= 2) once('c22Third', now);
    if (t.goal?.kind === 'surface') once('c22Enough', now);
    if (t.lamps) once('c22Lamps', now);
    nudge('c22Idle', now);
    return stalled(now, t, 'c22Timeout');
  }

  function escapeWork(now, t) {
    if (beat === 'search' && (t.nearHole || photosDone(t) > 0)) {
      enter('found', now);
      once('c23Fish', now, true);
    }
    if (beat === 'found' && ((Number(t.reports) || 0) > 0 || t.holding)) {
      enter('watch', now);
      once('c23Watch', now, true);
    }
    if (photosDone(t) >= 1) once('c23Found', now, true);
    if (photosDone(t) >= 2) once('c23Second', now);
    if (t.goal?.kind === 'station_keep') once('c23Circle', now);
    const left = Number(t.windowLeft);
    if (t.windowLeft != null && Number.isFinite(left) && left <= TIMING.windowWarn) once('c23Eight', now, true);
    if (t.goal?.kind === 'surface') once('c23Home', now);
    if (t.lamps) once('c23Lamps', now, true);
    if ((Number(t.speed) || 0) > TIMING.fishSpeed && beat === 'found') once('c23Chase', now, true);
    nudge('c23Idle', now);
    return stalled(now, t, 'c23Timeout');
  }

  function verdict(medal) {
    const table = VERDICT[contractId];
    return table[medal] || table.none;
  }

  function wrapUp(now, t) {
    if (!t.settled) return;
    if (!wrapping) {
      wrapping = true;
      outcome.medal = t.medal || 'none';
      outcome.complete = !!t.complete;
      const branch = t.complete ? 'complete' : 'partial';
      queue = [...WRAP_LINES[contractId][branch], verdict(outcome.medal)].filter(function fresh(id) {
        return !spoken.has(id);
      });
      lastLine = -99;
      since = now;
    }
    flush(now);
    const limit = beat === 'relief' ? TIMING.relief : TIMING.wrap;
    if (queue.length || elapsed(now) < limit) return;
    if (beat === 'relief') {
      enter('fade', now);
      return;
    }
    showResults = true;
    enter('done', now);
  }

  function onBoat(now) {
    if (!wrapping || queue.length || spoken.has(BOAT_LINES[0])) {
      flush(now);
      return;
    }
    queue = [...BOAT_LINES];
    lastLine = -99;
    flush(now);
  }

  function onCards(now, t) {
    if (!t.cardsDone) return;
    showResults = true;
    enter('done', now);
  }

  function work(now, t) {
    if (t.settled || t.complete) {
      enter(wrapBeat(), now);
      wrapUp(now, t);
      return;
    }
    let timedOut;
    if (contractId === 'c2_net_inspection') timedOut = netWork(now, t);
    else if (contractId === 'c2_mort_recovery') timedOut = mortWork(now, t);
    else timedOut = escapeWork(now, t);
    if (timedOut) {
      enter(wrapBeat(), now);
      return;
    }
    flush(now);
  }

  function playing() {
    const data = beats[beat] || {};
    return !data.scripted && !data.cinematic && beat !== 'deck' && beat !== 'handover';
  }

  function step(now, telemetry = {}) {
    said = [];
    clock = now;
    const t = telemetry;
    if (since === null) enter('black', now);
    if ((Number(t.input) || 0) > TIMING.stickInput) lastMoved = now;
    const cut = beatDecision(beats[beat], elapsed(now), t);
    if (cut) enter(cut, now);
    if (beat === 'deck' && !t.deck) enter('handover', now);
    if (beat === 'wrap' || beat === 'relief') wrapUp(now, t);
    else if (beat === 'boat') onBoat(now);
    else if (beat === 'cards') onCards(now, t);
    else if (playing()) work(now, t);
    else if ((beats[beat] || {}).cinematic) flush(now);
    return view(now, t);
  }

  function hintFor(t) {
    if (!playing()) return null;
    if (beat === 'billow') return 'clearance';
    if (beat === 'silt') return 'slow';
    const goal = t.goal;
    if (!goal) return null;
    if (goal.kind === 'photo' && Number(goal.distance) > 5) return 'move';
    if (goal.kind === 'station_keep' && Number(goal.distance) > 3) return 'move';
    return GOAL_HINT[goal.kind] || 'move';
  }

  function readout(t) {
    if (!playing()) return null;
    const left = Number(t.windowLeft);
    if (contractId === 'c2_escape_event' && t.windowLeft != null && Number.isFinite(left)) {
      return {kind: 'window', value: Math.max(0, left), warn: left <= TIMING.windowLow};
    }
    if (t.goal?.kind === 'lap') return {kind: 'lap', value: Number(t.goal.progress) || 0, warn: false};
    if (contractId === 'c2_mort_recovery' && t.goal?.kind !== 'surface') {
      return {kind: 'basket', value: Number(t.deposits) || 0, warn: false};
    }
    return null;
  }

  function blackLevel(now) {
    const time = elapsed(now);
    if (beat === 'black' || beat === 'boat' || beat === 'cards') return 1;
    if (beat === 'done') return wrapping ? 1 : 0;
    if (beat === 'establish') return Math.max(0, 1 - time / TIMING.fadeIn);
    if (beat === 'fade') return Math.min(1, time / TIMING.fade);
    return 0;
  }

  function view(now, t) {
    const data = beats[beat] || {};
    const results = showResults;
    showResults = false;
    return {
      beat,
      hint: hintFor(t),
      reveal: [...reveal],
      black: blackLevel(now),
      letterbox: !!data.cinematic || !!data.letterbox,
      cinematic: !!data.cinematic,
      location: !!data.location,
      music: data.music || null,
      said,
      ended: beat === 'done',
      outcome: {...outcome},
      readout: readout(t),
      handIn,
      card: beat === 'cards' && !t.cardsDone ? 'chapter' : null,
      showResults: results,
      windowLeft: t.windowLeft,
    };
  }

  function skip(now) {
    outcome.skipped = true;
    said = [];
    enter('done', now);
    return view(now, {});
  }

  function finish(now) {
    enter('done', now);
  }

  return {
    step,
    skip,
    finish,
    get beat() {
      return beat;
    },
    get clock() {
      return clock;
    },
  };
}

export const CHAPTER2_BEATS = Object.freeze({
  c2_net_inspection: Object.keys(NET),
  c2_mort_recovery: Object.keys(MORT),
  c2_escape_event: Object.keys(ESCAPE),
});
