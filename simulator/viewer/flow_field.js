// Host-sampled water flow for visual cues (drifting particles, kelp sway).
//
// The host sends `state.flow_field` (see PROTOCOL.md "Ocean current model"): a small NED grid around
// the vehicle with velocities in integer cm/s, refreshed about twice a second. This module
// interpolates it trilinearly (clamped at the grid edges) and blends between refreshes so the
// cues move with the same turbulence, tide and structure wakes that push the vehicle. Without a
// grid (older hosts, replays) `ready` stays false and callers keep their own fallback.
//
// A client with the `flow_near` capability also gets a finer grid around the lens of its vehicle, close enough
// for the eddies behind a pile. LocalFlow puts it inside the coarse one. Its eddies travel on (`drift`), so the
// pattern is shifted from the moment it was taken to the moment that is drawn. Without the fine grid the coarse
// one is matched to the water velocity that every state reports at the vehicle.

const BLEND_MS = 500;
const CARRY_LIMIT_S = 1.5;   // the eddies of a grid are carried on for at most this time
const EDGE_M = 0.5;          // the fine grid fades into the coarse one over this distance

/** Decode one state.flow_field packet into a grid object, or null if it is malformed. */
export function decodeFlowGrid(packet) {
  if (!packet || !Array.isArray(packet.size) || !Array.isArray(packet.cm_s)) return null;
  const [nx, ny, nz] = packet.size;
  if (!(nx > 0 && ny > 0 && nz > 0) || packet.cm_s.length !== nx * ny * nz * 3) return null;
  const values = Float32Array.from(packet.cm_s, (v) => v / 100);
  const drift = Array.isArray(packet.drift) ? packet.drift : null;
  return { seq: packet.seq, t: packet.t, origin: packet.origin, step: packet.step, size: [nx, ny, nz], drift, values };
}

function axisWeight(value, origin, step, count) {
  const f = count > 1 ? Math.min(Math.max((value - origin) / step, 0), count - 1) : 0;
  const i = Math.min(Math.floor(f), Math.max(count - 2, 0));
  return [i, count > 1 ? f - i : 0];
}

/** Trilinear NED velocity (m/s) at NED point (n, e, d); writes into `out` and returns it. */
export function sampleGrid(grid, n, e, d, out = [0, 0, 0]) {
  const [nx, ny, nz] = grid.size;
  const [i, fi] = axisWeight(n, grid.origin[0], grid.step[0], nx);
  const [j, fj] = axisWeight(e, grid.origin[1], grid.step[1], ny);
  const [k, fk] = axisWeight(d, grid.origin[2], grid.step[2], nz);
  out[0] = 0; out[1] = 0; out[2] = 0;
  for (let a = 0; a < 2; a++) {
    const wi = a ? fi : 1 - fi;
    if (!wi) continue;
    for (let b = 0; b < 2; b++) {
      const wj = b ? fj : 1 - fj;
      if (!wj) continue;
      for (let c = 0; c < 2; c++) {
        const wk = c ? fk : 1 - fk;
        if (!wk) continue;
        const base = (((i + a) * ny + (j + b)) * nz + (k + c)) * 3;
        const w = wi * wj * wk;
        out[0] += grid.values[base] * w;
        out[1] += grid.values[base + 1] * w;
        out[2] += grid.values[base + 2] * w;
      }
    }
  }
  return out;
}

/** Holds the latest two grids and blends between them over BLEND_MS. */
export class FlowField {
  constructor(blendMs = BLEND_MS) {
    this.blendMs = blendMs;
    this.previous = null;
    this.current = null;
    this.receivedAt = 0;
    this.time = null;                // displayed host time (s); grids with a drift are carried on to it
    this._a = [0, 0, 0];
    this._b = [0, 0, 0];
  }

  get ready() {
    return this.current !== null;
  }

  /** Accept `state.flow_field`; repeated packets with the same seq are ignored. */
  ingest(packet, nowMs) {
    if (!packet || (this.current && packet.seq === this.current.seq)) return;
    const grid = decodeFlowGrid(packet);
    if (!grid) return;
    this.previous = this.current;
    this.current = grid;
    this.receivedAt = nowMs;
  }

  /** Seconds by which the eddies of a grid have travelled on since it was taken. */
  _age(grid) {
    if (!grid.drift || this.time === null) return 0;
    return Math.min(Math.max(this.time - grid.t, -CARRY_LIMIT_S), CARRY_LIMIT_S);
  }

  _read(grid, n, e, d, out) {
    const age = this._age(grid);
    return age ? sampleGrid(grid, n - age * grid.drift[0], e - age * grid.drift[1], d, out)
      : sampleGrid(grid, n, e, d, out);
  }

  /** How far (n, e, d) is inside the current grid: 0 at its faces or outside, 1 from EDGE_M inwards. */
  cover(n, e, d) {
    const grid = this.current;
    if (!grid) return 0;
    const age = this._age(grid);
    const at = [n - age * (grid.drift?.[0] ?? 0), e - age * (grid.drift?.[1] ?? 0), d];
    let share = 1;
    for (let c = 0; c < 3; c++) {
      const from = at[c] - grid.origin[c];
      const margin = Math.min(from, grid.step[c] * (grid.size[c] - 1) - from);
      share = Math.min(share, margin / EDGE_M);
    }
    return Math.max(0, share);
  }

  /** Blended NED velocity at (n, e, d), or null without a grid. */
  sample(n, e, d, nowMs, out = [0, 0, 0]) {
    if (!this.current) return null;
    this._read(this.current, n, e, d, out);
    const t = this.previous ? Math.min(Math.max((nowMs - this.receivedAt) / this.blendMs, 0), 1) : 1;
    if (t >= 1) return out;
    const old = this._read(this.previous, n, e, d, this._a);
    for (let c = 0; c < 3; c++) out[c] = old[c] + (out[c] - old[c]) * t;
    return out;
  }

  /** Horizontal extent of the current grid: [n0, e0, stepN, stepE, countN, countE]. */
  horizontalBox() {
    if (!this.current) return null;
    const g = this.current;
    return [g.origin[0], g.origin[1], g.step[0], g.step[1], g.size[0], g.size[1]];
  }
}

const ANCHOR_M = 6;          // the reading at the vehicle counts for the water within about this distance

/** The water around the vehicle as it is drawn: coarse grid, fine grid inside it, and the reading at the vehicle. */
export class LocalFlow {
  constructor(blendMs = BLEND_MS) {
    this.far = new FlowField(blendMs);
    this.near = new FlowField(blendMs);
    this.pos = null;
    this.offset = [0, 0, 0];
    this._fine = [0, 0, 0];
    this._own = [0, 0, 0];
  }

  get ready() {
    return this.far.ready;
  }

  /** Accept the grids of a host state. */
  ingest(state, nowMs) {
    this.far.ingest(state?.flow_field, nowMs);
    this.near.ingest(state?.flow_near, nowMs);
    if (state && !state.flow_near) this.near.current = null;
  }

  /** Match the grids to the water velocity that the displayed state reports at the vehicle. */
  anchor(state, nowMs) {
    const here = state?.current_here;
    this.near.time = Number.isFinite(state?.t) ? state.t : null;
    this.pos = Array.isArray(here) && Array.isArray(state.pos) ? state.pos : null;
    if (!this.pos) return;
    const own = this._grids(this.pos[0], this.pos[1], this.pos[2], nowMs, this._own);
    for (let c = 0; c < 3; c++) this.offset[c] = here[c] - (own ? own[c] : 0);
  }

  _grids(n, e, d, nowMs, out) {
    const share = this.near.cover(n, e, d);
    if (share >= 1) return this.near.sample(n, e, d, nowMs, out);
    if (!this.far.sample(n, e, d, nowMs, out)) return null;
    if (share > 0) {
      const fine = this.near.sample(n, e, d, nowMs, this._fine);
      for (let c = 0; c < 3; c++) out[c] += (fine[c] - out[c]) * share;
    }
    return out;
  }

  /** NED velocity at (n, e, d), or null without a coarse grid. */
  sample(n, e, d, nowMs, out = [0, 0, 0]) {
    if (!this._grids(n, e, d, nowMs, out)) return null;
    if (this.pos && !this.near.ready) {
      const away = Math.hypot(n - this.pos[0], e - this.pos[1], d - this.pos[2]) / ANCHOR_M;
      const share = Math.exp(-away * away);
      for (let c = 0; c < 3; c++) out[c] += this.offset[c] * share;
    }
    return out;
  }

  /** Horizontal extent of the coarse grid: [n0, e0, stepN, stepE, countN, countE]. */
  horizontalBox() {
    return this.far.horizontalBox();
  }
}

/** The state without its fine flow grid, for mission recordings: a replay shows the coarse grid. */
export function withoutFineFlow(state) {
  if (!state?.flow_near) return state;
  const {flow_near: _, ...rest} = state;
  return rest;
}

export function createFlowField() {
  return new LocalFlow();
}
