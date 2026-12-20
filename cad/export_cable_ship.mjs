// Read the same unbatched working ship used by the game. Matrices are in ship space before the swell transform.
// Run from the Blender builder, or with node cad/export_cable_ship.mjs /tmp/ship.json for inspection.
import {register} from 'node:module';
import {readFileSync, writeFileSync} from 'node:fs';
import {createHash} from 'node:crypto';
register('../simulator/tools/three_resolve_hooks.mjs', import.meta.url);
const THREE = await import('three');
const film = '../simulator/viewer/story/cinematic/';
const {buildCableShip} = await import(film + 'cable_ship.js');
const {HULL} = await import(film + 'cable_ship_hull.js');
const board = JSON.parse(readFileSync(new URL(film + 'harbor.json', import.meta.url)));
const actor = board.sets.recovery.actors.find(a => a.recoveryAt != null && a.kind === 'cableShip');
// The geometry is independent of canvas. Native editable Blender materials replace the game's canvas textures.
const gradient = {addColorStop() {}};
const ctx = new Proxy({}, {get: () => () => gradient});
globalThis.document = {createElement: () => ({getContext: () => ctx})};
const ship = buildCableShip({working: true, separateParts: true, lights: .6});
const geometry = [];
const styles = [];
const styleIds = new Map();
const geometryIds = new Map();
const nodes = [];
const tracks = [];
const counts = new Map();
const mat = new THREE.Matrix4();
const position = new THREE.Vector3();
const rotation = new THREE.Quaternion();
const scale = new THREE.Vector3();
const shell = ['port-plating', 'starboard-plating', 'stern-plating', 'port-bulwark', 'starboard-bulwark',
  'weather-deck', 'keel', 'port-cap', 'starboard-cap'];
const shapes = {BoxGeometry: 'plate', TubeGeometry: 'pipe', CylinderGeometry: 'shaft', TorusGeometry: 'ring',
  ExtrudeGeometry: 'housing', PlaneGeometry: 'panel', SphereGeometry: 'bulb', CapsuleGeometry: 'launch'};

function numeric(v) {
  return Math.round(v * 1e7) / 1e7;
}

function meshIndex(g, mapped, machined) {
  const xyz = g.attributes.position.array;
  const faces = g.index?.array || null;
  const uv = mapped ? g.attributes.uv.array : null;
  const key = createHash('sha1').update(xyz).update(faces || '').update(uv || '').digest('hex');
  if (geometryIds.has(key)) return geometryIds.get(key);
  const index = geometry.length;
  geometryIds.set(key, index);
  geometry.push({type: g.type, xyz: Array.from(xyz, numeric), index: faces ? Array.from(faces) : null,
    normal: machined ? Array.from(g.attributes.normal.array, numeric) : null, uv: uv && Array.from(uv, numeric)});
  return index;
}

const paints = {hull: 'shell', piston: 'polished-rod', purchase: 'wire-rope'};
function styleIndex(m, role) {
  const paint = m.name || paints[role] || 'signal-' + m.emissive.getHexString();
  if (styleIds.has(paint)) return styleIds.get(paint);
  const index = styles.length;
  styleIds.set(paint, index);
  styles.push({paint, color: m.color.toArray(), roughness: m.roughness, metalness: m.metalness,
    light: m.emissive.toArray(), intensity: m.emissiveIntensity});
  return index;
}

function pose(o, instance) {
  if (instance === null) mat.copy(o.matrix);
  else {
    o.getMatrixAt(instance, mat);
    mat.premultiply(o.matrix);
  }
  mat.decompose(position, rotation, scale);
  return [...position.toArray(), ...rotation.toArray(), ...scale.toArray()].map(numeric);
}

function collect(o, parent, assembly) {
  if (o.renderOrder === 10) return; // foam belongs to the fluid surface
  const piece = o.userData.partId;
  const names = {'ram--1': 'ram-starboard', 'ram-1': 'ram-port'};
  const fallback = o.isMesh ? 'fitting' : assembly ? 'mount' : 'guide-rollers';
  const shape = names[o.name] || o.name || shapes[o.geometry?.type] || fallback;
  const section = assembly || shape;
  for (let i = 0; i < (o.isInstancedMesh ? o.count : 1); i++) {
    const instance = o.isInstancedMesh ? i : null;
    const geo = o.isMesh ? meshIndex(o.geometry, o.material.map, piece) : null;
    const style = o.isMesh ? styleIndex(o.material, shape === 'piston' ? shape : section) : null;
    const suffix = section === 'hull' && o.isMesh ? shell[o.parent.children.indexOf(o)] : shape;
    const key = piece || (section === suffix ? section : section + '.' + suffix);
    const serial = (counts.get(key) || 0) + 1;
    counts.set(key, serial);
    const id = serial === 1 ? key : key + '.' + String(serial).padStart(3, '0');
    const index = nodes.length;
    nodes.push({id, parent, section, geo, style, pose: pose(o, instance), role: o.userData.function || suffix});
    if (o.userData.hoseWeights) nodes[index].hose = {weights: o.userData.hoseWeights, offsets: []};
    if (o.isInstancedMesh || o.name) tracks.push({o, index, instance});
    for (const child of o.children) collect(child, index, section);
  }
}

function sample(t) {
  // Same heave phase as sets.js. Gravity determines block attitude relative to the deck.
  const time = t + actor.recoveryAt;
  const phase = actor.phase || 0;
  const swell = (actor.swell ?? 1) * .5;
  ship.group.position.y = Math.sin(time * .55 + phase) * .22 * swell;
  ship.group.rotation.z = Math.sin(time * .43 + phase) * .018 * swell;
  ship.group.rotation.x = Math.sin(time * .37 + phase * 1.7) * .012 * swell;
  return ship.rig.update(t, actor);
}

sample(0);
ship.group.updateMatrixWorld(true);
for (const child of ship.group.children) collect(child, -1, null);
const fps = 24;
const duration = 13.5;
const samples = [];
const motion = [];
for (let frame = 0; frame <= duration * fps; frame++) {
  const {portPressure, starboardPressure, haul, tension} = sample(frame / fps);
  ship.group.updateMatrix();
  motion.push(pose(ship.group, null));
  samples.push([portPressure, starboardPressure, haul, tension].map(numeric));
  for (const {o, index, instance} of tracks) {
    o.updateMatrix();
    const object = nodes[index];
    if (object.hose) {
      const [x, y, z] = o.morphTargetInfluences;
      object.hose.offsets.push([-x, z, y].map(numeric));
    }
    const values = pose(o, instance);
    if (!object.keys && values.every((v, n) => v === object.pose[n])) continue;
    object.keys ??= [0, ...object.pose];
    const sequence = object.keys;
    const last = sequence.slice(-10);
    if (values.every((v, n) => v === last[n])) continue;
    if (sequence.at(-11) < frame - 1) sequence.push(frame - 1, ...last);
    sequence.push(frame, ...values);
  }
}
const output = process.argv[2];
if (!output) throw new Error('Expected a target file path');
writeFileSync(output, JSON.stringify({hull: HULL, fps, duration, styles, geometry, nodes, samples, motion}));
console.log(nodes.length, 'parts,', geometry.length, 'shapes,', nodes.filter(o => o.keys).length, 'moving parts');
