// The line drawn through the solver's cable nodes.
//
// A cable bends for two reasons, and they look different. Current and weight act along its whole length and bow it
// evenly: neighbouring nodes then share the same curvature, and the pieces between them are drawn as arcs. An edge or
// a clamp bends it in one place: there the cable takes the shape of a stiff line under tension, y'''' = (T / EI) y'',
// straight up to about sqrt(EI / T) from the node. A plain spline through the same nodes swings out beside every
// loaded corner, and straight chords show a kink at every node. The two pieces at a node share what bend is left in
// proportion to their stiffness, so the line has no kink. The ends can be given a direction: the sleeve on the hull,
// the lead over the stern.
//
// Every node gets a ring of the tube, so the drawn cable never cuts a corner off, and the other rings go where the
// cable would show its corners most: in the bends, and in those near the eye. Where a structure is drawn thicker than
// it collides, the line is lifted onto it (surface_lift.js). Where the vehicle itself is, the whole stretch of cable
// round the place is raised with it (hull_lift.js).
// Presentation only; loads and contacts come from the host.
import * as THREE from 'three';
import {CABLE_EI, CLAMP_BEND_M} from './jacket.js';

const LEAST_PULL_N = 0.05;                  // a slack cable still has some pull from its weight and drag
const STEEPEST = 60;                        // beyond this many bend lengths a piece is simply straight in between
const LEAST_TURN = 0.003;                   // a straight piece is treated as turning by this angle (rad)
const NEAREST_EYE_M = 0.2;                  // the lens dissolves the cable from here on (cable.js)

const chordA = new THREE.Vector3();
const chordB = new THREE.Vector3();
const span = new THREE.Line3();

/** Stiffness of a piece against turning at its end, for length / bend length `sigma` (3 / L when slack). */
function turningStiffness(sigma, length) {
  if (sigma < 0.05) return 3 / length;
  const th = Math.tanh(sigma);
  return sigma * sigma * th / (sigma - th) / length;
}

/** Deflection at t of a unit piece that leaves its start at slope 1 and is held straight at its end. */
export function bendShape(t, sigma) {
  if (sigma < 0.3) return t * (1 - t) * (1 - t);
  const far = Math.exp(-sigma);
  const p = 1 - far - sigma;
  const q = 1 - far - sigma * far;
  const scale = 1 / (p * p - q * q);
  const near = p * scale;
  const other = q * scale;
  return -near - other * far + (1 - far) * (near - other) * t + near * Math.exp(-sigma * t)
    + other * Math.exp(-sigma * (1 - t));
}

function grow(list, count) {
  while (list.length < count) list.push(new THREE.Vector3());
}

// The curvature two neighbours have in common: the smaller one, and none if they bend at right angles or apart.
function shared(a, b, out) {
  const la = a.length();
  const lb = b.length();
  const same = a.dot(b);
  if (same <= 0) return out.set(0, 0, 0);
  const least = Math.min(la, lb) * Math.min(1, 2 * same / (la * lb));
  out.copy(a).divideScalar(la).addScaledVector(b, 1 / lb);
  return out.multiplyScalar(least / out.length());
}

export class DrawnPath {
  constructor() {
    this.count = 0;                         // nodes
    this.points = [];
    this.tangents = [];                     // per node
    this.arcs = [];                         // per piece: curvature vector shared by its two nodes
    this.lengths = [];
    this.back = [];                         // per node: length of cable from there to the vehicle
    this.sigmas = [];
    this.bends = [];                        // per half piece: angle turned near the node
    this.raised = [];                       // per half piece: angle turned because the hull raises it
    this.lift = null;                       // SurfaceLift or null
    this.eye = null;                        // where the picture is taken from, or null
    this._curvature = [];
  }

  /**
   * points: Vector3 per node, spool to vehicle. pull(i): tension in N at node i.
   * start, end: optional unit directions along the cable (towards the vehicle) at its two ends.
   * lift: optional SurfaceLift for the parts of the site drawn thicker than they collide. The two ends stay put.
   * eye: optional Vector3 the cable is seen from.
   */
  set(points, {pull = null, start = null, end = null, ei = CABLE_EI, lift = null, eye = null} = {}) {
    const n = points.length;
    this.count = n;
    this.eye = eye;
    this.lift = lift?.watch(points) ?? null;
    this.points = points;
    if (n < 2) return this;
    grow(this.tangents, n);
    grow(this.arcs, n);
    grow(this._curvature, n);
    for (let i = 0; i < n - 1; i++) {
      const length = Math.max(this.points[i].distanceTo(this.points[i + 1]), 1e-6);
      const tension = Math.max(LEAST_PULL_N, pull ? (pull(i) + pull(i + 1)) / 2 : 0);
      this.lengths[i] = length;
      this.sigmas[i] = Math.min(STEEPEST, length * Math.sqrt(tension / ei));
    }
    if (end) this.sigmas[n - 2] = Math.min(this.sigmas[n - 2], this.lengths[n - 2] / CLAMP_BEND_M);
    this._bow();
    for (let i = 0; i < n; i++) this._tangent(i, start, end);
    for (let i = 0; i < n - 1; i++) {
      this.bends[2 * i] = this._arcEnd(i, 0, chordA).angleTo(this.tangents[i]);
      this.bends[2 * i + 1] = this._arcEnd(i, 1, chordA).angleTo(this.tangents[i + 1]);
    }
    this._overTheHull();
    return this;
  }

  _overTheHull() {
    const {back, count, lengths, raised} = this;
    back[count - 1] = 0;
    for (let i = count - 2; i >= 0; i--) back[i] = back[i + 1] + lengths[i];
    const hull = this.lift?.hull;
    hull?.follow(this);
    for (let half = 0; half < 2 * (count - 1); half++) {
      const i = half >> 1;
      raised[half] = hull ? this._bentByHull(half, 0.5) : 0;
    }
  }

  // The angle by which the hull bends piece i between the node of a half piece and a fraction t of the piece from it.
  _bentByHull(half, t) {
    const i = half >> 1;
    const node = half % 2;
    const {hull} = this.lift;
    return Math.abs(hull.turned(this.toGo(i, node)) - hull.turned(this.toGo(i, Math.abs(node - t))));
  }

  /** Length of cable from the point a fraction t along piece i to the vehicle, in m. */
  toGo(i, t) {
    return this.back[i + 1] + (1 - t) * this.lengths[i];
  }

  /**
   * The cable of a host packet, whose tension is taken to run evenly from spool to vehicle.
   * into: unit direction in which it enters the hull, or null. A severed cable ends free. lift, eye: see set().
   */
  trace(points, tether, into = null, {lift = null, eye = null} = {}) {
    const spool = tether?.tension_spool || 0;
    const vehicle = tether?.tension_rov || 0;
    const last = Math.max(1, points.length - 1);
    return this.set(points, {
      pull: i => spool + (vehicle - spool) * i / last,
      end: tether?.broken ? null : into,
      lift, eye,
    });
  }

  // Even bowing of every piece.
  _bow() {
    const {count, lengths, arcs, _curvature: k} = this;
    for (let i = 1; i < count - 1; i++) {
      this._chord(i - 1, chordA);
      this._chord(i, k[i]).sub(chordA).multiplyScalar(2 / (lengths[i - 1] + lengths[i]));
    }
    for (let i = 1; i < count - 2; i++) shared(k[i], k[i + 1], arcs[i]);
    if (count < 4) {
      for (let i = 0; i < count - 1; i++) arcs[i].set(0, 0, 0);
      return;
    }
    arcs[0].copy(arcs[1]);
    arcs[count - 2].copy(arcs[count - 3]);
  }

  // Direction of piece i at its start (0) or end (1), before any concentrated bend; not normalised.
  _arcEnd(i, which, out) {
    return this._chord(i, out).addScaledVector(this.arcs[i], (which - 0.5) * this.lengths[i]);
  }

  _tangent(i, start, end) {
    const {lengths, sigmas, tangents, count} = this;
    const out = tangents[i];
    if (i === 0) return start ? out.copy(start).normalize() : this._arcEnd(0, 0, out).normalize();
    if (i === count - 1) return end ? out.copy(end).normalize() : this._arcEnd(count - 2, 1, out).normalize();
    this._arcEnd(i - 1, 1, chordA);
    this._arcEnd(i, 0, chordB);
    out.copy(chordA).multiplyScalar(turningStiffness(sigmas[i - 1], lengths[i - 1]));
    out.addScaledVector(chordB, turningStiffness(sigmas[i], lengths[i]));
    if (out.lengthSq() < 1e-12) out.copy(chordA);       // folded back on itself
    return out.normalize();
  }

  _chord(i, out) {
    out.subVectors(this.points[i + 1], this.points[i]);
    return out.lengthSq() > 1e-12 ? out.normalize() : out.set(0, -1, 0);
  }

  /** The point a fraction t along piece i. */
  at(i, t, out) {
    return this._lifted(this.line(i, t, out), i, t);
  }

  /** The same before it is lifted: the line as the solver's nodes ask for it. */
  line(i, t, out) {
    const {points, tangents, lengths, sigmas, arcs} = this;
    const length = lengths[i];
    const first = length * bendShape(t, sigmas[i]);
    const second = -length * bendShape(1 - t, sigmas[i]);
    out.lerpVectors(points[i], points[i + 1], t);
    out.addScaledVector(arcs[i], -length * length / 2 * t * (1 - t));
    out.addScaledVector(tangents[i], first).addScaledVector(this._arcEnd(i, 0, chordA), -first);
    return out.addScaledVector(tangents[i + 1], second).addScaledVector(this._arcEnd(i, 1, chordA), -second);
  }

  _lifted(point, i, t) {
    if (!this.lift) return point;
    this.lift.hull?.raise(point, this.toGo(i, t));
    return this.lift.apply(point);
  }

  /** The drawn place of node i. */
  node(i, out) {
    out.copy(this.points[i]);
    return i > 0 && i < this.count - 1 ? this._lifted(out, i, 0) : out;
  }

  /**
   * Places rings.length points along the cable. Returns how far along each is, as node index / (count - 1).
   * Every node gets one when there are enough of them.
   */
  place(rings, along = []) {
    const pieces = this.count - 1;
    const spans = rings.length - 1;
    if (spans < pieces) return this._even(rings, along);
    const extra = this._share(spans - pieces);
    let k = 0;
    this.node(0, rings[k]);
    along[k++] = 0;
    for (let i = 0; i < pieces; i++) {
      const early = extra[2 * i];
      const late = extra[2 * i + 1];
      for (let j = 1; j <= early; j++) {
        k = this._ring(rings, along, k, i, this._spot(2 * i, j / (early + 1)));
      }
      for (let j = late; j >= 1; j--) {
        k = this._ring(rings, along, k, i, 1 - this._spot(2 * i + 1, j / (late + 1)));
      }
      this.node(i + 1, rings[k]);
      along[k++] = (i + 1) / pieces;
    }
    return along;
  }

  // The angle that a half piece turns evenly along its length.
  _bowed(half) {
    const i = half >> 1;
    return this.arcs[i].length() * this.lengths[i] / 2 + this.raised[half];
  }

  // How closely the rings of a half piece crowd round its node: not at all where it only bows.
  _tightness(half) {
    return this.sigmas[half >> 1] * this.bends[half] / Math.max(this.bends[half] + this._bowed(half), 1e-9);
  }

  // How far from its node, as a fraction of the piece, a half piece has turned by that part of its angle. Over the
  // hull it bends where the edges are.
  _spot(half, part) {
    const near = spread(part, this._tightness(half));
    const raised = this.raised[half];
    if (!raised) return near;
    const even = this._bowed(half) + this.bends[half];
    const wanted = part * (even + raised);
    const ends = {low: 0, high: 0.5, before: 0, after: even + raised};
    for (let step = 0; step < 6; step++) {
      const t = (ends.low + ends.high) / 2;
      const turned = 2 * t * even + this._bentByHull(half, t);
      if (turned < wanted) Object.assign(ends, {low: t, before: turned});
      else Object.assign(ends, {high: t, after: turned});
    }
    return ends.low + (ends.high - ends.low) * (wanted - ends.before) / (ends.after - ends.before);
  }

  _ring(rings, along, k, i, t) {
    this.at(i, t, rings[k]);
    along[k] = (i + t) / (this.count - 1);
    return k + 1;
  }

  _even(rings, along) {
    const pieces = this.count - 1;
    for (let k = 0; k < rings.length; k++) {
      const u = k / (rings.length - 1) * pieces;
      const i = Math.min(pieces - 1, Math.floor(u));
      this.at(i, u - i, rings[k]);
      along[k] = u / pieces;
    }
    return along;
  }

  // How much of a corner a half piece shows. A bend of angle a over the length l, drawn with n straight pieces, misses
  // the curve by l a / (8 n^2), which looks smaller with the distance d: the square root, so that it falls with n.
  _corner(half) {
    const i = half >> 1;
    const across = this.bends[half ^ 1] / Math.max(4, this.sigmas[i] - 2);  // the bend at its other end reaches here
    const turn = LEAST_TURN + this.bends[half] + across + this._bowed(half);
    const over = this.lengths[i] * Math.min(0.5, 3 / Math.max(this._tightness(half), 1e-9));
    return Math.sqrt(turn * over / this._away(half));
  }

  // Distance from the eye to the nearest point of a half piece's chord; 1 without an eye.
  _away(half) {
    if (!this.eye) return 1;
    const i = half >> 1;
    const middle = chordA.lerpVectors(this.points[i], this.points[i + 1], 0.5);
    span.set(middle, this.points[i + half % 2]);
    return Math.max(NEAREST_EYE_M, span.closestPointToPoint(this.eye, true, chordB).distanceTo(this.eye));
  }

  // Spare rings per half piece: one at a time to the one that shows its corners most.
  _share(spare) {
    const halves = 2 * (this.count - 1);
    const out = new Array(halves).fill(0);
    const whole = [];
    for (let h = 0; h < halves; h++) whole[h] = this._corner(h);
    const shown = whole.slice();
    for (; spare > 0; spare--) {
      let worst = 0;
      for (let h = 1; h < halves; h++) if (shown[h] > shown[worst]) worst = h;
      shown[worst] = whole[worst] / (++out[worst] + 1);
    }
    return out;
  }
}

// Divides the turning in half a piece evenly: close together near the node when the cable is tight.
function spread(part, sigma) {
  if (sigma < 0.05) return part / 2;
  return -Math.log(1 - part * (1 - Math.exp(-sigma / 2))) / sigma;
}
