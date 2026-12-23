// Draws the cable over its own vehicle as that is drawn. The host lays it on a rounded slab (qysim/tether_hull.py).
// Floats with square shoulders, or a handle on the back, stand some centimetres out of the slab, and a cable that
// hangs over the side would run through them. The model says where: `cable_rest` on its tether_outlet node lists boxes
// [half width, top, aft end, fore end], in metres from that node. A point inside a box moves away from the middle of
// the hull until it lies on the box; past the two ends this fades out. Presentation only; loads and contacts come
// from the host.
import * as THREE from 'three';
import {CLEAR_M, REACH_M, SOFT_M, smooth} from './surface_lift.js';

const FADE_M = 0.12;                        // past the end of a box the cable comes back down over this length
const DEPTH_M = 0.17;                       // the middle of the hull lies this far below its back
const SQUARE = 24;                          // how square the shoulders are drawn; higher is sharper

const local = new THREE.Vector3();

function lift(point, {half, top, aft, fore}) {
  const beyond = Math.max(aft - point.z, point.z - fore, 0);
  if (beyond >= FADE_M) return false;
  const depth = Math.min(half, DEPTH_M);
  const below = Math.max(0, top - depth - point.y);
  if (below >= depth) return false;
  const inner = half - depth;
  const x = point.x - Math.min(inner, Math.max(-inner, point.x));
  const y = Math.max(0, point.y - (top - depth));
  const from = Math.hypot(x, y);
  if (from < 1e-6) return false;
  // From the middle to the surface in this direction, with rounded shoulders.
  const surface = depth * from / (Math.abs(x) ** SQUARE + y ** SQUARE) ** (1 / SQUARE);
  const under = surface + CLEAR_M - from;
  if (under < -REACH_M) return false;
  const share = (1 - smooth(beyond / FADE_M)) * (1 - smooth(below / depth));
  const out = SOFT_M * Math.log1p(Math.exp(under / SOFT_M)) * share / from;
  point.x += x * out;
  point.y += y * out;
  return true;
}

export class HullLift {
  /** For a model's tether_outlet node; null when its hull needs none. */
  static of(node) {
    return node?.userData.cable_rest ? new HullLift(node) : null;
  }

  constructor(node) {
    this.node = node;
    this._boxes = node.userData.cable_rest.map(([half, top, aft, fore]) => ({half, top, aft, fore}));
    this._toNode = new THREE.Matrix4();
    this._nodes = [];
  }

  /** Takes over the vehicle's present attitude. Call it before moving points. */
  watch() {
    this._toNode.copy(this.node.matrixWorld).invert();
    return this;
  }

  /** Copies of the nodes, moved onto the drawn hull, so that the line bends over its edges. The two ends stay put. */
  nodes(points) {
    const {_nodes: nodes} = this;
    const last = points.length - 1;
    while (nodes.length <= last) nodes.push(new THREE.Vector3());
    nodes.length = last + 1;
    points.forEach((point, i) => nodes[i].copy(point));
    for (let i = 1; i < last; i++) this.apply(nodes[i]);
    return nodes;
  }

  /** Moves the point onto the drawn hull where it would lie inside it. Returns the point. */
  apply(point) {
    local.copy(point).applyMatrix4(this._toNode);
    let moved = false;
    for (const box of this._boxes) moved = lift(local, box) || moved;
    return moved ? point.copy(local).applyMatrix4(this.node.matrixWorld) : point;
  }
}
