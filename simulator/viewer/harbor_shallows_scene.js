// Harbour shallows (directed prologue site): concrete piles with their attached growth, a crab pot, the pontoon
// chain and its shackle from the harbour prop models, a quay face in place of the plain backdrop, and the town
// skyline above it: portal cranes, sheds, buildings of uneven height, hills and a breakwater.
// Everything above the waterline except the pontoon float is out of the vehicle's reach and has no collider.
import * as THREE from 'three';
import {along, buildPiles, harborYard, pileSkin} from './harbor.js';
import {prop} from './harbor_props.js';

export const SHALLOWS_SCENARIO = 'harbor_shallows';

// Muted paint for the skyline. No livery, lettering or vessel name anywhere.
const PAINT = Object.freeze({
  craneOxide: [0x8a4a32, .82],
  shedCladding: [0x8f9ea3, .9],
  townPlaster: [0xb9b2a2, .95],
  townShade: [0x6d6c66, .95],
  hill: [0x46534b, 1],
  breakwater: [0x8d8b84, .97],
  beacon: [0x3d7a52, .7],
  superWhite: [0xd5d4cc, .8],
  quayRunoff: [0x7d4a2a, .93],
  pontoonFloat: [0x3a3f40, .82],
  pontoonSlime: [0x4b5434, 1],
  deckTimber: [0x7c6a52, .92],
});

// The yard of harbor.js was laid out behind a quay at north 42 m. Shift it behind this quay (north 14 m).
const YARD = Object.freeze({dz: -28, cranes: [-9, 13], sheds: [-27, 30], skyline: [-96, 96], skylineScale: 1.25});

function paintedMaterial(set) {
  const makeMaterial = set.makeMaterial;
  set.makeMaterial = function shallowsMaterial(kind) {
    const paint = PAINT[kind];
    if (!paint) return makeMaterial(kind);
    const material = new THREE.MeshStandardMaterial({color: paint[0], roughness: paint[1], metalness: 0});
    material.userData.structureKind = kind;
    return material;
  };
}

function boxPart(x, y, z, w, h, d, yaw = 0) {
  const geometry = new THREE.BoxGeometry(w, h, d);
  if (yaw) geometry.rotateY(yaw);
  return geometry.translate(x, y, z);
}

// The plain backdrop wall becomes a concrete quay face with a coping, joints and runoff streaks.
function quayFace(set, wall, seeded) {
  const north = wall.point[0];
  const top = -wall.top;
  const bottom = set.seabedY - .1;
  const face = new THREE.PlaneGeometry(wall.width, top - bottom, 6, 3);
  face.rotateY(Math.PI);
  face.translate(-wall.point[1], (top + bottom) / 2, north);
  set.add(face, 'concrete', [wall.name], 'solid', [wall]);
  set.addBatched('shallows-coping', boxPart(-wall.point[1], top + .12, north + .5, wall.width, .3, 1.3),
    'concrete', [], 'above', []);
  const rng = seeded('shallows-runoff');
  for (let x = -wall.width / 2 + 2; x < wall.width / 2 - 2; x += 2.2 + rng() * 3) {
    const length = .6 + rng() * 1.6;
    set.addBatched('shallows-runoff', boxPart(x, top - length / 2, north - .02, .12 + rng() * .25, length, .03),
      'quayRunoff', [], 'attached', []);
  }
}

// Mid-ground town between the sheds and the inland skyline: blocks with setbacks, rooftop tanks, a pair of silos.
function town(set, rng) {
  const plaster = [];
  const shade = [];
  for (let x = -70; x <= 70; x += 9 + rng() * 6) {
    if (Math.abs(x) < 8) continue;
    const width = 6 + rng() * 6;
    const height = 6 + rng() * rng() * 22;
    const z = 52 + rng() * 10;
    plaster.push(boxPart(x, height / 2, z, width, height, 7));
    if (rng() < .55) shade.push(boxPart(x - width * .2, height + 1.6, z, width * .45, 3.2, 5));
    if (rng() < .4) shade.push(boxPart(x + width * .25, height + .8, z + 1, 1.6, 1.6, 1.6));
    for (let floor = 3; floor < height - 1; floor += 3) {
      shade.push(boxPart(x, floor, z - 3.52, width * .82, .55, .05));
    }
  }
  for (const x of [-38, -33]) {
    const silo = new THREE.CylinderGeometry(2.4, 2.4, 19, 16);
    shade.push(silo.translate(x, 9.5, 46));
  }
  for (const part of plaster) set.addBatched('shallows-town', part, 'townPlaster', [], 'above', []);
  for (const part of shade) set.addBatched('shallows-town-shade', part, 'townShade', [], 'above', []);
}

// Two ridge lines far behind the town, so the skyline reads in layers through the haze.
function hills(set, rng) {
  for (const [z, height, span] of [[260, 55, 900], [420, 95, 1300]]) {
    const ridge = new THREE.PlaneGeometry(span, 1, 48, 1);
    const p = ridge.attributes.position;
    const phase = rng() * 10;
    for (let i = 0; i < p.count; i++) {
      const x = p.getX(i);
      const top = p.getY(i) > 0;
      const swell = .55 + .3 * Math.sin(x / 90 + phase) + .15 * Math.sin(x / 31 + phase * 2);
      p.setY(i, top ? height * swell : -2);
    }
    ridge.rotateY(Math.PI);
    set.addBatched('shallows-hills', ridge.translate(0, 0, z), 'hill', [], 'above', []);
  }
}

// A rubble breakwater with a wave wall closes the harbour to the south. Its head carries a starboard beacon.
function breakwater(set) {
  const section = new THREE.Shape();
  section.moveTo(-9, -1.5);
  section.lineTo(9, -1.5);
  section.lineTo(3, 2.7);
  section.lineTo(-3, 2.7);
  section.closePath();
  const mound = new THREE.ExtrudeGeometry(section, {depth: 150, bevelEnabled: false});
  mound.rotateY(-Math.PI / 2);
  mound.translate(15, 0, -72);
  set.addBatched('shallows-breakwater', mound, 'breakwater', [], 'above', []);
  set.addBatched('shallows-breakwater', boxPart(-60, 3.6, -73.5, 150, 1.8, 1.1), 'breakwater', [], 'above', []);
  const tower = new THREE.CylinderGeometry(.8, 1.1, 7, 10);
  set.addBatched('shallows-beacon', tower.translate(16, 6.2, -72), 'beacon', [], 'above', []);
  set.addBatched('shallows-beacon', new THREE.CylinderGeometry(.5, .5, 1.1, 8).translate(16, 10.3, -72),
    'superWhite', [], 'above', []);
}

// The pontoon float: a moulded float with a slimed waterline, a timber deck, a rubber rubbing strake round its
// sheer and four cleats. Every part stays inside the float's collision box (the ship outside the breakwater is
// the K2 cable-ship hull, staged by story/prologue.js for the one shot that shows it).
function pontoon(set, obstacles, consumed) {
  const ob = obstacles.find(item => item.name === 'Pontoon float');
  if (!ob) return;
  const [hx, hy, hz] = ob.half;
  const place = new THREE.Matrix4().makeRotationY(-ob.yaw_deg * Math.PI / 180)
    .setPosition(-ob.center[1], -ob.center[2], ob.center[0]);
  const width = 2 * hy;
  const length = 2 * hx;
  const top = hz - .2;
  const parts = {
    pontoonFloat: [boxPart(0, (top - hz) / 2, 0, width - .04, top + hz, length - .04)],
    pontoonSlime: [boxPart(0, -hz + .11, 0, width + .03, .22, length + .03)],
    rubber: [-1, 1].flatMap(side => [
      boxPart(side * (hy - .01), top - .14, 0, .12, .14, length + .1),
      boxPart(0, top - .14, side * (hx - .01), width + .1, .14, .12),
    ]),
    deckTimber: [],
    steel: [],
  };
  const boards = Math.floor(length / .16);
  for (let i = 0; i < boards; i++) {
    parts.deckTimber.push(boxPart(0, top + .035, -hx + .1 + i * (length - .2) / (boards - 1), width - .12, .07, .14));
  }
  for (const [x, z] of [[-1, -1], [-1, 1], [1, -1], [1, 1]]) {
    const at = [x * (hy - .2), z * (hx - .45)];
    parts.steel.push(boxPart(at[0], top + .12, at[1], .08, .08, .34), boxPart(at[0], top + .09, at[1], .07, .09, .1));
  }
  for (const [kind, list] of Object.entries(parts)) {
    for (const part of list) {
      part.applyMatrix4(place);
      const underwater = kind === 'pontoonFloat' || kind === 'pontoonSlime';
      set.addBatched('pontoon-' + kind, part, kind, underwater ? [ob.name] : [], underwater ? 'solid' : 'above',
        underwater ? [ob] : []);
    }
  }
  consumed.add(ob.name);
}

// Pontoon chain: links in two runs with the shackle model bridging the gap at the photo station.
function pontoonChain(set, obstacles, consumed) {
  const upper = obstacles.find(ob => ob.name === 'Pontoon chain upper');
  const lower = obstacles.find(ob => ob.name === 'Pontoon chain lower');
  const shackle = obstacles.find(ob => ob.name === 'Pontoon shackle');
  if (!upper || !lower || !shackle) return;
  for (const run of [upper, lower]) {
    const length = Math.abs(run.p1[2] - run.p0[2]);
    along(set, 'chain-links', run, .6, Math.max(1, Math.round(length / .6)));
    consumed.add(run.name);
  }
  const top = new THREE.Vector3(-upper.p1[1], -upper.p1[2], upper.p1[0]);
  const bottom = new THREE.Vector3(-lower.p0[1], -lower.p0[2], lower.p0[0]);
  const down = bottom.clone().sub(top);
  const rotation = new THREE.Quaternion().setFromUnitVectors(new THREE.Vector3(0, 1, 0), down.clone().normalize());
  // Show the bow broadside to a pilot coming in from the launch lane, south-west of the chain.
  const facing = Math.atan2(-upper.p1[1], upper.p1[0]);
  rotation.multiply(new THREE.Quaternion().setFromAxisAngle(new THREE.Vector3(0, 1, 0), facing + Math.PI / 2));
  const scale = new THREE.Vector3(1.4, down.length() / .66, 1.4);
  prop(set, 'shackle-chain', top, {rotation, scale, obstacles: [shackle]});
  consumed.add(shackle.name);
}

function crabPot(set, obstacles, consumed) {
  const pot = obstacles.find(ob => ob.name === 'Harbor crab pot');
  if (!pot) return;
  // Seated on the snag capsule's base point, as harbor.js seats the inspection pot.
  const base = new THREE.Vector3(-pot.point[1], -pot.point[2], pot.point[0]);
  const rotation = new THREE.Quaternion().setFromAxisAngle(new THREE.Vector3(0, 1, 0), -.35);
  prop(set, 'crab-pot', base, {rotation, scale: new THREE.Vector3(1, .65, 1), obstacles: [pot]});
  consumed.add(pot.name);
}

/** Build the harbour shallows dressing; a no-op for every other scenario. */
export function harborShallows(set, obstacles, consumed, seeded, boxAt) {
  if (set.world.scenario?.key !== SHALLOWS_SCENARIO) return;
  paintedMaterial(set);
  const piles = obstacles.filter(ob => ob.kind === 'pile');
  if (piles.length) buildPiles(set, piles, seeded, pileSkin(set));
  for (const ob of piles) consumed.add(ob.name);
  crabPot(set, obstacles, consumed);
  pontoonChain(set, obstacles, consumed);
  pontoon(set, obstacles, consumed);
  const wall = obstacles.find(ob => ob.name === 'Harbor backdrop');
  if (wall) {
    quayFace(set, wall, seeded);
    consumed.add(wall.name);
  }
  harborYard(set, seeded, boxAt, {...YARD, materials: {metal: 'craneOxide', roof: 'shedCladding'}});
  const rng = seeded('shallows-town');
  town(set, rng);
  hills(set, rng);
  breakwater(set);
}
