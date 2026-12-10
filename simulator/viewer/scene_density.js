// Scene density for the open-water and wreck scenes (task T1): attached growth, the mooring's rope riser and the
// lost pot that dress the server's new fittings (qysim/scene_density.py), and growth on the wreck model's
// forecastle. Everything reuses the CC0 harbour models already shipped in
// models/harbor (credits in models/CREDITS.md), drawn through harbor_props.js with its distance bands, so no new
// asset bytes are loaded. Collidable pieces (chains, plates, boom, buoy, sinker) are drawn by structures.js from
// their obstacles; this module only adds growth thinner than the scene tolerance, draws the rope riser on its
// collider and draws the lost pot inside its snag capsule.
//
//   sceneDensity(set, obstacles, consumed);   // from buildStructures(); a no-op for every other scenario
//   wreckModelGrowth(envGroup, world);         // from the environment; null for every other scenario
import * as THREE from 'three';
import {growth, prop} from './harbor_props.js';

const UP = new THREE.Vector3(0, 1, 0);
// Wreck-frame points (metres: +x bow, +y port, +z up from the model origin) on the listed forecastle.
// Starboard rail, windlass and bitts, where encrusting growth gathers on an old wreck at this depth.
const WRECK_GROWTH = [
  [14.8, -4.95, 3.9, 0], [16.9, -4.95, 3.9, 1], [17.8, -4.9, 3.92, 2], [18.9, -4.7, 3.97, 0],
  [19.8, -4.45, 4.06, 1], [20.9, -4.05, 4.17, 2], [21.8, -3.6, 4.27, 0], [22.7, -3.15, 4.42, 1],
  [18.1, -1.3, 6.2, 2], [18.0, -2.4, 5.6, 0], [17.4, -3.3, 4.38, 1], [19.4, -0.2, 5.15, 2],
];
// Structure material for the rope riser: dark grey under a thin growth cover, as a fouled mooring line.
const ROPE_LOOK = 'monopileSteel';
const GROWTH_MODELS = ['barnacles-60', 'filaments-ascidians', 'barnacles-30'];
// The forecastle lists about 14 degrees to starboard (deck height falls from port to starboard).
const WRECK_LIST = THREE.MathUtils.degToRad(14);

function toThree(ned) {
  return new THREE.Vector3(-ned[1], -ned[2], ned[0]);
}

/** Map a point in a scene model's frame (+x forward, +y to port, +z up) to three space. */
function modelPoint(model, local) {
  const h = THREE.MathUtils.degToRad(model.heading_deg);
  const c = Math.cos(h);
  const s = Math.sin(h);
  const north = model.origin[0] + c * local[0] + s * local[1];
  const east = model.origin[1] + s * local[0] - c * local[1];
  const depth = model.origin[2] - local[2];
  return toThree([north, east, depth]);
}

function seededTurns(text) {
  let state = 2166136261;
  for (const char of text) state = Math.imul(state ^ char.charCodeAt(0), 16777619) >>> 0;
  return function nextTurn() {
    state = Math.imul(state ^ (state >>> 15), 2246822519) >>> 0;
    state = (state + 0x6d2b79f5) >>> 0;
    return state / 4294967296;
  };
}

// Deck rotation of the wreck: turn to the ship's heading, then roll by the list about the ship's length.
function deckRotation(model, spin) {
  const heading = THREE.MathUtils.degToRad(model.heading_deg);
  const yaw = new THREE.Quaternion().setFromAxisAngle(UP, -heading + spin);
  const along = new THREE.Vector3(Math.sin(-heading), 0, Math.cos(heading)).normalize();
  const roll = new THREE.Quaternion().setFromAxisAngle(along, WRECK_LIST);
  return roll.multiply(yaw);
}

function wreckDressing(set, obstacles, consumed) {
  const turn = seededTurns('Wreck plates');
  // Fallen plates carry a thin crust of the same growth on their upper faces (inside the scene tolerance).
  for (const ob of obstacles.filter((o) => o.kind === 'wreck_plate')) {
    const top = toThree([ob.center[0], ob.center[1], ob.center[2] - ob.half[2]]);
    const rotation = new THREE.Quaternion().setFromAxisAngle(UP, turn() * Math.PI * 2);
    prop(set, GROWTH_MODELS[Math.floor(turn() * 3)], top, {rotation, scale: new THREE.Vector3(1, .6, 1)});
  }
  const pot = obstacles.find((o) => o.name === 'Wreck lost pot');
  if (pot) {
    const rotation = new THREE.Quaternion().setFromAxisAngle(UP, .6);
    prop(set, 'crab-pot', toThree(pot.p0), {rotation, scale: new THREE.Vector3(1, .65, 1), obstacles: [pot]});
    consumed.add(pot.name);
  }
}

/**
 * Encrusting growth on the wreck model's forecastle rail, windlass and bitts. The wreck is a scene model, not a
 * structure obstacle, so this growth lives in the environment group (decorative, under 0.1 m thick).
 */
export function wreckModelGrowth(group, world) {
  if (world.scenario?.key !== 'wreck_survey') return null;
  const model = (world.obstacles || []).find((ob) => ob.type === 'model' && ob.kind === 'wreck');
  if (!model) return null;
  const holder = new THREE.Group();
  holder.name = 'wreck-growth';
  group.add(holder);
  const host = {group: holder, world, anchor: function noAnchor() {}};
  const turn = seededTurns(model.name);
  for (const [x, y, z, kind] of WRECK_GROWTH) {
    const size = .8 + turn() * .5;
    prop(host, GROWTH_MODELS[kind], modelPoint(model, [x, y, z]), {
      rotation: deckRotation(model, turn() * Math.PI * 2), scale: new THREE.Vector3(size, size, size)});
  }
  return holder;
}

// Barnacles and ascidians round the buoy's wetted hull, bent to its radius like the harbour pile growth.
function buoyGrowth(set, obstacles) {
  const buoy = obstacles.find((o) => o.kind === 'marker_buoy');
  if (!buoy) return;
  const turn = seededTurns(buoy.name);
  const modules = [];
  for (let i = 0; i < 12; i++) {
    const angle = i / 12 * Math.PI * 2 + turn() * .3;
    const depth = .2 + (i % 4) * .17;
    const name = i % 3 === 2 ? 'filaments-ascidians' : 'barnacles-' + (i % 2 ? 30 : 60);
    const at = new THREE.Vector3(-buoy.p0[1] + buoy.radius * Math.sin(angle), -depth,
      buoy.p0[0] + buoy.radius * Math.cos(angle));
    const rotation = new THREE.Quaternion().setFromAxisAngle(UP, angle);
    modules.push({name, matrix: new THREE.Matrix4().compose(at, rotation, new THREE.Vector3(1, 1, 1))});
  }
  growth(set, buoy, modules);
}

// The buoy's synthetic rope riser: a dark, fouled line. The default hawser look (light rubber) reads as a
// bright streak in sunlit open water, so the rope is drawn here and consumed.
function ropeRiser(set, obstacles, consumed) {
  for (const ob of obstacles.filter((o) => o.kind === 'hawser' && o.name.startsWith('Site mooring riser'))) {
    const start = toThree(ob.p0);
    const end = toThree(ob.p1);
    const length = start.distanceTo(end);
    const geometry = new THREE.CylinderGeometry(ob.radius - .004, ob.radius - .004, length, 8, 1, true);
    const rotation = new THREE.Quaternion().setFromUnitVectors(UP, end.clone().sub(start).normalize());
    geometry.applyQuaternion(rotation);
    geometry.translate((start.x + end.x) / 2, (start.y + end.y) / 2, (start.z + end.z) / 2);
    set.add(geometry, ROPE_LOOK, [ob.name], 'solid', [ob]);
    consumed.add(ob.name);
  }
}

/** Dress the T1 scenes; every other scenario is left untouched. */
export function sceneDensity(set, obstacles, consumed) {
  const key = set.world.scenario?.key;
  if (key === 'wreck_survey') wreckDressing(set, obstacles, consumed);
  else if (key === 'open_water') {
    buoyGrowth(set, obstacles);
    ropeRiser(set, obstacles, consumed);
  }
}
