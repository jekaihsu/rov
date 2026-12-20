// Recover editable components of the actual game meshes at the monopile service berth.
// Invoked by build_wind_service.py. JSON goes to stdout, in local metres, before vertex-shader rotation.
import {register} from 'node:module';
import {readFileSync} from 'node:fs';

register('../simulator/tools/three_resolve_hooks.mjs', import.meta.url);
const THREE = await import('three');
const {buildSurfaceSet} = await import('../simulator/viewer/surface_set.js');
const {TURBINE_TYPES} = await import('../simulator/viewer/wind_farm.js');
const {seeded} = await import('../simulator/viewer/pile_growth.js');

function components(geometry) {
  const {position, color, aSpin, aBlade} = geometry.attributes;
  const buckets = new Map();
  const vertices = [];
  const labels = [];
  const faces = [];

  function root(i) {
    while (labels[i] !== i) i = labels[i];
    return i;
  }

  // Weld repeated positions on box corners and cylinder seams, retaining face paint at the blade bands.
  function vertex(i) {
    const p = new THREE.Vector3().fromBufferAttribute(position, i).toArray();
    const key = [aSpin?.getX(i) ?? 0, ...p.map(x => Math.round(x * 1e5))].join('/');
    if (!buckets.has(key)) {
      buckets.set(key, vertices.length);
      labels.push(vertices.length);
      vertices.push(p);
    }
    return buckets.get(key);
  }

  for (let i = 0; i < (geometry.index?.count ?? position.count); i += 3) {
    const indices = [i, i + 1, i + 2].map(k => geometry.index?.getX(k) ?? k);
    const points = indices.map(vertex);
    const [a, b, c] = points;
    labels[root(b)] = root(a);
    labels[root(c)] = root(a);
    const src = indices[0];
    faces.push({points, paint: new THREE.Color().fromBufferAttribute(color, src).getHexString(),
      spin: Boolean(aSpin?.getX(src)), blade: Boolean(aBlade?.getW(src))});
  }
  const parts = new Map();
  for (const face of faces) {
    const key = root(face.points[0]);
    if (!parts.has(key)) {
      parts.set(key, {spin: face.spin, blade: face.blade, verts: [], faces: [], lookup: new Map()});
    }
    const part = parts.get(key);
    const triangle = face.points.map(function local(i) {
      if (!part.lookup.has(i)) {
        part.lookup.set(i, part.verts.length);
        part.verts.push(vertices[i]);
      }
      return part.lookup.get(i);
    });
    part.faces.push([...triangle, face.paint]);
  }
  return Array.from(parts.values(), function finish({lookup, ...part}) {
    return part;
  });
}

function serviceSite() {
  const scenes = JSON.parse(readFileSync(new URL('../simulator/viewer/scene_previews.json', import.meta.url)));
  const {world} = scenes.find(scene => scene.key === 'monopile_current');
  const [n, e] = world.start_pos;
  const site = buildSurfaceSet(world, new THREE.Vector3(-e, 0, n), seeded('service'), {detail: 'medium'});
  const vessel = site.vessels.find(({v}) => v.getObjectByName('vessel-ctv'));
  const near = site.group.getObjectByName('wind-farm-near');
  const boat = vessel.v.getObjectByName('vessel-ctv');
  const position = vessel.v.position;
  const distance = t => Math.hypot(t.x - position.x, t.z - position.z);
  const tower = site.farm.turbines.reduce((a, b) => distance(a) < distance(b) ? a : b);
  const approach = new THREE.Vector3(0, 0, 1).applyQuaternion(vessel.v.quaternion);
  const anchor = new THREE.Vector3(tower.x, 0, tower.z);
  const face = new THREE.Vector3(Math.sin(tower.yaw), 0, Math.cos(tower.yaw));
  const toTower = position.clone().addScaledVector(approach, distance(tower));
  if (toTower.distanceTo(anchor) > 1e-5 || approach.dot(face) > -0.999999) {
    throw new Error('The service boat has moved off the landing centreline');
  }
  return {type: TURBINE_TYPES[site.farm.type], tower, hub: near.geometry.userData.hub.toArray(),
    berth: distance(tower), heavePhase: vessel.ph, seed: world.world_seed,
    turbine: components(near.geometry), boat: components(boat.geometry)};
}

process.stdout.write(JSON.stringify(serviceSite()));
