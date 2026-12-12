// Pilot chart. Bake the static layers once per world in metres, independent of heading, zoom and DPI.
import {planLines} from '../site_plan.js';
import {hidesTargets} from '../sonar/scenario.js';

const charts = new WeakMap();
const LINES = new Set(['mooring_chain', 'hawser', 'pen_rope', 'cable_protection']);
const SMALL_PARTS = new Set(['anode', 'anode_strap', 'propeller', 'bilge_keel', 'tyre_tread']);
const RADII = [24, 32, 40, 50, 64, 80, 100, 125, 160, 200];

export function pilotLayer(ob, searching, framed) {
  // The returns in both search exercises are ordinary box colliders, including the decoys.
  if (searching && ob.type === 'box') return null;
  // The collar already delineates the cage. Stacked net panels would paint an opaque disc.
  if (framed && (ob.kind === 'pen_net' || ob.kind === 'pen_sinker')) return null;
  if (ob.kind === 'habitat' || ob.kind === 'scour_rock') return 'reef';
  if (SMALL_PARTS.has(ob.kind)) return 'detail';
  if (LINES.has(ob.kind)) return 'lines';
  if (ob.type === 'wall' || ob.kind === 'pen_frame') return 'edge';
  return 'structure';
}

function buildChart(w) {
  const paths = new Map();
  const obstacles = w.obstacles || [];
  const framed = obstacles.some(ob => ob.kind === 'pen_frame');
  const searching = hidesTargets(w);
  // Determine the overview scale once, so it cannot change as the pilot moves or finishes a waypoint.
  const [north, east] = w.start_pos || [0, 0];
  let extent = 0;
  function include(p) {
    if (p) extent = Math.max(extent, Math.hypot(p[0] - north, p[1] - east));
  }
  if (!searching) {
    for (const objective of w.objectives || []) include(objective.point);
  }
  for (const ob of obstacles) {
    const layer = pilotLayer(ob, searching, framed);
    if (!layer) continue;
    if (!paths.has(layer)) paths.set(layer, new Path2D());
    const path = paths.get(layer);
    for (const line of planLines(ob)) {
      const [a, b] = line;
      if (layer !== 'reef' && layer !== 'detail') line.forEach(include);
      if (ob.type === 'cylinder' && Math.hypot(a[0] - b[0], a[1] - b[1]) < ob.radius) {
        const r = Math.max(ob.radius, .22);
        path.moveTo(a[1] + r, -a[0]);
        path.arc(a[1], -a[0], r, 0, 2 * Math.PI);
        continue;
      }
      path.moveTo(a[1], -a[0]);
      for (let i = 1; i < line.length; i++) path.lineTo(line[i][1], -line[i][0]);
      if (line.length > 2) path.closePath();
    }
  }
  return {paths, radius: RADII.find(r => r > extent * 1.08) || 200};
}

export function siteChart(world) {
  if (!world) return {paths: new Map(), radius: 32};
  if (!charts.has(world)) charts.set(world, buildChart(world));
  return charts.get(world);
}

export function chartObjectives(s, w) {
  const mode = s.mission?.mode;
  if (hidesTargets(w) || mode === 'free_explore') return [];
  if (mode === 'expedition') {
    const steps = s.expedition?.active?.steps || [];
    const markers = s.expedition?.markers || [];
    return [...steps.filter(item => item.point && !item.completed),
      ...markers.map(item => ({point: item.point || item.pos}))];
  }
  if (s.mission?.targets?.length) return s.mission.targets;
  if (mode && mode !== 'scenario_training') return [];
  return s.score?.objectives || w?.objectives || [];
}

export function currentObjective(s, objectives) {
  if (s.mission?.mode === 'expedition') return 0;
  if (s.mission?.mode !== 'inspection_coop') return s.score?.current_index ?? 0;
  let nearest = -1;
  let distance = Infinity;
  for (const [index, target] of objectives.entries()) {
    if (!target.point || target.completed || target.done) continue;
    const d = Math.hypot(...target.point.map((value, i) => value - s.pos[i]));
    if (d < distance) {
      distance = d;
      nearest = index;
    }
  }
  return nearest;
}
