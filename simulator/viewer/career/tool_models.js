// Assemble tool sockets in vehicle metres (+X port, +Y up, +Z forward). The sonar and the two contact probes are
// light meshes with textures baked from detailed CAD (cad/pack_detailed_models.py). The laser scaler and the
// recovery basket are editable in cad/inspection_tools.blend. See cad/build_inspection_tools.py.
import * as THREE from 'three';
import { fitsRail } from './fitting.js';
import { DETAILED_TOOL_MESHES } from './detailed_tool_meshes.js';
import { INSPECTION_MESHES } from './inspection_meshes.js';

const TOOLS = new Set(['laser_scaler', 'imaging_sonar', 'cp_probe', 'ut_gauge', 'gripper']);
const STRIDE = 12;
const DETAILED_STRIDE = 16;
const SHEETS = {
  imaging_sonar: ['models/tools/imaging_sonar_base.webp', 'models/tools/imaging_sonar_normal.webp',
    'models/tools/imaging_sonar_orm.webp'],
  cp_probe: ['models/tools/cp_probe_base.webp', 'models/tools/cp_probe_normal.webp',
    'models/tools/cp_probe_orm.webp'],
  ut_gauge: ['models/tools/ut_gauge_base.webp', 'models/tools/ut_gauge_normal.webp',
    'models/tools/ut_gauge_orm.webp'],
};
// Detailed rails are authored for the observation frame: clamps 32 mm off centre, feet 76 mm behind the beam.
const RAIL_SPREAD = .032;
const RAIL_DEPTH = .076;
const RAIL_HALF_LENGTH = .083;
const sheetLoads = new Map();

function bytesOf(encoded) {
  const raw = atob(encoded);
  const data = new DataView(new ArrayBuffer(raw.length));
  for (let i = 0; i < raw.length; i++) data.setUint8(i, raw.charCodeAt(i));
  return data;
}

// Only decode the selected attachment and its rail. Each split vertex carries three little-endian
// 0.01 mm signed coordinates (i16), a unit normal (i8) and linear RGB (u8), followed by u16 indices.
// Detailed meshes add an atlas coordinate (two u16) to every vertex.
function decode(key) {
  const detailed = DETAILED_TOOL_MESHES[key];
  const count = (detailed || INSPECTION_MESHES[key])[0];
  const data = bytesOf((detailed || INSPECTION_MESHES[key]).at(-1));
  const stride = detailed ? DETAILED_STRIDE : STRIDE;
  return { count, data, stride, indexCount: (data.byteLength - stride * count) / 2 };
}

// One indexed draw per mounted tool including all clamps, connectors, sleeves and service leads.
function toolGeometry(keys) {
  const parts = keys.map(decode);
  const points = parts.reduce((n, part) => n + part.count, 0);
  const positions = new Float32Array(points * 3);
  const normals = new Int8Array(points * 3);
  const colours = new Uint8Array(points * 3);
  const atlas = parts.every(part => part.stride === DETAILED_STRIDE) ? new Uint16Array(points * 2) : null;
  const indices = new Uint16Array(parts.reduce((n, part) => n + part.indexCount, 0));
  let base = 0;
  let cursor = 0;
  for (const { count, data, stride, indexCount } of parts) {
    for (let i = 0; i < count; i++) {
      const offset = i * stride;
      for (let axis = 0; axis < 3; axis++) {
        const j = 3 * (base + i) + axis;
        positions[j] = data.getInt16(offset + axis * 2, true) * .00001;
        normals[j] = data.getInt8(offset + 6 + axis);
        colours[j] = data.getUint8(offset + 9 + axis);
      }
      if (atlas) {
        atlas[2 * (base + i)] = data.getUint16(offset + 12, true);
        atlas[2 * (base + i) + 1] = data.getUint16(offset + 14, true);
      }
    }
    for (let i = 0; i < indexCount; i++) {
      indices[cursor++] = base + data.getUint16(stride * count + i * 2, true);
    }
    base += count;
  }
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute('position', new THREE.BufferAttribute(positions, 3));
  geometry.setAttribute('normal', new THREE.BufferAttribute(normals, 3, true));
  geometry.setAttribute('color', new THREE.BufferAttribute(colours, 3, true));
  if (atlas) geometry.setAttribute('uv', new THREE.BufferAttribute(atlas, 2, true));
  geometry.setIndex(new THREE.BufferAttribute(indices, 1));
  return geometry;
}

function toolPart(keys) {
  const material = new THREE.MeshStandardMaterial({ vertexColors: true, roughness: .45, metalness: .28 });
  const mesh = new THREE.Mesh(toolGeometry(keys), material);
  mesh.name = keys.at(-1);
  mesh.castShadow = true;
  mesh.receiveShadow = true;
  return mesh;
}

function prepareSheet(texture, index) {
  texture.flipY = false;
  texture.anisotropy = 4;
  if (index === 0) texture.colorSpace = THREE.SRGBColorSpace;
  return texture;
}

function loadSheets(key) {
  if (!sheetLoads.has(key)) {
    const loader = new THREE.TextureLoader();
    const loading = Promise.all(SHEETS[key].map(url => loader.loadAsync(url)))
      .then(textures => textures.map(prepareSheet));
    // A failed download may be tried again on the next fitting.
    loading.catch(() => sheetLoads.delete(key));
    sheetLoads.set(key, loading);
  }
  return sheetLoads.get(key);
}

// The vertex colours stand in until the baked textures arrive, and stay if they never do.
async function dressTool(mesh, key) {
  if (typeof document === 'undefined' || !document.createElementNS) return;
  try {
    const [base, normal, surface] = await loadSheets(key);
    if (mesh.userData.released) return;
    const { material } = mesh;
    Object.assign(material, {
      map: base, normalMap: normal, aoMap: surface, roughnessMap: surface, metalnessMap: surface,
      vertexColors: false, roughness: 1, metalness: 1,
    });
    // glTF texture rows grow downwards; without stored tangents the green channel is mirrored (see GLTFLoader).
    material.normalScale.set(1, -1);
    material.needsUpdate = true;
  } catch (error) {
    console.warn('Tool textures unavailable (' + key + ')', error);
  }
}

// Slide the clamps to the frame tubes of this hull and stretch the beam's plain middle when they sit wide.
function fitRail(geometry, [beam, clamps], { spread, depth }) {
  const position = geometry.attributes.position;
  const reach = Math.max(0, spread + .016 - RAIL_HALF_LENGTH);
  for (let i = 0; i < clamps; i++) {
    const side = Math.sign(position.getX(i));
    if (i < beam) {
      if (Math.abs(position.getX(i)) > .025) position.setX(i, position.getX(i) + side * reach);
    } else {
      position.setX(i, position.getX(i) + side * (spread - RAIL_SPREAD));
      if (position.getZ(i) < -.03) position.setZ(i, position.getZ(i) + RAIL_DEPTH - depth);
    }
  }
}

function detailedTool(key, seat) {
  const mesh = toolPart([key]);
  fitRail(mesh.geometry, DETAILED_TOOL_MESHES[key][1], seat);
  dressTool(mesh, key);
  return mesh;
}

// The two observation hulls share a camera datum but their front crossmembers differ by 30 mm.
function railSeat(vehicle) {
  if (vehicle.cameraAnchor.z < .3) return { key: 'rail_compact', drop: .09, spread: .175, depth: .062 };
  if (vehicle.arm) return { key: 'rail_work', drop: .12, spread: .064, depth: .043 };
  if (vehicle.model.position.y < -.1) return { key: 'rail_legacy', drop: .09, spread: .032, depth: .046 };
  return { key: 'rail_observation', drop: .09, spread: RAIL_SPREAD, depth: RAIL_DEPTH };
}

function buildKit(vehicle, items) {
  const lod = new THREE.LOD();
  lod.name = 'Inspection tools';
  const near = new THREE.Group();
  const camera = vehicle.cameraAnchor;
  const hardware = items.find(id => id !== 'gripper');
  if (hardware) {
    const seat = railSeat(vehicle);
    const instrument = SHEETS[hardware] ? detailedTool(hardware, seat) : toolPart([seat.key, hardware]);
    instrument.position.copy(camera);
    instrument.position.y -= seat.drop;
    instrument.position.z += .024;
    near.add(instrument);
  }
  if (items.includes('gripper') && vehicle.arm) {
    const bin = toolPart(['gripper']);
    bin.position.set(-.175, -.291, camera.z + .099);
    near.add(bin);
  }
  lod.addLevel(near, 0);
  lod.addLevel(new THREE.Group(), 12, .1);
  // Parenting under the hull follows its onboard visibility and streamed LODs, including offset legacy meshes.
  lod.position.copy(vehicle.model.position).negate();
  vehicle.model.add(lod);
  return lod;
}

export function applyVehicleTools(vehicle, items) {
  if (!vehicle) return;
  const selected = [...new Set(items.filter(id => TOOLS.has(id) && (id !== 'gripper' || vehicle.arm)))];
  if (!fitsRail(selected)) selected.length = 0;
  const key = selected.join(',');
  if ((vehicle.toolKey || '') === key) return;
  if (vehicle.toolKit) {
    vehicle.toolKit.removeFromParent();
    vehicle.toolKit.traverse(function release(node) {
      node.userData.released = true;
      node.geometry?.dispose();
      for (const slot of ['map', 'normalMap', 'aoMap']) node.material?.[slot]?.dispose();
      node.material?.dispose();
    });
  }
  vehicle.toolKit = selected.length ? buildKit(vehicle, selected) : null;
  vehicle.toolKey = key;
}
