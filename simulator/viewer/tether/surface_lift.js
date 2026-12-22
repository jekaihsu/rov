// Draws the cable on the structure as it is drawn, where that is thicker than the one the host collides with.
//
// The solver lays the cable on the bare member. At the joints of a jacket the viewer draws a sleeve 4 cm proud of the
// leg (structures.js), so a cable wound round a leg there would run inside the sleeve, and the wrap is just what the
// pilot is looking for. Points near a sleeve are moved away from its axis until they lie on it. How far depends on
// the place alone and fades out with the height over the sleeve and past its ends: the line stays smooth along the
// cable and steady from frame to frame. Presentation only; loads and contacts come from the host.
import * as THREE from 'three';
import {CABLE_RADIUS_M} from './jacket.js';

export const CLEAR_M = CABLE_RADIUS_M + 0.001;     // height of the cable's centre line over a sleeve it lies on
export const SOFT_M = 0.008;                // how gradually the cable comes to lie on it
export const REACH_M = 6 * SOFT_M;          // higher than this over a resting cable nothing moves
const FADE_M = 0.15;                        // past the end of a sleeve the cable comes back down over this length

const along = new THREE.Vector3();
const out = new THREE.Vector3();
const box = new THREE.Box3();

export function smooth(t) {
  const u = Math.min(1, Math.max(0, t));
  return u * u * (3 - 2 * u);
}

export class SurfaceLift {
  /** sleeves: [{a, b, radius}], the ends of the axis (Vector3, as drawn) and the outer radius in m. */
  constructor(sleeves = []) {
    this.sleeves = sleeves;
    this.hull = null;                       // HullLift of the vehicle the cable is clamped on, or null
    this._ready = sleeves.map(function prepare({a, b, radius}) {
      const reach = radius + CLEAR_M + REACH_M + FADE_M;
      const length = a.distanceTo(b);
      return {a, radius, length, axis: b.clone().sub(a).divideScalar(Math.max(length, 1e-9)),
        box: new THREE.Box3().setFromPoints([a, b]).expandByScalar(reach)};
    });
    this._near = [];
  }

  /** Picks the sleeves the cable through these nodes can reach. Call it before moving points. */
  watch(points) {
    this.hull?.watch();
    this._near.length = 0;
    if (!this._ready.length) return this;
    box.setFromPoints(points).expandByScalar(FADE_M);           // a drawn piece may bow out a little
    for (const sleeve of this._ready) if (sleeve.box.intersectsBox(box)) this._near.push(sleeve);
    return this;
  }

  /** The nodes to draw the line through: see HullLift. */
  nodes(points) {
    return this.hull ? this.hull.nodes(points) : points;
  }

  /** Moves the point onto the drawn surface where it would lie below it. Returns the point. */
  apply(point) {
    for (const {a, axis, length, radius} of this._near) {
      along.subVectors(point, a);
      const s = along.dot(axis);
      const beyond = Math.max(-s, s - length, 0);
      if (beyond >= FADE_M) continue;
      out.copy(along).addScaledVector(axis, -s);
      const from = out.length();
      const under = radius + CLEAR_M - from;
      if (under < -REACH_M || from < 1e-6) continue;
      const lift = SOFT_M * Math.log1p(Math.exp(under / SOFT_M)) * (1 - smooth(beyond / FADE_M));
      point.addScaledVector(out, lift / from);
    }
    return this.hull ? this.hull.apply(point) : point;
  }
}
