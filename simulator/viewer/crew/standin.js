// One-draw deck figures for the boat that stays at the spool during a dive.
// Four full skinned characters are about 48 draw calls and 48k triangles, which is more than the
// stored dive budgets have room for (one skinned crew was already in those measurements).
// The launch cutscene still uses the full GLBs. These boxes only have to read at several metres:
// suit, vest and helmet colors, height, and a static arm for the storyboard action.

import * as THREE from 'three';
import {crewById} from './roster.js';

const SKIN = [0.36, 0.24, 0.18];
const material = new THREE.MeshStandardMaterial({vertexColors: true, roughness: 0.8, metalness: 0});

function pushBox(positions, colors, center, size, color) {
  const hx = size[0] / 2;
  const hy = size[1] / 2;
  const hz = size[2] / 2;
  const [cx, cy, cz] = center;
  const corners = [
    [cx - hx, cy - hy, cz - hz], [cx + hx, cy - hy, cz - hz],
    [cx + hx, cy + hy, cz - hz], [cx - hx, cy + hy, cz - hz],
    [cx - hx, cy - hy, cz + hz], [cx + hx, cy - hy, cz + hz],
    [cx + hx, cy + hy, cz + hz], [cx - hx, cy + hy, cz + hz],
  ];
  const faces = [
    [0, 1, 2, 3], [5, 4, 7, 6], [4, 0, 3, 7],
    [1, 5, 6, 2], [3, 2, 6, 7], [4, 5, 1, 0],
  ];
  for (const face of faces) {
    for (const index of [0, 1, 2, 0, 2, 3]) {
      positions.push(...corners[face[index]]);
      colors.push(color[0], color[1], color[2]);
    }
  }
}

function armCenter(action) {
  if (action === 'point') return [0.34, 1.35, 0.28];
  if (action === 'radio') return [0.22, 1.55, 0.08];
  if (action === 'screen') return [0.16, 0.95, 0.22];
  if (action === 'cable' || action === 'grab') return [0.12, 1.05, 0.28];
  return [0.28, 1.05, 0.02];
}

/** A named person as one mesh. `member` is a storyboard cast entry. */
export function makeStandin(member) {
  const person = crewById(member.id);
  const suit = person?.suit || [0.2, 0.22, 0.26];
  const vest = person?.vest || [0.9, 0.4, 0.08];
  const helmet = person?.helmet || [0.9, 0.9, 0.88];
  const positions = [];
  const colors = [];
  const low = member.action === 'screen' ? 0.28 : 0;
  pushBox(positions, colors, [0, 0.42 - low, 0], [0.28, 0.84, 0.16], suit);
  pushBox(positions, colors, [0, 1.16 - low, 0], [0.36, 0.5, 0.18], suit);
  pushBox(positions, colors, [0, 1.18 - low, 0.03], [0.4, 0.4, 0.2], vest);
  pushBox(positions, colors, [0, 1.58 - low, 0], [0.16, 0.18, 0.16], SKIN);
  pushBox(positions, colors, [0, 1.68 - low, 0], [0.24, 0.12, 0.24], helmet);
  pushBox(positions, colors, armCenter(member.action), [0.1, 0.1, 0.28], suit);
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute('position', new THREE.Float32BufferAttribute(positions, 3));
  geometry.setAttribute('color', new THREE.Float32BufferAttribute(colors, 3));
  geometry.computeVertexNormals();
  const mesh = new THREE.Mesh(geometry, material);
  const height = person?.height || 1.75;
  mesh.scale.setScalar(height / 1.75);
  mesh.name = member.id;
  return mesh;
}

/** Place the shot's cast on the boat. `deck` is `{deckY, sternZ}`. */
export function placeStandins(parent, shot, deck) {
  const group = new THREE.Group();
  group.name = 'crew-standins';
  for (const member of shot.cast) {
    const mesh = makeStandin(member);
    mesh.position.set(member.at[0], deck.deckY + member.at[1], deck.sternZ + member.at[2]);
    mesh.rotation.y = member.yaw;
    group.add(mesh);
  }
  parent.add(group);
  return group;
}
