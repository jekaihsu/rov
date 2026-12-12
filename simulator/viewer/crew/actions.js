// Named poses for a deck character. The clip is a CC0 Quaternius action (retargeted by bone name);
// the pose is the procedural layer humanoid.js already applies (pelvis, spine, head, two-bone IK).
// Targets are metres in the figure's local frame: origin at the feet, facing +Z.

export const CREW_ACTIONS = Object.freeze([
  'idle', 'cable', 'screen', 'point', 'radio', 'grab',
]);

export function crewGrip(hand, forward, thumbSide) {
  return {
    aim: [hand[0] + forward[0] * 0.18, hand[1] + forward[1] * 0.18, hand[2] + forward[2] * 0.18],
    up: thumbSide,
    close: 1,
    flexDirection: forward[1] ? [0, 0, 1] : [0, -1, 0],
  };
}

function pose(clip, body) {
  return {clip, pose: body};
}

/** One frame of a named action. `time` seconds advances the cyclic cable and idle motion. */
export function actionPose(action, time = 0, height = 1.78) {
  const swing = Math.sin(time * 3.1);
  if (action === 'cable') {
    const lift = Math.cos(time * 3.1);
    const left = [0.16, 1.04 + 0.052 * swing, 0.4 - .053 * lift];
    const right = [-0.14, 0.9 - 0.046 * swing, 0.47 + .046 * lift];
    return pose('Idle', {
      bend: .3 + .018 * lift,
      twist: .057 * lift,
      pelvis: [.024 * swing, -.022, .015],
      elbowL: [.39, 1.08 + .055 * swing, .07 - .035 * lift],
      elbowR: [-.36, 1.04 - .04 * swing, .11 + .035 * lift],
      head: [0.04 * swing, 0.42],
      handL: left,
      handR: right,
      gripL: crewGrip(left, [0, 0, 1], [1, 0, 0]),
      gripR: crewGrip(right, [0, 0, 1], [-1, 0, 0]),
    });
  }
  if (action === 'screen') {
    const feetForward = 0.5 - (1.8 - height) * 0.5;
    return pose('Idle', {
      // Seat top is 0.475 m above deck. Hip offset follows actor height, rather than sinking shorter rigs.
      baseTime: 0.85,
      pelvis: [0, -0.2375 + (1.8 - height) * 0.41, 0.16],
      feet: [[0.12, 0.02, feetForward], [-0.12, 0.02, feetForward]],
      bend: 0.20,
      head: [.09 * Math.sin(.85 * time), .38 + .025 * Math.cos(.7 * time)],
      handL: [0.18, 0.98, 0.60],
      handR: [-0.16, 0.98, 0.60],
      gripL: {aim: [0.18, 0.98, 0.82], up: [1, 0, 0], close: 0.25, flexDirection: [0, -1, 0]},
      gripR: {aim: [-0.16, 0.98, 0.82], up: [-1, 0, 0], close: 0.25, flexDirection: [0, -1, 0]},
    });
  }
  if (action === 'point') {
    return pose('Idle', {
      bend: 0.08,
      twist: -.06,
      head: [-.15 + .07 * Math.sin(time), -.05 + .018 * Math.cos(time)],
      handL: [0.2, 0.98, 0.16],
      handR: [-0.23, 1.42, 0.62],
      elbowR: [-0.5, 1.25, 0.12],
    });
  }
  if (action === 'radio') {
    // Keep the microphone beside the mouth for the shorter visitors as well as
    // the deck supervisor. Console targets remain fixed to the real furniture.
    const right = [-0.19, height - 0.32, 0.19];
    return pose('Idle', {
      bend: 0.04,
      head: [.21 + .04 * Math.sin(time), .04 + .018 * Math.cos(time * 2)],
      handL: [0.18, 1.02, 0.18],
      handR: right,
      elbowR: [-0.42, height - 0.66, 0.16],
      gripR: crewGrip(right, [0, 1, 0], [-1, 0, 0]),
    });
  }
  if (action === 'grab') {
    return pose('Idle', {
      bend: .22 + .016 * Math.sin(time * 1.3),
      pelvis: [.012 * Math.sin(time * 1.4), -.04, .025],
      head: [0, 0.25],
      handL: [0.18, 0.92, 0.46],
      handR: [-0.18, 0.92, 0.46],
      gripL: crewGrip([0.18, 0.92, 0.46], [0, 0, 1], [1, 0, 0]),
      gripR: crewGrip([-0.18, 0.92, 0.46], [0, 0, 1], [-1, 0, 0]),
    });
  }
  if (action === 'idle') {
    return pose('Idle', {
      lean: .012 * Math.sin(time * .88),
      pelvis: [.012 * Math.sin(time * .88), -.008, 0],
      handL: [0.26, 0.88, 0.06],
      handR: [-0.26, 0.88, 0.06],
      elbowL: [0.35, 1.05, -0.12],
      elbowR: [-0.35, 1.05, -0.12],
      head: [0.03 * Math.sin(time * 0.6), 0.04 * Math.sin(time * 0.4)],
    });
  }
  throw new Error(`unknown crew action ${action}`);
}
