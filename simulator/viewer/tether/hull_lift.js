// Draws the cable over its own vehicle as that is drawn. The host lays it on a rounded slab (qysim/tether_hull.py).
// Floats with square shoulders, ducts beside them, or a handle on the back stand some centimetres out of the slab, and
// a cable that hangs over the side would run through them. The model says where: `cable_rest` on its tether_outlet node
// lists boxes [half width, top, aft end, fore end], in metres from that node. A model without that node has them on its
// root (vehicle_models.js), in metres from there. A fifth number is the half width of a gap between the floats: the
// cable leaves its sleeve in there, and nothing is lifted. Past the two ends a box fades out.
//
// The stretch of cable that passes the hull is pushed out of the boxes away from the middle of the hull. A cable does
// not turn sharply over an edge, so every push is shared by the cable on both sides; what is still inside is pushed
// again. All of it depends on the place alone and has no steps in it, so the line stays steady from frame to frame.
// Presentation only; loads and contacts come from the host.
import * as THREE from 'three';
import {CLEAR_M, smooth} from './surface_lift.js';

const FADE_M = 0.12;                        // past the end of a box the cable comes back down over this length
const DEPTH_M = 0.17;                       // the middle of the hull lies this far below its back
const GAP_EDGE_M = 0.06;                    // the cable comes up onto the floats over this length beside a gap
const STEP_M = 0.0125;                      // the cable that passes the hull is pushed at points this far apart,
const ROUNDS = 4;                           // so many times,
const EVENLY = 2;                           // the first of them evenly
const SPREAD_M = 0.1;                       // each push moves so much cable on both sides with it
const MARGIN_M = 2 * SPREAD_M;              // and all of them together no more than this
const END_M = 0.08;                         // the two ends of the cable stay where they are: pushes grow from there
const SOFT_M = 0.003;                       // a point that is still inside moves out this gradually
const REACH_M = 6 * SOFT_M;                 // and higher than this over the hull it stays where it is
const FAR_M = 0.05;                         // this far off a box nothing needs to be worked out

const local = new THREE.Vector3();
const probe = new THREE.Vector3();
const chordA = new THREE.Vector3();
const chordB = new THREE.Vector3();
const before = new THREE.Vector3();
const after = new THREE.Vector3();
const cross = new THREE.Vector3();
const stretch = new THREE.Line3();
const MIDDLE = new THREE.Vector3();
const seen = {x: 0, y: 0, from: 0, under: 0, share: 0};

// The share of a push that the cable takes so many steps away from it.
const SHARES = Array.from({length: Math.ceil(SPREAD_M / STEP_M)}, function share(_, steps) {
  return (1 - (steps * STEP_M / SPREAD_M) ** 2) ** 2;
});
const ALL_SHARES = 2 * SHARES.reduce((sum, share) => sum + share) - SHARES[0];

// How square the shoulders are drawn: a higher power is sharper.
const POWER = 24;
function raised(ratio) {
  const eighth = ratio ** 2 * ratio ** 2 * ratio ** 2 * ratio ** 2;
  return eighth * eighth * eighth;
}

// How a point lies to a box: its offset from the middle of the hull, how far it is inside the drawn surface, and how
// much of that counts there. False when it is out of reach.
function measure(point, {half, top, aft, fore, gap}) {
  const beyond = Math.max(aft - point.z, point.z - fore, 0);
  const within = Math.max(gap - Math.abs(point.x), 0);
  if (beyond >= FADE_M || within >= GAP_EDGE_M) return false;
  const below = Math.max(0, top - DEPTH_M - point.y);
  if (below >= DEPTH_M || point.y > top + FAR_M || Math.abs(point.x) > half + FAR_M) return false;
  const side = Math.min(half, DEPTH_M);
  const inner = half - side;
  const x = point.x - Math.min(inner, Math.max(-inner, point.x));
  const y = Math.max(0, point.y - (top - DEPTH_M));
  const from = Math.hypot(x, y);
  if (from < 1e-6) return false;
  // From the middle to the surface in this direction, with rounded shoulders.
  const surface = from / (raised(x / side) + raised(y / DEPTH_M)) ** (1 / POWER);
  seen.x = x;
  seen.y = y;
  seen.from = from;
  seen.under = surface + CLEAR_M - from;
  seen.share = (1 - smooth(beyond / FADE_M)) * (1 - smooth(within / GAP_EDGE_M)) * (1 - smooth(below / DEPTH_M));
  return seen.under >= -REACH_M;
}

function lift(point, box) {
  if (!measure(point, box)) return false;
  const out = SOFT_M * Math.log1p(Math.exp(seen.under / SOFT_M)) * seen.share / seen.from;
  point.x += seen.x * out;
  point.y += seen.y * out;
  return true;
}

function farthest({half, top, aft, fore}) {
  return Math.hypot(half, Math.max(fore, -aft) + FADE_M, Math.max(top, 2 * DEPTH_M - top)) + REACH_M;
}

// A smooth curve through four neighbouring values, between the second and the third.
function between(a, b, c, d, t) {
  return b + t / 2 * (c - a + t * (2 * a - 5 * b + 4 * c - d + t * (3 * (b - c) + d - a)));
}

// The angle between two pieces, in rad; close enough for small ones.
function bent(a, b) {
  return cross.crossVectors(a, b).length() / Math.max(a.length() * b.length(), 1e-12);
}

// A stretch of cable that passes the hull, in the hull's own axes. Point k lies k steps of cable past `first`, counted
// from the vehicle. The hull pushes it up and aside only.
class Stretch {
  constructor() {
    this.first = 0;
    this.count = 0;
    this.at = [];                           // Vector3 per point: where the solver's nodes ask for it
    this.x = [];                            // how far the hull has pushed it
    this.y = [];
    this._turned = [];                      // the angle that the hull adds to its bends from the first point to this
    this._push = [];
    this._pushX = [];
    this._pushY = [];
    this._hold = [];                        // 1, and less near the two ends of the cable, which stay where they are
    this._from = 0;                         // the points from here up to `_to` may be inside
    this._to = 0;
  }

  // from, to: length of cable to the vehicle, in m.
  lay(path, from, to, toNode) {
    const whole = path.back[0];
    this.first = Math.max(0, Math.floor(from / STEP_M));
    this.count = Math.max(0, Math.floor(Math.min(to, whole) / STEP_M) - this.first + 1);
    while (this.at.length < this.count) this.at.push(new THREE.Vector3());
    let i = path.count - 2;
    for (let k = 0; k < this.count; k++) {
      const toGo = (this.first + k) * STEP_M;
      while (i > 0 && path.back[i] < toGo) i--;
      path.line(i, 1 - (toGo - path.back[i + 1]) / path.lengths[i], this.at[k]).applyMatrix4(toNode);
      this.x[k] = 0;
      this.y[k] = 0;
      this._hold[k] = smooth(Math.min(1, toGo / END_M, (whole - toGo) / END_M));
    }
    this._from = 0;
    this._to = this.count;
    return this;
  }

  /**
   * Pushes the points that are inside the boxes out of them, and the cable beside them with them: evened out over the
   * pushes nearby, or, at the end, as much as the strongest one asks for. False when all of it is outside.
   */
  push(boxes, evenly) {
    const {at, x, y, _push, _pushX, _pushY, _hold, count} = this;
    let first = Infinity;
    let last = -1;
    for (let k = this._from; k < this._to; k++) {
      let outX = 0;
      let outY = 0;
      let most = 0;
      local.copy(at[k]);
      local.x += x[k];
      local.y += y[k];
      for (const box of boxes) {
        const out = measure(local, box) ? seen.under * seen.share : 0;
        if (out <= most) continue;
        most = out;
        outX = seen.x * out / seen.from;
        outY = seen.y * out / seen.from;
      }
      const asks = _hold[k] ** 3;                       // next to an end it cannot follow, and asks for little
      _push[k] = most * asks;
      _pushX[k] = outX * asks;
      _pushY[k] = outY * asks;
      if (!most) continue;
      first = Math.min(first, k);
      last = k;
    }
    if (last < 0) return false;
    this._from = Math.max(0, first - SHARES.length + 1);
    this._to = Math.min(count, last + SHARES.length);
    for (let k = this._from; k < this._to; k++) {
      let sumX = 0;
      let sumY = 0;
      let most = 0;
      const end = Math.min(last, k + SHARES.length - 1);
      for (let j = Math.max(first, k - SHARES.length + 1); j <= end; j++) {
        const share = SHARES[Math.abs(j - k)];
        sumX += _pushX[j] * share;
        sumY += _pushY[j] * share;
        most = Math.max(most, _push[j] * share);
      }
      if (!most) continue;
      // Pushes to opposite sides cancel each other out.
      const whole = evenly ? ALL_SHARES : Math.max(1, Math.hypot(sumX, sumY) / most);
      x[k] += sumX / whole * _hold[k];
      y[k] += sumY / whole * _hold[k];
    }
    return true;
  }

  /** How far the hull pushes the cable at that place, as a vector in the hull's axes. False past its ends. */
  pushed(toGo, out) {
    const along = toGo / STEP_M - this.first;
    if (along < 0 || along >= this.count - 1) return false;
    const k = Math.floor(along);
    const {x, y} = this;
    const less = Math.max(0, k - 1);
    const more = Math.min(this.count - 1, k + 2);
    out.x = between(x[less], x[k], x[k + 1], x[more], along - k);
    out.y = between(y[less], y[k], y[k + 1], y[more], along - k);
    out.z = 0;
    return true;
  }

  /** Call it after the last push(). */
  measureTurns() {
    const {at, _turned, count} = this;
    _turned[0] = 0;
    before.set(0, 0, 0);
    for (let k = 1; k < count; k++) {
      after.set(this.x[k] - this.x[k - 1], this.y[k] - this.y[k - 1], 0);
      let more = 0;
      if (k > 1) {
        chordA.subVectors(at[k - 1], at[k - 2]);
        chordB.subVectors(at[k], at[k - 1]);
        const bare = bent(chordA, chordB);
        more = Math.max(0, bent(chordA.add(before), chordB.add(after)) - bare);
      }
      _turned[k] = _turned[k - 1] + more;
      before.copy(after);
    }
  }

  /** The angle that the hull adds to its bends up to that place, in rad. */
  turned(toGo) {
    const along = Math.min(this.count - 1, Math.max(0, toGo / STEP_M - this.first));
    const k = Math.min(this.count - 2, Math.floor(along));
    return k < 0 ? 0 : this._turned[k] + (along - k) * (this._turned[k + 1] - this._turned[k]);
  }
}

export class HullLift {
  /** For the node of a model that carries the boxes; null when its hull needs none. */
  static of(node) {
    return node?.userData.cable_rest ? new HullLift(node) : null;
  }

  constructor(node) {
    this.node = node;
    this._boxes = node.userData.cable_rest.map(([half, top, aft, fore, gap = 0]) => ({half, top, aft, fore, gap}));
    this._reach = Math.max(...this._boxes.map(farthest));
    this._toNode = new THREE.Matrix4();
    this._stretches = [];
    this._laid = 0;
  }

  /** It can stand in for a SurfaceLift without sleeves. */
  get hull() {
    return this;
  }

  /** Takes over the vehicle's present attitude. Call it before the others. */
  watch() {
    this.node.updateWorldMatrix(true, false);           // the cable is laid before the frame is drawn
    this._toNode.copy(this.node.matrixWorld).invert();
    return this;
  }

  // Does the cable between these two points pass near the hull?
  _near(a, b) {
    stretch.set(a, b).applyMatrix4(this._toNode);
    return stretch.closestPointToPoint(MIDDLE, true, local).length() < this._reach;
  }

  /** Pushes the cable of a DrawnPath out of the hull. raise() and turned() then apply to that path. */
  follow(path) {
    this._laid = 0;
    let from = 0;
    let to = -1;
    for (let i = path.count - 2; i >= 0; i--) {         // from the vehicle outwards
      if (!this._near(path.points[i], path.points[i + 1])) continue;
      if (to < 0 || path.back[i + 1] > to + 2 * MARGIN_M) {
        this._lay(path, from, to);
        from = path.back[i + 1];
      }
      to = path.back[i];
    }
    this._lay(path, from, to);
  }

  _lay(path, from, to) {
    if (to < 0) return;
    const laid = this._stretches[this._laid] ??= new Stretch();
    laid.lay(path, from - MARGIN_M, to + MARGIN_M, this._toNode);
    let pushed = false;
    for (let round = 0; round < ROUNDS && laid.push(this._boxes, round < EVENLY); round++) pushed = true;
    if (!pushed) return;
    laid.measureTurns();
    this._laid++;
  }

  /** Moves a point of that path with the cable round it. toGo: length of cable from there to the vehicle, in m. */
  raise(point, toGo) {
    for (let k = 0; k < this._laid; k++) {
      if (!this._stretches[k].pushed(toGo, probe)) continue;
      return point.applyMatrix4(this._toNode).add(probe).applyMatrix4(this.node.matrixWorld);
    }
    return point;
  }

  /** The angle that the hull adds to the bends of the cable between the vehicle and that place, in rad. */
  turned(toGo) {
    let sum = 0;
    for (let k = 0; k < this._laid; k++) sum += this._stretches[k].turned(toGo);
    return sum;
  }

  /** Moves the point onto the drawn hull where it would lie inside it. Returns the point. */
  apply(point) {
    local.copy(point).applyMatrix4(this._toNode);
    let moved = false;
    for (const box of this._boxes) moved = lift(local, box) || moved;
    return moved ? point.copy(local).applyMatrix4(this.node.matrixWorld) : point;
  }
}
