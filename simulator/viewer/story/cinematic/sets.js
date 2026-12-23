// Film sets: the game's own dive sites (offline world data from scene_previews.json, the same the menu backdrop
// draws) dressed with storyboard actors: the cable ship, the work boat and its deck crew, the vehicle with its
// lamps and tether, a telecom cable laid on the seabed and an anchor-drag scar (seabed_cable.js). Deck crew are the
// named cast (crew/roster.js) posed with the game's crew actions. Pure scene construction; stage3d.js renders it.
//
//   const set = await buildSet(spec, {worlds, detail, assets});   // assets: {boat, human, crew: {id: lib}}
//   set.root          group to add to the scene
//   set.update(t)     moves and bobs the actors for film time t (seconds from the start of the film)
//   set.dispose()
import * as THREE from 'three';
import {Environment} from '../../environment.js';
import {buildStructures} from '../../structures.js';
import {createTetherOutlet} from '../../tether/outlet.js';
import {createVehicleModel} from '../../vehicle_models.js';
import {placeWorkBoat} from '../../deploy_intro.js';
import {Humanoid} from '../../humanoid.js';
import {interpolateScalar, interpolateVector} from '../../trailer/camera_path.js';
import {seabedMaterial, siteProfile} from '../../seabed.js';
import {crewById} from '../../crew/roster.js';
import {actionPose} from '../../crew/actions.js';
import {deckWatch} from '../../crew/deck_watch.js';
import {createCrewRadio} from '../../crew/props.js';
import {spawnCrew} from '../../crew/stage.js';
import {deckHeight} from './cable_ship_hull.js';
import {buildCableShip} from './cable_ship.js';
import {anchorScar, createRelief, seabedCable} from './seabed_cable.js';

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

function cableShipActor(spec, assets) {
  const ship = buildCableShip({lights: spec.lights || 0, working: spec.recoveryAt != null});
  const before = new THREE.Vector3();
  const updateCrew = deckCrew(ship.group, spec, assets, z => deckHeight(z) + .02, 0);
  return {
    object: ship.group,
    update(t) {
      // Speed through the water from the keyed path (a fixed position means at anchor: no wake).
      placeActor(ship.group, spec, Math.max(0, t - 0.5));
      before.copy(ship.group.position);
      placeActor(ship.group, spec, t);
      ship.setSpeed(spec.path ? before.distanceTo(ship.group.position) / 0.5 : 0);
      bob(ship.group, {...spec, swell: (spec.swell ?? 1) * 0.5}, t);
      const seconds = t - (spec.recoveryAt ?? 0);
      ship.rig?.update(seconds, spec);
      updateCrew(seconds);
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
  const helmet = member.rig && member.vest !== 'yellow' ? 0xf6bd22 : 0xf4f4ef;
  const figure = new Humanoid(human, {helmet, ...colours, height: member.height || 1.75});
  figure.root.position.set(member.x, deck, stern + member.z);
  figure.root.rotation.y = (member.heading || 0) * DEG;
  figure.play('Idle', {at: member.at || 0});
  const pose = POSES[member.pose || 'stand'];
  const vector = value => value && new THREE.Vector3().fromArray(value);
  figure.pose = {handL: vector(pose.handL), handR: vector(pose.handR), head: pose.head, bend: pose.bend};
  return figure;
}

// A named cast member (roster id) with a crew action, or the generic worker in one of the POSES above.
function castMember(member, assets, deck, stern) {
  const person = member.id ? crewById(member.id) : null;
  const lib = person ? assets.crew?.[member.id] : null;
  if (!lib) {
    // Background hands can share a dressed rig without assigning a story character to this vessel.
    const worker = assets.crew?.[member.rig] || assets.human;
    if (!worker) return null;
    const colours = member.vest === 'yellow' ? {shirt: 0x5b6770, pants: 0x30343a, vest: 0xffc21a}
      : {shirt: 0x2b3f55, pants: 0x2a2f36, vest: 0xff6a13};
    const figure = crewMember(worker, colours, member, deck, stern);
    const radio = member.watch === 'caller' ? createCrewRadio(figure) : null;
    return {
      human: figure,
      update(dt, t) {
        const rotation = figure.root.parent.rotation;
        const pose = member.watch ? deckWatch(member.watch, t, figure.height, rotation.z, rotation.x) : figure.pose;
        figure.update(dt, pose);
        radio?.update();
      },
    };
  }
  const human = spawnCrew(lib, person);
  human.root.position.set(member.x, deck, stern + member.z);
  human.root.rotation.y = (member.heading || 0) * DEG;
  human.play('Idle', {at: member.at || 0});
  const action = member.action || 'idle';
  const radio = action === 'radio' ? createCrewRadio(human) : null;
  return {
    human,
    update(dt, t) {
      human.update(dt, actionPose(action, t + (member.at || 0), human.height).pose);
      radio?.update();
    },
  };
}

// Deck crew move in ship-local coordinates, following the vessel's pitch, roll and heave.
function deckCrew(boat, spec, assets, heightAt, stern) {
  const crew = [];
  for (const member of spec.crew || []) {
    const cast = castMember(member, assets, heightAt(member.z), stern);
    if (!cast) continue;
    boat.add(cast.human.root);
    crew.push(cast);
  }
  let last = 0;
  return function updateCrew(t) {
    const dt = Math.max(0, Math.min(.1, t - last));
    last = t;
    for (const cast of crew) cast.update(dt, t);
  };
}

// The work boat and its deck crew.
function workBoatActor(spec, assets) {
  const boat = placeWorkBoat({boat: assets.boat}, [0, 0, 0], [-1, 0, 0]);
  const holder = new THREE.Group();
  holder.add(boat);
  boat.position.set(0, 0, 0);
  boat.rotation.set(0, 0, 0);
  const updateCrew = deckCrew(boat, spec, assets, () => boat.userData.deckY, boat.userData.sternZ);
  return {
    object: holder,
    update(t) {
      placeActor(holder, spec, t);
      bob(holder, spec, t);
      updateCrew(t);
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
  const pinTether = createTetherOutlet();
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
      anchor.copy(pinTether(model, [], null, model.root, model.tetherAnchor));
      const held = anchor.clone().addScaledVector(pinTether.into, -0.12);
      const back = anchor.clone().add(new THREE.Vector3(0, 0.35, -1.2).applyQuaternion(holder.quaternion));
      middle.copy(back).lerp(surface, 0.45);
      middle.y -= 0.8;
      const curve = new THREE.CatmullRomCurve3([anchor, held, back, middle, surface], false, 'centripetal');
      tether.geometry.dispose();
      tether.geometry = new THREE.TubeGeometry(curve, 48, 0.012, 6, false);
    },
  };
}

// Floor height under a point: the environment lays its flat seabed 2 cm above the site depth.
function floorHeight(world, x, z) {
  return -seabedDepth(world, x, z) + 0.02;
}

const ACTORS = {
  cableShip: cableShipActor,
  workBoat: workBoatActor,
  seabedCable,
  scar: anchorScar,
};
const ON_SEABED = new Set(['seabedCable', 'scar']);

// The strait borrows open water's 25 m seabed. Its training mooring would come through the recovery
// ship's hull. Keep the habitat and the board's own cable and vessel, without changing the source site.
export function filmWorld(world, {location, weather}) {
  if (!world) return world;
  const scenario = {...world.scenario};
  if (weather) scenario.weather = weather;
  if (location !== 'strait') return {...world, scenario};
  const obstacles = world.obstacles.filter(ob => ob.kind === 'habitat');
  return {...world, obstacles, scenario: {...scenario, key: 'cinematic_strait'}};
}

export async function buildSet(spec, {worlds, detail = 'medium', assets = {}, lod = 1}) {
  const root = new THREE.Group();
  root.name = 'film-set';
  const world = filmWorld(worlds[spec.world], spec);
  if (!world) throw new Error('Unknown film world: ' + spec.world);
  const env = new Environment(root, world, {detail});
  const structures = buildStructures(world, {detail});
  root.add(structures.group);
  const scars = (spec.actors || []).filter(actor => actor.kind === 'scar');
  const seabed = {world, relief: createRelief(scars), floor: floorHeight, ground: null};
  const actors = [];
  for (const actor of spec.actors || []) {
    if (ON_SEABED.has(actor.kind)) seabed.ground ||= seabedMaterial(siteProfile(world), detail);
    const made = actor.kind === 'vehicle' ? await vehicleActor(actor, {lod})
      : ACTORS[actor.kind](actor, ON_SEABED.has(actor.kind) ? seabed : assets);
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
