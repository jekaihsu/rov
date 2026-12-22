// Cable nodes between two host snapshots. The solver adds and removes nodes while the vehicle flies
// (tether_mesh.py), so two neighbouring snapshots often hold a different number of them. Pairing them by index, or
// holding the older list, makes the whole drawn cable stop and jump. Here every node is paired with the same place
// on the cable in the other snapshot. A node that exists on one side only starts from, or ends on, the other
// side's curve, so the drawn line moves evenly through a change of mesh.
//
// Plain [x, y, z] arrays in the host's frame; no renderer types, so recordings and tests can use it too.

const MAX_LONELY = 24;      // more unpaired nodes than this means the cable was laid out afresh, not remeshed

function distance(a, b) {
  return Math.hypot(a[0] - b[0], a[1] - b[1], a[2] - b[2]);
}

function mix(a, b, k) {
  return [a[0] + (b[0] - a[0]) * k, a[1] + (b[1] - a[1]) * k, a[2] + (b[2] - a[2]) * k];
}

/** Pairs [i, j] of the same place on the cable, from the spool to the vehicle; -1 where the other side has none. */
export function pairNodes(from, to) {
  const pairs = [[from.length - 1, to.length - 1]];
  let i = from.length - 2;
  let j = to.length - 2;
  while (i > 0 && j > 0) {
    const here = distance(from[i], to[j]);
    const gone = i > 1 ? distance(from[i - 1], to[j]) : Infinity;
    const fresh = j > 1 ? distance(from[i], to[j - 1]) : Infinity;
    if (here <= gone && here <= fresh) pairs.push([i--, j--]);
    else if (gone < fresh) pairs.push([i--, -1]);
    else pairs.push([-1, j--]);
  }
  while (i > 0) pairs.push([i--, -1]);
  while (j > 0) pairs.push([-1, j--]);
  pairs.push([0, 0]);
  return pairs.reverse();
}

// Tangent times the length of the piece it is used on; the shorter neighbour weighs more, as in a cable.
function slope(nodes, i, length) {
  const back = i > 0 ? distance(nodes[i], nodes[i - 1]) : 0;
  const ahead = i < nodes.length - 1 ? distance(nodes[i + 1], nodes[i]) : 0;
  const out = [0, 0, 0];
  for (let axis = 0; axis < 3; axis++) {
    if (back > 1e-9) out[axis] += (nodes[i][axis] - nodes[i - 1][axis]) / (back * back);
    if (ahead > 1e-9) out[axis] += (nodes[i + 1][axis] - nodes[i][axis]) / (ahead * ahead);
  }
  const size = Math.hypot(...out) || 1;
  return out.map(v => v / size * length);
}

/** Point a fraction f along the curve through nodes[i] and nodes[i + 1]. */
export function curvePoint(nodes, i, f) {
  const a = nodes[i];
  const b = nodes[i + 1];
  const length = distance(a, b);
  const start = slope(nodes, i, length);
  const end = slope(nodes, i + 1, length);
  const g = 1 - f;
  return a.map((v, axis) => v * g * g * (1 + 2 * f) + b[axis] * f * f * (3 - 2 * f)
    + start[axis] * f * g * g - end[axis] * f * f * g);
}

// Where the unpaired nodes first..last of `own` lie on the other side's curve.
function placeLonely(own, other, before, after, first, last, out) {
  let whole = 0;
  const walked = [];
  for (let i = before[0] + 1; i <= after[0]; i++) {
    whole += distance(own[i], own[i - 1]);
    walked.push(whole);
  }
  // The other side may hold unpaired nodes of its own in this stretch; follow its real lengths.
  const lengths = [];
  let far = 0;
  for (let j = before[1] + 1; j <= after[1]; j++) {
    far += distance(other[j], other[j - 1]);
    lengths.push(far);
  }
  for (let i = first; i <= last; i++) {
    const at = walked[i - before[0] - 1] / Math.max(whole, 1e-9) * far;
    let k = 0;
    while (k < lengths.length - 1 && lengths[k] < at) k++;
    const start = k ? lengths[k - 1] : 0;
    const f = Math.min(1, Math.max(0, (at - start) / Math.max(lengths[k] - start, 1e-9)));
    out.set(i, curvePoint(other, before[1] + k, f));
  }
}

/** The cable a fraction k of the way from snapshot `from` to snapshot `to`. */
export function blendNodes(from, to, k) {
  if (!from?.length) return from;
  if (!to?.length || !k) return from.map(v => v.slice());
  if (from.length < 2 || to.length < 2) {
    return from.map((v, i) => (from.length === to.length ? mix(v, to[i], k) : v.slice()));
  }
  const pairs = pairNodes(from, to);
  const lonely = pairs.filter(([i, j]) => i < 0 || j < 0).length;
  if (!lonely || lonely > MAX_LONELY) {
    if (from.length === to.length) return from.map((v, i) => mix(v, to[i], k));
    if (lonely) return from.map(v => v.slice());
  }
  const paired = pairs.map((pair, at) => [...pair, at]).filter(([i, j]) => i >= 0 && j >= 0);
  const inTo = new Map();         // place on `to`'s curve of nodes that only `from` has
  const inFrom = new Map();
  for (let p = 1; p < paired.length; p++) {
    const before = paired[p - 1];
    const after = paired[p];
    if (after[0] - before[0] > 1) placeLonely(from, to, before, after, before[0] + 1, after[0] - 1, inTo);
    if (after[1] - before[1] > 1) {
      const [bi, bj] = before;
      const [ai, aj] = after;
      placeLonely(to, from, [bj, bi], [aj, ai], bj + 1, aj - 1, inFrom);
    }
  }
  return pairs.map(([i, j]) => {
    if (i >= 0 && j >= 0) return mix(from[i], to[j], k);
    return i >= 0 ? mix(from[i], inTo.get(i), k) : mix(inFrom.get(j), to[j], k);
  });
}
