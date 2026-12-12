// Film rig in ship metres. The twin cylinders meter oil under an overhauling load. Dimensions,
// flow, masses and speed are staging assumptions. No vehicle or trainer control uses this clock.
import * as THREE from 'three';
import {deckHeight, HULL} from './cable_ship_hull.js';

const D = HULL.freeboard;
const aft = -HULL.length / 2;
const hinge = new THREE.Vector3(0, deckHeight(-36.5) + 1.05, -36.5);
const foot = new THREE.Vector3(4.85, deckHeight(-36.5) + .49, -32.15);
const eye = new THREE.Vector3(4.3, D + 6.7, -37.22);
// Upper purchase mounted just to port. Split its reaction at the two arm pins.
export const purchaseX = .16;
const head = new THREE.Vector3(purchaseX, D + 8.6, aft + .5);
const across = new THREE.Vector3(1, 0, 0);
const up = new THREE.Vector3(0, 1, 0);
const forwardAxis = new THREE.Vector3(0, 0, 1);
// Radius to the cable centreline, including the jacket. The flanges must clear the stern sheer.
export const wheelY = D + 2.29;
export const pitchRadius = 1.73;
export const cableRadius = .084;
export const gripRadius = .204;
export const gripStations = Object.freeze(Array.from({length: 9}, (_, i) => -26.92 - i * .42));
export const rollerRadius = .22;
const boreArea = Math.PI * .1 ** 2;
const rodRadius = .07;
const rodArea = Math.PI * rodRadius ** 2;
const arm = eye.clone().sub(hinge);
const base = foot.clone().sub(hinge);
const span = eye.distanceTo(foot);
const r = Math.hypot(arm.y, arm.z);
const b = Math.hypot(base.y, base.z);
const included = Math.atan2(base.z, base.y) - Math.atan2(arm.z, arm.y);

// Integral of a trapezoidal flow/speed demand with equal start/stop ramps.
function travel(t, duration, ramp) {
  if (t <= 0) return 0;
  if (t >= duration) return duration - ramp;
  if (t < ramp) return t * t / (2 * ramp);
  if (t > duration - ramp) return duration - ramp - (duration - t) ** 2 / (2 * ramp);
  return t - ramp / 2;
}

const gravity = 9.81;
const boomMass = 9800;
const headY = head.y - hinge.y;
const headZ = head.z - hinge.z;
// Estimated mass distribution of welded box sections with a heavier crosshead.
const inertia = .42 * boomMass * (headY ** 2 + headZ ** 2);
const nominalFlow = .0103; // m³/s, both cylinders
const hz = 100;
const initialDrop = 1.91;

// Derivatives of travel. The actuator demand has finite acceleration either side of the cruise.
function rampAt(t, duration, ramp) {
  if (t <= 0 || t >= duration) return {speed: 0, accel: 0};
  if (t < ramp) return {speed: t / ramp, accel: 1 / ramp};
  if (t > duration - ramp) return {speed: (duration - t) / ramp, accel: -1 / ramp};
  return {speed: 1, accel: 0};
}

// Acceleration at the upper purchase on the stationary recovery vessel. Differentiate the
// heave, roll and pitch in sets.js bob(), including the moving axle's velocity during extension.
// The shot has fixed heading, with the ship's origin at the waterline near midships.
function headMotion(actor, t, y, z, omega, ay, az) {
  const time = t + (actor.recoveryAt ?? 0);
  const phase = actor.phase || 0;
  const swell = (actor.swell ?? 1) * .5;
  const heaveAcc = -.22 * swell * .55 ** 2 * Math.sin(.55 * time + phase);
  const roll = .018 * swell * Math.sin(.43 * time + phase);
  const rollRate = .018 * swell * .43 * Math.cos(.43 * time + phase);
  const rollAcc = -roll * .43 ** 2;
  const pitch = .012 * swell * Math.sin(.37 * time + 1.7 * phase);
  const pitchRate = .012 * swell * .37 * Math.cos(.37 * time + 1.7 * phase);
  const pitchAcc = -pitch * .37 ** 2;
  const cr = Math.cos(roll);
  const sr = Math.sin(roll);
  const cp = Math.cos(pitch);
  const sp = Math.sin(pitch);
  // Same order as the ship transform, roll about z followed by pitch about x.
  const x1 = purchaseX * cr - (hinge.y + y) * sr;
  const y1 = purchaseX * sr + (hinge.y + y) * cr;
  const z1 = hinge.z + z;
  const vy1 = -z * omega * cr + x1 * rollRate;
  const vz1 = y * omega;
  const ax = -ay * sr + 2 * z * omega * cr * rollRate - y1 * rollAcc - x1 * rollRate ** 2;
  const ay1 = ay * cr + 2 * z * omega * sr * rollRate + x1 * rollAcc - y1 * rollRate ** 2;
  const normal = ay1 - 2 * vz1 * pitchRate - z1 * pitchAcc - y1 * pitchRate ** 2;
  const forward = az + 2 * vy1 * pitchRate + y1 * pitchAcc - z1 * pitchRate ** 2;
  return {ax, ay: normal * cp - forward * sp + heaveAcc, az: normal * sp + forward * cp,
    pitch, pitchAcc, heaveAcc};
}

function solve(t, flow, loadKg, swing, swingRate, sway, swayRate, actor) {
  const pump = rampAt(t - 2.1, 6.3, .85);
  const oil = flow * travel(t - 2.1, 6.3, .85);
  const reach = span + oil / (2 * boreArea);
  const speed = flow * pump.speed / (2 * boreArea);
  const accel = flow * pump.accel / (2 * boreArea);
  // Differentiate the pin-to-pin triangle twice. Its mechanical advantage changes during extension.
  const chord2 = reach ** 2 - (eye.x - foot.x) ** 2;
  const cos = (r * r + b * b - chord2) / (2 * r * b);
  const sin = Math.sqrt(1 - cos * cos);
  const tilt = included - Math.acos(cos);
  const lever = r * b * sin / reach;
  const omega = -speed / lever;
  const alpha = (cos * omega ** 2 - (speed ** 2 + reach * accel) / (r * b)) / sin;
  const y = headY * Math.cos(tilt) - headZ * Math.sin(tilt);
  const z = headZ * Math.cos(tilt) + headY * Math.sin(tilt);
  const localY = -y * omega ** 2 - z * alpha;
  const localZ = -z * omega ** 2 + y * alpha;
  const motion = actor ? headMotion(actor, t, y, z, omega, localY, localZ) : null;
  const ay = motion?.ay ?? localY;
  const az = motion?.az ?? localZ;
  const ax = motion?.ax ?? 0;

  // Spherical variable-length pendulum. Positive swing is forward, positive sway is to port.
  // The two tangential equations share the same radial tension across all four falls.
  const lowering = rampAt(t - 3.2, 4.8, .9);
  // When the arms are derated, keep the suspended block high until full outreach is available.
  const lineSpeed = flow < nominalFlow ? 0 : .13;
  const lower = lineSpeed * travel(t - 3.2, 4.8, .9);
  const length = initialDrop + lower;
  const c = Math.cos(swing);
  const s = Math.sin(swing);
  const side = Math.sin(sway);
  const vertical = Math.cos(sway);
  const radial = (gravity + ay) * c - az * s;
  const drag = .82 + 2 * lineSpeed * lowering.speed / length;
  const swingAccel = (-(gravity + ay) * s - az * c) / (vertical * length)
    + (2 * side * swayRate / vertical - drag) * swingRate;
  const swayAccel = (-ax * vertical - radial * side) / length
    - side * vertical * swingRate ** 2 - drag * swayRate;
  const centripetal = length * ((vertical * swingRate) ** 2 + swayRate ** 2);
  const tension = loadKg * (radial * vertical - ax * side - lineSpeed * lowering.accel + centripetal);
  // Pitch and heave at the hinge also alter the overturning moment. Ignore second-order hull
  // rotation terms in the frame reaction, but keep the full acceleration in the pendant above.
  const pitch = motion?.pitch ?? 0;
  const pitchAcc = motion?.pitchAcc ?? 0;
  const down = gravity + (motion?.heaveAcc ?? 0) - hinge.z * pitchAcc;
  const frameTorque = inertia * (alpha + pitchAcc)
    - boomMass * .6 * ((z + pitch * y) * down - y * hinge.y * pitchAcc);
  const hoistTorque = -tension * vertical * (z * Math.cos(swing + pitch) + y * Math.sin(swing + pitch));
  const areaLever = (boreArea - rodArea) * lever;
  const pressure = (frameTorque + hoistTorque) / (2 * areaLever);
  const offset = hoistTorque * purchaseX / (2 * eye.x * areaLever);
  // A restricted pump can end the timed extension short. The cable engine waits for full stroke.
  const haul = flow < nominalFlow ? 0 : .57 * travel(t - 8.5, 4.1, .87);
  return {
    tilt, oil, reach, pressure, haul, lower, sheave: haul / pitchRadius, alpha,
    swing, swingRate, swingAccel, sway, swayRate, swayAccel, tension, flow: flow * pump.speed,
    portPressure: pressure + offset, starboardPressure: pressure - offset,
  };
}

// Integrate independently of rendering and cache just the pendulum coordinates for random access.
// Survey the whole manoeuvre before releasing the holding brake. Clipping a pressure reading while
// gravity continued to drive the load would falsely imply the valves could arrest an overload.
export function createRecoveryCycle({loadKg = 520, maxFlow = nominalFlow, pressureLimit = 5e6, actor} = {}) {
  for (const value of [loadKg, maxFlow, pressureLimit]) {
    if (!Number.isFinite(value) || value < 0) throw new RangeError('Invalid recovery load or circuit limit');
  }
  const flow = Math.min(nominalFlow, maxFlow);
  // Run the hanging block in before the cut, so wave forcing is already established on frame one.
  const lead = actor ? 10 * hz : 0;
  const steps = 30 * hz + lead;
  const angles = new Float64Array(steps + 1);
  const rates = new Float64Array(steps + 1);
  const sides = new Float64Array(steps + 1);
  const lateralRates = new Float64Array(steps + 1);
  let requiredPressure = 0;
  for (let i = 0; i < steps; i++) {
    const time = (i - lead) / hz;
    const state = solve(time, flow, loadKg, angles[i], rates[i], sides[i], lateralRates[i], actor);
    // Explicit midpoint method with the commanded acceleration evaluated on the half step.
    const mid = solve(time + .5 / hz, flow, loadKg, angles[i] + rates[i] / (2 * hz),
      rates[i] + state.swingAccel / (2 * hz), sides[i] + lateralRates[i] / (2 * hz),
      lateralRates[i] + state.swayAccel / (2 * hz), actor);
    lateralRates[i + 1] = lateralRates[i] + mid.swayAccel / hz;
    sides[i + 1] = sides[i] + mid.swayRate / hz;
    rates[i + 1] = rates[i] + mid.swingAccel / hz;
    angles[i + 1] = angles[i] + mid.swingRate / hz;
    requiredPressure = Math.max(requiredPressure, state.portPressure, state.starboardPressure,
      mid.portPressure, mid.starboardPressure);
  }
  // Test the left limits as well. Deceleration demand drops abruptly at the end of each ramp.
  for (const t of [8, 8.4]) {
    const end = sample(t - 1e-9);
    requiredPressure = Math.max(requiredPressure, end.portPressure, end.starboardPressure);
  }
  if (requiredPressure > pressureLimit) {
    const parked = solve(0, 0, loadKg, 0, 0, 0, 0);
    return function inhibited() {
      return {...parked, pressure: 0, portPressure: 0, starboardPressure: 0, brake: true, requiredPressure};
    };
  }
  return sample;

  function sample(seconds) {
    const frame = THREE.MathUtils.clamp(seconds * hz + lead, 0, steps);
    const i = Math.min(steps - 1, Math.floor(frame));
    const swing = THREE.MathUtils.lerp(angles[i], angles[i + 1], frame - i);
    const rate = THREE.MathUtils.lerp(rates[i], rates[i + 1], frame - i);
    const sway = THREE.MathUtils.lerp(sides[i], sides[i + 1], frame - i);
    const swayRate = THREE.MathUtils.lerp(lateralRates[i], lateralRates[i + 1], frame - i);
    return solve((frame - lead) / hz, flow, loadKg, swing, rate, sway, swayRate, actor);
  }
}

let cycle;
export function recoveryCycle(t) {
  // Initial placement happens before the shot supplies its sea state. Avoid integrating a still
  // water trajectory that will never be used by the film.
  if (!cycle && t <= 0) return solve(0, nominalFlow, 520, 0, 0, 0, 0);
  cycle ??= createRecoveryCycle();
  return cycle(t);
}

function knuckle(root, pivot, name, kitFor) {
  const axis = new THREE.Group();
  const parts = new THREE.Group();
  axis.name = name;
  axis.position.copy(pivot);
  parts.position.copy(pivot).negate();
  axis.add(parts);
  root.add(axis);
  return {axis, parts, kit: kitFor(parts)};
}

function ram(root, side, kitFor, batchJoint) {
  const origin = foot.clone().setX(foot.x * side);
  const lug = arm.clone().setX(arm.x * side);
  const cylinder = new THREE.Group();
  cylinder.name = 'ram-' + side;
  cylinder.position.copy(origin);
  root.add(cylinder);
  const kit = kitFor(cylinder);
  const barrel = 5.45;
  kit.post('red', 0, barrel / 2, 0, .154, barrel, 20);
  for (const y of [.31, .48, barrel - .26, barrel]) kit.post('dark', 0, y, 0, .177, .095, 20);
  kit.post('steel', 0, barrel - .12, 0, .161, .12, 20);
  kit.post('steel', 0, barrel + .06, 0, .109, .085, 20);
  kit.post('dark', 0, barrel + .11, 0, .092, .035, 20);
  for (const s of [-1, 1]) {
    kit.line('dark', [[.2 * s, -.15, .05], [.29 * s, .58, .09], [.192 * s, .92, .09],
      [.192 * s, barrel - .52, .09], [.1 * s, barrel - .43, .08]], .028, 18);
  }
  // Plumb the pressure and return ports into fixed steel tubes strapped to the barrel.
  for (const y of [1, 2.92, 4.67]) {
    kit.post('steel', 0, y, 0, .162, .045, 20);
    for (const x of [-.17, .17]) kit.block('red', x, y, .09, .112, .065, .094);
  }
  for (const x of [-.192, .192]) {
    for (const y of [.91, barrel - .53]) {
      kit.post('steel', x, y, .09, .047, .12, 6);
    }
  }
  batchJoint(cylinder);
  const chrome = new THREE.MeshStandardMaterial({color: 0xc6d3d9, metalness: .52, roughness: .23});
  const piston = new THREE.Mesh(new THREE.CylinderGeometry(rodRadius, rodRadius, 1, 20), chrome);
  piston.name = 'piston';
  cylinder.add(piston);
  const vector = new THREE.Vector3();
  return function extend(tilt) {
    vector.copy(lug).applyAxisAngle(across, tilt).add(hinge).sub(origin);
    const length = vector.length();
    piston.scale.y = length - barrel;
    piston.position.y = (barrel + length) / 2;
    cylinder.quaternion.setFromUnitVectors(up, vector.normalize());
  };
}

function reeve(root, kitFor, batchJoint) {
  const block = new THREE.Group();
  block.name = 'lifting-block';
  root.add(block);
  const kit = kitFor(block);
  for (const s of [-1, 1]) {
    kit.drum('red', s * .36, 0, 0, .55, .18);
    kit.drum('dark', s * .46, 0, 0, .2, .065);
    kit.drum('steel', s * .5, 0, 0, .125, .053, 6);
  }
  kit.drum('dark', 0, 0, 0, .46, .65);
  kit.block('steel', 0, -.58, 0, .36, .52, .33);
  batchJoint(block);
  kit.roll('steel', 0, -1.04, 0, .28, .088).name = 'lifting-ring';
  const falls = new THREE.InstancedMesh(new THREE.CylinderGeometry(.034, .034, 1, 8),
    new THREE.MeshStandardMaterial({color: 0x353331, roughness: .83}), 4);
  falls.frustumCulled = false;
  falls.name = 'purchase';
  root.add(falls);
  const load = new THREE.Object3D();
  const delta = new THREE.Vector3();
  const rotation = new THREE.Quaternion();
  const sway = new THREE.Quaternion();
  const a = new THREE.Vector3();
  const end = new THREE.Vector3();
  const origin = new THREE.Vector3();
  return function lowerBlock(motion) {
    origin.copy(head).sub(hinge).applyAxisAngle(across, motion.tilt).add(hinge);
    // Align with gravity while keeping the sheave axles athwartships through changes of heading.
    rotation.copy(root.quaternion).invert();
    rotation.setFromUnitVectors(up, delta.copy(up).applyQuaternion(rotation));
    rotation.multiply(sway.setFromAxisAngle(across, -motion.swing));
    rotation.multiply(sway.setFromAxisAngle(forwardAxis, motion.sway));
    block.quaternion.copy(rotation);
    const drop = initialDrop + motion.lower;
    block.position.set(0, -drop, 0).applyQuaternion(rotation).add(origin);
    // Common external tangents between unequal sheaves, allowing for the 34 mm wire radius.
    const ny = -(.77 - .46) / drop;
    const nz = Math.sqrt(1 - ny * ny);
    for (let i = 0; i < 4; i++) {
      const side = i < 2 ? -1 : 1;
      const face = i % 2 ? 1 : -1;
      a.set(side * .18, ny * .804, face * nz * .804).applyQuaternion(rotation).add(origin);
      end.set(side * .18, ny * .494, face * nz * .494).applyQuaternion(rotation).add(block.position);
      delta.subVectors(end, a);
      load.position.copy(a).lerp(end, .5);
      load.scale.y = delta.length();
      load.quaternion.setFromUnitVectors(up, delta.normalize());
      load.updateMatrix();
      falls.setMatrixAt(i, load.matrix);
    }
    falls.instanceMatrix.needsUpdate = true;
  };
}

// Counter-rotating jaws. One instance per tyre, plus a witness stripe recessed in each top face.
function grippers(root, kitFor) {
  const parts = new THREE.Group();
  const kit = kitFor(parts);
  const tyre = kit.post('rubber', 0, 0, 0, gripRadius, .39, 24);
  const stripe = kit.block('white', 0, 0, 0, .068, .005, .027);
  stripe.geometry.translate(.155, .196, 0);
  const count = 2 * gripStations.length;
  const tyres = new THREE.InstancedMesh(tyre.geometry, tyre.material, count);
  const stripes = new THREE.InstancedMesh(stripe.geometry, stripe.material, count);
  tyres.name = 'grip-tyres';
  stripes.name = 'grip-stripes';
  root.add(tyres, stripes);
  const transform = new THREE.Object3D();
  let lastHaul = -1;
  return function drive(haul) {
    if (lastHaul === haul) return;
    lastHaul = haul;
    for (let i = 0; i < count; i++) {
      const side = i < gripStations.length ? -1 : 1;
      const z = gripStations[i % gripStations.length];
      transform.position.set(side * (gripRadius + cableRadius), D + 1.8, z);
      transform.rotation.y = side * haul / gripRadius;
      transform.updateMatrix();
      tyres.setMatrixAt(i, transform.matrix);
      stripes.setMatrixAt(i, transform.matrix);
    }
    tyres.instanceMatrix.needsUpdate = true;
    stripes.instanceMatrix.needsUpdate = true;
  };
}

export function rigRecovery(group, kitFor, batchJoint) {
  const boom = knuckle(group, hinge, 'stern-boom', kitFor);
  const wheel = knuckle(group, new THREE.Vector3(0, wheelY, aft), 'stern-wheel', kitFor);
  const rams = [-1, 1].map(side => ram(group, side, kitFor, batchJoint));
  const lowerBlock = reeve(group, kitFor, batchJoint);
  const grip = grippers(group, kitFor);
  // Short painted serving around the hauling line. Follow the incoming tangent, then wrap around the wheel.
  const marks = new THREE.Group();
  marks.name = 'haul-mark';
  group.add(marks);
  const paint = kitFor(marks);
  paint.post('white', 0, 0, 0, .091, .24, 12);
  for (const y of [-.16, .16]) paint.post('orange', 0, y, 0, .092, .052, 12);
  const rollers = [];
  const guide = new THREE.Group();
  group.add(guide);
  function addRoller(y, z) {
    const part = knuckle(guide, new THREE.Vector3(0, y, z), 'guide', kitFor);
    part.kit.drum('steel', 0, y, z, rollerRadius, 1.18);
    part.kit.block('dark', 0, y + rollerRadius, z, .87, .01, .058);
    rollers.push(part.axis);
  }
  let activeActor;
  let sample = recoveryCycle;
  function update(seconds, actor) {
    if (actor !== activeActor) {
      activeActor = actor;
      sample = actor ? createRecoveryCycle({actor}) : recoveryCycle;
    }
    const state = sample(seconds);
    boom.axis.rotation.x = state.tilt;
    wheel.axis.rotation.x = state.sheave;
    const length = state.haul - .59;
    const angle = Math.max(0, length) / pitchRadius;
    marks.position.set(0, wheelY + Math.min(length, 0) + pitchRadius * Math.sin(angle),
      aft - pitchRadius * Math.cos(angle));
    marks.rotation.x = angle;
    grip(state.haul);
    for (const roller of rollers) roller.rotation.x = state.haul / rollerRadius;
    for (const extend of rams) extend(state.tilt);
    lowerBlock(state);
    return state;
  }
  return {boom, wheel, addRoller, update};
}
