// Scene density for the open-water and wreck scenes (task T1). It dresses the server's new fittings
// (qysim/scene_density.py): growth on the wreck's fallen plates and forecastle and the lost crab pot, reusing the
// CC0 harbour models already shipped in models/harbor (credits in models/CREDITS.md) through harbor_props.js and
// its distance bands, so no new asset bytes are loaded; and the open-water mooring's buoy and rope riser, drawn
// on their colliders with plain textureless materials. Chains, plates, the boom and the sinker are drawn by
// structures.js from their obstacles.
//
//   sceneDensity(set, obstacles, consumed);   // from buildStructures(); a no-op for every other scenario
//   wreckModelGrowth(envGroup, world);         // from the environment; null for every other scenario
import * as THREE from 'three';
import {prop} from './harbor_props.js';

const UP = new THREE.Vector3(0, 1, 0);
// Wreck-frame points (metres: +x bow, +y port, +z up from the model origin) on the listed forecastle.
// Starboard rail, windlass and bitts, where encrusting growth gathers on an old wreck at this depth.
const WRECK_GROWTH = [
  [14.8, -4.95, 3.9, 0], [16.9, -4.95, 3.9, 1], [17.8, -4.9, 3.92, 2], [18.9, -4.7, 3.97, 0],
  [19.8, -4.45, 4.06, 1], [20.9, -4.05, 4.17, 2], [21.8, -3.6, 4.27, 0], [22.7, -3.15, 4.42, 1],
  [18.1, -1.3, 6.2, 2], [18.0, -2.4, 5.6, 0], [17.4, -3.3, 4.38, 1], [19.4, -0.2, 5.15, 2],
];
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

// The marker buoy: weathered yellow paint above the waterline grading into olive growth below, a rounded bottom
// over its capsule. Vertex colours, no textures: the open-water spawn frame stays inside its texture budget.
const BUOY_PAINT = new THREE.Color(0xb88f2c);
const BUOY_GROWTH = new THREE.Color(0x5b5431);
const BUOY_DEEP = new THREE.Color(0x2c3023);

function buoyProfile(radius, top, bottom) {
  const points = [new THREE.Vector2(0, top + .08), new THREE.Vector2(radius * .7, top + .06),
    new THREE.Vector2(radius, top)];
  for (let i = 0; i <= 12; i++) points.push(new THREE.Vector2(radius, top + (bottom - top) * i / 12));
  for (let i = 1; i <= 8; i++) {
    const angle = i / 8 * Math.PI / 2;
    points.push(new THREE.Vector2(Math.max(radius * Math.cos(angle), .001), bottom - radius * Math.sin(angle)));
  }
  return points;
}

// Paint above the waterline; below it, patchy growth that thickens and darkens with depth.
function buoyColours(geometry, seed) {
  const turn = seededTurns(seed);
  const position = geometry.attributes.position;
  const colours = new Float32Array(position.count * 3);
  const colour = new THREE.Color();
  for (let i = 0; i < position.count; i++) {
    const y = position.getY(i);
    const wet = THREE.MathUtils.clamp(-y / .3, 0, 1);
    const patch = turn() < .45 ? 1 : .35;
    colour.copy(BUOY_PAINT).lerp(BUOY_GROWTH, wet * (.55 + .45 * patch));
    colour.lerp(BUOY_DEEP, wet * patch * .55 + THREE.MathUtils.clamp(-(y + .9) / .5, 0, 1) * .4);
    colour.multiplyScalar(.8 + turn() * .3);
    colour.toArray(colours, i * 3);
  }
  geometry.setAttribute('color', new THREE.BufferAttribute(colours, 3));
}

function drawBuoy(set, obstacles, consumed) {
  const buoy = obstacles.find((o) => o.kind === 'marker_buoy');
  if (!buoy) return;
  const top = toThree(buoy.p0);
  const bottom = toThree(buoy.p1);
  const radius = buoy.radius - .01;
  const geometry = new THREE.LatheGeometry(buoyProfile(radius, top.y, bottom.y), 32);
  geometry.translate(top.x, 0, top.z);
  buoyColours(geometry, buoy.name);
  consumed.add(buoy.name);
  const material = new THREE.MeshStandardMaterial({vertexColors: true, roughness: .8, metalness: .05});
  material.userData.structureKind = 'markerBuoy';
  addPlainMesh(set, geometry, material, buoy);
}

// Add a mesh with its own plain material the way StructureSet.addMesh does. Going through set.add would first
// build a scanned structure material whose texture requests start at once, even if it is replaced: in the
// open-water room every page passes through before a launch scene, those early scan loads changed when the
// next scene's textures arrived (the cold open's topside maps).
function addPlainMesh(set, geometry, material, ob) {
  const mesh = new THREE.Mesh(geometry, material);
  mesh.userData.paintable = true;
  mesh.userData.colliders = [ob.name];
  mesh.userData.role = 'solid';
  set.group.add(mesh);
  if (!set.entries.has(ob.name)) set.entries.set(ob.name, {mesh, ob});
  return mesh;
}

// The buoy's synthetic rope riser: a dark, fouled line. The default hawser look (light rubber) reads as a
// bright streak in sunlit open water, so the rope is drawn here and consumed (plain material, no textures).
// Plain material for the rope riser: a dark fouled line (no textures). Its own kind keeps structures.js
// mergeByMaterial from merging the rope with the buoy or the site steel.
function ropeMaterial() {
  const material = new THREE.MeshStandardMaterial({color: 0x2f2e27, roughness: .9, metalness: 0});
  material.userData.structureKind = 'mooringRope';
  return material;
}

function ropeRiser(set, obstacles, consumed) {
  for (const ob of obstacles.filter((o) => o.kind === 'hawser' && o.name.startsWith('Site mooring riser'))) {
    const start = toThree(ob.p0);
    const end = toThree(ob.p1);
    const length = start.distanceTo(end);
    const geometry = new THREE.CylinderGeometry(ob.radius - .004, ob.radius - .004, length, 8, 1, true);
    const rotation = new THREE.Quaternion().setFromUnitVectors(UP, end.clone().sub(start).normalize());
    geometry.applyQuaternion(rotation);
    geometry.translate((start.x + end.x) / 2, (start.y + end.y) / 2, (start.z + end.z) / 2);
    addPlainMesh(set, geometry, ropeMaterial(), ob);
    consumed.add(ob.name);
  }
}

// The mooring's concrete sinker, 23 m below the launch and far outside the visibility: a plain box, so the room
// loads no scanned concrete for it.
function plainSinker(set, obstacles, consumed) {
  const sinker = obstacles.find((o) => o.name === 'Site mooring sinker');
  if (!sinker) return;
  const [hx, hy, hz] = sinker.half;
  const centre = toThree(sinker.center);
  const geometry = new THREE.BoxGeometry(2 * hy - .01, 2 * hz - .01, 2 * hx - .01);
  geometry.rotateY(-THREE.MathUtils.degToRad(sinker.yaw_deg));
  geometry.translate(centre.x, centre.y, centre.z);
  const material = new THREE.MeshStandardMaterial({color: 0x6c695f, roughness: .95, metalness: 0});
  material.userData.structureKind = 'mooringSinker';
  addPlainMesh(set, geometry, material, sinker);
  consumed.add(sinker.name);
}

/** Dress the T1 scenes; every other scenario is left untouched. */
export function sceneDensity(set, obstacles, consumed) {
  const key = set.world.scenario?.key;
  if (key === 'wreck_survey') wreckDressing(set, obstacles, consumed);
  else if (key === 'open_water') {
    drawBuoy(set, obstacles, consumed);
    ropeRiser(set, obstacles, consumed);
    plainSinker(set, obstacles, consumed);
  }
}
