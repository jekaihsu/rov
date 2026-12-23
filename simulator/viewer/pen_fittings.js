// Fittings of the net pen from CAD: collar brackets with rail posts, sinker bands, mooring clamps, rail lamps, the
// control box, corner buoys and anchors. Each kind is one instanced draw. They replace the plain saddles, posts,
// buoys and anchor blocks of aquaculture.js, which stay as the fallback when the kit cannot be read. Pipes, ropes,
// chain and net are still drawn by aquaculture.js on their collision shapes.
//
// Anything with no collision shape stays above the water: the grating walkway, the lamps and the control box.
// Below the surface only the fittings within sight are drawn (updatePenFittings, once per frame).
import * as THREE from 'three';
import {habitatRange} from './habitat_range.js';
import {canLoadKit, loadSiteKit} from './site_kit.js';
import {metreUv, topsideMaterial} from './topside_materials.js';

const RING = 18.4;                                      // metres to the collar parts' origin (cad/detailed_site.py)
const REPLACED = /^pen-(saddle|post|buoy|anchor)-/;
const SINKER_KIND = 'pen_sinker';
const DEFAULT_VISIBILITY = 12;                          // metres, as in environment.js
const LAMP_EVERY = 6;                                   // bays between two rail lamps
const LAMP_OFFSET = 1.05 * Math.PI / 180;               // the lamp clamps on beside the post
const CONTROL_BAY = 1;
const CONTROL_OFFSET = -.35 * Math.PI / 180;
const WALKWAY = Object.freeze({inner: 18.02, outer: 18.74, height: .27, colour: 0x858b8d});

const toScene = (p) => new THREE.Vector3(-p[1], -p[2], p[0]);

function fittingMaterial() {
  const material = new THREE.MeshStandardMaterial({vertexColors: true, roughness: .58, metalness: .12});
  material.userData.structureKind = 'pen_fitting';
  // Lighting patches wrap every shader alike, so an unnamed instanced program could be mistaken for the kelp's.
  material.customProgramCacheKey = () => 'pen-fitting-v1';
  return material;
}

// Moulded glass-fibre grating: the steel scan gives the holes and the wear, the grey is the resin's own.
function walkwayMaterial() {
  const material = topsideMaterial('grating', 'low');   // no relief map, which costs more than it shows here
  material.color.setHex(WALKWAY.colour);
  material.metalness = 0;
  material.roughness = .8;
  material.onBeforeCompile = function compileWalkway(shader) {
    shader.fragmentShader = shader.fragmentShader.replace('#include <map_fragment>', `
      vec4 scan = texture2D(map, vMapUv);
      diffuseColor.rgb *= 0.7 + 0.3 * min(dot(scan.rgb, vec3(2.62)), 1.5);
      diffuseColor.a *= scan.a;
    `);
  };
  material.customProgramCacheKey = () => 'pen-walkway-v1';
  return material;
}

/** Turn about the vertical that carries a part from +X to the direction of ``point`` seen from ``centre``. */
function bearing(centre, point) {
  return Math.atan2(centre.z - point.z, point.x - centre.x);
}

function place(position, angle) {
  const turn = new THREE.Quaternion().setFromAxisAngle(new THREE.Vector3(0, 1, 0), angle);
  return new THREE.Matrix4().compose(position, turn, new THREE.Vector3(1, 1, 1));
}

function addInstances(set, geometry, material, matrices, obstacles, role) {
  const mesh = new THREE.InstancedMesh(geometry, material, matrices.length);
  matrices.forEach((matrix, i) => mesh.setMatrixAt(i, matrix));
  mesh.instanceMatrix.needsUpdate = true;
  mesh.computeBoundingSphere();
  mesh.userData.colliders = obstacles.map((ob) => ob.name);
  mesh.userData.role = role;
  mesh.userData.paintable = role === 'solid';
  set.group.add(mesh);
  for (const ob of obstacles) set.anchor(ob, mesh);
  return mesh;
}

function addWalkway(set, centre) {
  const ring = new THREE.RingGeometry(WALKWAY.inner, WALKWAY.outer, 96, 1);
  ring.rotateX(-Math.PI / 2);
  ring.translate(centre.x, WALKWAY.height, centre.z);
  const mesh = new THREE.Mesh(metreUv(ring), walkwayMaterial());
  mesh.name = 'pen-walkway';
  mesh.userData.role = 'above';
  mesh.userData.colliders = [];
  set.group.add(mesh);
}

function addFittings(set, parts, obstacles, sinkerY) {
  const material = fittingMaterial();
  const of = (kind) => obstacles.filter((ob) => ob.name.startsWith(`pen-${kind}-`));
  const saddles = of('saddle');
  const centre = saddles.reduce((sum, ob) => sum.add(toScene(ob.center)), new THREE.Vector3())
    .divideScalar(saddles.length).setY(0);
  const bays = saddles.map((ob) => bearing(centre, toScene(ob.center)));
  const ring = (angle, y = 0) => place(new THREE.Vector3(Math.cos(angle) * RING, y, -Math.sin(angle) * RING)
    .add(centre), angle);
  const buoys = of('buoy');
  const anchors = of('anchor');
  const buoyAt = buoys.map((ob) => toScene(ob.p0).lerp(toScene(ob.p1), .5));
  const meshes = [];
  const add = (name, matrices, owners, role) =>
    meshes.push(addInstances(set, parts.get(name), material, matrices, owners, role));
  add('bay', bays.map((angle) => ring(angle)), [...saddles, ...of('post')], 'solid');
  add('band', bays.map((angle) => ring(angle, sinkerY)), [], 'attached');
  add('clamp', buoyAt.map((at) => ring(bearing(centre, at))), [], 'attached');
  add('lamp', bays.filter((_, i) => i % LAMP_EVERY === 0).map((angle) => ring(angle + LAMP_OFFSET)), [], 'above');
  add('control', [ring(bays[CONTROL_BAY] + CONTROL_OFFSET)], [], 'above');
  add('buoy', buoyAt.map((at) => place(at, bearing(centre, at))), buoys, 'solid');
  add('anchor', anchors.map((ob) => place(toScene(ob.center), bearing(centre, toScene(ob.center)))), anchors, 'solid');
  addWalkway(set, centre);
  const visibility = set.world.scenario?.visibility_m || DEFAULT_VISIBILITY;
  set.penFittingRanges = meshes.map((mesh) => habitatRange(mesh, [], visibility));
}

/** Leaves out the fittings that the water hides from ``eye``. All of them are drawn when it is above the water. */
export function updatePenFittings(set, eye) {
  for (const updateRange of set?.penFittingRanges || []) updateRange(eye);
}

/**
 * Claims the pen's saddles, posts, buoys and anchors (adds them to ``consumed``) and draws them from the CAD kit.
 * ``fallback(ob)`` draws one of them plainly if the kit cannot be read. Does nothing for other scenes.
 */
export function penFittings(set, obstacles, consumed, fallback) {
  const mine = obstacles.filter((ob) => REPLACED.test(ob.name));
  const sinker = obstacles.find((ob) => ob.kind === SINKER_KIND);
  const complete = sinker && mine.some((ob) => ob.name.startsWith('pen-saddle-'));
  if (!complete || !canLoadKit(set.harborLoader)) return;
  const holder = new THREE.Object3D();
  for (const ob of mine) {
    consumed.add(ob.name);
    set.anchor(ob, holder);
  }
  let live = true;
  set.group.addEventListener('dispose', function forget() {
    live = false;
  });
  const ready = loadSiteKit('pen', {detail: set.detailName, loader: set.harborLoader}).then(function build(parts) {
    if (live) addFittings(set, parts, mine, -sinker.p0[2]);
  }).catch(function drawPlain(error) {
    if (set.pendingHarbor) throw error;
    console.error('Pen fittings', error);
    if (!live) return;
    for (const ob of mine) fallback(ob);
    set.flushBatches();
  });
  set.pendingHarbor?.push(ready);
}
