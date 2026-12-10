// Per-pile marine growth layout. The harbor scene places its colony modules from this layout, and the laser scale
// reads growth thickness at a pile and depth from the same layout, so a reading matches what the camera shows.
// Pure data: no three.js, no DOM.

/** Deterministic random stream keyed by text (shared with structures.js). */
export function seeded(text) {
  let h = 2166136261;
  for (let i = 0; i < text.length; i++) h = Math.imul(h ^ text.charCodeAt(i), 16777619);
  let a = h >>> 0;
  return function next() {
    a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

/** Colony modules down one pile: {name, species, size, depth, angle}. Order of random draws is the scene's. */
export function colonyLayout(ob, random = seeded) {
  const rng = random(ob.name);
  const top = Math.max(-.35, ob.p0[2] + .18);
  const phase = rng() * Math.PI * 2;
  const modules = [];
  for (let depth = top; depth < ob.p1[2] - .2; depth += (.5 + rng()) * (depth > 7 ? 1.8 : .75)) {
    const angle = phase + depth * 2.4 + rng() * 1.8;
    const size = [30, 60, 100][Math.floor(rng() * 3)];
    const kind = depth < 1.45 ? 'barnacles' : depth < 4.6 ? 'mussels' : 'filaments';
    const species = depth > 7 ? ['barnacles', 'mussels', 'filaments'][Math.floor(rng() * 3)] : kind;
    const name = species === 'filaments' ? 'filaments-ascidians' : species + '-' + size;
    modules.push({name, species, size, depth, angle});
  }
  return modules;
}

// Thickness of a full-size module of each species, cm. Barnacles and mussels are hard growth; ascidian and
// filament mats are soft.
const SPECIES_CM = {barnacles: 3.2, mussels: 6.5, filaments: 8.5};
const SOFT = new Set(['filaments']);
const BAND_M = .8;
const FILM_CM = .6;
const NEAR_PILE_M = 3;

/** Growth at one depth on one pile: {thickness_cm, growth, modules}. */
export function growthAtDepth(ob, depth, random = seeded) {
  const near = colonyLayout(ob, random).filter(function inBand(module) {
    return Math.abs(module.depth - depth) <= BAND_M;
  });
  if (!near.length) return {thickness_cm: FILM_CM, growth: 'soft', modules: 0};
  let best = null;
  let bestCm = 0;
  for (const module of near) {
    const fade = 1 - Math.abs(module.depth - depth) / (BAND_M * 2);
    const cm = SPECIES_CM[module.species] * (.45 + .55 * module.size / 100) * fade;
    if (cm > bestCm) {
      best = module;
      bestCm = cm;
    }
  }
  const crowd = Math.min(1.5, .35 * (near.length - 1));
  const thickness = Math.round((bestCm + crowd) * 10) / 10;
  return {thickness_cm: thickness, growth: SOFT.has(best.species) ? 'soft' : 'hard', modules: near.length};
}

function isPile(ob) {
  return ob?.type === 'cylinder' && Array.isArray(ob.p0) && Array.isArray(ob.p1) && /pile/i.test(ob.name || '')
    && Math.abs(ob.p0[0] - ob.p1[0]) < 1e-6 && Math.abs(ob.p0[1] - ob.p1[1]) < 1e-6;
}

/** Nearest pile to a world point (north, east, depth): its name, axis [north, east] and growth there, or null. */
export function growthAtPoint(obstacles, point) {
  if (!Array.isArray(obstacles) || !Array.isArray(point) || point.length < 3) return null;
  let pile = null;
  let gap = NEAR_PILE_M;
  for (const ob of obstacles) {
    if (!isPile(ob)) continue;
    const away = Math.hypot(point[0] - ob.p0[0], point[1] - ob.p0[1]) - (Number(ob.radius) || 0);
    if (away >= gap) continue;
    pile = ob;
    gap = away;
  }
  if (!pile) return null;
  return {pile: pile.name, axis: [pile.p0[0], pile.p0[1]], ...growthAtDepth(pile, Number(point[2]))};
}
