// Assemble Blender sockets in vehicle metres (+X port, +Y up, +Z forward). The original service
// geometry and materials are editable in cad/inspection_tools.blend. See cad/build_inspection_tools.py.
import * as THREE from 'three';
import { fitsRail } from './fitting.js';
import { INSPECTION_MESHES } from './inspection_meshes.js';

const TOOLS = new Set(['laser_scaler', 'imaging_sonar', 'cp_probe', 'ut_gauge', 'gripper']);
const STRIDE = 12;

// Only decode the selected attachment and its rail. Each split vertex carries three little-endian
// 0.01 mm signed coordinates (i16), a unit normal (i8) and linear RGB (u8), followed by u16 indices.
function decode(key) {
  const [count, encoded] = INSPECTION_MESHES[key];
  const raw = atob(encoded);
  const data = new DataView(new ArrayBuffer(raw.length));
  for (let i = 0; i < raw.length; i++) data.setUint8(i, raw.charCodeAt(i));
  return { count, data, indexCount: (raw.length - STRIDE * count) / 2 };
}

// One indexed draw per mounted tool including all clamps, connectors, sleeves and service leads.
function assembly(keys) {
  const parts = keys.map(decode);
  const points = parts.reduce((n, part) => n + part.count, 0);
  const positions = new Float32Array(points * 3);
  const normals = new Int8Array(points * 3);
  const colours = new Uint8Array(points * 3);
  const indices = new Uint16Array(parts.reduce((n, part) => n + part.indexCount, 0));
  let base = 0;
  let cursor = 0;
  for (const { count, data, indexCount } of parts) {
    for (let i = 0; i < count; i++) {
      const offset = i * STRIDE;
      for (let axis = 0; axis < 3; axis++) {
        const j = 3 * (base + i) + axis;
        positions[j] = data.getInt16(offset + axis * 2, true) * .00001;
        normals[j] = data.getInt8(offset + 6 + axis);
        colours[j] = data.getUint8(offset + 9 + axis);
      }
    }
    for (let i = 0; i < indexCount; i++) {
      indices[cursor++] = base + data.getUint16(STRIDE * count + i * 2, true);
    }
    base += count;
  }
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute('position', new THREE.BufferAttribute(positions, 3));
  geometry.setAttribute('normal', new THREE.BufferAttribute(normals, 3, true));
  geometry.setAttribute('color', new THREE.BufferAttribute(colours, 3, true));
  geometry.setIndex(new THREE.BufferAttribute(indices, 1));
  const material = new THREE.MeshStandardMaterial({ vertexColors: true, roughness: .45, metalness: .28 });
  const mesh = new THREE.Mesh(geometry, material);
  mesh.name = keys.at(-1);
  mesh.castShadow = true;
  mesh.receiveShadow = true;
  return mesh;
}

// The two observation hulls share a camera datum but their front crossmembers differ by 30 mm.
function railSeat(vehicle) {
  if (vehicle.cameraAnchor.z < .3) return { key: 'rail_compact', drop: .09 };
  if (vehicle.arm) return { key: 'rail_work', drop: .12 };
  return { key: vehicle.model.position.y < -.1 ? 'rail_legacy' : 'rail_observation', drop: .09 };
}

function buildKit(vehicle, items) {
  const lod = new THREE.LOD();
  lod.name = 'Inspection tools';
  const near = new THREE.Group();
  const camera = vehicle.cameraAnchor;
  const hardware = items.find(id => id !== 'gripper');
  if (hardware) {
    const seat = railSeat(vehicle);
    const instrument = assembly([seat.key, hardware]);
    instrument.position.copy(camera);
    instrument.position.y -= seat.drop;
    instrument.position.z += .024;
    near.add(instrument);
  }
  if (items.includes('gripper') && vehicle.arm) {
    const bin = assembly(['gripper']);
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
      node.geometry?.dispose();
      node.material?.dispose();
    });
  }
  vehicle.toolKit = selected.length ? buildKit(vehicle, selected) : null;
  vehicle.toolKey = key;
}
