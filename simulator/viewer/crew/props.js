// Unmarked handheld radio shared by storyboard actors and the deck review fixture.
import * as THREE from 'three';

export function createCrewRadio(human) {
  const group = new THREE.Group();
  const material = new THREE.MeshStandardMaterial({color: 0x252b2d, roughness: 0.8});
  const body = new THREE.Mesh(new THREE.BoxGeometry(0.045, 0.105, 0.032), material);
  const antenna = new THREE.Mesh(new THREE.CylinderGeometry(0.003, 0.003, 0.075, 6), material);
  antenna.position.set(0.012, 0.083, 0);
  group.add(body, antenna);
  human.root.add(group);
  const point = new THREE.Vector3();
  function update() {
    human.b.MiddleHandR.getWorldPosition(point);
    human.root.worldToLocal(point);
    group.position.copy(point);
    group.position.z += 0.01;
    group.visible = true;
  }
  function dispose() {
    group.removeFromParent();
    body.geometry.dispose();
    antenna.geometry.dispose();
    material.dispose();
  }
  return {group, update, dispose};
}
