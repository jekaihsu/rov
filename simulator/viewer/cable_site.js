// Chapter four's cable worksite (host biome `cable_repair`, qysim/cable_repair.py) drawn as a worksite rather than
// as its collision primitives: the two armoured runs as the films' telecom cable (story/cinematic/seabed_cable.js)
// with berm, armour lay, growth and splayed armour wires at the break; the anchor's drag furrow as a tinted patch
// of the site's own sand with plough striations; the spoil and the reference outcrop as CC0 scanned rocks; the
// unidentified housing as a bevelled, coated and lightly fouled case with a sediment skirt; soft contact shadows
// under everything that sits on the bed. Everything is visual: the host's obstacles keep their names, and
// structures.js anchors them to these meshes for labels and snag highlights. The terrain surface is the host's own
// grid (environment.js), sampled here the same bilinear way.
//
//   const dressing = dressCableSite(world, {detail});   // null for every other site
//   dressing.group                                       // add to the structure group
//   dressing.meshFor(obstacle)                           // the mesh that draws a host obstacle, or null
//   dressing.dispose()                                   // after the structure set has freed its group
import * as THREE from 'three';
import {mergeGeometries} from 'three/addons/utils/BufferGeometryUtils.js';
import {seabedCable} from './story/cinematic/seabed_cable.js';
import {seabedMaterial, siteProfile} from './seabed.js';
import {applyRockAtlas, loadScanRocks, rockLod} from './scan_materials.js';

// Host geometry (qysim/cable_repair.py, NED metres): the break lies across the origin, the runs go east and west.
const BREAK_EAST = 0.72;
const RUN_EAST = [8.4, 10.7];
const CABLE_RADIUS = 0.05;
// The dragged ends rest about 0.24 m above the cable's normal height and come down within a metre.
const TIP_LIFT = 0.24;
const TIP_REACH = 1.0;
// The furrow follows east = 0.38 north for |north| < 10 (RepairBed.groove), about a metre wide between banks.
const FURROW = Object.freeze({slope: 0.38, half: 10, width: 1.05, bank: 0.83});
const CABLE_NAMES = /^(armoured run|exposed core|armour strand) /;
const ROCK_NAMES = /^(spoil \d+|reference outcrop)$/;
const HOUSING_NAMES = /^(unidentified housing|housing lid|lid fastener )/;
const SCAN_ROCKS = ['rock_07', 'rock_09', 'boulder_01', 'stone_01'];
// Loose stones and shell grit that only dress the floor (smaller than any collision tolerance).
const PEBBLES = 70;

export function isCableSite(world) {
  return world?.biome === 'cable_repair' || world?.scenario?.biome === 'cable_repair';
}

function seeded(seed) {
  let state = seed >>> 0;
  return function next() {
    state = (state * 1664525 + 1013904223) >>> 0;
    return state / 4294967296;
  };
}

function smooth(edge0, edge1, value) {
  const t = Math.max(0, Math.min(1, (value - edge0) / (edge1 - edge0)));
  return t * t * (3 - 2 * t);
}

/**
 * Bed height (three.js y) at x, z on the drawn terrain: the host's grid split into the same two triangles per
 * cell as environment.js, so patches and cables lie on the surface the player sees (the host samples the same
 * nodes bilinearly; the two differ by a few millimetres between nodes).
 */
export function terrainFloor(world) {
  const terrain = world.terrain;
  const [rows, columns] = terrain.size;
  return function floorAt(x, z) {
    const n = Math.max(0, Math.min(rows - 1.000001, (z - terrain.origin[0]) / terrain.spacing));
    const e = Math.max(0, Math.min(columns - 1.000001, (-x - terrain.origin[1]) / terrain.spacing));
    const n0 = Math.floor(n);
    const e0 = Math.floor(e);
    const fn = n - n0;
    const fe = e - e0;
    const d = terrain.depths;
    const a = d[n0][e0];
    const b = d[n0 + 1][e0];
    const c = d[n0][e0 + 1];
    const corner = d[n0 + 1][e0 + 1];
    const depth = fn + fe <= 1 ? a + fe * (c - a) + fn * (b - a)
      : corner + (1 - fe) * (b - corner) + (1 - fn) * (c - corner);
    return -depth;
  };
}

// The floor material with vertex colours, as seabed_cable.js tints its berm.
function tintedGround(ground) {
  const material = ground.clone();
  material.onBeforeCompile = ground.onBeforeCompile;
  material.customProgramCacheKey = ground.customProgramCacheKey;
  material.defines = {...ground.defines};
  material.vertexColors = true;
  return material;
}

function patchMesh(rows, colours, material, terrain) {
  const positions = [];
  const uvs = [];
  const tones = [];
  const index = [];
  const width = rows[0].length;
  for (let j = 0; j < rows.length; j++) {
    for (let i = 0; i < width; i++) {
      const [x, , z] = rows[j][i];
      positions.push(...rows[j][i]);
      tones.push(...colours[j][i]);
      // The terrain's own texture coordinates (environment.js), so the floor's maps continue across the patch.
      uvs.push((z - terrain.origin[0]) / 6, (-x - terrain.origin[1]) / 6);
    }
  }
  for (let j = 0; j < rows.length - 1; j++) {
    for (let i = 0; i < width - 1; i++) {
      const a = j * width + i;
      index.push(a, a + 1, a + width, a + 1, a + width + 1, a + width);
    }
  }
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute('position', new THREE.Float32BufferAttribute(positions, 3));
  geometry.setAttribute('uv', new THREE.Float32BufferAttribute(uvs, 2));
  geometry.setAttribute('color', new THREE.Float32BufferAttribute(tones, 3));
  geometry.setIndex(index);
  geometry.computeVertexNormals();
  const mesh = new THREE.Mesh(geometry, material);
  mesh.receiveShadow = true;
  return mesh;
}

/**
 * The anchor's drag: fresh, darker silt in the furrow, paler spoil thrown onto the banks, plough striations along
 * the drag and a scuffed patch where the fluke caught the cable. Lies 1 cm over the host's furrow.
 */
function furrowPatch(floor, material, terrain) {
  const rows = [];
  const colours = [];
  const length = Math.hypot(2 * FURROW.half, 2 * FURROW.half * FURROW.slope);
  const along = [FURROW.slope, 1].map((value) => value / Math.hypot(FURROW.slope, 1));
  const across = [along[1], -along[0]];
  const reach = FURROW.bank + 0.7;
  const next = seeded(17);
  const streaks = Array.from({length: 9}, () => [(next() - 0.5) * FURROW.width * 0.9, 0.5 + next() * 0.5]);
  for (let s = -0.6; s <= length + 0.6; s += 0.12) {
    const row = [];
    const tone = [];
    const north = -FURROW.half + s * along[1];
    const east = FURROW.slope * north;
    const fade = smooth(-0.6, 1.4, s) * (1 - smooth(length - 1.4, length + 0.6, s));
    for (let k = -reach; k <= reach + 1e-6; k += 0.07) {
      const x = -(east + across[0] * k);
      const z = north + across[1] * k;
      row.push([x, floor(x, z) + 0.025, z]);
      const d = Math.abs(k);
      let shade = 1 - 0.34 * (1 - smooth(FURROW.width * 0.3, FURROW.width * 0.62, d));
      shade += 0.12 * Math.exp(-(((d - FURROW.bank) / 0.22) ** 2));
      for (const [offset, depth] of streaks) shade -= 0.11 * depth * Math.exp(-(((k - offset) / 0.022) ** 2));
      // Scuff and broken shell where the fluke dragged across the cable.
      shade -= 0.12 * Math.exp(-(north ** 2) / 0.5 - (k ** 2) / 0.4);
      shade = 1 + (shade - 1) * fade;
      tone.push([shade, shade * 0.985, shade * 0.95]);
    }
    rows.push(row);
    colours.push(tone);
  }
  return patchMesh(rows, colours, material, terrain);
}

// Materials that look the same draw as one mesh: the films' cable builds a mesh per armour wire and growth patch.
function lookKey(material) {
  if (material.map || material.vertexColors) return material.uuid;
  return [material.type, material.color?.getHex(), material.roughness, material.metalness, material.side].join('|');
}

function bakedGeometry(mesh, withColour) {
  const geometry = mesh.geometry.index ? mesh.geometry.toNonIndexed() : mesh.geometry.clone();
  geometry.applyMatrix4(mesh.matrixWorld);
  for (const name of Object.keys(geometry.attributes)) {
    if (!['position', 'normal', 'uv', ...(withColour ? ['color'] : [])].includes(name)) geometry.deleteAttribute(name);
  }
  if (!geometry.attributes.uv) {
    const count = geometry.attributes.position.count;
    geometry.setAttribute('uv', new THREE.Float32BufferAttribute(new Float32Array(count * 2), 2));
  }
  return geometry;
}

/** Merges the plain meshes under `root` by look into meshes directly under a new group. */
function mergeByLook(root) {
  root.updateMatrixWorld(true);
  const groups = new Map();
  root.traverse(function collect(object) {
    if (!object.isMesh || object.isInstancedMesh) return;
    const key = lookKey(object.material);
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(object);
  });
  const out = new THREE.Group();
  for (const meshes of groups.values()) {
    const material = meshes[0].material;
    const parts = meshes.map((mesh) => bakedGeometry(mesh, !!material.vertexColors));
    const mesh = new THREE.Mesh(mergeGeometries(parts, false), material);
    mesh.castShadow = meshes.some((item) => item.castShadow);
    mesh.receiveShadow = true;
    out.add(mesh);
    for (const part of parts) part.dispose();
    for (const item of meshes) {
      item.geometry.dispose();
      if (item.material !== material && lookKey(item.material) === lookKey(material)) item.material.dispose();
    }
  }
  return out;
}

/** Soft dark disc textures: contact shadow under anything sitting on the bed. */
let blobTexture = null;
function contactTexture() {
  if (blobTexture) return blobTexture;
  const canvas = document.createElement('canvas');
  canvas.width = 64;
  canvas.height = 64;
  const ctx = canvas.getContext('2d');
  const gradient = ctx.createRadialGradient(32, 32, 2, 32, 32, 31);
  gradient.addColorStop(0, 'rgba(0,0,0,0.8)');
  gradient.addColorStop(0.55, 'rgba(0,0,0,0.42)');
  gradient.addColorStop(1, 'rgba(0,0,0,0)');
  ctx.fillStyle = gradient;
  ctx.fillRect(0, 0, 64, 64);
  blobTexture = new THREE.CanvasTexture(canvas);
  return blobTexture;
}

function contactShadows(spots, floor) {
  const material = new THREE.MeshBasicMaterial({
    map: contactTexture(), transparent: true, depthWrite: false, color: 0x000000, opacity: 0.55,
    polygonOffset: true, polygonOffsetFactor: -2,
  });
  const geometry = new THREE.PlaneGeometry(1, 1);
  geometry.rotateX(-Math.PI / 2);
  const mesh = new THREE.InstancedMesh(geometry, material, spots.length);
  const matrix = new THREE.Matrix4();
  const rotation = new THREE.Quaternion();
  spots.forEach(function place([x, z, sx, sz, yaw], i) {
    rotation.setFromAxisAngle(new THREE.Vector3(0, 1, 0), yaw);
    matrix.compose(new THREE.Vector3(x, floor(x, z) + 0.016, z), rotation, new THREE.Vector3(sx, 1, sz));
    mesh.setMatrixAt(i, matrix);
  });
  mesh.renderOrder = 1;
  return mesh;
}

/** Cable route ([x, z] three.js) from the outer end of a run to its break, following the host's lay. */
function runRoute(side, outer) {
  const route = [];
  for (let east = outer; east > BREAK_EAST + 0.5; east -= 1) {
    const e = side * east;
    route.push([-e, 0.18 * Math.sin(e * 0.6)]);
  }
  const first = side * (BREAK_EAST + 1);
  route.push([-first, 0.18 * Math.sin(first * 0.6)]);
  route.push([-side * BREAK_EAST, 0]);
  return route;
}

function cableRuns(floor, ground) {
  const group = new THREE.Group();
  const relief = () => 0;
  const floorAt = (_world, x, z) => floor(x, z);
  RUN_EAST.forEach(function run(outer, k) {
    const side = k === 0 ? -1 : 1;
    const spec = {route: runRoute(side, outer), radius: CABLE_RADIUS, broken: 'end', burial: side < 0 ? 0.5 : 0.35,
      tipLift: TIP_LIFT, tipReach: TIP_REACH};
    const made = seabedCable(spec, {world: null, relief, ground, floor: floorAt}).object;
    // Years on the bed: the armour wires' lay under a dull film of silt and slime, not bright steel.
    const armour = made.children[0].material;
    armour.userData.cableArmour = true;
    armour.metalness = 0.12;
    armour.roughness = 0.72;
    armour.color.setHex(0xc9c3a8);
    group.add(made);
  });
  return mergeByLook(group);
}

// A sealed case: bevelled edges, a seam under the lid, captive fasteners; grey coating with a season of silt.
function housingTexture() {
  const canvas = document.createElement('canvas');
  canvas.width = 256;
  canvas.height = 256;
  const ctx = canvas.getContext('2d');
  ctx.fillStyle = '#7d8584';
  ctx.fillRect(0, 0, 256, 256);
  const next = seeded(41);
  for (let i = 0; i < 900; i++) {
    const shade = 100 + Math.floor(next() * 50);
    ctx.fillStyle = `rgba(${shade},${shade + 6},${shade + 2},0.18)`;
    ctx.fillRect(next() * 256, next() * 256, 1 + next() * 3, 1 + next() * 3);
  }
  // Silt settles on the top and in the lower band; slime spots at the edges.
  const silt = ctx.createLinearGradient(0, 160, 0, 256);
  silt.addColorStop(0, 'rgba(96,88,66,0)');
  silt.addColorStop(1, 'rgba(96,88,66,0.55)');
  ctx.fillStyle = silt;
  ctx.fillRect(0, 160, 256, 96);
  for (let i = 0; i < 40; i++) {
    ctx.fillStyle = `rgba(70,84,56,${0.15 + next() * 0.2})`;
    ctx.beginPath();
    ctx.arc(next() * 256, 200 + next() * 56, 2 + next() * 7, 0, Math.PI * 2);
    ctx.fill();
  }
  const texture = new THREE.CanvasTexture(canvas);
  texture.colorSpace = THREE.SRGBColorSpace;
  return texture;
}

function bevelledBox(hx, hy, hz, bevel) {
  const shape = new THREE.Shape();
  const w = hy - bevel;
  const l = hx - bevel;
  shape.moveTo(-w, -l);
  shape.lineTo(w, -l);
  shape.lineTo(w, l);
  shape.lineTo(-w, l);
  shape.lineTo(-w, -l);
  const geometry = new THREE.ExtrudeGeometry(shape, {
    depth: 2 * hz - 2 * bevel, bevelEnabled: true, bevelThickness: bevel, bevelSize: bevel, bevelSegments: 2,
  });
  geometry.translate(0, 0, -(hz - bevel));
  geometry.rotateX(-Math.PI / 2);
  geometry.computeVertexNormals();
  return geometry;
}

function housingMeshes(world, floor) {
  const body = world.obstacles.find((ob) => ob.name === 'unidentified housing');
  const lid = world.obstacles.find((ob) => ob.name === 'housing lid');
  if (!body || !lid) return null;
  const group = new THREE.Group();
  const material = new THREE.MeshStandardMaterial({map: housingTexture(), roughness: 0.72, metalness: 0.15});
  const yaw = -body.yaw_deg * Math.PI / 180;
  const [hx, hy, hz] = body.half;
  const case_ = new THREE.Mesh(bevelledBox(hx - 0.006, hy - 0.006, hz - 0.004, 0.025), material);
  case_.position.set(-body.center[1], -body.center[2], body.center[0]);
  case_.rotation.y = yaw;
  const top = new THREE.Mesh(bevelledBox(lid.half[0] - 0.004, lid.half[1] - 0.004, lid.half[2], 0.012), material);
  top.position.set(-lid.center[1], -lid.center[2], lid.center[0]);
  top.rotation.y = yaw;
  const seam = new THREE.Mesh(new THREE.BoxGeometry(2 * hy - 0.03, 0.008, 2 * hx - 0.03),
    new THREE.MeshStandardMaterial({color: 0x1d2121, roughness: 0.9}));
  seam.position.copy(top.position).setY(top.position.y - lid.half[2] - 0.002);
  seam.rotation.y = yaw;
  group.add(case_, top, seam);
  for (const ob of world.obstacles.filter((item) => item.name.startsWith('lid fastener '))) {
    const head = new THREE.Mesh(new THREE.CylinderGeometry(ob.radius, ob.radius * 1.1, 0.014, 10),
      new THREE.MeshStandardMaterial({color: 0x9a9a92, roughness: 0.4, metalness: 0.75}));
    head.position.set(-ob.p0[1], -ob.p0[2] + 0.004, ob.p0[0]);
    group.add(head);
  }
  material.userData.housing = true;
  for (const mesh of group.children) mesh.castShadow = true;
  return {group: mergeByLook(group), body, yaw, hx, hy};
}

// Rocks: the host's snag capsules (spoil along the banks, the reference outcrop) plus loose dressing stones.
function rockPlacements(world, floor) {
  const placements = [];
  for (const ob of world.obstacles.filter((item) => ROCK_NAMES.test(item.name))) {
    const rise = Math.max(ob.height - ob.radius, 0);
    const x = -ob.point[1];
    const z = ob.point[0];
    const base = -ob.point[2];
    placements.push({x, z, y: base + rise / 2, r: ob.radius * 1.02, h: (rise / 2 + ob.radius) * 0.95,
      collider: ob, outcrop: ob.name === 'reference outcrop'});
  }
  const next = seeded(29);
  for (let i = 0; i < PEBBLES; i++) {
    const n = (next() - 0.5) * 16;
    const e = FURROW.slope * n + (next() - 0.5) * 3.2;
    const x = -e;
    const r = 0.025 + next() * next() * 0.06;
    placements.push({x, z: n, y: floor(x, n) + r * 0.25, r, h: r * 0.7});
  }
  return placements;
}

function rockMeshes(placements, detail) {
  const material = new THREE.MeshStandardMaterial({color: 0x8a8270, roughness: 0.95});
  const group = new THREE.Group();
  const meshes = SCAN_ROCKS.map(function rockMesh(rock, k) {
    const mine = placements.filter((_, i) => i % SCAN_ROCKS.length === k);
    const mesh = new THREE.InstancedMesh(new THREE.IcosahedronGeometry(1, 1), material, mine.length);
    const next = seeded(53 + k);
    const matrix = new THREE.Matrix4();
    const rotation = new THREE.Quaternion();
    mine.forEach(function place(spot, i) {
      rotation.setFromEuler(new THREE.Euler((next() - 0.5) * 0.4, next() * Math.PI * 2, (next() - 0.5) * 0.4));
      matrix.compose(new THREE.Vector3(spot.x, spot.y, spot.z), rotation, new THREE.Vector3(spot.r, spot.h, spot.r));
      mesh.setMatrixAt(i, matrix);
    });
    mesh.castShadow = true;
    mesh.receiveShadow = true;
    mesh.userData.colliders = mine.filter((spot) => spot.collider).map((spot) => spot.collider.name);
    mesh.userData.rock = rock;
    group.add(mesh);
    return mesh;
  });
  loadScanRocks().then(function scanned(rocks) {
    if (!rocks) return;
    for (const mesh of meshes) {
      const geometry = rocks.geometry(mesh.userData.rock, rockLod(detail));
      if (!geometry) continue;
      mesh.geometry.dispose();
      mesh.geometry = geometry;
      mesh.userData.scanRock = true;
    }
    applyRockAtlas(material, detail);
  });
  return {group, meshes};
}

/** Builds the dressing for a cable worksite; null for every other site. */
export function dressCableSite(world, {detail = 'medium'} = {}) {
  if (!isCableSite(world) || !world.terrain || !globalThis.document) return null;
  const floor = terrainFloor(world);
  const ground = seabedMaterial(siteProfile(world), detail);
  const group = new THREE.Group();
  group.name = 'cable site';
  const cable = cableRuns(floor, ground);
  const furrow = furrowPatch(floor, tintedGround(ground), world.terrain);
  const housing = housingMeshes(world, floor);
  const placements = rockPlacements(world, floor);
  const rocks = rockMeshes(placements, detail);
  const spots = placements.filter((spot) => spot.r > 0.06).map((spot) => [spot.x, spot.z, spot.r * 3, spot.r * 3, 0]);
  for (const k of [-1, 1]) {
    for (let e = BREAK_EAST; e < 6; e += 0.5) spots.push([-k * e, 0.18 * Math.sin(k * e * 0.6), 0.5, 0.26, 0]);
  }
  if (housing) spots.push([-housing.body.center[1], housing.body.center[0], housing.hy * 3.4, housing.hx * 3.4,
    housing.yaw]);
  group.add(furrow, cable, rocks.group, contactShadows(spots, floor));
  if (housing) group.add(housing.group);
  const cableMesh = cable.children.find((mesh) => mesh.material.userData.cableArmour);
  const housingMesh = housing?.group.children.find((mesh) => mesh.material.userData.housing) || null;
  function meshFor(ob) {
    if (CABLE_NAMES.test(ob.name)) return cableMesh;
    if (HOUSING_NAMES.test(ob.name)) return housingMesh;
    if (ROCK_NAMES.test(ob.name)) return rocks.meshes.find((mesh) => mesh.userData.colliders.includes(ob.name));
    return null;
  }
  // The structure set disposes the meshes in its group; the floor template is this module's own.
  function dispose() {
    ground.dispose();
  }
  return {group, meshFor, dispose};
}
