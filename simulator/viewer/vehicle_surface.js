// The upper surface of a vehicle's hull, for props that lie on it in the launch film and in the deck check.
import * as THREE from 'three';

const REACH = 2;            // rays start this far above the vehicle's origin (m)
const caster = new THREE.Raycaster();

/** The opaque meshes of a vehicle. Lamp beams, glows and other effect geometry are not part of its hull. */
export function solidMeshes(root) {
  const meshes = [];
  root.traverse(function collect(object) {
    if (!object.isMesh || !object.geometry) return;
    const material = Array.isArray(object.material) ? object.material[0] : object.material;
    if (material && !material.transparent && !material.isShaderMaterial) meshes.push(object);
  });
  return meshes;
}

/**
 * Height of the hull's upper surface above (x, z), in the vehicle frame of ``root``. ``fallback`` where the hull is
 * open there or has only parts below its origin.
 */
export function surfaceHeight(root, x, z, fallback) {
  root.updateMatrixWorld(true);
  const from = root.localToWorld(new THREE.Vector3(x, REACH, z));
  const down = new THREE.Vector3(0, -1, 0).transformDirection(root.matrixWorld);
  caster.set(from, down);
  caster.far = REACH;
  const hit = caster.intersectObjects(solidMeshes(root), false)[0];
  return hit ? root.worldToLocal(hit.point).y : fallback;
}
