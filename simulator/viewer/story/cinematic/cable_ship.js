// Procedural cable-repair ship for the storyboard films: an original, unmarked generic design (no flag, no name,
// no operator livery). Forward accommodation block and bridge, bow cable sheaves, cable tank hatches amidships,
// a deck crane and a stern A-frame. Local axes: +Z bow, +Y up, waterline at y = 0, about 78 m overall.
//
//   const ship = buildCableShip({lights: 0.6});
//   ship.group           add to the scene
//   ship.setLights(v)    0 = deck lamps off, 1 = full working lights (night and dawn shots)
import * as THREE from 'three';

const LENGTH = 78;
const BEAM = 15;
const FREEBOARD = 5.2;
const DRAFT = 4.6;
const COLOURS = Object.freeze({
  hull: 0x3d5f7d,
  boot: 0x9b2f24,
  deck: 0x6f7a74,
  white: 0xe9ebe6,
  glass: 0x24333f,
  steel: 0x8b9294,
  frame: 0xe0a321,
  dark: 0x30363a,
  lamp: 0xffd9a0,
});

function standard(colour, options = {}) {
  return new THREE.MeshStandardMaterial({color: colour, roughness: 0.62, metalness: 0.08, ...options});
}

// Deck outline in plan (x across, y along): square transom, straight sides, a fine raked bow.
function hullOutline(beam, length, inset = 0) {
  const half = beam / 2 - inset;
  const stern = -length / 2 + inset;
  const bow = length / 2 - inset;
  const shape = new THREE.Shape();
  shape.moveTo(-half * 0.9, stern);
  shape.lineTo(half * 0.9, stern);
  shape.quadraticCurveTo(half, stern, half, stern + 4);
  shape.lineTo(half, bow - 22);
  shape.bezierCurveTo(half, bow - 9, half * 0.42, bow - 2, 0, bow);
  shape.bezierCurveTo(-half * 0.42, bow - 2, -half, bow - 9, -half, bow - 22);
  shape.lineTo(-half, stern + 4);
  shape.quadraticCurveTo(-half, stern, -half * 0.9, stern);
  return shape;
}

// One horizontal slab of hull between two heights, extruded from the outline and laid flat.
function hullSlab(beam, length, bottom, top, material, inset = 0) {
  const geometry = new THREE.ExtrudeGeometry(hullOutline(beam, length, inset), {
    depth: top - bottom, bevelEnabled: true, bevelSize: 0.25, bevelThickness: 0.25, bevelSegments: 2,
    curveSegments: 18,
  });
  geometry.rotateX(-Math.PI / 2);
  // The outline's bow points along +y, which the rotation turns to -z: turn it round to +z.
  geometry.rotateY(Math.PI);
  geometry.translate(0, bottom, 0);
  return new THREE.Mesh(geometry, material);
}

function box(width, height, depth, x, y, z, material) {
  const mesh = new THREE.Mesh(new THREE.BoxGeometry(width, height, depth), material);
  mesh.position.set(x, y, z);
  return mesh;
}

function cylinder(radius, height, x, y, z, material, segments = 24) {
  const mesh = new THREE.Mesh(new THREE.CylinderGeometry(radius, radius, height, segments), material);
  mesh.position.set(x, y, z);
  return mesh;
}

// A row of square windows along each side and the front of an accommodation tier; a few are lit from inside.
function portholes(group, tier, materials) {
  const y = tier.y + 1.6;
  const count = Math.floor(tier.depth / 2.2);
  for (let i = 0; i < count; i++) {
    const z = tier.z - tier.depth / 2 + 1.3 + i * 2.2;
    const material = (i * 7 + Math.round(tier.y)) % 3 === 0 ? materials.window : materials.glass;
    for (const side of [-1, 1]) group.add(box(0.08, 0.85, 1.1, side * (tier.width / 2 + 0.03), y, z, material));
  }
  const across = Math.floor(tier.width / 2.2);
  for (let i = 0; i < across; i++) {
    const x = -tier.width / 2 + 1.2 + i * 2.2;
    const material = i % 2 ? materials.glass : materials.window;
    group.add(box(1.1, 0.85, 0.08, x, y, tier.z + tier.depth / 2 + 0.03, material));
  }
}

// Accommodation tiers stepping back from the bridge, each with a band of windows.
function superstructure(group, materials) {
  const tiers = [
    {width: 13.4, height: 2.9, depth: 17, z: 18, y: FREEBOARD},
    {width: 12.6, height: 2.8, depth: 15, z: 17.4, y: FREEBOARD + 2.9},
    {width: 11.4, height: 2.8, depth: 12.5, z: 17.6, y: FREEBOARD + 5.7},
  ];
  for (const tier of tiers) {
    group.add(box(tier.width, tier.height, tier.depth, 0, tier.y + tier.height / 2, tier.z, materials.white));
    portholes(group, tier, materials);
  }
  const bridgeY = FREEBOARD + 8.5;
  group.add(box(15.6, 2.7, 7, 0, bridgeY + 1.35, 20.4, materials.white));
  group.add(box(15.66, 1.15, 7.06, 0, bridgeY + 1.65, 20.4, materials.glass));
  group.add(box(16.2, 0.25, 7.6, 0, bridgeY + 2.85, 20.4, materials.dark));
  // Mast with radar scanners and a masthead lamp.
  group.add(cylinder(0.32, 7.5, 0, bridgeY + 6.4, 19.2, materials.white, 12));
  group.add(box(4.6, 0.2, 0.5, 0, bridgeY + 5.4, 19.2, materials.dark));
  group.add(box(3.6, 0.2, 0.5, 0, bridgeY + 8.1, 19.2, materials.dark));
  group.add(box(0.5, 0.5, 2.8, 0, bridgeY + 4.2, 19.2, materials.steel));
  const masthead = new THREE.Mesh(new THREE.SphereGeometry(0.28, 10, 8), materials.lamp);
  masthead.position.set(0, bridgeY + 10.2, 19.2);
  group.add(masthead);
  // Funnel aft of the accommodation.
  const funnel = cylinder(1.6, 6.2, 0, FREEBOARD + 9.2, 7.8, materials.white, 20);
  funnel.scale.z = 1.5;
  group.add(funnel);
  group.add(cylinder(1.65, 1.0, 0, FREEBOARD + 11.8, 7.8, materials.dark, 20));
  group.children.at(-1).scale.z = 1.5;
  return [masthead];
}

// Bow cable sheaves on a projecting platform: the silhouette that says "cable ship".
function bowSheaves(group, materials) {
  const deck = FREEBOARD + 0.6;
  group.add(box(6.4, 1.2, 7.5, 0, deck, LENGTH / 2 - 0.4, materials.hull));
  for (const x of [-2.2, 0, 2.2]) {
    const wheel = new THREE.Mesh(new THREE.TorusGeometry(1.55, 0.32, 10, 28), materials.steel);
    wheel.position.set(x, deck + 2.0, LENGTH / 2 + 2.4);
    wheel.rotation.y = Math.PI / 2;
    group.add(wheel);
    const hub = cylinder(0.42, 0.7, x, deck + 2.0, LENGTH / 2 + 2.4, materials.dark, 12);
    hub.rotation.z = Math.PI / 2;
    group.add(hub);
    group.add(box(0.25, 2.2, 1.0, x - 0.5, deck + 1.1, LENGTH / 2 + 2.4, materials.dark));
    group.add(box(0.25, 2.2, 1.0, x + 0.5, deck + 1.1, LENGTH / 2 + 2.4, materials.dark));
  }
}

// Deck-edge railings and an orange lifeboat on each side of the accommodation.
function outfit(group, materials) {
  const rail = new THREE.MeshStandardMaterial({color: 0xd9dcd6, roughness: 0.5, metalness: 0.3});
  for (const side of [-1, 1]) {
    const x = side * (BEAM / 2 - 0.25);
    group.add(box(0.07, 0.07, LENGTH - 26, x, FREEBOARD + 1.05, -6, rail));
    group.add(box(0.05, 0.05, LENGTH - 26, x, FREEBOARD + 0.55, -6, rail));
    for (let z = -LENGTH / 2 + 3; z < LENGTH / 2 - 21; z += 2.4) group.add(box(0.06, 1.05, 0.06, x, FREEBOARD + 0.52, z,
      rail));
    const boat = new THREE.Mesh(new THREE.CapsuleGeometry(1.05, 4.6, 4, 12), materials.lifeboat);
    boat.rotation.x = Math.PI / 2;
    boat.scale.set(1, 1, 0.75);
    boat.position.set(side * 7.4, FREEBOARD + 4.6, 13.5);
    group.add(boat);
    group.add(box(0.25, 2.2, 0.25, side * 7.0, FREEBOARD + 3.6, 11.4, materials.steel));
    group.add(box(0.25, 2.2, 0.25, side * 7.0, FREEBOARD + 3.6, 15.6, materials.steel));
  }
}

// Cable tank hatches and the cable run on the main deck.
function cableDeck(group, materials) {
  for (const z of [-6, -18]) {
    group.add(cylinder(4.6, 0.6, 0, FREEBOARD + 0.3, z, materials.dark, 36));
    group.add(cylinder(3.8, 0.7, 0, FREEBOARD + 0.4, z, materials.steel, 36));
  }
  group.add(box(0.9, 0.5, 44, 3.4, FREEBOARD + 0.25, 2, materials.steel));
  // Deck crane on the port side.
  group.add(cylinder(0.9, 4.2, -5.2, FREEBOARD + 2.1, -11, materials.frame, 16));
  const jib = box(0.7, 0.7, 17, -5.2, FREEBOARD + 7.6, -4.4, materials.frame);
  jib.rotation.x = -0.42;
  group.add(jib);
}

// Stern A-frame over the transom with its own sheave.
function sternFrame(group, materials) {
  const top = FREEBOARD + 9;
  for (const x of [-4.6, 4.6]) {
    const leg = box(0.8, 9.4, 0.8, x, FREEBOARD + 4.4, -LENGTH / 2 + 2.2, materials.frame);
    leg.rotation.x = 0.16;
    group.add(leg);
  }
  group.add(box(10.2, 0.9, 0.9, 0, top, -LENGTH / 2 + 0.9, materials.frame));
  const sheave = new THREE.Mesh(new THREE.TorusGeometry(0.9, 0.2, 8, 24), materials.steel);
  sheave.position.set(0, top - 1.6, -LENGTH / 2 + 0.9);
  sheave.rotation.y = Math.PI / 2;
  group.add(sheave);
}

// Working floodlights on the accommodation front and the A-frame; their glow fades with setLights.
function deckLamps(group, materials) {
  const spots = [[-5.6, FREEBOARD + 8.2, 26.2], [5.6, FREEBOARD + 8.2, 26.2], [-4.6, FREEBOARD + 9.5, -LENGTH / 2 + 1],
    [4.6, FREEBOARD + 9.5, -LENGTH / 2 + 1], [0, FREEBOARD + 3.6, 9.4]];
  return spots.map(function lamp([x, y, z]) {
    const bulb = new THREE.Mesh(new THREE.SphereGeometry(0.34, 10, 8), materials.lamp);
    bulb.position.set(x, y, z);
    group.add(bulb);
    return bulb;
  });
}

export function buildCableShip({lights = 0} = {}) {
  const group = new THREE.Group();
  group.name = 'cable-ship';
  const lamp = new THREE.MeshStandardMaterial({color: 0x2a2a26, emissive: COLOURS.lamp, emissiveIntensity: 0});
  const materials = {
    hull: standard(COLOURS.hull, {roughness: 0.48, metalness: 0.2}),
    boot: standard(COLOURS.boot, {roughness: 0.7}),
    deck: standard(COLOURS.deck, {roughness: 0.85}),
    white: standard(COLOURS.white, {roughness: 0.5}),
    glass: standard(COLOURS.glass, {roughness: 0.2, metalness: 0.3}),
    steel: standard(COLOURS.steel, {roughness: 0.4, metalness: 0.6}),
    frame: standard(COLOURS.frame, {roughness: 0.5, metalness: 0.15}),
    dark: standard(COLOURS.dark, {roughness: 0.7}),
    lamp,
    lifeboat: standard(0xf06a1c, {roughness: 0.45}),
    window: new THREE.MeshStandardMaterial({color: 0x2a2620, emissive: 0xffc98a, emissiveIntensity: 0.9,
      roughness: 0.3}),
  };
  group.add(hullSlab(BEAM - 0.6, LENGTH - 1, -DRAFT, 0.15, materials.boot, 0.3));
  group.add(hullSlab(BEAM, LENGTH, 0.1, FREEBOARD - 0.2, materials.hull));
  group.add(hullSlab(BEAM - 0.5, LENGTH - 0.5, FREEBOARD - 0.25, FREEBOARD - 0.05, materials.deck, 0.25));
  // Pale sheer stripe just under the deck edge.
  group.add(hullSlab(BEAM + 0.04, LENGTH + 0.04, FREEBOARD - 0.9, FREEBOARD - 0.6, materials.white));
  bowSheaves(group, materials);
  const masthead = superstructure(group, materials);
  cableDeck(group, materials);
  outfit(group, materials);
  sternFrame(group, materials);
  const bulbs = deckLamps(group, materials);
  group.traverse(function shadows(object) {
    if (!object.isMesh) return;
    object.castShadow = true;
    object.receiveShadow = true;
  });
  function setLights(level) {
    lamp.emissiveIntensity = 6 * level;
    for (const bulb of [...bulbs, ...masthead]) bulb.visible = level > 0.02;
  }
  setLights(lights);
  return {group, setLights, length: LENGTH, beam: BEAM};
}
