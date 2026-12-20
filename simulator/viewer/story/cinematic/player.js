// Modal, presentation-only storyboard player. One clock owns the 3D picture (stage3d.js), the 2D overlays
// (frame.js), captions and sound. The WebGL canvas stays off-screen; each frame is composed into one visible
// 1600 x 900 canvas, so a film looks the same here as in the review capture.
import {createCinematicLook} from '../cutscene_look.js';
import {installAudio} from '../../audio/engine.js';
import {installMusic} from '../../audio/music.js';
import {createFrameGate} from '../../prefs/display.js';
import {createDevices} from '../../input/devices.js';
import {boardWords, drawFrame, filmDuration, HEIGHT, shotAt, WIDTH} from './frame.js';
import {createShearTrack} from './shear_audio.js';
import {createFilmStage} from './stage3d.js';
import {loadBoard} from './board.js';
import {STRINGS} from './copy.js';

const QUALITIES = ['performance', 'low', 'medium', 'high', 'ultra'];
const AMBIENT_LEVEL = 0.045;
const HOLD_TO_SKIP_MS = 800;

// The player's render quality: the game's own setting (URL, then the stored choice); automatic means medium.
export function filmQuality() {
  const search = new URLSearchParams(globalThis.location?.search || '');
  if (search.has('safe')) return 'low';
  let mode = search.get('quality');
  try {
    mode = mode || globalThis.localStorage?.getItem('rov.quality');
  } catch {
    mode = null;
  }
  return QUALITIES.includes(mode) ? mode : 'medium';
}

function buildDialog(id, title) {
  const dialog = document.createElement('dialog');
  dialog.id = 'cinematicPlayer';
  dialog.dataset.film = id;
  dialog.setAttribute('aria-label', title || STRINGS[id] || STRINGS.harbor);
  dialog.style.cssText = 'position:fixed;inset:0;margin:0;padding:0;width:100vw;height:100vh;max-width:none;'
    + 'max-height:none;border:0;background:#000;color:white;overflow:hidden;';
  const canvas = document.createElement('canvas');
  canvas.width = WIDTH;
  canvas.height = HEIGHT;
  canvas.setAttribute('role', 'img');
  canvas.setAttribute('aria-label', STRINGS.loading);
  canvas.style.cssText = 'width:100%;height:100%;object-fit:contain;display:block';
  const controls = document.createElement('div');
  controls.style.cssText = 'position:absolute;bottom:1%;right:4%;display:flex;gap:1em';
  const pause = document.createElement('button');
  const skip = document.createElement('button');
  pause.textContent = STRINGS.pause;
  skip.textContent = STRINGS.skip;
  skip.id = 'cinematicSkip';
  controls.append(pause, skip);
  dialog.append(canvas, controls);
  return {dialog, canvas, pause, skip};
}

function drawLoading(ctx) {
  ctx.fillStyle = '#000';
  ctx.fillRect(0, 0, WIDTH, HEIGHT);
  ctx.fillStyle = 'rgba(234, 244, 247, 0.6)';
  ctx.font = '500 22px Inter, "Noto Sans TC", system-ui, sans-serif';
  ctx.textAlign = 'center';
  ctx.fillText(STRINGS.loading, WIDTH / 2, HEIGHT / 2);
  ctx.textAlign = 'left';
}

function shotLabel(shot, words) {
  const keys = [shot.card?.location, shot.card?.date, shot.news?.headline, shot.map?.title,
    shot.subtitle?.speaker, shot.subtitle?.line, shot.phone?.from, shot.phone?.text, shot.sheet?.title,
    shot.sheet?.note];
  return keys.filter(Boolean).map(key => words[key]).filter(Boolean).join(' · ');
}

/**
 * Plays storyboard `id` full screen. `variant` picks the log-book page ('photo' or 'unchecked'); `quality`
 * overrides the game's render quality. `board` plays a board built in code instead of loading `id`.json, with
 * `title` as its accessible name; `onShot(index, shot)` hears each cut. Returns a function that ends the film early.
 */
export function playBoard(id, {onEnd, signal, menu = false, variant = 'photo', quality = filmQuality(),
  board: given = null, title = '', onShot = null} = {}) {
  const abort = new AbortController();
  const {dialog, canvas, pause, skip} = buildDialog(id, title);
  const ctx = canvas.getContext('2d');
  document.body.append(dialog);
  dialog.showModal();
  drawLoading(ctx);
  const look = createCinematicLook();
  look.set(true);
  const engine = installAudio();
  const devices = createDevices({});
  const skipFrame = createFrameGate();
  const music = installMusic({engine});
  let ambience;
  let shear = null;
  let shearStart = null;
  let frame;
  let paused = false;
  let elapsed = 0;
  let previous;
  let holdStart = null;
  let current = -1;
  let board;
  let stage = null;
  let duration;
  function sound(shot) {
    shear?.stop();
    shearStart = shot?.set === 'shear' ? elapsed - shotAt(board, elapsed).t : null;
    if (ambience) {
      ambience.source.stop();
      for (const node of Object.values(ambience)) node.disconnect();
      ambience = null;
    }
    music.cue(shot?.cue);
    if (!shot?.cue) music.setScreen(null);
    if (shot?.ambient && engine.buses?.environment) ambience = engine.noiseLayer(AMBIENT_LEVEL, shot.ambient);
  }
  function releaseStage() {
    try {
      stage?.dispose();
    } catch (error) {
      console.warn('[cinematic] stage dispose failed', error);
    }
    stage = null;
  }
  function finish() {
    if (abort.signal.aborted) return;
    abort.abort();
    cancelAnimationFrame(frame);
    releaseStage();
    look.release();
    sound(null);
    shear = null;
    music.pauseCue(false);
    if (menu) music.setScreen('training');
    dialog.close();
    dialog.remove();
    onEnd?.();
  }
  function toggle() {
    paused = !paused;
    previous = performance.now();
    pause.textContent = paused ? STRINGS.resume : STRINGS.pause;
    music.pauseCue(paused);
    if (paused) shear?.stop();
    if (ambience) ambience.level.gain.value = paused ? 0 : AMBIENT_LEVEL;
  }
  function tick(now) {
    try {
      advance(now);
    } catch (error) {
      console.error(error);
      finish();
    }
  }
  function compose() {
    const render = stage ? stage.render : null;
    const {shot, index} = drawFrame(ctx, board, elapsed, {render, images: stage?.images, variant});
    if (index === current) return;
    current = index;
    dialog.dataset.shot = String(index);
    canvas.setAttribute('aria-label', shotLabel(shot, boardWords(board)) || title || STRINGS[id] || '');
    sound(shot);
    onShot?.(index, shot);
    if (paused && ambience) ambience.level.gain.value = 0;
  }
  function advance(now) {
    const dt = (now - (previous ?? now)) / 1000;
    previous = now;
    const circle = devices.poll().snapshot?.buttons[1] > 0.5;
    holdStart = circle ? (holdStart ?? now) : null;
    if (!paused) elapsed += Math.min(dt, 1);
    if ((circle && now - holdStart >= HOLD_TO_SKIP_MS) || elapsed >= duration) return finish();
    if ((!paused && !skipFrame(now)) || current < 0) compose();
    if (!paused && shearStart !== null) shear.sync(elapsed - shearStart);
    frame = requestAnimationFrame(tick);
  }
  skip.onclick = finish;
  pause.onclick = toggle;
  dialog.oncancel = function cancel(event) {
    event.preventDefault();
    finish();
  };
  window.addEventListener('keydown', function key(event) {
    if (!['Escape', 'Space'].includes(event.code)) return;
    event.preventDefault();
    event.stopImmediatePropagation();
    if (event.repeat) return;
    if (event.code === 'Escape') finish();
    else toggle();
  }, {capture: true, signal: abort.signal});
  signal?.addEventListener('abort', finish, {once: true, signal: abort.signal});
  window.addEventListener('pagehide', finish, {once: true, signal: abort.signal});
  async function prepare() {
    board = given || await loadBoard(id, abort.signal);
    duration = filmDuration(board);
    if (board.shots.some(shot => shot.set === 'shear')) shear = createShearTrack(engine);
    try {
      stage = await createFilmStage(board, {quality});
    } catch (error) {
      // Without WebGL the film still plays its cards, news, chart and subtitles over black.
      console.warn('[cinematic] 3D stage unavailable', error);
      stage = null;
    }
    if (abort.signal.aborted) releaseStage();
  }
  prepare().then(function start() {
    if (abort.signal.aborted) return;
    previous = undefined;
    frame = requestAnimationFrame(tick);
  }).catch(function unavailable(error) {
    if (!abort.signal.aborted) console.error(error);
    finish();
  });
  return finish;
}
