// Procedural cable-repair ship for the storyboard films: an original, unmarked generic design (no flag, no name,
// no operator livery). Lofted hull with sheer, flare and bulwarks (cable_ship_hull.js); forward accommodation with
// a raked bridge and wings; bow sheave housing and cable chute; open cable tanks with coiled cable, a linear cable
// engine and a knuckle crane on the after deck; a stern A-frame; mast with navigation and restricted-manoeuvrability
// lights. Local axes: +Z bow, +Y up, waterline at y = 0, about 78 m overall.
//
//   const ship = buildCableShip({lights: 0.6});
//   ship.group           add to the scene
//   ship.setLights(v)    0 = deck floodlights off, 1 = full working lights
//   ship.setSpeed(v)     metres per second through the water; drives the bow wave and wake
import * as THREE from 'three';
import {batchFittings, foredeck, outfitHouse, outfitStern, section} from './ship_equipment.js';
import {HULL, buildHull, deckHeight, halfBreadth} from './cable_ship_hull.js';

const COLOURS = Object.freeze({
  deck: 0xffffff,
  white: 0xe6e8e3,
  glass: 0x1b2730,
  steel: 0x8b9294,
  frame: 0xedaa19,
  dark: 0x2c3236,
  cable: 0x15181a,
  lamp: 0xffd9a0,
});
const BOW = HULL.length / 2;
const MAIN = HULL.freeboard;

function standard(colour, options = {}) {
  return new THREE.MeshStandardMaterial({color: colour, roughness: 0.62, metalness: 0.08, ...options});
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

function lightBulb(colour, radius, x, y, z) {
  const material = new THREE.MeshStandardMaterial({color: 0x111111, emissive: colour, emissiveIntensity: 4});
  const bulb = new THREE.Mesh(new THREE.SphereGeometry(radius, 10, 8), material);
  bulb.position.set(x, y, z);
  return bulb;
}

// Rounded rectangle in plan, extruded upwards from y = 0 to `height`.
function roundedBlock(width, depth, height, radius, material) {
  const w = width / 2;
  const d = depth / 2;
  const r = Math.min(radius, w, d);
  const shape = new THREE.Shape();
  shape.moveTo(-w + r, -d);
  shape.lineTo(w - r, -d);
  shape.quadraticCurveTo(w, -d, w, -d + r);
  shape.lineTo(w, d - r);
  shape.quadraticCurveTo(w, d, w - r, d);
  shape.lineTo(-w + r, d);
  shape.quadraticCurveTo(-w, d, -w, d - r);
  shape.lineTo(-w, -d + r);
  shape.quadraticCurveTo(-w, -d, -w + r, -d);
  const geometry = new THREE.ExtrudeGeometry(shape, {depth: height, bevelEnabled: false, curveSegments: 6});
  geometry.rotateX(-Math.PI / 2);
  return new THREE.Mesh(geometry, material);
}

// One accommodation tier: a rounded white block, a dark window band with mullions and a deck overhang above.
function tier(group, spec, materials) {
  const block = roundedBlock(spec.width, spec.depth, spec.height, 1.4, materials.white);
  block.position.set(0, spec.y, spec.z);
  group.add(block);
  const band = roundedBlock(spec.width + 0.06, spec.depth + 0.06, spec.band, 1.42, materials.glass);
  band.position.set(0, spec.y + spec.height - spec.band - 0.55, spec.z);
  group.add(band);
  const top = band.position.y + spec.band / 2;
  for (let z = spec.z - spec.depth / 2 + 1.6; z < spec.z + spec.depth / 2 - 1; z += 1.7) {
    for (const side of [-1, 1]) group.add(box(0.12, spec.band, 0.14, side * (spec.width / 2 + 0.04), top, z,
      materials.white));
  }
  for (let x = -spec.width / 2 + 1.6; x < spec.width / 2 - 1; x += 1.7) {
    for (const end of [-1, 1]) {
      group.add(box(0.14, spec.band, 0.12, x, top, spec.z + end * (spec.depth / 2 + 0.04), materials.white));
    }
  }
  const overhang = roundedBlock(spec.width + 0.8, spec.depth + 0.8, 0.18, 1.8, materials.white);
  overhang.position.set(0, spec.y + spec.height, spec.z);
  group.add(overhang);
}

function railRun(group, points, material) {
  const curve = new THREE.CatmullRomCurve3(points.map(p => new THREE.Vector3(...p)));
  group.add(new THREE.Mesh(new THREE.TubeGeometry(curve, points.length * 4, 0.035, 5), material));
  const lower = points.map(([x, y, z]) => new THREE.Vector3(x, y - 0.5, z));
  group.add(new THREE.Mesh(new THREE.TubeGeometry(new THREE.CatmullRomCurve3(lower), points.length * 4, 0.025, 5),
    material));
  for (const [x, y, z] of points) group.add(box(0.05, 1.05, 0.05, x, y - 0.52, z, material));
}

// Forward accommodation, bridge with raked windows and open wings, funnel, lifeboats on davits.
function accommodation(group, materials) {
  const base = MAIN - 0.4;
  const tiers = [
    {width: 12.2, depth: 16, height: 3.2, band: 1.0, z: 14, y: base},
    {width: 12, depth: 14.2, height: 2.9, band: 1.0, z: 14.4, y: base + 3.38},
    {width: 11.6, depth: 11.4, height: 2.9, band: 1.0, z: 15.2, y: base + 6.46},
  ];
  for (const spec of tiers) tier(group, spec, materials);
  const bridgeY = base + 9.54;
  const bridge = roundedBlock(11.2, 6.6, 3.0, 1.2, materials.white);
  bridge.position.set(0, bridgeY, 17.6);
  group.add(bridge);
  // Raked bridge front: the glass leans out at the top, under a dark visor.
  const front = new THREE.Mesh(new THREE.PlaneGeometry(10.4, 1.6), materials.glass);
  front.position.set(0, bridgeY + 2.0, 21.19);
  front.rotation.x = 0.28;
  group.add(front);
  const sides = roundedBlock(11.26, 6.66, 1.3, 1.22, materials.glass);
  sides.position.set(0, bridgeY + 1.35, 17.6);
  group.add(sides);
  group.add(box(12.2, 0.22, 7.6, 0, bridgeY + 3.1, 17.8, materials.dark));
  for (const side of [-1, 1]) {
    group.add(box(2.4, 0.2, 3.2, side * 6.8, bridgeY + 0.1, 19.4, materials.white));
    group.add(box(2.4, 1.1, 0.08, side * 6.8, bridgeY + 0.65, 21.0, materials.white));
    group.add(box(0.08, 1.1, 3.2, side * 8.0, bridgeY + 0.65, 19.4, materials.white));
  }
  const funnel = roundedBlock(3.2, 4.8, 5.2, 1.4, materials.white);
  funnel.position.set(0, base + 9.36, 9.8);
  funnel.rotation.x = -0.1;
  group.add(funnel);
  const cap = roundedBlock(3.26, 4.86, 0.9, 1.42, materials.dark);
  cap.position.set(0, base + 13.9, 9.36);
  cap.rotation.x = -0.1;
  group.add(cap);
  for (const side of [-1, 1]) {
    const boat = new THREE.Mesh(new THREE.CapsuleGeometry(1.0, 4.4, 4, 12), materials.lifeboat);
    boat.rotation.x = Math.PI / 2;
    boat.scale.set(1, 1, 0.78);
    boat.position.set(side * 7.25, base + 5.0, 11.4);
    group.add(boat);
    group.add(box(1.8, 0.55, 4.6, side * 7.25, base + 5.85, 11.4, materials.lifeboat));
    for (const z of [9.2, 13.6]) {
      const davit = box(0.22, 2.8, 0.22, side * 6.7, base + 5.4, z, materials.steel);
      davit.rotation.z = side * -0.35;
      group.add(davit);
    }
  }
  outfitHouse(group, materials, bridgeY);
  return bridgeY;
}

// Tripod mast on the bridge top: radar scanners, masthead light, the red-white-red lights of a vessel
// restricted in her ability to manoeuvre, and the sidelights on the wings.
function mast(group, bridgeY, materials) {
  const top = bridgeY + 3.2;
  group.add(cylinder(0.22, 9, 0, top + 4.5, 16.4, materials.white, 10));
  for (const side of [-1, 1]) {
    const leg = cylinder(0.14, 6.2, side * 1.1, top + 3.0, 15.7, materials.white, 8);
    leg.rotation.z = side * 0.18;
    group.add(leg);
  }
  group.add(box(5.6, 0.16, 0.3, 0, top + 5.6, 16.4, materials.dark));
  group.add(box(4.2, 0.18, 0.4, 0, top + 2.6, 17.6, materials.dark));
  group.add(box(3.2, 0.18, 0.4, 0, top + 4.0, 15.4, materials.dark));
  const lights = [
    lightBulb(0xfff4dc, 0.18, 0, top + 9.15, 16.4),
    lightBulb(0xff2a1c, 0.16, 0, top + 8.2, 16.65),
    lightBulb(0xfff4dc, 0.16, 0, top + 7.5, 16.65),
    lightBulb(0xff2a1c, 0.16, 0, top + 6.8, 16.65),
    lightBulb(0xff2a1c, 0.16, 7.9, bridgeY + 1.5, 20.6),
    lightBulb(0x1cff6a, 0.16, -7.9, bridgeY + 1.5, 20.6),
  ];
  for (const bulb of lights) group.add(bulb);
  return lights;
}

// Side profile (z, y) extruded across the ship from x = -width / 2: used for the bow sponson and its cheek plates.
function profileBlock(points, width, x, material) {
  const shape = new THREE.Shape(points.map(([z, y]) => new THREE.Vector2(z, y)));
  const geometry = new THREE.ExtrudeGeometry(shape, {depth: width, bevelEnabled: false});
  // Shape x -> ship z, shape y -> ship y, extrusion (+z) -> ship -x.
  geometry.applyMatrix4(new THREE.Matrix4().set(0, 0, -1, 0, 0, 1, 0, 0, 1, 0, 0, 0, 0, 0, 0, 1));
  const mesh = new THREE.Mesh(geometry, material);
  mesh.position.x = x + width;
  return mesh;
}

// Bow sheave sponson overhanging the stem with three sheaves between cheek plates, the cable chute leading aft
// and the anchor windlass.
function bowGear(group, materials) {
  const deck = deckHeight(BOW - 3);
  const sponson = [[BOW - 6, deck - 0.1], [BOW - 1, deck - 1.6], [BOW + 2.4, deck - 0.5], [BOW + 2.8, deck + 0.3],
    [BOW - 6, deck + 0.3]];
  group.add(profileBlock(sponson, 5.4, -2.7, materials.hull));
  // Inner bearing plates carry the axle; the outer cheeks stay low so the sheave rims show from the side.
  const cheek = [[BOW - 5, deck + 0.2], [BOW + 2.8, deck + 0.2], [BOW + 3.1, deck + 1.6], [BOW + 1.2, deck + 2.6],
    [BOW - 2.5, deck + 2.6], [BOW - 5, deck + 1.2]];
  const outer = [[BOW - 5, deck + 0.2], [BOW + 2.8, deck + 0.2], [BOW + 3.0, deck + 1.0], [BOW + 1.8, deck + 1.75],
    [BOW - 1.2, deck + 1.75], [BOW - 5, deck + 0.9]];
  for (const x of [-0.78, 0.78]) group.add(profileBlock(cheek, 0.16, x - 0.08, materials.steel));
  for (const x of [-2.75, 2.75]) group.add(profileBlock(outer, 0.28, x - 0.14, materials.white));
  for (const x of [-1.77, 0, 1.77]) {
    const centre = [x, deck + 1.55, BOW + 1.1];
    const sheave = cylinder(1.3, 0.34, ...centre, materials.steel, 40);
    sheave.rotation.z = Math.PI / 2;
    group.add(sheave);
    const groove = new THREE.Mesh(new THREE.TorusGeometry(1.3, 0.07, 6, 40), materials.dark);
    groove.position.set(...centre);
    groove.rotation.y = Math.PI / 2;
    group.add(groove);
    const hub = cylinder(0.32, 1.0, ...centre, materials.dark, 14);
    hub.rotation.z = Math.PI / 2;
    group.add(hub);
  }
  group.add(cylinder(0.12, 5.6, 0, deck + 1.55, BOW + 1.1, materials.steel, 8));
  group.children.at(-1).rotation.z = Math.PI / 2;
  foredeck(group, materials);
  for (const side of [-1, 1]) {
    const z = BOW - 7.5;
    const drum = cylinder(0.6, 1.2, side * 3.4, deckHeight(z) + 0.8, z, materials.dark, 16);
    drum.rotation.z = Math.PI / 2;
    group.add(drum);
    group.add(box(1.8, 0.9, 1.6, side * 3.4, deckHeight(z) + 0.45, z - 1.2, materials.frame));
  }
}

// Open cable tank: coaming ring, coiled cable inside and the centre cone.
function cableTank(group, z, materials) {
  const coaming = new THREE.Mesh(new THREE.CylinderGeometry(4.6, 4.6, 1.3, 48, 1, true), materials.hullInside);
  coaming.position.set(0, MAIN + 0.62, z);
  group.add(coaming);
  const lip = new THREE.Mesh(new THREE.TorusGeometry(4.6, 0.08, 6, 48), materials.white);
  lip.position.set(0, MAIN + 1.28, z);
  lip.rotation.x = Math.PI / 2;
  group.add(lip);
  for (let ring = 0; ring < 7; ring++) {
    const coil = new THREE.Mesh(new THREE.TorusGeometry(1.5 + ring * 0.42, 0.15, 5, 44), materials.cable);
    coil.position.set(0, MAIN + 0.85 + (ring % 2) * 0.12, z);
    coil.rotation.x = Math.PI / 2;
    group.add(coil);
  }
  for (let i = 0; i < 22; i++) {
    const a = i * Math.PI / 11;
    const rib = box(.095, 1.23, .21, 4.67 * Math.sin(a), MAIN + .65, z + 4.67 * Math.cos(a), materials.steel);
    rib.rotation.y = a;
    group.add(rib);
  }
  const cone = new THREE.Mesh(new THREE.ConeGeometry(1.1, 2.6, 24), materials.frame);
  cone.position.set(0, MAIN + 1.6, z);
  group.add(cone);
}

// After working deck: two cable tanks, the cable engine and trough, a knuckle crane, aft rails and the A-frame.
function afterDeck(deck, materials, working) {
  cableTank(section(deck, 'tank-forward'), -4.2, materials);
  cableTank(section(deck, 'tank-aft'), -14.8, materials);
  const group = section(deck, 'knuckle-crane');
  // A parked knuckle crane between the tanks. Keep its load block clear of the workshop.
  const pedestal = cylinder(.83, 3.4, 4.85, MAIN + 1.7, -9.5, materials.frame, 16);
  group.add(pedestal);
  group.add(cylinder(.93, .39, 4.85, MAIN + 3.1, -9.5, materials.dark, 16));
  const boom = box(.81, .92, 8.1, 4.85, MAIN + 5.9, -6.72, materials.frame);
  boom.rotation.x = -.78;
  group.add(boom);
  const knuckle = box(.72, .76, 5.98, 4.03, MAIN + 7.19, -6.42, materials.frame);
  knuckle.rotation.x = -.54;
  group.add(knuckle);
  for (const [x, y, z] of [[4.45, 8.61, -3.89], [4.85, 3.35, -9.44], [4.04, 5.76, -8.93]]) {
    const pin = cylinder(.39, 1.94, x, MAIN + y, z, materials.steel, 14);
    pin.rotation.z = Math.PI / 2;
    group.add(pin);
  }
  const hydraulic = box(.26, .32, 5.4, 5.39, MAIN + 5.46, -7.23, materials.steel);
  hydraulic.rotation.x = -.78;
  group.add(hydraulic);
  group.add(box(.065, 3.95, .065, 4.03, MAIN + 3.79, -8.93, materials.dark));
  group.add(box(.46, .64, .41, 4.03, MAIN + 1.94, -8.93, materials.red));
  for (const side of [-1, 1]) {
    const points = [];
    for (let z = -HULL.length / 2 + 0.6; z <= -27.5; z += 1.8) {
      const y = deckHeight(z);
      points.push([side * (halfBreadth(z, y, 1) - 0.15), y + 1.08, z]);
    }
    railRun(section(deck, side > 0 ? 'rail-port' : 'rail-starboard'), points, materials.rail);
  }
  return outfitStern(deck, materials, working);
}

// Working floodlights; their glow fades with setLights.
function floodlights(group, materials, extra) {
  const spots = [[-5.4, MAIN + 9.0, 22.4], [5.4, MAIN + 9.0, 22.4], [0, MAIN + 3.4, 2.4], ...extra];
  return spots.map(function lamp([x, y, z]) {
    const bulb = new THREE.Mesh(new THREE.SphereGeometry(0.3, 10, 8), materials.lamp);
    bulb.position.set(x, y, z);
    group.add(bulb);
    return bulb;
  });
}

export function buildCableShip({lights = 0, working = false, separateParts = false} = {}) {
  const group = new THREE.Group();
  group.name = 'cable-ship';
  const lamp = new THREE.MeshStandardMaterial({color: 0x2a2a26, emissive: COLOURS.lamp, emissiveIntensity: 0});
  const materials = {
    deck: standard(COLOURS.deck, {roughness: 0.88, side: THREE.DoubleSide}),
    white: standard(COLOURS.white, {roughness: 0.5}),
    glass: standard(COLOURS.glass, {roughness: 0.12, metalness: 0.4}),
    steel: standard(COLOURS.steel, {roughness: 0.42, metalness: 0.55}),
    frame: standard(COLOURS.frame, {roughness: 0.55, metalness: 0.12}),
    dark: standard(COLOURS.dark, {roughness: 0.7}),
    cable: standard(COLOURS.cable, {roughness: 0.55}),
    red: standard(0xb13a24, {roughness: .54, metalness: .16}),
    enamel: standard(0xe2c789, {roughness: .43, metalness: .08}),
    orange: standard(0xff4a14, {roughness: .38}),
    rubber: standard(0x32383c, {roughness: .62, metalness: .13}),
    hull: standard(0x2c4964, {roughness: 0.55, metalness: 0.12}),
    hullInside: standard(0x56605c, {roughness: 0.8, side: THREE.DoubleSide}),
    rail: standard(0xd9dcd6, {roughness: 0.5, metalness: 0.3}),
    lifeboat: standard(0xf06a1c, {roughness: 0.45}),
    lamp,
  };
  if (separateParts) {
    group.userData.separateParts = true;
    materials.frame.userData.separateParts = true;
    for (const [key, finish] of Object.entries(materials)) finish.name = key;
  }
  const hull = buildHull(materials);
  if (separateParts) hull.group.name = 'hull';
  group.add(hull.group);
  const bridgeY = accommodation(section(group, 'bridge'), materials);
  const navigation = mast(section(group, 'navigation'), bridgeY, materials);
  bowGear(section(group, 'bow-sheaves'), materials);
  const {lamps: frameLamps, rig} = afterDeck(group, materials, working);
  batchFittings(group, materials);
  const bulbs = floodlights(section(group, 'work-lights'), materials, frameLamps);
  group.traverse(function shadows(object) {
    if (!object.isMesh || hull.wake.includes(object)) return;
    object.castShadow = true;
    object.receiveShadow = !object.userData.shell;
  });
  function setLights(level) {
    lamp.emissiveIntensity = 6 * level;
    for (const bulb of bulbs) bulb.visible = level > 0.02;
  }
  setLights(lights);
  return {group, rig, setLights, setSpeed: hull.setSpeed, navigation, length: HULL.length, beam: HULL.beam};
}
