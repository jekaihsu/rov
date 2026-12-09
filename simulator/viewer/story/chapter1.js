// Chapter 1 presentation: the four directed career dives (docs/story/chapters/chapter1.md) staged like the cold
// open. The director (chapter1_model.js) owns beats and radio; this module reads the server state and the career
// tracker into telemetry, then draws: black, the establishing shot with the location super, the mid-job handover
// (lamps, depth hold, unlock), one hint at a time, the twist with aids hidden, the report card (photos, readings,
// medal, the crew's word), and for C1-4 the K1 paper beats and the chapter card before the results screen.
// Presentation only: never writes fidelity or localStorage; scripted beats may hold the cutscene look.
import {createBeatStage, element, establishingShot, presentStage} from './beat_stage.js';
import {CHAPTER1_MISSIONS, TIMING, createChapter1Director, medalLine} from './chapter1_model.js';
import {SPEAKER_OF, STRINGS} from './chapter1_copy.js';
import {CINEMATIC_MUSIC, createCinematicLook, isScriptedBeat} from './cutscene_look.js';
import {lineSeconds} from './cold_open.js';
import {FLAG as COLD_OPEN_FLAG} from './cold_open_flow.js';
import {beautifyEnabled} from '../fx/beautify.js';
import {getFidelity} from '../fidelity.js';
import {PROCEDURE_ITEM} from '../procedure/fidelity_item.js';
import {actionCaps, axisCaps} from '../play/onboarding.js';
import {deviceFamily} from '../input/glyphs.js';
import {axisChannel, bindingRow} from '../input/bindings.js';
import {showTitleCard} from '../brand/chapter_card.js';
import {careerChapterCardData} from '../brand/chapters.js';
import {installVoice} from '../audio/voice.js';
import {getLanguage} from '../i18n/index.js';
import {growthAtPoint} from '../pile_growth.js';

const MISSION_SET = new Set(CHAPTER1_MISSIONS);
const CLOCK_STEP_MAX_S = 1.0;
const CUT_SETTLE_S = 0.6;
const ARM_WAIT_S = 6;
const STAMP_S = 2.6;
const THUMB_W = 320;
const THUMB_H = 180;
const THUMB_HALF_M = 1.1;             // half-width framed round a pile (0.6 m radius plus growth and margin)
const THUMB_FOV_MIN = 24;
const PLATE_W = 800;
const PLATE_H = 900;
const PLATE_SUBJECT_X = 0.3;          // the vehicle's place across the plate
const PLATE_SHOT_K = 0.5;              // point on the establishing arc (the report card's framing)
// Twist thresholds (presentation reads of the server state; the physics lives in qysim/chapter1.py).
const MURK_VIS_M = 2.2;              // C1-1: inside the near-bed layer the pile only shows up close
const SNAG_TENSION_N = 120;          // C1-4: a hooked or hard-loaded tether starts the twist
const FREE_TENSION_N = 60;
const TENSION_WARN_N = 80;
const PROP_HUB = [14.4, 0];          // C1-2: qysim/chapter1.py PROP_HUB
const DRIFT_SMOOTH = 0.15;
const SONAR_RANGE_M = '20';
const CLOSING_BEATS = ['report', 'paper', 'chapter'];
const BLOCKING_BEATS = ['black', 'establish', ...CLOSING_BEATS];

let activeChapter1 = null;

/** True while a Chapter 1 scripted beat or closing card owns the sticks. */
export function chapter1ControlsBlocked() {
  return !!activeChapter1?.controlsBlocked?.();
}

function easeInOut(x) {
  const k = Math.max(0, Math.min(1, x));
  return k * k * (3 - 2 * k);
}

function wantedMission(params) {
  if (params.get(COLD_OPEN_FLAG)) return '';
  const id = params.get('contract') || '';
  return MISSION_SET.has(id) ? id : '';
}

function lineText(id) {
  return STRINGS.lines[id] || '';
}

function speakerName(id) {
  return STRINGS.speakers[SPEAKER_OF[id]] || '';
}

function horizontal(a, b) {
  if (!a || !b) return Infinity;
  return Math.hypot(a[0] - b[0], a[1] - b[1]);
}

function hooked(s) {
  const snags = Array.isArray(s?.tether?.snags) ? s.tether.snags : [];
  return snags.some(function held(entry) {
    return entry?.held;
  });
}

function inertApi() {
  return {
    update() {},
    frame() {},
    controlsBlocked() {
      return false;
    },
    get active() {
      return false;
    },
  };
}

/**
 * Options: input, setCam, camera, rovG, music, getWorld, readOnly, params, hidden (aids hidden in cutscenes and
 * twists), plain (clears structure highlights), send (the dive pauses through the opening), renderer and scene
 * (the frame a deliverable is accepted on becomes a report thumbnail).
 */
export function installChapter1({
  input, setCam, camera, rovG, music = null, getWorld = null, readOnly = false,
  params = new URLSearchParams(globalThis.location?.search || ''),
  hidden = [], plain = null, send = null, renderer = null, scene = null,
} = {}) {
  const missionId = readOnly ? '' : wantedMission(params);
  if (!missionId) {
    activeChapter1 = inertApi();
    return activeChapter1;
  }
  const voice = installVoice();
  const look = createCinematicLook();
  const director = createChapter1Director(missionId);
  const style = document.createElement('link');
  style.rel = 'stylesheet';
  style.href = new URL('./chapter1.css', import.meta.url).href;
  document.head.append(style);
  let stage = null;
  let world = null;
  let state = null;
  let view = null;
  let family = 'keyboard';
  let clock = 0;
  let worldHeld = false;
  let deckDone = false;
  let worldReleased = false;
  let workSince = null;
  let wasLocked = false;
  let lastFrameAt = null;
  let queue = [];
  let speaking = null;
  let lineToken = 0;
  let cineMode = false;
  let cutAt = -Infinity;
  let hintSignature = '';
  let lastCue = '';
  let stampedUntil = -Infinity;
  let lampsSet = false;
  let handedOver = false;
  let pendingReport = null;
  let reportShown = false;
  let lotoConfirmed = false;
  let sonarPinned = false;
  let lastContacts = 0;
  let drift = {distance: null, speed: 0, at: 0};
  let cardEl = null;
  let paperEl = null;
  let chapterCard = null;
  const shots = new Map();
  const seenDone = new Set();
  const log = [];
  const report = {beats: [], lines: log, hints: [], twist: [], relocks: [], missionId, outcome: null, card: null};

  window.__chapter1 = {
    controls: () => ({
      surge: axisControl('surge'),
      yaw: axisControl('yaw'),
      heave: axisControl('heave'),
      sway: axisControl('sway'),
      photo: actionControl('photo'),
      lock: actionControl('lock'),
      light: actionControl('light'),
    }),
    debug: () => ({
      beat: view?.beat || 'waiting',
      reveal: view?.reveal || [],
      hint: view?.hint || null,
      twist: view?.twist || null,
      hideAids: !!view?.hideAids,
      paper: view?.paper ?? null,
      missionId,
      lines: log.map(function id(entry) {
        return entry.id;
      }),
      look: {cinematic: look.active, beautify: beautifyEnabled(), fidelity: getFidelity().snapshot()},
    }),
    report,
    skip: () => {
      if (view) apply(director.skip(clock));
    },
  };

  document.addEventListener('rov-key-rows', function invalidateHint() {
    hintSignature = '';
  });
  document.addEventListener('rov-input-device', function deviceChanged(event) {
    family = event.detail && event.detail !== 'touch' ? deviceFamily(event.detail) : 'keyboard';
    hintSignature = '';
  });
  // The career tracker settled the dive: hold its results screen until the report card (and C1-4's close) ran.
  document.addEventListener('career-report', function holdResults(event) {
    if (event.detail?.contract?.id !== missionId || reportShown) return;
    event.preventDefault();
    pendingReport = event.detail;
    const outcome = event.detail.outcome;
    report.outcome = {medal: outcome?.medal || null, success: !!outcome?.success, examPassed: !!outcome?.examPassed};
  });

  function career() {
    return globalThis.__career || null;
  }
  function careerSnapshot() {
    return career()?.snapshot?.() || null;
  }
  function controls() {
    const hud = input?.hudState?.() || {};
    return {
      bindings: hud.bindings,
      rows: hud.keyRows,
      operationMode: state?.operation_mode || hud.operationMode || 'ROV_USA',
    };
  }
  function axisControl(axis) {
    const keys = controls();
    const rows = keys.rows || [];
    const own = rows.find(function pilotRow(row) {
      return row.action === axis && row.pilot;
    });
    const drive = axisChannel(axis, keys.operationMode);
    const channel = drive && rows.find(function channelRow(row) {
      return row.action === drive.channel;
    });
    const codes = own?.keys?.length === 2 ? own.keys : channel?.keys || [];
    return {
      keys: !own && drive?.sign < 0 ? [codes[1], codes[0]] : codes,
      pad: keys.bindings?.[drive?.channel] ?? bindingRow(drive?.channel)?.pad ?? null,
      sign: drive?.sign ?? 1,
    };
  }
  function actionControl(action) {
    const keys = controls();
    const row = (keys.rows || []).find(function actionRow(entry) {
      return entry.action === action;
    });
    return {keys: row?.keys || [], pad: keys.bindings?.[action] ?? bindingRow(action)?.pad ?? null};
  }

  // ── telemetry ─────────────────────────────────────────────────────────
  // The deck check (real mode, no ?nointro) is the player's own work before the dive: the opening waits until the
  // vehicle is in the water. The procedure panel's own rule says whether that check runs (procedure/index.js).
  function deckPending(s) {
    if (s.procedure?.phase === 'diving') deckDone = true;
    if (deckDone || params.has('nointro')) return false;
    return getFidelity().get(PROCEDURE_ITEM) === 'full';
  }
  function live(s) {
    if (!s || !world?.scenario || !career()?.active) return false;
    if (document.getElementById('vp')?.classList.contains('intro')) return false;
    if (deckPending(s)) return false;
    const procedure = s.procedure;
    return !procedure?.active || procedure.phase === 'diving';
  }
  function trackDrift(s) {
    const distance = horizontal(s?.pos, PROP_HUB);
    if (!Number.isFinite(distance)) return;
    if (drift.distance !== null && clock > drift.at) {
      const rate = (drift.distance - distance) / (clock - drift.at);
      drift.speed += (rate - drift.speed) * DRIFT_SMOOTH;
    }
    drift = {distance, speed: drift.speed, at: clock};
  }
  function telemetry(s) {
    const snap = careerSnapshot();
    const items = snap?.items || [];
    const done = items.filter(function finished(item) {
      return item.done;
    }).map(function id(item) {
      return item.id;
    });
    const sticks = Object.values(input?.out || {}).reduce(function largest(most, value) {
      return Math.max(most, Math.abs(Number(value) || 0));
    }, 0);
    const tension = Number(s?.tether?.tension_rov) || 0;
    const vis = Number(s?.turbidity?.visibility_m);
    const contacts = (snap?.penalties || []).filter(function contact(entry) {
      return entry.kind === 'contact';
    }).length;
    const touched = contacts > lastContacts;
    lastContacts = contacts;
    const isHooked = hooked(s);
    return {
      live: live(s),
      input: sticks,
      done,
      contact: touched,
      tension: tension >= TENSION_WARN_N,
      settled: !!pendingReport,
      murk: Number.isFinite(vis) && vis < MURK_VIS_M,
      murkDone: done.includes('a3_lower'),
      atProp: done.includes('prop_gate'),
      lotoDone: done.includes('loto'),
      sonarUp: true,
      atContact: done.includes('contact'),
      hooked: isHooked || tension >= SNAG_TENSION_N,
      freed: !isHooked && tension < FREE_TENSION_N,
    };
  }

  // ── radio, hint, stamp, meter ─────────────────────────────────────────
  // The dive's last calls (a tension shout on the way up) never run over into the closing beats.
  function quietRadio() {
    queue = [];
    speaking = null;
    voice.stop?.();
    stage?.radio.classList.remove('speaking');
  }
  function enqueue(entries) {
    for (const entry of entries) {
      queue.push({id: entry.id, speaker: speakerName(entry.id), text: lineText(entry.id)});
    }
  }
  function updateRadio() {
    if (speaking && clock >= speaking.until) {
      speaking = null;
      stage.radio.classList.remove('speaking');
    }
    if (speaking || !queue.length) return;
    const next = queue.shift();
    const language = getLanguage();
    const scale = getFidelity().get('radioDuration') ?? 1;
    lineToken += 1;
    const token = lineToken;
    const startedAt = clock;
    speaking = {...next, token, until: clock + lineSeconds(next.text, language) * scale};
    stage.speaker.textContent = next.speaker;
    stage.words.textContent = next.text;
    stage.radio.classList.add('speaking');
    log.push({id: next.id, at: Math.round(clock * 10) / 10, text: next.text});
    // A recorded clip holds its caption for as long as it plays (audio clock), as in the cold open.
    Promise.resolve(voice.playLine?.({speaker: next.speaker, text: next.text, language}))
      .then(function synced(result) {
        if (!speaking || speaking.token !== token || !result?.duration) return;
        speaking.until = Math.max(speaking.until, startedAt + result.duration * scale);
      })
      .catch(function quiet() {});
  }
  // The work hint names the next deliverable, so the one hint on screen also says where to go.
  function nextLabel() {
    const items = careerSnapshot()?.items || [];
    const next = items.find(function pending(item) {
      return item.required && !item.done && item.kind !== 'confirm';
    });
    return next?.label || '';
  }
  function hintLine(id) {
    const keys = controls();
    if (id === 'move') {
      const label = nextLabel();
      return [axisCaps('surge', family, keys), label ? `${STRINGS.hints.move} · ${label}` : STRINGS.hints.move];
    }
    if (id === 'slow') return [axisCaps('surge', family, keys), STRINGS.hints.slow];
    if (id === 'hold') return [axisCaps('sway', family, keys), STRINGS.hints.hold];
    if (id === 'reverse') return [axisCaps('surge', family, keys), STRINGS.hints.reverse];
    if (id === 'sonar') return ['', STRINGS.hints.sonar];
    if (id === 'photo') return [actionCaps('photo', family, keys), STRINGS.stamp.photo];
    if (id === 'unlock') return [actionCaps('lock', family, keys), STRINGS.hints.unlock];
    return null;
  }
  // A vehicle locked while the player flies (their own lock key, or the link failsafe after a stalled page) can
  // not move; the one hint then says how to unlock, with the player's own control (as in the cold open).
  function relockHint(next) {
    const flying = ['work', 'twist'].includes(next.beat);
    return flying && handedOver && state?.locked ? 'unlock' : null;
  }
  function renderHint(id) {
    const line = id ? hintLine(id) : null;
    const signature = `${id}|${family}|${line?.[1] || ''}`;
    if (signature === hintSignature) return;
    hintSignature = signature;
    stage.hint.dataset.hint = id || '';
    stage.body.dataset.coldHint = id || '';
    stage.hint.classList.toggle('visible', !!line);
    if (!line) return;
    report.hints.push(id);
    const row = element('div', 'cold-open-hint-line');
    const caps = element('span', 'ob-caps');
    caps.innerHTML = line[0];
    row.append(caps, element('span', 'cold-open-hint-label', line[1]));
    stage.hint.replaceChildren(row);
  }
  function stampFor(snap) {
    for (const item of snap?.items || []) {
      if (!item.done || seenDone.has(item.id)) continue;
      seenDone.add(item.id);
      if (item.kind !== 'photo' && item.kind !== 'measure') continue;
      capture(item);
      stage.stamp.textContent = item.kind === 'measure' ? STRINGS.stamp.measure : STRINGS.stamp.photo;
      stampedUntil = clock + STAMP_S;
    }
    stage.stamp.classList.toggle('visible', clock < stampedUntil && !CLOSING_BEATS.includes(view?.beat));
  }
  // Clean renders for the report thumbnails and the chapter-card plate: the aids the cutscenes hide (objective
  // wireframes, guide line, current arrow, tether rings and contact dots) stay hidden for this one render.
  function renderClean(eye) {
    if (!renderer || !scene || !eye) return null;
    const shown = hidden.filter(function visible(object) {
      return object?.visible;
    });
    for (const object of shown) object.visible = false;
    plain?.();
    renderer.render(scene, eye);
    for (const object of shown) object.visible = true;
    return renderer.domElement;
  }
  // Report thumbnail: from where the vehicle stood when the deliverable was accepted (the measuring or photo
  // distance), with its lamps as they were, turned onto the item's point and narrowed so the pile fills the frame.
  function photoEye(item) {
    if (!camera) return null;
    const eye = camera.clone();
    const point = Array.isArray(item.point) ? item.point.map(Number) : null;
    if (!point || point.some(Number.isNaN)) return eye;
    // On a pile, frame the pile itself (the contract point may sit a little off its axis).
    const pile = growthAtPoint(world?.obstacles, point);
    const [north, east] = pile ? pile.axis : point;
    const target = [-east, -point[2], north];
    const gap = Math.hypot(eye.position.x - target[0], eye.position.y - target[1], eye.position.z - target[2]);
    eye.lookAt(target[0], target[1], target[2]);
    if (eye.isPerspectiveCamera && gap > 0.2) {
      eye.fov = Math.min(camera.fov, Math.max(THUMB_FOV_MIN, 2 * Math.atan(THUMB_HALF_M / gap) * 180 / Math.PI));
      eye.aspect = THUMB_W / THUMB_H;
      eye.updateProjectionMatrix();
    }
    eye.updateMatrixWorld(true);
    return eye;
  }
  function capture(item) {
    // A still is metered on its own subject: the underwater pipeline's exposure loop snaps for this frame instead of
    // easing in from the live view (no pipeline on the performance tier).
    const exposure = renderer?.userData?.underwaterPipeline?.exposurePass;
    if (exposure) exposure.reset = true;
    const canvas = renderClean(photoEye(item));
    if (!canvas) return;
    try {
      const thumb = document.createElement('canvas');
      thumb.width = THUMB_W;
      thumb.height = THUMB_H;
      const sh = Math.min(canvas.height, canvas.width * THUMB_H / THUMB_W);
      const sw = sh * THUMB_W / THUMB_H;
      thumb.getContext('2d').drawImage(canvas, (canvas.width - sw) / 2, (canvas.height - sh) / 2, sw, sh, 0, 0,
        THUMB_W, THUMB_H);
      shots.set(item.id, thumb.toDataURL('image/jpeg', 0.8));
    } catch {
      shots.delete(item.id);
    }
  }
  // Chapter-card plate: the report card's closing framing of the vehicle and its lamps (the establishing arc), rendered
  // clean instead of the stock plate (which shows the objective wireframes). A portrait crop keeps the vehicle in its
  // left third.
  function chapterPlate() {
    if (!camera || !rovG) return null;
    const eye = camera.clone();
    establishingShot(eye, rovG, PLATE_SHOT_K);
    eye.updateMatrixWorld(true);
    const canvas = renderClean(eye);
    if (!canvas) return null;
    try {
      const plate = document.createElement('canvas');
      plate.width = PLATE_W;
      plate.height = PLATE_H;
      const sw = Math.min(canvas.width, canvas.height * PLATE_W / PLATE_H);
      const sh = sw * PLATE_H / PLATE_W;
      const onScreen = rovG ? rovG.getWorldPosition(rovG.position.clone()).project(eye) : null;
      const centre = onScreen && Math.abs(onScreen.x) <= 1 ? (onScreen.x + 1) / 2 * canvas.width : canvas.width / 2;
      const sx = Math.max(0, Math.min(canvas.width - sw, centre - sw * PLATE_SUBJECT_X));
      plate.getContext('2d').drawImage(canvas, sx, (canvas.height - sh) / 2, sw, sh, 0, 0, PLATE_W, PLATE_H);
      return plate.toDataURL('image/jpeg', 0.85);
    } catch {
      return null;
    }
  }
  function renderMeter() {
    const reveal = view.reveal;
    let text = '';
    let warn = false;
    if (reveal.includes('tether')) {
      const tension = Math.round(Number(state?.tether?.tension_rov) || 0);
      text = `${STRINGS.tension} ${tension} N`;
      warn = tension >= TENSION_WARN_N || hooked(state);
    } else if (reveal.includes('drift') && view.beat === 'twist' && drift.distance !== null) {
      text = `${STRINGS.drift} ${drift.speed.toFixed(2)} m/s · ${drift.distance.toFixed(1)} m`;
      warn = drift.speed > 0.05;
    }
    stage.tension.classList.toggle('visible', !!text && ['work', 'twist'].includes(view.beat));
    if (stage.tension.textContent !== text) stage.tension.textContent = text;
    stage.tension.dataset.tone = warn ? 'warn' : '';
  }

  // ── stage, handover, actions ──────────────────────────────────────────
  function ensureStage() {
    if (stage) return;
    stage = createBeatStage('chapter1', STRINGS.locations[missionId], STRINGS.stamp.photo);
    stage.body.classList.add('chapter1');
  }
  // A lock after the hand-over (link failsafe or the lock key) is logged for the smoke checks, with the page clock.
  function noteRelock(s) {
    const locked = !!s?.locked;
    if (handedOver && locked && !wasLocked) {
      report.relocks.push({beat: view?.beat || '', at: Math.round(clock * 10) / 10, wall: Math.round(performance.now()),
        latched: !!s.input_latched});
    }
    wasLocked = locked;
  }
  function midJob(s) {
    const rc = input?.rc;
    if (!rc || !s) return;
    if (!lampsSet) {
      if ((s.rc?.right_switch || 0) >= 2) lampsSet = true;
      else rc.right_switch = 2;
    }
    const cutscene = ['black', 'establish', 'handover'].includes(view?.beat);
    if (handedOver) return;
    if (!s.locked && s.keep_depth) {
      handedOver = !cutscene;
      return;
    }
    rc.keep_depth = 1;
    // After a scenario load the server latches the controls until it has seen a locked packet (server.py).
    rc.rc_lock = s.input_latched ? 1 : 0;
  }
  function pinSonar(on) {
    const panel = document.querySelector('.sonar-panel');
    if (!panel || on === sonarPinned) return;
    sonarPinned = on;
    if (on && panel.hidden) {
      const range = panel.querySelector('select');
      if (range) range.value = SONAR_RANGE_M;
      document.getElementById('sonarToggle')?.click();
    } else if (!on && !panel.hidden) {
      document.getElementById('sonarToggle')?.click();
    }
  }
  function act(actions) {
    for (const name of actions) {
      report.twist.push({act: name, at: Math.round(clock * 10) / 10});
      if (name === 'loto' && !lotoConfirmed) {
        lotoConfirmed = true;
        career()?.confirm?.('loto');
      }
      if (name === 'handIn') {
        career()?.submit?.();
        career()?.submit?.();
      }
    }
  }
  function cue(name) {
    if (name === lastCue) return;
    lastCue = name;
    music?.cue?.(name);
  }
  function cutDip() {
    const since = clock - cutAt;
    if (since < 0 || since > CUT_SETTLE_S) return 0;
    return since < CUT_SETTLE_S / 2 ? 1 : 2 - 2 * since / CUT_SETTLE_S;
  }
  // The opening is told before the dive starts: the world waits (paused) through the black and the establishing shot,
  // so the vehicle is handed over where the shot showed it rather than wherever the current carried it meanwhile.
  // The world stays paused through the opening and the cut to the onboard camera, and on into the first work frames
  // until the vehicle is armed again. The cut is the page's heaviest moment (first onboard render, shader compiles):
  // if it stalls longer than the input heartbeat covers, the server's link failsafe locks the vehicle. midJob's
  // locked-packet handshake re-arms it while the world is still held, so the pilot is never handed a locked vehicle.
  // The failsafe and its timings are untouched. ARM_WAIT_S bounds the wait if the vehicle never reports armed.
  function holdWorld(beat) {
    if (beat === 'work' && workSince === null) workSince = clock;
    const arming = beat === 'work' && !handedOver && clock - workSince < ARM_WAIT_S;
    const opening = ['black', 'establish', 'handover'].includes(beat) || arming;
    if (readOnly || !send || opening === worldHeld) return;
    if (opening && worldReleased) return;
    worldHeld = opening;
    if (!opening) worldReleased = true;
    send({type: 'pause', value: opening});
  }
  function apply(next) {
    const before = view?.beat;
    view = next;
    if (next.beat === 'waiting') return;
    ensureStage();
    holdWorld(next.beat);
    if (next.beat !== before) {
      report.beats.push({beat: next.beat, at: Math.round(clock * 10) / 10});
      stage.body.dataset.coldBeat = next.beat;
      if (CLOSING_BEATS.includes(next.beat) && !CLOSING_BEATS.includes(before)) quietRadio();
    }
    enqueue(next.said);
    act(next.actions);
    const camShot = ['black', 'establish', 'report'].includes(next.beat);
    if (camShot && !cineMode) {
      cineMode = true;
      setCam?.('cine');
    } else if (!camShot && cineMode) {
      cineMode = false;
      cutAt = clock;
      setCam?.('onboard');
    }
    const dip = cutDip();
    stage.black.style.transition = dip > 0 ? 'none' : '';
    presentStage(stage, {
      black: Math.max(next.black, dip),
      letterbox: next.letterbox,
      cinematic: next.cinematic || clock - cutAt < CUT_SETTLE_S,
      location: next.location,
      reveal: next.reveal,
    });
    renderHint(next.ended ? null : relockHint(next) || next.hint);
    pinSonar(next.reveal.includes('sonar') && !next.ended && !CLOSING_BEATS.includes(next.beat));
    look.set(isScriptedBeat(next) && next.beat !== 'paper' && next.beat !== 'chapter');
    if (['black', 'establish'].includes(next.beat) || next.twist) cue(CINEMATIC_MUSIC.scripted);
    else if (CLOSING_BEATS.includes(next.beat)) cue(CINEMATIC_MUSIC.closing);
    else cue(null);
    if (next.beat !== before) enterBeat(next.beat);
  }
  function enterBeat(beat) {
    if (beat === 'report') showReport();
    if (beat === 'paper') {
      cardEl?.classList.remove('visible');
      showPaper();
    }
    if (beat === 'chapter') {
      paperEl?.classList.remove('visible');
      const image = chapterPlate();
      const data = careerChapterCardData('ch1', {title: STRINGS.cards.ch1End});
      if (image) data.image = image;
      chapterCard = showTitleCard(data, {duration: TIMING.chapter * 1000});
    }
    if (beat === 'done') finish();
  }

  // ── closing: report card, K1 paper, chapter card ──────────────────────
  function readingRow(item) {
    const row = element('li');
    row.dataset.missing = String(!item.done);
    const value = item.done ? item.reading : STRINGS.report.missing;
    row.append(element('span', '', item.label), element('span', '', value));
    return row;
  }
  function photoFigure(item) {
    const figure = element('figure');
    const src = shots.get(item.id);
    if (src) {
      const img = element('img');
      img.src = src;
      img.alt = item.label;
      figure.append(img);
    } else {
      figure.append(element('i'));
    }
    figure.append(element('figcaption', '', item.label));
    return figure;
  }
  function section(title, body) {
    const block = element('div');
    block.append(element('h3', '', title), body);
    return block;
  }
  function showReport() {
    const items = careerSnapshot()?.items || [];
    const outcome = pendingReport?.outcome || null;
    const card = element('section', 'chapter1-report');
    card.setAttribute('role', 'dialog');
    const header = element('header');
    const place = `${pendingReport?.contract?.title || ''} · ${STRINGS.locations[missionId][0]}`;
    header.append(element('h2', '', STRINGS.report.title), element('small', '', place));
    const photos = element('div', 'chapter1-photos');
    const readings = element('ul', 'chapter1-readings');
    for (const item of items) {
      const pictured = item.kind === 'photo' || item.kind === 'measure';
      if (pictured && (item.done || item.required)) photos.append(photoFigure(item));
      if (item.reading || (item.kind === 'measure' && item.required)) readings.append(readingRow(item));
    }
    const medal = outcome?.success === false ? 'none' : outcome?.medal || 'bronze';
    const badge = element('div', 'chapter1-medal', STRINGS.medals[medal]);
    badge.dataset.medal = medal;
    const comment = medalLine(missionId, outcome);
    const quote = element('blockquote');
    quote.append(document.createTextNode(lineText(comment)), element('cite', '', speakerName(comment)));
    const verdict = element('div', 'chapter1-verdict');
    verdict.append(badge, quote);
    card.append(header, section(STRINGS.report.photos, photos));
    if (readings.children.length) card.append(section(STRINGS.report.readings, readings));
    card.append(verdict, element('footer', '', STRINGS.report.continue));
    cardEl = card;
    stage.root.append(card);
    requestAnimationFrame(function reveal() {
      card.classList.add('visible');
    });
    report.card = {photos: photos.children.length, thumbs: shots.size, readings: readings.children.length, medal,
      comment};
    globalThis.setTimeout(function armSkip() {
      globalThis.addEventListener('keydown', skipClosing, {once: true});
    }, 1500);
  }
  function skipClosing() {
    if (view && CLOSING_BEATS.includes(view.beat)) apply(director.skip(clock));
  }
  // One carbon set of the shore-desk receipt: header, then label/value rows the crew filled in.
  function sheet(part, note, time) {
    const node = element('div', 'chapter1-sheet');
    const head = element('div', 'chapter1-sheet-head');
    head.append(element('b', '', STRINGS.paper.title), element('span', '', part));
    const rows = element('dl', 'chapter1-sheet-rows');
    const counts = {photos: report.card?.photos ?? 0, readings: report.card?.readings ?? 0};
    const files = STRINGS.paper.filesValue.replace(/\{(\w+)\}/g, function fill(match, key) {
      return key in counts ? String(counts[key]) : match;
    });
    const fields = [[STRINGS.paper.job, pendingReport?.contract?.title || ''],
      [STRINGS.paper.site, STRINGS.locations[missionId][0]], [STRINGS.paper.files, files],
      [STRINGS.paper.sent, time], [STRINGS.paper.note, note]];
    for (const [label, value] of fields) rows.append(element('dt', '', label), element('dd', '', value));
    node.append(head, rows);
    return node;
  }
  function showPaper() {
    const paper = element('div', 'chapter1-paper');
    const sheets = element('div', 'chapter1-sheets');
    const time = new Date().toTimeString().slice(0, 5);
    const copy = sheet(STRINGS.paper.copy, STRINGS.paper.noteCopy, time);
    copy.append(element('div', 'chapter1-ink', STRINGS.paper.stamp));
    sheets.append(sheet(STRINGS.paper.receipt, STRINGS.paper.noteOriginal, time), copy);
    paper.append(sheets, element('div', 'chapter1-link', STRINGS.paper.line),
      element('div', 'chapter1-desk', STRINGS.paper.window));
    paper.dataset.shot = '0';
    paperEl = paper;
    stage.root.insertBefore(paper, stage.radio);
    requestAnimationFrame(function reveal() {
      paper.classList.add('visible');
    });
  }
  function finish() {
    holdWorld(null);
    look.release();
    cue(null);
    queue = [];
    voice.stop?.();
    stage?.radio.classList.remove('speaking');
    cardEl?.remove();
    paperEl?.remove();
    chapterCard?.dismiss?.();
    pinSonar(false);
    stage?.body.classList.remove('cold-open', 'cold-open-cinematic', 'chapter1');
    if (stage) stage.root.hidden = true;
    reportShown = true;
    report.done = true;
    if (cineMode) setCam?.('onboard');
    cineMode = false;
    pendingReport?.show?.();
  }

  // ── loop ──────────────────────────────────────────────────────────────
  function update(s, w) {
    if (w) world = w;
    else if (getWorld) world = getWorld() || world;
    state = s;
    if (view && !view.ended && view.beat !== 'waiting') midJob(s);
    noteRelock(s);
  }
  function shot() {
    if (!camera || !rovG) return;
    if (view.beat === 'establish') establishingShot(camera, rovG, easeInOut(view.elapsed / TIMING.establish));
    if (view.beat === 'report') establishingShot(camera, rovG, 0.2 + 0.3 * easeInOut(view.elapsed / TIMING.report));
  }
  function frame(dt = 0) {
    if (view?.ended) return;
    const wall = performance.now() / 1000;
    const since = lastFrameAt === null ? dt : wall - lastFrameAt;
    lastFrameAt = wall;
    clock += Math.max(0, Math.min(CLOCK_STEP_MAX_S, since));
    if (missionId === 'c1_hull_fouling') trackDrift(state);
    apply(director.step(clock, telemetry(state)));
    if (!stage || view.beat === 'waiting' || view.ended) return;
    if (view.hideAids) {
      for (const object of hidden) {
        if (object) object.visible = false;
      }
      plain?.();
    }
    if (paperEl && view.paper !== null) paperEl.dataset.shot = String(view.paper);
    stampFor(careerSnapshot());
    updateRadio();
    renderMeter();
    shot();
  }
  function controlsBlocked() {
    return !!view && BLOCKING_BEATS.includes(view.beat);
  }
  activeChapter1 = {
    update,
    frame,
    controlsBlocked,
    get active() {
      return !view?.ended;
    },
  };
  return activeChapter1;
}
