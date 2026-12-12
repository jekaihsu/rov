// Illustrative cross-pull on a fixed ten-metre span, unrelated to the host's ROV umbilical.
// One half by symmetry. Effective (laid, including slack) axial response, bed friction and
// flooded mass are assumptions for the watch review, not measurements of a particular line.
const n = 20;
const rest = 5 / n;
const mass = 8 * rest;
const ea = 9500;
const limit = 485;
const h = 1 / 480;
const fps = 60;
const frames = 7 * fps;

export function simulateDrag() {
  const history = [];
  let cut = null;
  let peak = 0;
  const nodes = Array.from({length: n + 1}, (_, i) => ({
    x: 0, y: 0, z: rest * i, vx: 0, vy: 0, vz: 0, fx: 0, fy: 0, fz: 0,
  }));
  for (let step = 0; step <= frames * (480 / fps); step++) {
    const time = step * h;
    for (const p of nodes) {
      const drag = 3.6 + 11 * Math.hypot(p.vx, p.vy, p.vz);
      p.fx = -drag * p.vx;
      p.fy = -drag * p.vy - 5.3 * mass;
      p.fz = -drag * p.vz;
    }
    let tension = 0;
    for (let i = 0; i < n; i++) {
      const a = nodes[i];
      const b = nodes[i + 1];
      const dx = b.x - a.x;
      const dy = b.y - a.y;
      const dz = b.z - a.z;
      const length = Math.max(1e-6, Math.hypot(dx, dy, dz));
      const rate = (dx * (b.vx - a.vx) + dy * (b.vy - a.vy) + dz * (b.vz - a.vz)) / length;
      const load = Math.max(0, ea * (length / rest - 1) + 52 * rate);
      if (i === 0) tension = load;
      const pull = load / length;
      a.fx += dx * pull;
      a.fy += dy * pull;
      a.fz += dz * pull;
      b.fx -= dx * pull;
      b.fy -= dy * pull;
      b.fz -= dz * pull;
    }
    peak = Math.max(peak, tension);
    if (cut === null && tension >= limit) cut = time;
    if (cut === null) {
      const u = Math.max(0, (time - .6) / 3.8);
      const p = nodes[0];
      p.vx = .86 * Math.sin(Math.PI * u);
      p.vy = p.vx * .128;
      p.x += h * p.vx;
      p.y += h * p.vy;
    }
    for (let i = cut === null ? 1 : 0; i < n; i++) {
      const p = nodes[i];
      p.vx += h * p.fx / mass;
      p.vy += h * p.fy / mass;
      p.vz += h * p.fz / mass;
      if (p.y + h * p.vy <= 0) {
        const friction = Math.max(0, 1 - .38 * Math.abs(p.vy) / Math.max(1e-8, Math.hypot(p.vx, p.vz)));
        p.vx *= friction;
        p.vz *= friction;
        p.vy = 0;
        p.y = 0;
      }
      p.x += h * p.vx;
      p.y += h * p.vy;
      p.z += h * p.vz;
    }
    if (step % (480 / fps) === 0) {
      const points = nodes.map(p => [p.x, p.y, p.z]);
      history.push({points, tension, parted: cut !== null});
    }
  }
  function at(t) {
    return history[Math.max(0, Math.min(frames, Math.round(t * fps)))];
  }
  return {cut, peak, at};
}
