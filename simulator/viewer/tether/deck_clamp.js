// The fitting on a vehicle's back that holds the end of its cable: a flange on the deck and a post with a round head.
// The gland is the centre of the head, so the cable leaves it cleanly in any direction. Only for hulls whose model
// brings no sleeve of its own. The host says where the gland is; this plain shape is assumed, not taken from a part.
import * as THREE from 'three';

export const DECK_CLAMP_HEIGHT = 0.18;      // a gland this far above the hull's centre sits on its back
const FLANGE_RADIUS = 0.022;
const FLANGE_THICKNESS = 0.006;
const POST_RADIUS = 0.011;
const LONGEST_POST = 0.08;
const HEAD_STEPS = 6;
const SIDES = 20;
const COLOUR = 0x23292b;

export function onItsBack(gland) {
  return gland.y >= DECK_CLAMP_HEIGHT;
}

// How far the model's own surface lies below the gland. A gland over open water gets the longest post.
function deckDrop(model, gland) {
  const above = model.localToWorld(gland.clone());
  const down = new THREE.Vector3(0, -1, 0).transformDirection(model.matrixWorld);
  const ray = new THREE.Raycaster(above, down, 0, LONGEST_POST);
  const meshes = [];
  model.traverse(object => { if (object.isMesh) meshes.push(object); });
  return ray.intersectObjects(meshes, false)[0]?.distance ?? LONGEST_POST;
}

// Turned profile (radius, height), the gland at height 0.
function outline(drop) {
  const rows = [[0, -drop], [FLANGE_RADIUS, -drop], [FLANGE_RADIUS, FLANGE_THICKNESS - drop],
    [POST_RADIUS, FLANGE_THICKNESS - drop]];
  for (let i = 0; i <= HEAD_STEPS; i++) {
    const turn = i / HEAD_STEPS * Math.PI / 2;
    rows.push([POST_RADIUS * Math.cos(turn), POST_RADIUS * Math.sin(turn)]);
  }
  return rows.map(([radius, height]) => new THREE.Vector2(Math.max(0, radius), height));
}

/** Adds the fitting to a loaded model where it is needed. gland: its place in the frame of the model's parent. */
export function fitDeckClamp(model, gland) {
  if (!onItsBack(gland) || model.getObjectByName('Tether_spring_core')) return null;
  model.updateMatrixWorld(true);
  const place = gland.clone().sub(model.position);
  const material = new THREE.MeshStandardMaterial({color: COLOUR, roughness: .55, metalness: .2});
  const clamp = new THREE.Mesh(new THREE.LatheGeometry(outline(deckDrop(model, place)), SIDES), material);
  clamp.name = 'tether-deck-clamp';
  clamp.position.copy(place);
  model.add(clamp);
  return clamp;
}
