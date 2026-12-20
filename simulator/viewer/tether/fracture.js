// Two physically separate runs. Allocate nothing for an intact line and never bridge the free tips.
import * as THREE from 'three';
import {Cable} from '../cable.js';
import {CABLE_TUBE_SHADE} from './tension.js';

const axis = new THREE.Vector3(0, 1, 0);
const direction = new THREE.Vector3();
const jacket = new THREE.Color('#e9c534').multiplyScalar(CABLE_TUBE_SHADE);

function exposedEnd() {
  const geometry = new THREE.CylinderGeometry(.32, .39, 1, 5);
  geometry.translate(0, .5, 0);
  const metal = new THREE.MeshStandardMaterial({roughness: .55, metalness: .38});
  const fibres = new THREE.InstancedMesh(geometry, metal, 9);
  const strand = new THREE.Object3D();
  for (let i = 0; i < 9; i++) {
    const a = i * Math.PI / 4;
    const end = i === 8;
    strand.position.set(Math.cos(a), 0, Math.sin(a)).multiplyScalar(end ? 0 : .64);
    strand.scale.set(end ? 1.4 : .65, end ? 3 : 4 + Math.sin(9 * a + i) * 1.8, end ? 1.4 : .65);
    strand.rotation.set(end ? 0 : .22 * Math.sin(a), 0, end ? 0 : -.22 * Math.cos(a));
    strand.updateMatrix();
    fibres.setMatrixAt(i, strand.matrix);
    fibres.setColorAt(i, new THREE.Color(end ? 0x3c3731 : i % 3 ? 0xaa8359 : 0xdfd1a0));
  }
  return fibres;
}

function placeEnd(mesh, points, radius) {
  const tip = points.at(-1);
  direction.subVectors(tip, points.at(-2));
  mesh.visible = direction.lengthSq() > 1e-10;
  mesh.position.copy(tip);
  mesh.scale.setScalar(radius);
  mesh.quaternion.setFromUnitVectors(axis, direction.normalize());
}

export function createFracture(scene, cable) {
  const group = new THREE.Group();
  const outer = exposedEnd();
  const inner = exposedEnd();
  const tail = new Cable(new THREE.MeshStandardMaterial({color: jacket, roughness: .92}),
    {segments: 84, radial: 5, radius: cable.radius, fadeNearCamera: true});
  group.add(outer, inner, tail.mesh);
  scene.add(group);
  const points = [];
  function update(nodes, state, gland) {
    group.visible = !!state?.broken && nodes.length > 1;
    if (!group.visible) return;
    placeEnd(outer, nodes, cable.radius);
    const rows = state.tail_nodes || [];
    inner.visible = rows.length > 1;
    if (!inner.visible) {
      tail.hide();
      return;
    }
    while (points.length < rows.length) points.push(new THREE.Vector3());
    points.length = rows.length;
    for (let i = 0; i < rows.length; i++) {
      const [n, e, d] = rows[i];
      points[i].set(-e, -d, n);
    }
    if (gland) points[0].copy(gland);
    tail.setOptions({segments: 84, radial: 5, radius: cable.radius});
    tail.update(points);
    placeEnd(inner, points, cable.radius);
  }
  function dispose() {
    group.removeFromParent();
    for (const mesh of group.children) {
      mesh.dispose?.();
      mesh.geometry.dispose();
      mesh.material.dispose();
    }
  }
  return {group, update, dispose};
}
