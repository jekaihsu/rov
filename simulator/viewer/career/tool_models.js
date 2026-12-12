// Original inspection kit in CG metres (X port, Y up, Z forward). Dimensions and brackets are art assumptions.
// All parts of a kit share one vertex-coloured draw. Instrument spacing follows the measurement overlay.
import * as THREE from 'three';
import { mergeGeometries } from 'three/addons/utils/BufferGeometryUtils.js';
import { fitsRail } from './fitting.js';
import { LASER_BASELINE_M } from './laser_scaler.js';

const STEEL = 0xb4c3c3;
const RUBBER = 0x19272c;
const ALLOY = 0x526872;
const PAINT = 0xe8a032;
const BUILD = { laser_scaler: lasers, imaging_sonar: sonar, cp_probe: probe, ut_gauge: probe, gripper: basket };

function kitBuilder() {
  const parts = [];
  function add(part, tint) {
    const color = new THREE.Color(tint);
    const colors = new THREE.BufferAttribute(new Float32Array(part.attributes.position.count * 3), 3);
    for (let i = 0; i < colors.count; i++) colors.setXYZ(i, color.r, color.g, color.b);
    part.setAttribute('color', colors);
    parts.push(part);
  }
  function block(tint, x, y, z, w, h, d) {
    add(new THREE.BoxGeometry(w, h, d).translate(x, y, z), tint);
  }
  function barrel(tint, x, y, z, radius, length, segments = 16) {
    const cylinder = new THREE.CylinderGeometry(radius, radius, length, segments);
    add(cylinder.rotateX(Math.PI / 2).translate(x, y, z), tint);
  }
  function lead(x) {
    // A short service loop returns into the rail. A fixed tail toward the hull dangles on open frames.
    const curve = new THREE.CatmullRomCurve3([
      new THREE.Vector3(x, 0, -.008),
      new THREE.Vector3(x, -.014, -.029),
      new THREE.Vector3(x * .72, -.028, -.033),
      new THREE.Vector3(x * .35, -.023, -.023),
      new THREE.Vector3(x * .26, -.009, -.008),
    ]);
    add(new THREE.TubeGeometry(curve, 12, .004, 6), RUBBER);
  }
  function finish() {
    const geometry = mergeGeometries(parts);
    for (const part of parts) part.dispose();
    const material = new THREE.MeshStandardMaterial({ vertexColors: true, roughness: .45, metalness: .28 });
    const mesh = new THREE.Mesh(geometry, material);
    mesh.castShadow = true;
    mesh.receiveShadow = true;
    return mesh;
  }
  return { block, barrel, lead, finish };
}

// Feet seat 1–5 mm into the visible frame across the three authored detail levels. The two observation
// hulls share a camera datum but their front crossmembers differ by 30 mm. Only the legacy CG is offset.
function railSeat(vehicle) {
  const camera = vehicle.cameraAnchor;
  if (camera.z < .3) return { spread: .175, drop: .09, depth: .062 };
  if (vehicle.arm) return { spread: .064, drop: .12, depth: .043 };
  return { spread: .032, drop: .09, depth: vehicle.model.position.y < -.1 ? .046 : .076 };
}

function mountingRail({ block, barrel }, { spread, depth }) {
  const half = Math.max(.083, spread + .016);
  block(ALLOY, 0, 0, 0, 2 * half, .033, .023);
  for (const side of [-1, 1]) {
    block(ALLOY, side * spread, 0, -depth / 2, .022, .024, depth);
    const x = side * (half - .016);
    block(STEEL, x, 0, .012, .027, .031, .006);
    barrel(RUBBER, x, 0, .018, .006, .007, 6);
  }
}

function lasers({ barrel, lead }) {
  for (const x of [-LASER_BASELINE_M / 2, LASER_BASELINE_M / 2]) {
    barrel(ALLOY, x, 0, .013, .019, .077);
    barrel(PAINT, x, 0, .028, .0205, .016);
    barrel(STEEL, x, 0, .052, .022, .016);
    barrel(RUBBER, x, 0, .061, .016, .004);
    barrel(0xa83222, x, 0, .064, .008, .003);
    lead(x);
  }
}

function sonar({ block, barrel, lead }) {
  block(PAINT, 0, 0, .04, .153, .083, .059);
  block(RUBBER, 0, 0, .07, .146, .069, .012);
  // Faceted rubber acoustic window and perimeter fasteners.
  block(0x354850, 0, 0, .078, .111, .05, .009);
  for (const side of [-1, 1]) {
    for (const row of [-1, 1]) barrel(STEEL, side * .064, row * .023, .079, .004, .008, 6);
    lead(side * .052);
  }
}

function probe({ block, barrel, lead }, id) {
  const ut = id === 'ut_gauge';
  const x = -.062;
  block(ALLOY, x, 0, .024, .06, .062, .034);
  barrel(ut ? 0x428397 : PAINT, x, 0, .064, .027, .096);
  for (const z of [.05, .103]) barrel(STEEL, x, 0, z, .029, .012);
  barrel(RUBBER, x, 0, .121, .019, .034);
  // Broad contact shoe for ultrasound, insulated narrow contact pin for potential measurement.
  barrel(STEEL, x, 0, .149, ut ? .016 : .005, .035);
  if (ut) barrel(0xe5ddc8, x, 0, .167, .013, .004);
  lead(x);
}

// The articulated jaws already live on the vehicle rig. The recovery kit adds a starboard collection basket.
function basket({ block }) {
  for (const y of [-.065, .065]) {
    for (const side of [-1, 1]) {
      block(PAINT, side * .095, y, 0, .01, .012, .21);
      block(PAINT, 0, y, side * .1, .2, .012, .01);
    }
  }
  for (let i = -3; i <= 3; i++) {
    block(ALLOY, i * .03, -.065, 0, .007, .008, .2);
    for (const side of [-1, 1]) {
      block(STEEL, i * .03, 0, side * .1, .006, .13, .006);
      block(STEEL, side * .095, 0, i * .031, .006, .13, .006);
    }
  }
  // The lower bay is open. Clamp the top rim to the crossmember immediately above it.
  for (const x of [-.07, .07]) block(ALLOY, x, .065, -.116, .018, .024, .034);
}

function buildKit(vehicle, items) {
  const lod = new THREE.LOD();
  lod.name = 'Inspection tools';
  const near = new THREE.Group();
  const camera = vehicle.cameraAnchor;
  const hardware = items.find(id => id !== 'gripper');
  if (hardware) {
    const kit = kitBuilder();
    const seat = railSeat(vehicle);
    mountingRail(kit, seat);
    BUILD[hardware](kit, hardware);
    const instrument = kit.finish();
    instrument.position.copy(camera);
    instrument.position.y -= seat.drop;
    instrument.position.z += .024;
    near.add(instrument);
  }
  if (items.includes('gripper') && vehicle.arm) {
    const kit = kitBuilder();
    basket(kit);
    const bin = kit.finish();
    bin.position.set(-.175, -.291, camera.z + .099);
    near.add(bin);
  }
  lod.addLevel(near, 0);
  lod.addLevel(new THREE.Group(), 12, .1);
  // Parenting under the hull follows its onboard visibility and streamed LODs, including offset legacy meshes.
  lod.position.copy(vehicle.model.position).negate();
  vehicle.model.add(lod);
  return lod;
}

export function applyVehicleTools(vehicle, items) {
  if (!vehicle) return;
  const selected = [...new Set(items.filter(id => Object.hasOwn(BUILD, id) && (id !== 'gripper' || vehicle.arm)))];
  if (!fitsRail(selected)) selected.length = 0;
  const key = selected.join(',');
  if ((vehicle.toolKey || '') === key) return;
  if (vehicle.toolKit) {
    vehicle.toolKit.removeFromParent();
    vehicle.toolKit.traverse(function release(node) {
      node.geometry?.dispose();
      node.material?.dispose();
    });
  }
  vehicle.toolKit = selected.length ? buildKit(vehicle, selected) : null;
  vehicle.toolKey = key;
}
