// Static, terrain-aligned shading under existing site objects. The floor geometry stays unchanged.
/** Seabed height (three.js y) at a NED north / east from the world's terrain grid, matching its triangles. */
export function terrainHeight(world, north, east) {
  const terrain = world.terrain;
  if (!terrain) return -(world.seabed_depth || 0);
  const [rows, columns] = terrain.size;
  const n = Math.min(rows - 1.0001, Math.max(0, (north - terrain.origin[0]) / terrain.spacing));
  const e = Math.min(columns - 1.0001, Math.max(0, (east - terrain.origin[1]) / terrain.spacing));
  const row = Math.floor(n);
  const column = Math.floor(e);
  const fn = n - row;
  const fe = e - column;
  const a = terrain.depths[row][column];
  const b = terrain.depths[row + 1][column];
  const c = terrain.depths[row][column + 1];
  const d = terrain.depths[row + 1][column + 1];
  const depth = fn + fe <= 1 ? a + fn * (b - a) + fe * (c - a) : d + (1 - fn) * (c - d) + (1 - fe) * (b - d);
  return -depth;
}

// Core radius per unit of entity scale, outer feather in metres and maximum darkening weight.
const ROOTS = {
  rock: [.54, .85, .96], coral: [.32, 1.05, .92], seastar: [.44, .13, .58],
  seagrass: [.06, .56, .65], kelp: [.08, .53, .72],
};
const FOUNDATIONS = new Set(['pile', 'jacket_leg', 'monopile', 'scour_rock', 'toe_rock',
  'mudmat', 'debris_block', 'tyre', 'wreck_plate', 'debris_pipe', 'mooring_chain', 'pen_anchor', 'cable_protection']);

function contacts(world) {
  const stamps = [];
  function gap(p) {
    return -terrainHeight(world, p[0], p[1]) - p[2];
  }
  function stamp([n, e], x, y, yaw, feather, weight) {
    stamps.push({n, e, x, y, yaw, feather, weight, reach: Math.hypot(x, y) + feather});
  }
  for (const item of world.habitat?.entities || []) {
    const root = ROOTS[item.kind];
    if (!root || Math.abs(gap(item.pos)) > .08) continue;
    const [radius, feather, weight] = root;
    stamp(item.pos, radius * item.scale, 0, 0, feather * item.scale, weight);
  }
  for (const ob of world.obstacles || []) {
    if (!FOUNDATIONS.has(ob.kind)) continue;
    if (ob.half) {
      if (gap(ob.center) <= ob.half[2] + .08) {
        stamp(ob.center, ob.half[0], ob.half[1], (ob.yaw_deg || 0) * Math.PI / 180, .7, .95);
      }
    } else if (ob.p0 && ob.p1) {
      // A vertical pile shades only its foot. A grounded pipe or chain shades its length.
      const [a, b] = ob.p0[2] > ob.p1[2] ? [ob.p0, ob.p1] : [ob.p1, ob.p0];
      if (gap(a) > ob.radius + .08) continue;
      const dn = b[0] - a[0];
      const de = b[1] - a[1];
      const length = Math.hypot(dn, de);
      if (ob.kind === 'cable_protection' && length > ob.radius) {
        // The rising end at the bellmouth must not leave a trench. Fade out away from touchdown.
        const count = Math.ceil(length / .15);
        for (let i = 0; i <= count; i++) {
          const t = i / count;
          const p = [a[0] + t * dn, a[1] + t * de, a[2] + t * (b[2] - a[2])];
          const opacity = Math.min(1, 1 - (gap(p) - ob.radius) / .17);
          if (opacity > 0) stamp(p, ob.radius, 0, 0, .42, opacity * .9);
        }
      } else if (length > ob.radius && gap(b) <= ob.radius + .08) {
        stamp([a[0] + dn / 2, a[1] + de / 2], length / 2, ob.radius, Math.atan2(de, dn), .4, .85);
      } else {
        stamp(a, ob.radius, 0, 0, Math.min(1.4, .48 + ob.radius * .6), .95);
      }
    }
  }
  return stamps;
}

// Positive U is east, positive V north. Fit the occupied area and leave a clear clamp border.
// Max blending keeps clustered plants from creating a black patch.
export function bedContacts(world, size = 512) {
  const anchors = contacts(world);
  if (!anchors.length) return null;
  let north = Infinity;
  let east = Infinity;
  let top = -Infinity;
  let right = -Infinity;
  for (const {n, e, reach} of anchors) {
    north = Math.min(north, n - reach);
    east = Math.min(east, e - reach);
    top = Math.max(top, n + reach);
    right = Math.max(right, e + reach);
  }
  const step = Math.max(top - north, right - east) / (size - 4);
  north -= 2 * step;
  east -= 2 * step;
  const data = new Uint8Array(size * size);
  for (const {n, e, x, y, yaw, feather, weight, reach} of anchors) {
    const c = Math.cos(yaw);
    const s = Math.sin(yaw);
    const u0 = Math.floor((e - east - reach) / step);
    const v0 = Math.floor((n - north - reach) / step);
    const u1 = Math.ceil((e - east + reach) / step);
    const v1 = Math.ceil((n - north + reach) / step);
    for (let v = v0; v < v1; v++) {
      const dn = north + (v + .5) * step - n;
      for (let u = u0; u < u1; u++) {
        const de = east + (u + .5) * step - e;
        const dist = y ? Math.sqrt(Math.max(0, Math.abs(c * dn + s * de) - x) ** 2
          + Math.max(0, Math.abs(c * de - s * dn) - y) ** 2) : Math.sqrt(dn * dn + de * de) - x;
        if (dist >= feather) continue;
        const t = 1 - Math.max(0, dist) / feather;
        const i = v * size + u;
        data[i] = Math.max(data[i], 255 * weight * t * t * (3 - 2 * t));
      }
    }
  }
  return {data, size, north, east, span: step * size};
}
