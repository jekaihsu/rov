// Carries the marine snow around the camera with the water (fx/suspension.js draws it).
//
// Every particle has a place in the water and moves with the local flow: with the vehicle's own current when it
// drifts free, sideways past a pile, round in the eddies behind it, back and forth under waves. The box of
// particles follows the camera. A particle that leaves it comes back where water flows in, so the snow stays
// even although the current differs across the box. The flow is read once per frame on a small lattice over the
// box (flow_field.js LocalFlow) and interpolated for each particle.
// Three-space: x = -east, y = -down, z = north.

export const BOX = 4;                    // edge of the cube of particles around the camera, m
export const LIFE_S = 30;                // a particle fades out and starts again elsewhere after this time
const NODES = [6, 6, 6];                 // lattice nodes along x, y and z, as close as those of the fine grid
const STEP_LIMIT_S = 0.25;               // longer gaps between frames move the particles no further
const CUT_M = 0.5;                       // a camera that moves further in one frame was cut to another place
const TRIES = 24;                        // random points tried to find one where water flows in
const SINK_M_S = 0.01;                   // marine snow sinks, bubbles rise (assumptions, see suspension.js)
const RISE_M_S = 0.25;

function wrap(value) {
  return value - BOX * Math.floor(value / BOX);
}

export class ParticleDrift {
  /** seeds: three random numbers in 0..1 per particle. */
  constructor(seeds) {
    this.seeds = seeds;
    this.place = Float32Array.from(seeds, (value) => value * BOX);
    this.time = null;
    this.lattice = new Float32Array(NODES[0] * NODES[1] * NODES[2] * 3);
    this.fastest = 0;
    this.eye = null;
    this.count = 0;
    this._ned = [0, 0, 0];
    this._flow = [0, 0, 0];
    this._random = 1;
  }

  _next() {
    this._random = (this._random * 48271) % 2147483647;
    return this._random / 2147483647;
  }

  /** Water velocity (three-space, m/s) on the lattice over the box whose lowest corner is (x0, y0, z0). */
  _readFlow(x0, y0, z0, field, current, nowMs) {
    const [nx, ny, nz] = NODES;
    let at = 0;
    this.fastest = 0;
    for (let i = 0; i < nx; i++) {
      const east = -(x0 + (BOX * i) / (nx - 1));
      for (let j = 0; j < ny; j++) {
        const down = Math.max(0, -(y0 + (BOX * j) / (ny - 1)));
        for (let k = 0; k < nz; k++) {
          const v = field?.sample(z0 + (BOX * k) / (nz - 1), east, down, nowMs, this._ned) || current;
          this.lattice[at++] = v ? -v[1] : 0;
          this.lattice[at++] = v ? -v[2] : 0;
          this.lattice[at++] = v ? v[0] : 0;
          if (v) this.fastest = Math.max(this.fastest, Math.abs(v[0]), Math.abs(v[1]), Math.abs(v[2]));
        }
      }
    }
  }

  /** Velocity at (x, y, z) metres from the lowest corner of the box, into this._flow. */
  _flowAt(x, y, z) {
    const [nx, ny, nz] = NODES;
    const {lattice, _flow} = this;
    const rowY = nz * 3, rowX = ny * nz * 3;
    const fx = x * (nx - 1) / BOX, fy = y * (ny - 1) / BOX, fz = z * (nz - 1) / BOX;
    const i = Math.min(Math.floor(fx), nx - 2), j = Math.min(Math.floor(fy), ny - 2);
    const k = Math.min(Math.floor(fz), nz - 2);
    const a = fx - i, b = fy - j, c = fz - k;
    for (let axis = 0, n = i * rowX + j * rowY + k * 3; axis < 3; axis++, n++) {
      const low = (lattice[n] * (1 - c) + lattice[n + 3] * c) * (1 - b)
        + (lattice[n + rowY] * (1 - c) + lattice[n + rowY + 3] * c) * b;
      const high = (lattice[n + rowX] * (1 - c) + lattice[n + rowX + 3] * c) * (1 - b)
        + (lattice[n + rowX + rowY] * (1 - c) + lattice[n + rowX + rowY + 3] * c) * b;
      _flow[axis] = low * (1 - a) + high * a;
    }
    return _flow;
  }

  /** Put a particle where water flows into the box that moves with `eye` (m/s); `at` receives its place in the box. */
  _enter(at, rise, eye, dt) {
    const limit = this.fastest + Math.abs(rise) + Math.max(Math.abs(eye[0]), Math.abs(eye[1]), Math.abs(eye[2]));
    for (let n = 0; n < TRIES; n++) {
      const axis = Math.floor(this._next() * 3), far = this._next() < 0.5;
      for (let c = 0; c < 3; c++) at[c] = this._next() * BOX;
      at[axis] = far ? BOX : 0;
      const v = this._flowAt(at[0], at[1], at[2]);
      const speed = v[axis] - eye[axis] + (axis === 1 ? rise : 0);
      const inward = far ? -speed : speed;
      if (inward > this._next() * limit) {
        at[axis] += speed * dt * this._next();
        return;
      }
    }
    for (let c = 0; c < 3; c++) at[c] = this._next() * BOX;
  }

  /**
   * Move `count` particles up to host time `t` (s). `field` samples the flow, `current` (NED) is used without one.
   * `bubbles` is true while part of the particles are rising bubbles. Returns whether anything moved.
   */
  update(t, eye, count, {field = null, current = null, bubbles = false, nowMs = 0} = {}) {
    const before = this.time ?? t;
    const dt = Math.min(Math.max(t - before, 0), STEP_LIMIT_S);
    this.time = t;
    if (!(dt > 0)) return false;
    const corner = [eye.x - BOX / 2, eye.y - BOX / 2, eye.z - BOX / 2];
    this._readFlow(corner[0], corner[1], corner[2], field, current, nowMs);
    const travel = this.eye ? corner.map((value, c) => value - this.eye[c]) : [0, 0, 0];
    const cut = !this.eye || count > this.count || Math.hypot(travel[0], travel[1], travel[2]) > CUT_M;
    const eyeSpeed = travel.map((value) => value / dt);
    this.eye = corner;
    this.count = count;
    const {place, seeds} = this;
    const at = [0, 0, 0];
    for (let p = 0, end = count * 3; p < end; p += 3) {
      const born = Math.floor(t / LIFE_S + seeds[p]);
      const rise = bubbles && (seeds[p + 2] * 53.7) % 1 >= 0.6 ? RISE_M_S - SINK_M_S : -SINK_M_S;
      if (born !== Math.floor((t - dt) / LIFE_S + seeds[p])) {
        for (let c = 0; c < 3; c++) at[c] = this._next() * BOX;
      } else {
        let outside = false;
        for (let c = 0; c < 3; c++) {
          at[c] = place[p + c] - corner[c];
          if (at[c] < 0 || at[c] >= BOX) outside = true;
        }
        if (outside && cut) for (let c = 0; c < 3; c++) at[c] = wrap(at[c]);
        else if (outside) this._enter(at, rise, eyeSpeed, dt);
      }
      const v = this._flowAt(Math.min(at[0], BOX), Math.min(at[1], BOX), Math.min(at[2], BOX));
      place[p] = corner[0] + at[0] + v[0] * dt;
      place[p + 1] = corner[1] + at[1] + (v[1] + rise) * dt;
      place[p + 2] = corner[2] + at[2] + v[2] * dt;
    }
    return true;
  }
}
