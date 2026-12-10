// Chapter 2 directed presentation: beat_stage + chapter2_model for the three aquaculture work orders.
// The stage owns the one hint, the one radio line and the lower-right readout; the career checklist card and its
// cue box stay hidden while it runs (the hole-report sheet is lifted onto the stage when a report is due).
// Cinematic look only during scripted beats; never writes fidelity or localStorage. When the career tracker
// settles, the stage holds the results sheet until the wrap-up (and for C2-3 the chapter-end cards) has played.
import {actionCaps, axisCaps} from '../play/onboarding.js';
import {deviceFamily} from '../input/glyphs.js';
import {installVoice} from '../audio/voice.js';
import {getLanguage} from '../i18n/index.js';
import {getFidelity} from '../fidelity.js';
import {showTitleCard} from '../brand/chapter_card.js';
import {createBeatStage, establishingShot, presentStage} from './beat_stage.js';
import {createCinematicLook} from './cutscene_look.js';
import {CHAPTER2_CONTRACTS, SCRIPT_BEATS, TIMING, createChapter2Director} from './chapter2_model.js';
import {STRINGS, locationFor, readoutText, speakerFor} from './chapter2_copy.js';

const SCRIPTED = new Set(SCRIPT_BEATS);
const PEN_RADIUS_M = 17.96;
const PEN_DEPTH_M = 16;
const BILLOW_CLEARANCE_M = 1.6;
const NEAR_HOLE_M = 7;
const CARD_MS = 4500;
const STAGE_STYLE = `
  body.chapter2-stage.cold-open-cinematic #procedurePanel,
  body.chapter2-stage.cold-open-cinematic .brand-card-overlay ~ #procedurePanel { visibility: hidden; }
  body.chapter2-stage .c2-radio { display: none !important; }
  #chapter2 .hole-report { position: absolute; left: 6vw; bottom: 34vh; width: min(320px, 30vw);
    pointer-events: auto; zoom: var(--rov-ui-scale, 1); }
`;

function stickInput(input) {
  if (!input?.out) return 0;
  return Math.max(...Object.values(input.out).map((value) => Math.abs(Number(value) || 0)));
}

// Close to the bowed lee wall: the same belly the server builds (qysim/chapter2.py billow_offset).
function nearBillow(world, pos) {
  const band = world?.scenario?.aquaculture?.chapter2?.billow;
  if (!band?.peak_m || !Array.isArray(pos)) return false;
  const center = band.center || [24, 0];
  const dn = pos[0] - center[0];
  const de = pos[1] - center[1];
  const clock = ((Math.atan2(de, dn) * 180 / Math.PI + 360) % 360) / 30;
  const [lo, hi] = band.clock || [1.5, 4.5];
  if (clock < lo || clock > hi) return false;
  const depth = Math.min(Math.max(Number(pos[2]) || 0, 0), PEN_DEPTH_M);
  const belly = band.peak_m * Math.sin(Math.PI * (clock - lo) / (hi - lo)) * Math.sin(Math.PI * depth / PEN_DEPTH_M);
  const clearance = Math.hypot(dn, de) - (PEN_RADIUS_M + belly);
  return clearance > -0.5 && clearance < BILLOW_CLEARANCE_M;
}

function currentGoal(snapshot) {
  const items = snapshot?.items || [];
  return items.find((item) => !item.done && item.required && !item.note)
    || items.find((item) => !item.done && item.required) || null;
}

function goalDistance(goal, pos) {
  if (!goal?.point || !Array.isArray(pos)) return null;
  return Math.hypot(pos[0] - goal.point[0], pos[1] - goal.point[1], pos[2] - goal.point[2]);
}

function lampsOn(state) {
  return (Number(state?.rc?.right_switch) || 0) > 0;
}

export function chapter2ControlsBlocked(state, career) {
  const id = career?.contract?.id;
  if (!CHAPTER2_CONTRACTS.includes(id)) return false;
  return SCRIPTED.has(state?.__chapter2Beat);
}

/**
 * career: installCareerDive API (contract, snapshot, settled, submit). hidden / plain: objects kept hidden and the
 * structure highlight reset every frame while the stage runs, as the cold open does. Returns {update, frame}.
 */
export function installChapter2({input, camera, rovG, setCam, music, career, hidden = [], plain = null}) {
  const look = createCinematicLook();
  const voice = installVoice();
  let stage = null;
  let director = null;
  let contractId = null;
  let radioUntil = 0;
  let family = 'keyboard';
  let shotStart = 0;
  let beat = null;
  let pending = null;
  let cards = null;
  let cardsDone = false;
  let handedIn = false;
  let report = null;
  let state = null;
  let styleNode = null;
  let diveStart = null;

  document.addEventListener('rov-input-device', function device(event) {
    family = deviceFamily(event.detail === 'touch' ? '' : event.detail);
  });
  // The career tracker settled: hold its results sheet until the wrap-up has played.
  document.addEventListener('rov-career-result', function holdResult(event) {
    if (!stage || !CHAPTER2_CONTRACTS.includes(event.detail?.contract)) return;
    event.preventDefault();
    pending = event.detail;
  });
  // Contract cue captions: the stage already speaks for the crew, so the second box stays shut.
  document.addEventListener('rov-radio-cue', function quietCue(event) {
    if (stage) event.preventDefault();
  });

  function liftReport() {
    const node = document.querySelector('.hole-report');
    if (!node || !stage || node.parentNode === stage.root) return;
    report = {node, parent: node.parentNode, next: node.nextSibling};
    stage.root.append(node);
  }

  function dropReport() {
    if (!report) return;
    report.parent?.insertBefore(report.node, report.next || null);
    report = null;
  }

  function clear() {
    if (!stage) {
      director = null;
      contractId = null;
      return;
    }
    if (look.active) setCam('onboard');
    look.release();
    music?.cue?.(null);
    voice.stop?.();
    cards?.dismiss?.();
    dropReport();
    stage.body.classList.remove('cold-open', 'cold-open-cinematic', 'chapter2-stage');
    delete stage.body.dataset.coldReveal;
    delete stage.body.dataset.coldHint;
    stage.root.remove();
    stage.style.remove();
    styleNode?.remove();
    stage = null;
    director = null;
    contractId = null;
    beat = null;
    cards = null;
    cardsDone = false;
    handedIn = false;
    diveStart = null;
    if (pending) pending.show();
    pending = null;
  }

  function say(line, now) {
    const text = STRINGS[line.id];
    if (!text || !stage) return;
    const speaker = speakerFor(line.id);
    stage.words.textContent = text;
    stage.speaker.textContent = speaker ? `${speaker}${STRINGS.sep}` : '';
    stage.radio.classList.add('speaking');
    radioUntil = now + 5.5 * getFidelity().get('radioDuration');
    Promise.resolve(voice.playLine({speaker, text, language: getLanguage()})).catch(function quiet() {});
  }

  function ensure(id) {
    if (contractId === id && director && stage) return;
    clear();
    contractId = id;
    director = createChapter2Director(id);
    stage = createBeatStage('chapter2', locationFor(id), STRINGS.stamp);
    stage.body.classList.add('chapter2-stage');
    styleNode = document.createElement('style');
    styleNode.textContent = STAGE_STYLE;
    document.head.append(styleNode);
    shotStart = performance.now() / 1000;
  }

  // Chapter end (C2-3): the chapter card, then the schedule card that points back at the wind farm.
  function playCards() {
    if (cards) return;
    const end = {
      id: 'ch2-end', symbol: 'generic', scenario: 'aquaculture_pen',
      number: STRINGS.endNumber, client: STRINGS.endClient, title: STRINGS.endTitle, sub: STRINGS.endSub,
    };
    const next = {
      id: 'ch2-continue', symbol: 'offshore', scenario: 'jacket_inspection',
      number: STRINGS.c23Schedule, client: STRINGS.continueClient, title: STRINGS.c23Continue,
      sub: STRINGS.continueSub,
    };
    cards = showTitleCard(end, {duration: CARD_MS});
    cards.done.then(function second() {
      if (!stage) return;
      cards = showTitleCard(next, {duration: CARD_MS});
      cards.done.then(function finished() {
        cardsDone = true;
      });
    });
  }

  function telemetry(world) {
    const snap = career?.snapshot?.() || {};
    const items = snap.items || [];
    const goal = currentGoal(snap);
    const aqua = world?.scenario?.aquaculture || {};
    const windowS = aqua.escape?.window_s || aqua.chapter2?.escape?.window_s;
    const vis = Number(state?.turbidity?.visibility_m);
    const hooks = state?.tether?.snags;
    const hole = aqua.escape?.truth?.pos;
    const pos = state?.pos;
    const procedure = state?.procedure;
    const deposits = items.filter((item) => item.kind === 'deposit' && item.required)
      .reduce((most, item) => Math.max(most, Math.round((Number(item.progress) || 0) * 3)), 0);
    const outcome = pending?.outcome;
    const deck = !!(procedure?.active && procedure.phase !== 'diving');
    // The repair window (方晴: 十二分窗口) runs from the moment the vehicle is in the water, not from the deck.
    if (!deck && diveStart === null && Number.isFinite(Number(state?.t))) diveStart = Number(state.t);
    return {
      deck,
      goal: goal ? {id: goal.id, kind: goal.kind, distance: goalDistance(goal, pos), progress: goal.progress} : null,
      progress: items.reduce((sum, item) => sum + (item.done ? 1 : Number(item.progress) || 0), 0),
      photos: items.filter((item) => item.kind === 'photo' && item.done).length,
      reports: items.filter((item) => item.kind === 'report' && item.done).length,
      deposits,
      complete: !!snap.complete,
      billow: nearBillow(world, pos),
      snagged: Array.isArray(hooks) ? hooks.length > 0 : !!state?.tether?.snagged_on?.length,
      tension: Number(state?.tether?.tension) || 0,
      visibility: Number.isFinite(vis) ? vis : Number(world?.scenario?.visibility_m) || 12,
      silted: Number.isFinite(vis) && vis < TIMING.siltVis,
      nearHole: Array.isArray(hole) && Array.isArray(pos)
        && Math.hypot(pos[0] - hole[0], pos[1] - hole[1], pos[2] - hole[2]) < NEAR_HOLE_M,
      input: stickInput(input),
      holding: !!state?.operations?.arm?.held,
      lamps: lampsOn(state),
      speed: Array.isArray(state?.vel) ? Math.hypot(...state.vel) : 0,
      windowLeft: windowS && diveStart !== null ? Math.max(0, windowS - ((Number(state?.t) || 0) - diveStart)) : null,
      settled: !!pending,
      medal: outcome?.medal || null,
      cardsDone,
    };
  }

  function hintHtml(hint) {
    const hud = input.hudState();
    const controls = {bindings: hud.bindings, rows: hud.keyRows, operationMode: null};
    let caps = '';
    if (hint === 'move' || hint === 'slow') caps = axisCaps('surge', family, controls);
    else if (hint === 'clearance') caps = axisCaps('sway', family, controls) || axisCaps('yaw', family, controls);
    else if (hint === 'hold' || hint === 'surface') caps = axisCaps('heave', family, controls);
    else if (hint === 'photo') caps = actionCaps('photo', family, controls);
    // The pad and keyboard bindings have no grip button: the arm mode toggle is the one control that opens the jaws.
    else if (hint === 'grip' || hint === 'basket') caps = actionCaps('arm', family, controls);
    return `${caps} ${STRINGS.hints[hint] || hint}`.trim();
  }

  function present(view, now) {
    presentStage(stage, {
      black: view.black,
      letterbox: view.letterbox,
      cinematic: view.cinematic,
      location: !!view.location,
      reveal: view.reveal,
    });
    if (look.active !== !!view.cinematic) setCam(view.cinematic ? 'cine' : 'onboard');
    look.set(!!view.cinematic);
    for (const line of view.said || []) say(line, now);
    stage.radio.classList.toggle('speaking', now < radioUntil);
    const hint = view.hint;
    stage.body.dataset.coldHint = hint || '';
    stage.hint.classList.toggle('visible', !!hint && hint !== 'report');
    if (hint && hint !== 'report') {
      const html = hintHtml(hint);
      if (stage.hint.innerHTML !== html) stage.hint.innerHTML = html;
    }
    if (hint === 'report') liftReport();
    else dropReport();
    const text = readoutText(view.readout);
    if (stage.tension.textContent !== text) stage.tension.textContent = text;
    stage.tension.classList.toggle('visible', !!text);
    stage.tension.dataset.tone = view.readout?.warn ? 'warn' : '';
    music?.cue?.(view.music);
  }

  function afterView(view) {
    if (view.handIn && !handedIn && !career?.settled) {
      handedIn = true;
      // Two presses: the tracker asks to confirm a partial hand-in, as it does for the player.
      career?.submit?.();
      career?.submit?.();
    }
    if (view.card) playCards();
    if (view.showResults && pending) {
      const result = pending;
      pending = null;
      result.show();
    }
  }

  function update(next, world) {
    state = next;
    const id = career?.contract?.id;
    const holding = !!pending || (director && beat !== 'done' && career?.settled);
    if (!CHAPTER2_CONTRACTS.includes(id) || (career?.settled && !holding)) {
      if (next) delete next.__chapter2Beat;
      return clear();
    }
    if (!next || world?.scenario?.key && !String(world.scenario.key).startsWith('aquaculture_pen')) {
      return clear();
    }
    ensure(id);
    const now = Number(next.t) || performance.now() / 1000;
    const view = director.step(now, telemetry(world));
    if (view.beat !== beat && view.cinematic) shotStart = performance.now() / 1000;
    beat = view.beat;
    next.__chapter2Beat = view.beat;
    present(view, now);
    afterView(view);
  }

  function frame() {
    if (!stage) return;
    for (const object of hidden) {
      if (object) object.visible = false;
    }
    plain?.();
    if (beat !== 'black' && beat !== 'establish') return;
    const span = contractId === 'c2_escape_event' ? TIMING.establish + 3.5 : TIMING.establish;
    const k = Math.min(1, (performance.now() / 1000 - shotStart) / span);
    establishingShot(camera, rovG, k);
  }

  return {
    update,
    frame,
    clear,
    get active() {
      return !!director;
    },
  };
}
