// Install the original machined parts from cad/build_recovery_details.py into the existing paint batches.
// All points and offsets use the same right-handed coordinates as the ship, now in 0.1 mm units.
import * as THREE from 'three';
import {stock, fittings} from './recovery_details_data.js';

function partGeometry(name) {
  const [vertices, indices] = stock[name];
  const shape = new THREE.BufferGeometry();
  const count = vertices.length / 6;
  const position = new THREE.BufferAttribute(new Float32Array(count * 3), 3);
  const normal = new THREE.BufferAttribute(new Float32Array(count * 3), 3);
  const uv = new THREE.BufferAttribute(new Float32Array(count * 2), 2);
  for (let i = 0; i < count; i++) {
    const k = 6 * i;
    position.setXYZ(i, vertices[k] / 10000, vertices[k + 1] / 10000, vertices[k + 2] / 10000);
    normal.setXYZ(i, vertices[k + 3] / 1000, vertices[k + 4] / 1000, vertices[k + 5] / 1000);
    uv.setXY(i, vertices[k] / 10000, vertices[k + 1] / 10000);
  }
  shape.setAttribute('position', position);
  shape.setAttribute('normal', normal);
  shape.setAttribute('uv', uv);
  shape.setIndex(indices);
  shape.normalizeNormals();
  return shape;
}

const parked = new Set(['yoke-a', 'yoke-b', 'heel', 'neck']);

export function installRecoveryDetails(kit, side, mount, origin = [0, 0, 0], orientation = null) {
  const prefix = side > 0 ? 'recovery.port.' : 'recovery.starboard.';
  const anchor = new THREE.Vector3(...origin);
  // Pin retainers face outboard. Moving parts are already in the local cylinder frame.
  const rotation = new THREE.Quaternion();
  if (orientation) rotation.copy(orientation);
  if (mount === 'pin') rotation.setFromAxisAngle(new THREE.Vector3(0, 0, 1), -side * Math.PI / 2);
  const offset = new THREE.Vector3();
  for (const [id, shape, attachment, finish, point, flip, purpose] of fittings) {
    if (attachment !== mount || (orientation && !parked.has(id))) continue;
    offset.fromArray(point).multiplyScalar(.0001).applyQuaternion(rotation).add(anchor);
    const mesh = kit.put(finish, partGeometry(shape), ...offset);
    mesh.quaternion.copy(rotation);
    if (flip) mesh.rotateY(Math.PI);
    mesh.name = prefix + id;
    Object.assign(mesh.userData, {
      partId: mesh.name, assembly: prefix + mount, material: finish,
      pivot: offset.toArray(), function: purpose,
    });
  }
}
