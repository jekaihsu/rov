// Watch review of a transverse pull on ten metres of laid cable. Both remote anchors are fixed.
// Effective axial and bending response, flooded mass, drag and bed resistance are staging estimates,
// independent of the host's ROV umbilical.
const n = 20;
const rest = 5 / n;
const mass = 8 * rest;
const ea = 9500;
const limit = 485;
const hz = 480;
const h = 1 / hz;

function span(side) {
  return Array.from({length: n + 1}, (_, i) => ({
    x: 0, y: 0, z: side * rest * i, vx: 0, vy: 0, vz: 0, fx: 0, fy: 0, fz: 0,
  }));
}

function loadSpan(nodes) {
  for (const p of nodes) {
    // Drag relative to the same weak current on both sides, including the suspended bight.
    const dx = p.vx + .08;
    const dz = p.vz - .06;
    const drag = 3.6 + 11 * Math.hypot(dx, p.vy, dz);
    p.fx = -drag * dx;
    p.fy = -drag * p.vy - 5.3 * mass;
    p.fz = -drag * dz;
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
    const strain = length / rest - 1;
    const load = Math.max(0, ea * strain + 52 * rate);
    if (i === 0) tension = load;
    // Slack armour may flex, but adjacent jacket sections cannot collapse into each other.
    // A damped compressive reaction contributes no tensile load to the failure criterion.
    const compression = strain < 0 ? Math.min(0, .22 * ea * strain + 32 * rate) : 0;
    const pull = (load + compression) / length;
    a.fx += dx * pull;
    a.fy += dy * pull;
    a.fz += dz * pull;
    b.fx -= dx * pull;
    b.fy -= dy * pull;
    b.fz -= dz * pull;
    // Penalise curvature with equal and opposite internal forces. No fictitious thrust on release.
    if (i === 0) continue;
    const prev = nodes[i - 1];
    const bx = 135 * (prev.x + b.x - 2 * a.x);
    const by = 135 * (prev.y + b.y - 2 * a.y);
    const bz = 135 * (prev.z + b.z - 2 * a.z);
    prev.fx -= bx;
    prev.fy -= by;
    prev.fz -= bz;
    a.fx += 2 * bx;
    a.fy += 2 * by;
    a.fz += 2 * bz;
    b.fx -= bx;
    b.fy -= by;
    b.fz -= bz;
  }
  return tension;
}

function advance(nodes, free, friction) {
  for (let i = free ? 0 : 1; i < n; i++) {
    const p = nodes[i];
    p.vx += h * p.fx / mass;
    p.vy += h * p.fy / mass;
    p.vz += h * p.fz / mass;
    if (p.y + h * p.vy <= 0) {
      const sliding = Math.max(0, 1 - friction * Math.abs(p.vy) / Math.max(1e-8, Math.hypot(p.vx, p.vz)));
      p.vx *= sliding;
      p.vz *= sliding;
      p.vy = 0;
      p.y = 0;
    }
    p.x += h * p.vx;
    p.y += h * p.vy;
    p.z += h * p.vz;
  }
}

function snapshot(nodes) {
  return nodes.map(p => [p.x, p.y, p.z, p.vx, p.vy, p.vz]);
}

function interpolate(a, b, u, dt, target) {
  const weight = u * u * (3 - 2 * u);
  const left = dt * u * (1 - u) ** 2;
  const right = -dt * (1 - u) * u ** 2;
  for (let i = 0; i <= n; i++) {
    const p = a[i];
    const q = b[i];
    const out = target[i] ??= [];
    for (let k = 0; k < 3; k++) {
      out[k] = p[k] + weight * (q[k] - p[k]) + left * p[k + 3] + right * q[k + 3];
    }
    out[1] = Math.max(0, out[1]);
  }
}

export function simulateDrag() {
  const history = [];
  const positive = span(1);
  const negative = span(-1);
  let cut = null;
  let peak = 0;
  let release;
  for (let step = 0; step <= 7 * hz; step++) {
    const time = step / hz;
    if (cut === null) {
      // Prescribed tow while caught. At failure each tip inherits the actual contact velocity.
      const angle = Math.PI * Math.max(0, Math.min(1, (time - .6) / 3.8));
      const x = .86 * 3.8 / Math.PI * (1 - Math.cos(angle));
      const vx = .86 * Math.sin(angle);
      for (const p of [positive[0], negative[0]]) {
        p.x = x;
        p.y = x * .128;
        p.vx = vx;
        p.vy = vx * .128;
      }
    }
    const tension = Math.max(loadSpan(positive), loadSpan(negative));
    peak = Math.max(peak, tension);
    if (cut === null && tension >= limit) {
      cut = time;
      const {x, y, vx, vy} = positive[0];
      release = {x, y, vx, vy};
    }
    // Include the exact failure sample so interpolation never starts one end moving early.
    if (step % 4 === 0 || time === cut) {
      history.push({time, tension, points: snapshot(positive), opposite: snapshot(negative)});
    }
    // Less consolidated sand to one side of the scar. The release instant is shared, the recoil is not.
    advance(positive, cut !== null, .36);
    advance(negative, cut !== null, .52);
  }
  function at(t, target = {}) {
    const time = Math.max(0, Math.min(7, t));
    let lo = 0;
    let hi = history.length - 1;
    while (hi - lo > 1) {
      const mid = (lo + hi) >> 1;
      if (history[mid].time <= time) lo = mid;
      else hi = mid;
    }
    const a = history[lo];
    const b = history[hi];
    const dt = b.time - a.time;
    const u = (time - a.time) / dt;
    interpolate(a.points, b.points, u, dt, target.points ??= []);
    interpolate(a.opposite, b.opposite, u, dt, target.opposite ??= []);
    target.tension = a.tension + u * (b.tension - a.tension);
    target.parted = time >= cut;
    return target;
  }
  return {cut, peak, release, at};
}
