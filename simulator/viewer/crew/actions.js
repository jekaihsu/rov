// Named poses for a deck character. The clip is a CC0 Quaternius action (retargeted by bone name);
// the pose is the procedural layer humanoid.js already applies (pelvis, spine, head, two-bone IK).
// Targets are metres in the figure's local frame: origin at the feet, facing +Z.

export const CREW_ACTIONS = Object.freeze([
  'idle', 'cable', 'screen', 'point', 'radio', 'grab',
]);

function pose(clip, body) {
  return {clip, pose: body};
}

/** One frame of a named action. `time` seconds advances the cyclic cable and idle motion. */
export function actionPose(action, time = 0) {
  const swing = Math.sin(time * 3.1);
  if (action === 'cable') {
    return pose('Idle', {
      bend: 0.32,
      head: [0.04 * swing, 0.42],
      handL: [0.16, 1.04 + 0.07 * swing, 0.4],
      handR: [-0.14, 0.9 - 0.06 * swing, 0.5],
    });
  }
  if (action === 'screen') {
    return pose('Idle', {
      pelvis: [0, -0.4, 0.02],
      bend: 0.28,
      feet: [[0.12, 0, 0.28], [-0.12, 0, 0.22]],
      head: [0, 0.38],
      handL: [0.18, 0.76, 0.42],
      handR: [-0.1, 0.78, 0.46],
    });
  }
  if (action === 'point') {
    return pose('Idle', {
      bend: 0.08,
      head: [-0.15, -0.05],
      handL: [0.2, 0.98, 0.16],
      handR: [0.06, 1.42, 0.62],
    });
  }
  if (action === 'radio') {
    return pose('Idle', {
      bend: 0.04,
      head: [0.25, 0.04],
      handL: [0.18, 1.02, 0.18],
      handR: [0.2, 1.5, 0.1],
    });
  }
  if (action === 'grab') {
    return pose('Idle', {
      bend: 0.22,
      head: [0, 0.25],
      handL: [0.18, 0.92, 0.46],
      handR: [-0.18, 0.92, 0.46],
    });
  }
  if (action === 'idle') {
    return pose('Idle', {
      head: [0.03 * Math.sin(time * 0.6), 0.04 * Math.sin(time * 0.4)],
    });
  }
  throw new Error(`unknown crew action ${action}`);
}
