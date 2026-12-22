// Detailed stand-in arm for a work vehicle whose own file brings none. Same joints, lengths and motion as the
// primitive manipulator() in vehicle_models.js; the gripper is the CAD four-bar linkage (cad/detailed_arm.py).
import * as THREE from 'three';
import { loadGLTF } from './glb.js';

export const WORK_ARM_URL = 'models/tools/work_arm.glb';
const DEGREE = Math.PI / 180;
// CAD millimetres: crank pivot A, crank length, drive horn and crosshead pin. The gripper is drawn at 70 %.
const SCALE = .0007;
const CRANK = 44;
const HORN = 20;
const HORN_ANGLE = -112.5 * DEGREE;
const REST = 22.5 * DEGREE;
const A = { x: 32, z: 54 };
const PIN = { x: 13, z: 32 };
const REST_PAD = 20.9;           // pad face to centre line in the modelled pose
const OPEN_PAD = 45;             // pad face to centre line at grip = 1

function hornEnd(angle) {
  return { x: A.x + HORN * Math.sin(angle + HORN_ANGLE), z: A.z + HORN * Math.cos(angle + HORN_ANGLE) };
}

const REST_HORN = hornEnd(REST);
const LINK = Math.hypot(REST_HORN.x - PIN.x, REST_HORN.z - PIN.z);
const REST_LINK = Math.atan2(REST_HORN.x - PIN.x, REST_HORN.z - PIN.z);

/** Linkage pose for a jaw opening of 0 to 1: angles in radians, travel in metres from the modelled pose. */
export function gripPose(opening) {
  const pad = OPEN_PAD * THREE.MathUtils.clamp(opening, 0, 1);
  const angle = Math.asin(Math.sin(REST) + (pad - REST_PAD) / CRANK);
  const horn = hornEnd(angle);
  const pin = horn.z - Math.sqrt(LINK * LINK - (horn.x - PIN.x) ** 2);
  return {
    crank: angle - REST,
    link: Math.atan2(horn.x - PIN.x, horn.z - pin) - REST_LINK,
    crosshead: (pin - PIN.z) * SCALE,
    finger: [CRANK * (Math.sin(angle) - Math.sin(REST)) * SCALE, CRANK * (Math.cos(angle) - Math.cos(REST)) * SCALE],
  };
}

function gripSides(model) {
  const body = model.getObjectByName('grip_body');
  const crosshead = model.getObjectByName('grip_crosshead');
  const port = {};
  for (const name of ['drive', 'idle', 'finger', 'link']) port[name] = model.getObjectByName('grip_' + name);
  // The linkage is symmetric under half a turn about the gripper axis, so both sides share their meshes.
  const turned = new THREE.Group();
  const turnedLink = new THREE.Group();
  turned.rotation.z = Math.PI;
  turnedLink.rotation.z = Math.PI;
  body.add(turned);
  crosshead.add(turnedLink);
  const starboard = {};
  for (const [name, node] of Object.entries(port)) {
    starboard[name] = node.clone();
    (name === 'link' ? turnedLink : turned).add(starboard[name]);
  }
  const sides = [{ sign: 1, parts: port }, { sign: -1, parts: starboard }];
  for (const side of sides) side.home = side.parts.finger.position.clone();
  return { crosshead, home: crosshead.position.z, sides };
}

/** Load the arm at ``mount`` (vehicle metres). Resolves to the same shape as manipulator(). */
export async function loadWorkArm(mount) {
  const model = (await loadGLTF(WORK_ARM_URL)).scene;
  const root = new THREE.Group();
  root.name = 'Sampling manipulator';
  root.position.copy(mount);
  root.add(model);
  model.traverse(function shadows(node) {
    if (!node.isMesh) return;
    node.castShadow = true;
    node.receiveShadow = true;
  });
  const joints = ['arm_yaw', 'arm_shoulder', 'arm_elbow', 'arm_wrist'].map(name => model.getObjectByName(name));
  const [yaw, shoulder, elbow, wrist] = joints;
  const { crosshead, home, sides } = gripSides(model);
  function update(state = {}) {
    root.visible = state.available !== false;
    const angles = state.joints || [0, -15, 30, -15];
    yaw.rotation.y = -(angles[0] || 0) * DEGREE;
    [shoulder, elbow, wrist].forEach(function bend(joint, i) {
      joint.rotation.x = (angles[i + 1] || 0) * DEGREE;
    });
    const pose = gripPose(state.grip ?? 1);
    crosshead.position.z = home + pose.crosshead;
    for (const { parts, home: rest } of sides) {
      parts.drive.rotation.y = pose.crank;
      parts.idle.rotation.y = pose.crank;
      parts.link.rotation.y = pose.link;
      parts.finger.position.set(rest.x + pose.finger[0], rest.y, rest.z + pose.finger[1]);
    }
  }
  update();
  const jaws = sides.map(({ sign, parts }) => ({ jaw: parts.finger, sign }));
  return { root, joints, jaws, tip: model.getObjectByName('arm_tip'), update };
}
