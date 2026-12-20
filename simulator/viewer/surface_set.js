// Above-water set around a site, seen from the surface and in the deployment intro: an offshore wind farm
// (wind_farm.js), a low coastline far off where the site needs land, other vessels and navigation buoys.
//
// What appears is chosen per site from the scenario summary and the obstacles (surfacePlan): offshore wind
// sites stand inside a farm, open_water sees one on the horizon, the strait has broken islands, and
// harbour traffic stays on the water side of the quay. Related inspections share a physical site, even
// when the launch point, weather, seabed dressing or level of detail changes.
//
// At offshore wind sites the inspected jacket or monopile also gets its above-water part and turbine
// (site_topside.js).
//
//   const set = buildSurfaceSet(world, centre, random, {detail, time});
//   set.group      add to the scene; hide it under water
//   set.vessels    [{v, ph, speed}]  bobbing and moving forward (environment.js update)
//   set.buoys      [{b, lamp, ph}]   bobbing and flashing (environment.js update)
import * as THREE from 'three';
import {mergeGeometries} from 'three/addons/utils/BufferGeometryUtils.js';
import {seeded} from './pile_growth.js';
import {buildSiteTopside} from './site_topside.js';
import {buildWindFarm, horizonMaterial, horizonMesh, TURBINE_TYPES} from './wind_farm.js';

const HARBOUR_KINDS = new Set(['quay', 'bollard', 'fender', 'toe_rock']);
const JACKET_KINDS = new Set(['jacket_leg']);
const MONOPILE_KINDS = new Set(['monopile', 'transition_piece']);
const PORT_VISITS = new Set(['hull_inspection_berth', 'hull_quarter', 'hull_sides', 'sonar_search_echoes']);

const P = (p) => new THREE.Vector3(-p[1], -p[2], p[0]);          // NED -> three

function obstacleKinds(world) {
  return new Set((world?.obstacles || []).map((ob) => ob.kind).filter(Boolean));
}

function anyOf(kinds, wanted) {
  for (const kind of wanted) {
    if (kinds.has(kind)) return true;
  }
  return false;
}

// Mean position of the obstacles of the given kinds (three.js, y = 0), relative to the site centre.
function anchorOf(world, wanted, centre) {
  const points = (world?.obstacles || []).filter((ob) => wanted.has(ob.kind) && (ob.p0 || ob.center))
    .map((ob) => P(ob.p0 || ob.center));
  if (!points.length) return {x: 0, z: 0};
  const sum = points.reduce((total, p) => total.add(p), new THREE.Vector3()).divideScalar(points.length);
  return {x: sum.x - centre.x, z: sum.z - centre.z};
}

/**
 * What stands round a site. Pure: decided from the world message only.
 * Returns {kind, farm: null|{type, mode, anchor?}, coast: null|{...}, vessels: [names], buoys: boolean}.
 */
export function surfacePlan(world, centre = new THREE.Vector3()) {
  const scenario = world?.scenario || {};
  const key = String(scenario.key || '');
  const biome = scenario.biome ?? world?.biome;
  const kinds = obstacleKinds(world);
  if (key.includes('pool') || biome === 'pool') {
    return {kind: 'indoor', farm: null, coast: null, vessels: [], buoys: false};
  }
  if (scenario.water_type === 'fresh_clear') {
    return {kind: 'lake', farm: null, coast: {arc: 300, distance: [900, 1600], height: [30, 120]}, vessels: [],
      buoys: false};
  }
  if (biome === 'aquaculture' || kinds.has('pen_frame')) {
    return {kind: 'fish-farm', farm: null, coast: {arc: 120, distance: [3800, 5200], height: [60, 260], toward: 1.4},
      vessels: ['workboat', 'fishing', 'fishing'], buoys: true};
  }
  if (biome === 'reef' || biome === 'seagrass') {
    return {kind: 'islands', farm: null,
      coast: {arc: 14, pieces: 2, distance: [3500, 5500], height: [40, 140], toward: 0.8},
      vessels: ['fishing', 'fishing'], buoys: true};
  }
  if (PORT_VISITS.has(key) || biome === 'harbor' || biome === 'harbour' || scenario.water_type === 'harbour'
      || anyOf(kinds, HARBOUR_KINDS)) {
    // A quay normal points out to sea. At the starboard berth the stern post is on the ship's +east side.
    const wall = world.obstacles?.find(ob => ob.type === 'wall');
    const hull = world.obstacles?.find(ob => ob.type === 'ship_hull');
    const toward = Number.isFinite(wall?.normal_deg) ? THREE.MathUtils.degToRad(wall.normal_deg) - Math.PI / 2
      : hull ? THREE.MathUtils.degToRad(hull.yaw_deg ?? 0) + Math.PI : Math.PI / 2;
    return {kind: 'harbour', farm: null,
      coast: {arc: 160, distance: [800, 1300], height: [30, 90], toward},
      vessels: ['coaster', 'workboat', 'fishing'], buoys: true};
  }
  const straitFilm = key === 'cinematic_strait';
  if (straitFilm || kinds.has('shore_cable') || key === 'cable_survey' || key === 'cable_recheck') {
    // The island link is a different job from the export line on the wind site.
    return {kind: 'strait', farm: null,
      coast: {arc: 12, pieces: 3, distance: [1700, 3100], height: [38, 100], toward: Math.PI / 2},
      vessels: straitFilm ? ['workboat'] : ['repair', 'workboat'], buoys: !straitFilm};
  }
  // Do not infer a lease from the absence of scenery. Unknown, dry and deep sites get open water.
  // These bounds describe the fixed foundations in this catalogue, not an engineering limit.
  const offshore = {kind: 'open-sea', farm: null, coast: null,
    vessels: ['coaster', 'fishing', 'workboat'], buoys: false};
  const depth = world?.seabed_depth;
  if (depth < 15 || depth > 60 || world?.terrain?.depths?.some(row => row.some(d => d <= 0))) {
    return offshore;
  }
  const support = kinds.has('cable_protection') ? 'repair' : 'coaster';
  if (anyOf(kinds, JACKET_KINDS)) {
    return {kind: 'farm', farm: {type: 'jacket', mode: 'inside', anchor: anchorOf(world, JACKET_KINDS, centre)},
      coast: null, vessels: ['ctv', support, 'fishing'], buoys: true};
  }
  if (anyOf(kinds, MONOPILE_KINDS)) {
    return {kind: 'farm', farm: {type: 'large', mode: 'inside', anchor: anchorOf(world, MONOPILE_KINDS, centre)},
      coast: null, vessels: ['ctv', support], buoys: true};
  }
  if (key === 'open_water') return {...offshore, farm: {type: 'mid', mode: 'distant'}, buoys: true};
  return offshore;
}

// Walkway, pool and submerged spools stay fixed. Older hosts may lack the fixed_spool flag.
export function launchesFromBoat(world) {
  return Boolean(world?.spool) && !world.fixed_spool && world.scenario?.key !== 'aquaculture_pen_inside' &&
    Math.abs(world.spool[2] ?? 0) <= 1e-6 &&
    !world.scenario?.enclosed && surfacePlan(world).kind !== 'indoor';
}

// Coastline ------------------------------------------------------------------------------------------------

function ridgeNoise(x, seed) {
  let sum = 0;
  let amplitude = 0.55;
  let frequency = 1;
  for (let octave = 0; octave < 3; octave++) {
    sum += amplitude * Math.sin(x * frequency * 6.1 + seed * (octave + 1.7)) *
      Math.cos(x * frequency * 3.7 - seed * 0.9 * octave);
    amplitude *= 0.5;
    frequency *= 2.1;
  }
  return sum;
}

// A ridge of land: a vertical card along an arc facing the site, its top a noisy hill profile tapering to the
// sea at both ends. Far away and hazed it reads as a low band of coast.
function ridgeGeometry(start, span, distance, height, seed, hex, steps) {
  const positions = [];
  const colours = [];
  const index = [];
  const top = new THREE.Color(hex);
  const foot = top.clone().multiplyScalar(0.8);
  for (let i = 0; i <= steps; i++) {
    const k = i / steps;
    const angle = start + span * k;
    const taper = Math.min(1, Math.sin(Math.PI * k) * 2.4) ** 0.7;
    const h = height * taper * (0.62 + 0.38 * ridgeNoise(k * 3 + seed, seed));
    const d = distance * (1 + 0.04 * ridgeNoise(k * 2 + 5, seed + 3));
    const x = Math.cos(angle) * d;
    const z = Math.sin(angle) * d;
    positions.push(x, -4, z, x, h, z);
    colours.push(foot.r, foot.g, foot.b, top.r, top.g, top.b);
    if (i < steps) {
      const a = i * 2;
      index.push(a, a + 2, a + 1, a + 1, a + 2, a + 3);
    }
  }
  const g = new THREE.BufferGeometry();
  g.setAttribute('position', new THREE.Float32BufferAttribute(positions, 3));
  g.setAttribute('color', new THREE.Float32BufferAttribute(colours, 3));
  g.setIndex(index);
  g.computeVertexNormals();
  // Light it as land facing the site, a little upward.
  const normals = g.attributes.normal;
  for (let i = 0; i < normals.count; i++) {
    const n = new THREE.Vector3(-positions[i * 3], 0, -positions[i * 3 + 2]).normalize();
    n.y = 0.45;
    n.normalize();
    normals.setXYZ(i, n.x, n.y, n.z);
  }
  return g;
}

function buildCoast(group, centre, plan, random, detail) {
  const coast = plan.coast;
  const pieces = coast.pieces || 1;
  const steps = detail === 'low' ? 40 : 90;
  const parts = [];
  const facing = Number.isFinite(coast.toward) ? coast.toward : random() * Math.PI * 2;
  for (let piece = 0; piece < pieces; piece++) {
    const span = THREE.MathUtils.degToRad(coast.arc) * (0.7 + random() * 0.3);
    const middle = facing + (pieces > 1 ? (piece - (pieces - 1) / 2) * 0.9 : 0) + (random() - 0.5) * 0.3;
    const distance = THREE.MathUtils.lerp(coast.distance[0], coast.distance[1], random());
    const height = THREE.MathUtils.lerp(coast.height[0], coast.height[1], random());
    parts.push(ridgeGeometry(middle - span / 2, span, distance, height, random() * 10, '#5c6a55', steps));
    const ridgeSeed = random() * 10;
    if (detail !== 'low' && pieces === 1) {
      // A taller, paler range behind the coast; the haze makes it the faintest band.
      parts.push(ridgeGeometry(middle - span * 0.42, span * 0.84, distance * 1.25, height * 1.7, ridgeSeed,
        '#66735f', steps));
    }
  }
  const mesh = horizonMesh(new THREE.Mesh(mergeGeometries(parts, false), horizonMaterial()));
  for (const part of parts) part.dispose();
  mesh.name = 'surface-coast';
  mesh.position.set(centre.x, 0, centre.z);
  group.add(mesh);
  return mesh;
}

// Vessels --------------------------------------------------------------------------------------------------

function coloured(geometry, hex) {
  const c = new THREE.Color(hex);
  const count = geometry.attributes.position.count;
  const colours = new Float32Array(count * 3);
  for (let i = 0; i < count; i++) colours.set([c.r, c.g, c.b], i * 3);
  geometry.setAttribute('color', new THREE.BufferAttribute(colours, 3));
  geometry.deleteAttribute('uv');
  return geometry;
}

function block(w, h, l, x, y, z, hex) {
  const g = new THREE.BoxGeometry(w, h, l);
  g.translate(x, y, z);
  return coloured(g, hex);
}

function post(radius, y0, y1, x, z, hex) {
  const g = new THREE.CylinderGeometry(radius, radius, y1 - y0, 5, 1, true);
  g.translate(x, (y0 + y1) / 2, z);
  return coloured(g, hex);
}

// Flat-sided hull: transom stern, parallel body, straight raked bow to a point (plan view), from y0 to y1.
function hull(length, beam, y0, y1, bowShare, hex) {
  const half = beam / 2;
  const stern = -length / 2;
  const shoulder = length / 2 - length * bowShare;
  const shape = new THREE.Shape();
  shape.moveTo(-half, -stern);
  shape.lineTo(half, -stern);
  shape.lineTo(half, -shoulder);
  shape.lineTo(0, -length / 2);
  shape.lineTo(-half, -shoulder);
  shape.closePath();
  const g = new THREE.ExtrudeGeometry(shape, {depth: y1 - y0, bevelEnabled: false});
  g.rotateX(-Math.PI / 2);
  g.translate(0, y0, 0);
  return coloured(g, hex);
}

// The bow fender projects ahead of both 13 m hull tips. Its back meets the full-width deck.
const CTV_FENDER_FACE = 13.6;
const CTV_FENDER_DEPTH = 0.9;

// Each builder returns parts in the vessel frame: bow on +z, waterline at y = 0.
const VESSEL_BUILDERS = {
  // Crew transfer vessel: a 26 m catamaran, dark hulls, flat working deck forward of a white wheelhouse.
  ctv() {
    const stern = -12;
    const fore = CTV_FENDER_FACE - CTV_FENDER_DEPTH;
    return [
      hull(26, 2.6, -1.2, 2.0, 0.25, '#2f3438').translate(-3.2, 0, 0),
      hull(26, 2.6, -1.2, 2.0, 0.25, '#2f3438').translate(3.2, 0, 0),
      block(9.0, 1.0, fore - stern, 0, 2.4, (fore + stern) / 2, '#e2a21a'),
      block(6.6, 2.6, 7.5, 0, 4.2, -1.5, '#e9ecec'),
      block(5.2, 0.9, 5.5, 0, 6.0, -2.0, '#2c3238'),
      block(8.4, 0.9, CTV_FENDER_DEPTH, 0, 2.6, CTV_FENDER_FACE - CTV_FENDER_DEPTH / 2, '#1d1f22'),
      post(0.08, 6.4, 10.0, 0, -3.0, '#d9dcdc')
    ];
  },
  // Small general cargo ship (about 90 m): dark hull, hatch covers, superstructure and funnel aft.
  // The story vessel at several hundred metres, built as one untextured silhouette.
  repair() {
    const parts = [
      hull(78, 15, -4.6, 5.5, .27, '#304d68'),
      block(13.6, 9, 16, 0, 10, 14, '#d8dfdb'),
      block(12.2, 2, 8, 0, 15.5, 17, '#293237'),
      block(12.6, .6, 8.5, 0, 16.8, 17, '#e0dfd8'),
      block(3, 6, 4, 0, 16, 9.8, '#eeeeea'),
      post(.25, 17, 26, 0, 16.4, '#dce1df'),
      block(5.6, .27, .4, 0, 22, 16, '#33444d'),
      block(8.86, 1, .96, 0, 14.7, -38.5, '#edaa19'),
      block(2.5, 3.5, 3, 0, 7, -38.5, '#edaa19')
    ];
    for (const side of [-1, 1]) {
      parts.push(block(.8, 9.2, .9, side * 4.22, 10, -37.7, '#edaa19'));
      parts.push(block(2, 1.6, 6, side * 7.24, 10, 11.4, '#f06a1c'));
      parts.push(block(3.2, 3.6, 3.6, side * 3.34, 7.3, -23.5, '#9f422f'));
    }
    return parts;
  },
  coaster() {
    return [
      hull(90, 14, -3, 5.5, 0.16, '#24323f'),
      block(13.6, 0.7, 88, 0, 5.4, -1, '#8b2a22'),
      block(11.5, 1.6, 22, 0, 6.6, 18, '#5b6670'),
      block(11.5, 1.6, 22, 0, 6.6, -6, '#5b6670'),
      block(13.4, 9.0, 11, 0, 10.0, -36, '#eceeee'),
      block(16.0, 1.6, 4.2, 0, 15.2, -33.5, '#eceeee'),
      block(2.6, 4.8, 3.0, 0, 16.4, -40, '#2a2c2e'),
      post(0.25, 5.5, 20, 0, 31, '#d9dcdc'),
      post(0.18, 16, 24, 0, -34, '#d9dcdc')
    ];
  },
  // Coastal fishing boat (about 18 m): white hull with a blue band, wheelhouse forward, masts and booms.
  fishing() {
    return [
      hull(18, 5, -1, 2.0, 0.3, '#e7eaea'),
      block(5.1, 0.45, 17, 0, 1.4, -0.4, '#2c5ea8'),
      block(3.6, 2.6, 4.2, 0, 3.3, 2.5, '#eef0f0'),
      block(3.8, 0.3, 4.6, 0, 4.7, 2.5, '#2c5ea8'),
      post(0.1, 2, 10, 0, 5.5, '#c9cccc'),
      post(0.1, 2, 7.5, 0, -6, '#c9cccc')
    ];
  },
  // Survey and supply workboat (about 30 m): high bow, bridge forward, open aft deck with an A-frame.
  workboat() {
    return [
      hull(30, 8, -2, 3.2, 0.24, '#2e4a66'),
      block(7.8, 1.8, 7, 0, 4.1, 9, '#2e4a66'),
      block(7.0, 3.0, 8, 0, 6.2, 5.5, '#eceeee'),
      block(6.0, 1.1, 5.5, 0, 8.2, 6, '#2b3036'),
      post(0.3, 3.2, 9, -3.2, -13.5, '#e0a81c'),
      post(0.3, 3.2, 9, 3.2, -13.5, '#e0a81c'),
      block(7.0, 0.6, 0.6, 0, 9.1, -13.5, '#e0a81c'),
      post(0.1, 8.8, 13.5, 0, 5, '#d9dcdc')
    ];
  }
};

function vesselMesh(name) {
  const parts = VESSEL_BUILDERS[name]().map((part) => (part.index ? part.toNonIndexed() : part));
  for (const part of parts) {
    if (!part.attributes.normal) part.computeVertexNormals();
  }
  const mesh = horizonMesh(new THREE.Mesh(mergeGeometries(parts, false), horizonMaterial()));
  for (const part of parts) part.dispose();
  mesh.name = `vessel-${name}`;
  return mesh;
}

// A transfer vessel presses its bow against a monopile landing or waits off a jacket without one.
function placeVessel(name, centre, random, farm, bearing, lane) {
  const v = vesselMesh(name);
  const group = new THREE.Group();
  group.add(v);
  let speed = 0;
  if (name === 'ctv' && farm?.turbines?.length) {
    const nearest = farm.turbines.reduce((best, t) => {
      const d = Math.hypot(t.x - centre.x, t.z - centre.z);
      return d < best.d ? {t, d} : best;
    }, {t: null, d: Infinity}).t;
    // The landing is on local +z, rotated with the tower (wind_farm.js).
    const type = TURBINE_TYPES[farm.type];
    const reach = type.fender
      ? type.tpDiameter / 2 + type.fender.offset + type.fender.radius + CTV_FENDER_FACE
      : type.jacketHalf + 16;
    group.position.set(nearest.x + Math.sin(nearest.yaw) * reach, 0, nearest.z + Math.cos(nearest.yaw) * reach);
    group.rotation.y = Math.atan2(nearest.x - group.position.x, nearest.z - group.position.z);
    return {v: group, ph: random() * 6.28, speed};
  }
  const range = {repair: [275, 380], coaster: [3200, 5200], fishing: [700, 1900],
    workboat: [450, 1200], ctv: [500, 1200]}[name];
  // Outbound tracks cannot cross the shoreline or each other. In the farm the first outbound row is
  // staggered by half a column. Keep the narrow outbound lanes in the gap on either side of the centre.
  const a = farm ? bearing : bearing + lane * 0.7 + (random() - 0.5) * 0.18;
  const lateral = farm ? lane * 160 : 0;
  const d = THREE.MathUtils.lerp(range[0], range[1], random());
  group.position.set(centre.x + Math.cos(a) * d - Math.sin(a) * lateral, 0,
    centre.z + Math.sin(a) * d + Math.cos(a) * lateral);
  group.rotation.y = Math.PI / 2 - a;
  speed = {repair: 0, coaster: 4.5, fishing: 1.2, workboat: 0, ctv: 0}[name] * (random() < 0.6 ? 1 : 0);
  return {v: group, ph: random() * 6.28, speed};
}

// Navigation buoys ------------------------------------------------------------------------------------------

function buildBuoys(group, centre, random, positions) {
  const buoys = [];
  const cols = positions?.length === 4 ? [0xc62828, 0x2e7d32] : [0xf2c200, 0xc62828, 0x2e7d32, 0xf2c200];
  const material = (color) => new THREE.MeshStandardMaterial({color, roughness: 0.5, metalness: 0.05});
  for (let i = 0; i < (positions?.length ?? 5); i++) {
    const a = i * 1.26 + random() * 0.4;
    const d = 70 + random() * 90;
    const b = new THREE.Group();
    const m = material(cols[i % cols.length]);
    b.add(new THREE.Mesh(new THREE.CylinderGeometry(0.9, 1.1, 1.6, 16), m));
    const mast = new THREE.Mesh(new THREE.CylinderGeometry(0.12, 0.12, 2.6, 8), m);
    mast.position.y = 2;
    b.add(mast);
    const top = new THREE.Mesh(new THREE.ConeGeometry(0.5, 0.8, 12), material(0x222222));
    top.position.y = 3.5;
    b.add(top);
    const lamp = new THREE.Mesh(new THREE.SphereGeometry(0.16, 8, 6), new THREE.MeshBasicMaterial({color: 0xfff1a8}));
    lamp.position.y = 4.05;
    b.add(lamp);
    if (positions) b.position.set(positions[i][0], 0, positions[i][1]);
    else b.position.set(centre.x + Math.cos(a) * d, 0, centre.z + Math.sin(a) * d);
    group.add(b);
    buoys.push({b, lamp, ph: random() * 6.28});
  }
  return buoys;
}

// Assembly -------------------------------------------------------------------------------------------------

// Harbour marks form a pair at each end of the approach. Rotate them with the wall, even on random sites.
function channelMarks(world, coast) {
  const wall = world.obstacles?.find(ob => ob.type === 'wall');
  const hull = world.obstacles?.find(ob => ob.type === 'ship_hull');
  const origin = P(wall?.point ?? hull?.center ?? [0, 0, 0]);
  const x = Math.cos(coast.toward);
  const z = Math.sin(coast.toward);
  // Keep both gates outside the cable ship's berth in the harbour sequence.
  return [[110, -54], [110, 54], [240, -54], [240, 54]].map(function project([off, side]) {
    return [origin.x - off * x - side * z, origin.z - off * z + side * x];
  });
}

/** Builds the whole above-water set. time: {value} uniform with the scene time (turns the rotors). */
export function buildSurfaceSet(world, centre, random, {detail = 'medium', time = {value: 0}} = {}) {
  const group = new THREE.Group();
  group.name = 'surface-set';
  const plan = surfacePlan(world, centre);
  group.userData.plan = plan;
  // A separate stream prevents unrelated changes to the underwater random draws from moving a whole bay.
  const seed = world.world_seed ?? world.scenario?.seed;
  if (seed != null) random = seeded(`surface:${plan.kind}:${plan.farm?.type ?? ''}:${seed}`);
  const origin = plan.coast ? new THREE.Vector3() : centre.clone();
  let bearing;
  let farm = null;
  if (plan.farm) {
    const windAngle = random() * Math.PI * 2;
    const farmPlan = {...plan.farm, windAngle};
    if (farmPlan.mode === 'distant') {
      // Up- or downwind of the site, so the rows recede from it rather than run past it.
      farmPlan.bearing = windAngle + (random() < 0.5 ? 0 : Math.PI) + (random() - 0.5) * 0.6;
      farmPlan.offset = 2600 + random() * 900;
      bearing = farmPlan.bearing + Math.PI;
    } else {
      bearing = windAngle + Math.PI;
      origin.x += plan.farm.anchor.x;
      origin.z += plan.farm.anchor.z;
    }
    farm = buildWindFarm(group, centre, farmPlan, random, {detail, time});
    farm.type = plan.farm.type;
    group.userData.farmCentre = farm.centre.clone();
    group.userData.turbines = farm.turbines.length;
    // Inside a farm the inspected foundation is one of its turbines: draw what stands above the water.
    if (farmPlan.mode === 'inside') farm.site = buildSiteTopside(group, world, plan.farm, farm, time, detail);
  }
  if (plan.coast) {
    buildCoast(group, origin, plan, random, detail);
    bearing = (plan.coast.toward ?? 0) + Math.PI;
  }
  bearing ??= random() * Math.PI * 2;
  const vessels = plan.vessels.map(function traffic(name, index) {
    return placeVessel(name, origin, random, farm, bearing, index - (plan.vessels.length - 1) / 2);
  });
  for (const vessel of vessels) group.add(vessel.v);
  // In the shallows the breakwater runs from x=-135 to x=15 at z=-72 (harbor_shallows_scene.js).
  // Keep traffic offshore and place the channel marks west of the head, clear of the pontoon and yard.
  const shallows = world.scenario?.key === 'harbor_shallows';
  if (shallows) {
    // Keep the 30 m boat away from the repair vessel passing the entrance along z = -186.
    const anchorage = [[-190, -820], [86, -273], [290, -420]];
    vessels.forEach(function moor({v}, index) {
      v.position.set(anchorage[index][0], 0, anchorage[index][1]);
      vessels[index].speed = 0;
    });
  }
  const marks = shallows ? [[38, -37], [65, -89], [28, -106]]
    : plan.kind === 'harbour' ? channelMarks(world, plan.coast) : null;
  const buoys = plan.buoys ? buildBuoys(group, origin, random, marks) : [];
  return {group, vessels, buoys, plan, farm};
}
