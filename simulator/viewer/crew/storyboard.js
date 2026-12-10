// Storyboard shots for deck crew. A shot names each person, where they stand, and which action
// they play. The camera helper keeps a face from filling the frame: these models are built to read
// at a few metres, and a close-up of the face is intentionally out of range.
//
// Pure data. No DOM and no three.js, so node tests load this file directly.

import {CREW_ACTIONS} from './actions.js';

export const FACE_MIN_METRES = 1.65;
export const FACE_MAX_FRACTION = 0.16;
export const HEAD_RADIUS_M = 0.11;

function fail(source, message) {
  throw new Error(`${source}: ${message}`);
}

function finiteTriple(value, source, label) {
  if (!Array.isArray(value) || value.length !== 3 || value.some((item) => !Number.isFinite(item))) {
    fail(source, `${label} must be three finite numbers`);
  }
}

/** Throw unless `shot` can place a cast. Returns the same object. */
export function validateCrewShot(shot, source = 'shot') {
  if (!shot || typeof shot !== 'object') fail(source, 'shot must be an object');
  if (typeof shot.id !== 'string' || shot.id.length === 0) fail(source, 'shot needs an id');
  if (!Array.isArray(shot.cast) || shot.cast.length === 0) fail(source, 'cast must list at least one person');
  const seen = new Set();
  for (const member of shot.cast) {
    if (!member || typeof member.id !== 'string' || member.id.length === 0) fail(source, 'cast member needs an id');
    if (seen.has(member.id)) fail(source, `duplicate cast id ${member.id}`);
    seen.add(member.id);
    if (!CREW_ACTIONS.includes(member.action)) fail(source, `unknown action ${member.action}`);
    finiteTriple(member.at, source, `${member.id} at`);
    if (!Number.isFinite(member.yaw)) fail(source, `${member.id} yaw must be finite`);
  }
  if (shot.camera) {
    finiteTriple(shot.camera.position, source, 'camera position');
    finiteTriple(shot.camera.look, source, 'camera look');
    if (shot.camera.fov != null && !(shot.camera.fov >= 10 && shot.camera.fov <= 90)) {
      fail(source, 'camera fov out of range');
    }
  }
  return shot;
}

/** Validate a storyboard document `{shots: [...]}` and return the shot list. */
export function validateCrewStoryboard(data, source = 'storyboard') {
  if (!data || !Array.isArray(data.shots) || data.shots.length === 0) fail(source, 'shots must be a non-empty list');
  const ids = new Set();
  for (const shot of data.shots) {
    validateCrewShot(shot, shot && shot.id ? shot.id : source);
    if (ids.has(shot.id)) fail(source, `duplicate shot id ${shot.id}`);
    ids.add(shot.id);
  }
  return data.shots;
}

function sub(a, b) {
  return [a[0] - b[0], a[1] - b[1], a[2] - b[2]];
}

function length(v) {
  return Math.hypot(v[0], v[1], v[2]);
}

function dot(a, b) {
  return a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
}

function scale(v, k) {
  return [v[0] * k, v[1] * k, v[2] * k];
}

function add(a, b) {
  return [a[0] + b[0], a[1] + b[1], a[2] + b[2]];
}

/**
 * Move the camera back along its view axis when a head near the centre of the frame is too close
 * or too large. Vehicle inspections that merely pass a person at the edge of frame stay put.
 * `position`, `look` and each head are `[x, y, z]` metres. `fovDeg` is the vertical field of view.
 */
export function avoidFaceCloseup(position, look, heads, fovDeg = 46) {
  const pos = position.slice();
  const target = look.slice();
  const fov = fovDeg * Math.PI / 180;
  const need = Math.max(FACE_MIN_METRES, HEAD_RADIUS_M / Math.tan((FACE_MAX_FRACTION * fov) / 2));
  let moved = false;
  for (let step = 0; step < 6; step += 1) {
    let worst = null;
    const view = sub(target, pos);
    const viewLength = length(view) || 1;
    for (const head of heads) {
      const toHead = sub(head, pos);
      const dist = length(toHead);
      if (dist < 1e-4) continue;
      const aligned = dot(toHead, view) / (dist * viewLength);
      const centered = aligned > Math.cos(fov * 0.28);
      const fraction = (2 * Math.atan(HEAD_RADIUS_M / dist)) / fov;
      if (centered && (dist < FACE_MIN_METRES || fraction > FACE_MAX_FRACTION)) {
        if (!worst || dist < worst) worst = dist;
      }
    }
    if (worst == null) break;
    const away = sub(pos, target);
    const awayLength = length(away) || 1;
    const push = Math.max(0.12, need - worst + 0.05);
    const stepped = add(pos, scale(away, push / awayLength));
    pos[0] = stepped[0];
    pos[1] = stepped[1];
    pos[2] = stepped[2];
    moved = true;
  }
  return {position: pos, look: target, moved};
}
