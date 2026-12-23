// A slack loop far along the cable can come to lie across the vehicle. Its nodes are half a metre apart there, and the
// host keeps it on a rounded slab. Drawn, it lies on the ducts, floats and frames of the real meshes of every vehicle
// in the fleet, at every level: no part of it runs through one.
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {register} from 'node:module';
import test from 'node:test';

register('../tools/three_resolve_hooks.mjs', import.meta.url);
const THREE = await import('three');
const {DrawnPath} = await import('../viewer/tether/drawn_path.js');
const {CABLE_RADIUS_M} = await import('../viewer/tether/jacket.js');
const {createTetherOutlet} = await import('../viewer/tether/outlet.js');
const {createVehicleModel} = await import('../viewer/vehicle_models.js');

// Use the viewer's own loader and decoder. No image pixels are needed for a geometry test.
globalThis.document = {baseURI: new URL('../viewer/', import.meta.url).href};
globalThis.self = globalThis;
globalThis.createImageBitmap = async function image() { return {}; };
const fetchBlob = globalThis.fetch;
globalThis.fetch = async function localFile(url) {
  if (String(url).startsWith('blob:')) return fetchBlob(url);
  return new Response(await readFile(new URL(url, document.baseURI)));
};

// Half width and radius of qysim.tether_hull.hull_slab, and places along the hull clear of its sleeve and its sonar.
const FLEET = [
  {id: 'x1', assets: 'generic', slab: [.1144, .1716], levels: [0, 1, 2], stations: [-.1, .1, .2]},
  {id: 'x1', assets: 'training', slab: [.1144, .1716], levels: [1, 2], stations: [-.2, -.1, .1, .2]},
  {id: 'bluerov2_heavy', slab: [.1248, .1872], levels: [0, 1, 2], stations: [-.13, 0, .13]},
  {id: 'falcon', slab: [.156, .234], levels: [0, 1, 2], stations: [-.1, .13, .42]},
];

// Nodes `apart` metres from each other, along a cable that hangs down on both sides of the slab; `shift` moves them
// along it. The last ones lead off to the clamp.
function acrossTheBack([width, radius], station, apart, shift, gland) {
  const out = radius + CABLE_RADIUS_M;
  const quarter = out * Math.PI / 2;
  const points = [];
  for (let s = -1.2 + shift; s < 1.2; s += apart) {
    const beside = Math.abs(s) - width;
    const turn = Math.min(Math.PI / 2, Math.max(0, beside) / out);
    const x = Math.min(Math.abs(s), width) + out * Math.sin(turn);
    points.push(new THREE.Vector3(Math.sign(s) * x, out * Math.cos(turn) - Math.max(0, beside - quarter), station));
  }
  for (let round = 0; round < 60; round++) keepOut(points, width, out);
  const {y, z} = gland;
  return [...points, new THREE.Vector3(1.2, -.4, z - .9), new THREE.Vector3(.5, y + .5, z - 1), gland.clone()];
}

// Pieces that cut the slab are pushed out of it, both ends alike, as the host does it.
function keepOut(points, width, out) {
  const place = new THREE.Vector3();
  const away = new THREE.Vector3();
  for (let i = 1; i < points.length; i++) {
    let least = out;
    for (let share = 0; share <= 1; share += .02) {
      place.lerpVectors(points[i - 1], points[i], share);
      place.x -= Math.min(width, Math.max(-width, place.x));
      place.z = 0;
      if (place.length() >= least) continue;
      least = place.length();
      away.copy(place).normalize();
    }
    if (least === out) continue;
    points[i - 1].addScaledVector(away, (out - least) / 2);
    points[i].addScaledVector(away, (out - least) / 2);
  }
}

// Meshes that the line runs through, ring by ring, leaving out its end in the clamp and the skids below the hull.
function cuts(meshes, rings) {
  const ray = new THREE.Raycaster();
  const way = new THREE.Vector3();
  const found = new Set();
  for (let i = 1; i < rings.length; i++) {
    way.subVectors(rings[i], rings[i - 1]);
    if (rings[i].length() > .8 || rings[i].y < -.1 || rings[i].distanceTo(rings.at(-1)) < .1) continue;
    ray.far = way.length();
    ray.set(rings[i - 1], way.normalize());
    for (const hit of ray.intersectObjects(meshes, false)) found.add(hit.object.name);
  }
  return [...found];
}

for (const {id, assets = 'training', slab, levels, stations} of FLEET) {
  test(`a loop across the back lies on the ${id} (${assets}) as drawn`, async function onTheHull() {
    let bare = 0;
    for (const lod of levels) {
      const vehicle = await createVehicleModel(id, {assets, lod, coverDistance: 0});
      vehicle.root.updateMatrixWorld(true);
      const meshes = [];
      vehicle.model.traverse(function collect(object) {
        if (object.isMesh && !object.material.transparent) meshes.push(object);
      });
      const pin = createTetherOutlet();
      const rings = Array.from({length: 97}, () => new THREE.Vector3());
      for (const station of stations) for (const [apart, shift] of [[.5, 0], [.5, .2], [.5, .35], [.13, 0]]) {
        const points = acrossTheBack(slab, station, apart, shift, vehicle.tetherAnchor);
        pin(vehicle, points, {}, vehicle.root, vehicle.tetherAnchor);
        const pull = {tension_spool: 3, tension_rov: 3};
        new DrawnPath().trace(points, pull, pin.into).place(rings);
        bare += cuts(meshes, rings).length;
        new DrawnPath().trace(points, pull, pin.into, {lift: pin.hull}).place(rings);
        assert.deepEqual(cuts(meshes, rings), [], `level ${lod}, ${station} m ahead, a node every ${apart} m`);
      }
    }
    assert.ok(bare > 0, 'without the lift it runs through the hull');
  });
}
