// Physical, shutter-time photo checks for multi-point inspection briefs. Distances in NED metres.
// The camera in inspectObservation includes the vehicle's actual lens mount and the capture aspect ratio.
import { obstacleDistance } from '../structure_sdf.js';

const RAD = Math.PI / 180;
// Fictional review tolerances. Match the central subject separately from peripheral reference features.
const CENTRE_DEG = 12;
const FRAME_LIMIT = 0.94;

function finiteVector(value, size) {
  return Array.isArray(value) && value.length === size && value.every(Number.isFinite);
}

// Scripted dives can supply only the body's Euler angles. Pitch up is positive in NED.
function fromEuler([roll = 0, pitch = 0, yaw = 0] = []) {
  const [cr, cp, cy] = [roll, pitch, yaw].map(angle => Math.cos(angle * RAD / 2));
  const [sr, sp, sy] = [roll, pitch, yaw].map(angle => Math.sin(angle * RAD / 2));
  return [
    cr * cp * cy + sr * sp * sy,
    sr * cp * cy - cr * sp * sy,
    cr * sp * cy + sr * cp * sy,
    cr * cp * sy - sr * sp * cy,
  ];
}

// Transpose of the body-to-world rotation. Local axes are forward, right and down.
function project([n, e, d], [w, x, y, z]) {
  return [
    n * (1 - 2 * (y * y + z * z)) + 2 * e * (x * y + w * z) + 2 * d * (x * z - w * y),
    2 * n * (x * y - w * z) + e * (1 - 2 * (x * x + z * z)) + 2 * d * (y * z + w * x),
    2 * n * (x * z + w * y) + 2 * e * (y * z - w * x) + d * (1 - 2 * (x * x + y * y)),
  ];
}

// The samples are on or inside their subject. March the ray against *other* physical shapes, so a leg
// can hide the far-side anode or a rock the case. This runs only at the shutter, never in the render loop.
function blocked(pos, point, delta, distance, obstacles) {
  for (const obstacle of obstacles) {
    if (obstacleDistance(point, obstacle) <= 0.005) continue;
    let step = obstacleDistance(pos, obstacle);
    while (step < distance) {
      const sample = pos.map((value, index) => value + delta[index] * step / distance);
      const clearance = obstacleDistance(sample, obstacle);
      if (clearance <= 0.002) return true;
      step += clearance;
    }
  }
  return false;
}

export function checkFrame(target, frame, state, { camera, obstacles = [], range }) {
  const { pos, q, fov, aspect } = camera || {
    pos: state.pos, q: state.q || fromEuler(state.euler), fov: 70, aspect: 16 / 9,
  };
  const missed = { ok: false, reason: 'offFrame' };
  if (!finiteVector(pos, 3) || !finiteVector(q, 4) || Math.abs(Math.hypot(...q) - 1) > 0.01) return missed;
  if (!(fov > 0 && fov < 180 && aspect > 0 && Number.isFinite(aspect))) return missed;
  const vertical = Math.tan(fov * RAD / 2);
  let angle = 0;
  for (const point of [target, ...frame]) {
    const delta = point.map((value, index) => value - pos[index]);
    const distance = Math.hypot(...delta);
    if (!(distance <= range)) return { ok: false, reason: 'murky' };
    const [forward, right, down] = project(delta, q);
    if (forward <= 0.05) return missed;
    const extent = Math.max(Math.abs(right) / aspect, Math.abs(down)) / (forward * vertical);
    // The assigned subject belongs near the centre. Leave a small margin around the reference features.
    if (point === target) {
      angle = Math.atan2(Math.hypot(right, down), forward) / RAD;
      if (angle > CENTRE_DEG) return missed;
    }
    if (extent > FRAME_LIMIT) return missed;
    if (blocked(pos, point, delta, distance, obstacles)) return { ok: false, reason: 'obscured' };
  }
  return { ok: true, reason: '', yaw: angle };
}
