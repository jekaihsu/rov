// A supported, unmarked deck console for reviewing the screen pose and its hand clearance.
import * as THREE from 'three';
import {mergeGeometries} from 'three/addons/utils/BufferGeometryUtils.js';

const finish = new THREE.MeshStandardMaterial({color: 0x354047, roughness: 0.65});
const metal = new THREE.MeshStandardMaterial({color: 0x77838a, roughness: 0.45, metalness: 0.25});
const rubber = new THREE.MeshStandardMaterial({color: 0x20272a, roughness: 0.85});
const display = new THREE.MeshStandardMaterial({
  color: 0x17343a, roughness: 0.48, emissive: 0x143238, emissiveIntensity: 0.18,
});
const indicator = new THREE.MeshBasicMaterial({color: 0x8fa7a7});

function box(parent, size, position, material) {
  const mesh = new THREE.Mesh(new THREE.BoxGeometry(...size), material);
  mesh.position.set(...position);
  mesh.castShadow = true;
  mesh.receiveShadow = true;
  parent.add(mesh);
  return mesh;
}

function lowestGlove(human) {
  let lowest = Infinity;
  let count = 0;
  const point = new THREE.Vector3();
  human.root.updateMatrixWorld(true);
  human.model.traverse(function glove(node) {
    if (!node.isSkinnedMesh || node.material.name !== 'Gloves') return;
    node.skeleton.update();
    for (let index = 0; index < node.geometry.attributes.position.count; index += 1) {
      node.getVertexPosition(index, point);
      point.applyMatrix4(node.matrixWorld);
      human.root.worldToLocal(point);
      // Only vertices over the fixed keyboard footprint can intersect its top.
      if (Math.abs(point.x) <= 0.25 && point.z >= 0.62 && point.z <= 0.98) {
        lowest = Math.min(lowest, point.y);
        count += 1;
      }
    }
  });
  return {lowest, count};
}

function mergeConsole(group) {
  group.updateWorldMatrix(true, true);
  const inverse = group.matrixWorld.clone().invert();
  const batches = new Map();
  group.traverse(function collect(node) {
    if (!node.isMesh) return;
    if (!batches.has(node.material)) batches.set(node.material, []);
    const transform = inverse.clone().multiply(node.matrixWorld);
    batches.get(node.material).push(node.geometry.clone().applyMatrix4(transform));
    node.geometry.dispose();
  });
  group.clear();
  for (const [material, geometries] of batches) {
    const mesh = new THREE.Mesh(mergeGeometries(geometries), material);
    mesh.castShadow = true;
    mesh.receiveShadow = true;
    group.add(mesh);
    for (const geometry of geometries) geometry.dispose();
  }
}

/** Fixed console dimensions match the production keyboard; hand positions only measure clearance. */
export function addScreenProp(parent, human, {measureOnly = false} = {}) {
  const contact = lowestGlove(human);
  const top = 0.912;
  parent.userData.screenContact = {
    lowestGlove: contact.lowest, contactVertices: contact.count, keyboardTop: 0.93, deskTop: top,
    keyboardCenter: [0, 0.93, 0.8],
  };
  if (measureOnly) return;
  const props = new THREE.Group();
  props.name = 'ReviewConsole';
  props.position.z = 0.355;
  parent.add(props);
  // Fixed-height stool matching the production pilot station, not fitted to the current pose.
  box(props, [0.4, 0.035, 0.36], [0, 0.4575, -0.355], rubber);
  for (const x of [-0.17, 0.17]) {
    for (const z of [-0.495, -0.215]) {
      box(props, [0.025, 0.44, 0.025], [x, 0.22, z], metal);
    }
  }
  const screenBase = top + 0.13;
  const desk = box(props, [0.72, 0.035, 0.45], [0, top - 0.0175, 0.505], finish);
  desk.name = 'ConsoleWorkSurface';
  for (const x of [-0.31, 0.31]) {
    for (const z of [0.32, 0.69]) {
      box(props, [0.027, top - 0.04, 0.027], [x, (top - 0.04) / 2, z], metal);
      box(props, [0.06, 0.012, 0.06], [x, 0.006, z], rubber);
    }
    box(props, [0.022, 0.022, 0.4], [x, top * 0.35, 0.505], metal);
  }
  box(props, [0.24, 0.012, 0.16], [0, top + 0.006, 0.66], rubber);
  box(props, [0.045, 0.13, 0.038], [0, top + 0.065, 0.66], metal);
  const screen = new THREE.Group();
  screen.name = 'ConsoleDisplay';
  screen.position.set(0, screenBase, 0.66);
  screen.rotation.x = -0.12;
  props.add(screen);
  box(screen, [0.49, 0.295, 0.035], [0, 0.1475, 0], rubber);
  // The display faces the operator, so its unmarked rear casing is visible from the front deck angle.
  box(screen, [0.44, 0.247, 0.003], [0, 0.15, -0.019], display);
  for (let index = 0; index < 4; index += 1) {
    box(screen, [0.12 + index * 0.025, 0.0018, 0.001], [-0.1 + index * 0.0125, 0.08 + index * 0.028, -0.021],
      indicator);
  }
  box(props, [0.42, 0.012, 0.14], [0, top + 0.006, 0.445], rubber);
  for (let row = 0; row < 3; row += 1) {
    for (let key = 0; key < 11; key += 1) {
      box(props, [0.032, 0.006, 0.031], [-0.18 + key * 0.036, top + 0.015, 0.405 + row * 0.035], finish);
    }
  }
  mergeConsole(props);
}
