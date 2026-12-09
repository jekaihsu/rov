// Film sets: the game's own dive sites (offline world data from scene_previews.json, the same the menu backdrop
// draws) dressed with storyboard actors: the cable ship, the work boat and its deck crew, the vehicle with its
// lamps and tether, and a telecom cable laid on the seabed. Pure scene construction; stage3d.js renders it.
//
//   const set = await buildSet(spec, {worlds, detail, assets});
//   set.root          group to add to the scene
//   set.update(t)     moves and bobs the actors for film time t (seconds from the start of the film)
//   set.dispose()
import * as THREE from 'three';
import {Environment} from '../../environment.js';
import {buildStructures} from '../../structures.js';
import {createVehicleModel} from '../../vehicle_models.js';
import {placeWorkBoat} from '../../deploy_intro.js';
import {Humanoid} from '../../humanoid.js';
import {interpolateScalar, interpolateVector} from '../../trailer/camera_path.js';
import {buildCableShip} from './cable_ship.js';

const DEG = Math.PI / 180;

// Seabed depth (m, positive down) under a three.js point, bilinear in the world's terrain grid.
export function seabedDepth(world, x, z) {
  const terrain = world.terrain;
  if (!terrain) return world.seabed_depth;
  const [rows, columns] = terrain.size;
  const n = Math.max(0, Math.min(rows - 1.001, (z - terrain.origin[0]) / terrain.spacing));
  const e = Math.max(0, Math.min(columns - 1.001, (-x - terrain.origin[1]) / terrain.spacing));
  const n0 = Math.floor(n);
  const e0 = Math.floor(e);
  const fn = n - n0;
  const fe = e - e0;
  const row = terrain.depths;
  const top = row[n0][e0] * (1 - fe) + row[n0][e0 + 1] * fe;
  const bottom = row[n0 + 1][e0] * (1 - fe) + row[n0 + 1][e0 + 1] * fe;
  return top * (1 - fn) + bottom * fn;
}

// Position and heading of an actor at film time t: a fixed spot or a keyed path.
function placeActor(object, spec, t) {
  const path = spec.path || [{t: 0, position: spec.position, heading: spec.heading || 0}];
  const position = interpolateVector(path, 'position', t) || [0, 0, 0];
  object.position.fromArray(position);
  object.rotation.y = interpolateScalar(path, 'heading', t, spec.heading || 0) * DEG;
}

function bob(object, spec, t) {
  const phase = spec.phase || 0;
  const swell = spec.swell ?? 1;
  object.position.y += Math.sin(t * 0.55 + phase) * 0.22 * swell;
  object.rotation.z = Math.sin(t * 0.43 + phase) * 0.018 * swell;
  object.rotation.x = Math.sin(t * 0.37 + phase * 1.7) * 0.012 * swell;
}

function cableShipActor(spec) {
  const ship = buildCableShip({lights: spec.lights || 0});
  return {
    object: ship.group,
    update(t) {
      placeActor(ship.group, spec, t);
      bob(ship.group, {...spec, swell: (spec.swell ?? 1) * 0.5}, t);
    },
  };
}

// Hand targets (figure-local metres, +z forward, +x the figure's left) for the poses a film asks for.
const POSES = {
  stand: {handL: [0.24, 0.86, 0.04], handR: [-0.24, 0.86, 0.04]},
  rail: {handL: [0.22, 1.05, 0.38], handR: [-0.22, 1.05, 0.38], bend: 0.12},
  phone: {handL: [0.2, 0.9, 0.06], handR: [-0.12, 1.5, 0.1], head: [0.15, -0.05]},
  tablet: {handL: [0.14, 1.12, 0.32], handR: [-0.14, 1.1, 0.3], head: [0, -0.45], bend: 0.08},
};

function crewMember(human, colours, member, deck, stern) {
  const figure = new Humanoid(human, {helmet: 0xf4f4ef, ...colours, height: member.height || 1.75});
  figure.root.position.set(member.x, deck, stern + member.z);
  figure.root.rotation.y = (member.heading || 0) * DEG;
  figure.play('Idle', {at: member.at || 0});
  const pose = POSES[member.pose || 'stand'];
  const vector = value => value && new THREE.Vector3().fromArray(value);
  figure.pose = {handL: vector(pose.handL), handR: vector(pose.handR), head: pose.head, bend: pose.bend};
  return figure;
}

// The work boat, its deck crew and (optionally) the vehicle resting in the A-frame.
function workBoatActor(spec, assets) {
  const boat = placeWorkBoat({boat: assets.boat}, [0, 0, 0], [-1, 0, 0]);
  const holder = new THREE.Group();
  holder.add(boat);
  boat.position.set(0, 0, 0);
  boat.rotation.set(0, 0, 0);
  const deck = boat.userData.deckY;
  const stern = boat.userData.sternZ;
  const crew = [];
  if (assets.human) {
    for (const member of spec.crew || []) {
      const colours = member.vest === 'yellow' ? {shirt: 0x5b6770, pants: 0x30343a, vest: 0xffc21a}
        : {shirt: 0x2b3f55, pants: 0x2a2f36, vest: 0xff6a13};
      const figure = crewMember(assets.human, colours, member, deck, stern);
      boat.add(figure.root);
      crew.push(figure);
    }
  }
  let last = 0;
  return {
    object: holder,
    update(t) {
      placeActor(holder, spec, t);
      bob(holder, spec, t);
      const dt = Math.max(0, Math.min(0.1, t - last));
      last = t;
      for (const figure of crew) figure.update(dt, figure.pose);
    },
  };
}

function lampPair(root) {
  const lamps = new THREE.Group();
  for (const side of [-0.16, 0.16]) {
    const lamp = new THREE.SpotLight(0xfff0d8, 60, 22, 0.42, 0.55, 1.4);
    lamp.position.set(side, 0.05, 0.3);
    lamp.target.position.set(side * 4, -0.9, 6);
    lamps.add(lamp, lamp.target);
  }
  root.add(lamps);
  return lamps;
}

// The vehicle flying a keyed path with its lamps on, trailing a yellow tether towards the surface.
async function vehicleActor(spec, options) {
  const model = await createVehicleModel(spec.model || 'x1', {assets: 'generic', lod: options.lod});
  const holder = new THREE.Group();
  holder.add(model.root);
  lampPair(model.root);
  const material = new THREE.MeshStandardMaterial({color: 0xe9c534, roughness: 0.5});
  const tether = new THREE.Mesh(new THREE.BufferGeometry(), material);
  const surface = spec.tetherTo ? new THREE.Vector3().fromArray(spec.tetherTo) : null;
  const anchor = new THREE.Vector3();
  const middle = new THREE.Vector3();
  return {
    object: holder,
    extra: surface ? [tether] : [],
    update(t) {
      placeActor(holder, spec, t);
      holder.position.y += Math.sin(t * 0.8) * 0.03;
      holder.rotation.z = Math.sin(t * 0.6) * 0.02;
      if (!surface) return;
      holder.updateMatrixWorld(true);
      anchor.set(0, 0.12, -0.32).applyMatrix4(holder.matrixWorld);
      const back = anchor.clone().add(new THREE.Vector3(0, 0.35, -1.2).applyQuaternion(holder.quaternion));
      middle.copy(back).lerp(surface, 0.45);
      middle.y -= 0.8;
      const curve = new THREE.CatmullRomCurve3([anchor, back, middle, surface], false, 'centripetal');
      tether.geometry.dispose();
      tether.geometry = new THREE.TubeGeometry(curve, 48, 0.012, 6, false);
    },
  };
}

// A telecom cable lying on (and partly settled into) the seabed along a polyline of three.js x, z points.
function seabedCableActor(spec, world) {
  const points = [];
  const route = spec.route;
  for (let i = 0; i < route.length - 1; i++) {
    for (let step = 0; step < 12; step++) {
      const u = step / 12;
      const x = route[i][0] + (route[i + 1][0] - route[i][0]) * u;
      const z = route[i][1] + (route[i + 1][1] - route[i][1]) * u;
      points.push(new THREE.Vector3(x, -seabedDepth(world, x, z) + 0.02, z));
    }
  }
  const last = route.at(-1);
  points.push(new THREE.Vector3(last[0], -seabedDepth(world, last[0], last[1]) + 0.02, last[1]));
  const curve = new THREE.CatmullRomCurve3(points);
  const material = new THREE.MeshStandardMaterial({color: 0x2b2d2a, roughness: 0.75, metalness: 0.1});
  const mesh = new THREE.Mesh(new THREE.TubeGeometry(curve, points.length * 4, spec.radius || 0.035, 10), material);
  mesh.receiveShadow = true;
  const group = new THREE.Group();
  group.add(mesh);
  // Marine growth patches and a scour shadow along the cable so it reads as having lain there for years.
  const growth = new THREE.MeshStandardMaterial({color: 0x6f6a4e, roughness: 0.95});
  for (let i = 4; i < points.length - 4; i += 5) {
    const patch = new THREE.Mesh(new THREE.SphereGeometry(spec.radius * 1.5 || 0.05, 8, 6), growth);
    patch.position.copy(points[i]);
    patch.scale.set(1, 0.6, 2.2);
    group.add(patch);
  }
  return {object: group, update() {}};
}

const ACTORS = {
  cableShip: cableShipActor,
  workBoat: workBoatActor,
  seabedCable: seabedCableActor,
};
const NEEDS_WORLD = new Set(['seabedCable']);

export async function buildSet(spec, {worlds, detail = 'medium', assets = {}, lod = 1}) {
  const root = new THREE.Group();
  root.name = 'film-set';
  const world = worlds[spec.world];
  if (!world) throw new Error('Unknown film world: ' + spec.world);
  const env = new Environment(root, world, {detail});
  const structures = buildStructures(world, {detail});
  root.add(structures.group);
  const actors = [];
  for (const actor of spec.actors || []) {
    const made = actor.kind === 'vehicle' ? await vehicleActor(actor, {lod})
      : ACTORS[actor.kind](actor, NEEDS_WORLD.has(actor.kind) ? world : assets);
    root.add(made.object, ...(made.extra || []));
    actors.push(made);
  }
  const state = {t: 0, current_here: null};
  return {
    root, world, env, spec, state,
    update(t, dt, camera) {
      state.t = t;
      for (const actor of actors) actor.update(t);
      env.update(dt, camera, null, state);
    },
    dispose() {
      env.dispose();
      root.traverse(function release(object) {
        object.geometry?.dispose();
      });
    },
  };
}
