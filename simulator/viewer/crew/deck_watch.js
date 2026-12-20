// Positional choreography for the two people outside the stern machinery lanes. A repeatable
// film clock drives the call, hand signal and stop, even after a seek.
import {actionPose, crewGrip} from './actions.js';

function gate(t, start, stop, ramp) {
  const x = Math.max(0, Math.min(1, (t - start) / ramp, (stop - t) / ramp));
  return x * x * (3 - 2 * x);
}

function blend(a, b, k) {
  return a.map((v, i) => v + (b[i] - v) * k);
}

export function deckWatch(role, seconds, height, roll = 0, pitch = 0) {
  const radio = role === 'caller';
  const live = gate(seconds, .15, 3.65, .68);
  const stop = gate(seconds, 10.8, 14.3, .57);
  const working = gate(seconds, 2, 12.9, 1.35);
  const signal = radio ? Math.max(live, stop) : Math.max(gate(seconds, 1.05, 3.35, .6), stop);
  const pose = actionPose(radio ? 'radio' : 'point', seconds, height).pose;
  const breath = Math.sin(seconds * 1.91 + (radio ? .3 : 2.1));
  const hand = blend([-.268, height * .56, .18], pose.handR, signal);
  if (!radio) {
    hand[1] += .13 * stop - .04 * signal * working;
    hand[2] -= .1 * stop;
  }
  hand[2] += Math.sin(Math.PI * signal) * .085;
  return {
    ...pose,
    baseTime: radio ? .72 : 1.23,
    pelvis: [roll * .45, -.018 - .018 * working, .013 * working],
    lean: -roll * .85 + (radio ? .03 : -.04) * signal,
    twist: (radio ? -.08 : .1) * working,
    bend: .042 + .062 * working + .006 * breath - pitch,
    head: [(radio ? 1 : -1) * (.26 * live - .18 * working), .07 - .17 * working + .15 * stop],
    handL: [.246, height * .53 + .006 * breath, .1 + .08 * working],
    handR: hand,
    elbowR: blend([-.39, height * .64, -.045], pose.elbowR, signal),
    gripR: radio ? crewGrip(hand, [0, 1, 0], [-1, 0, 0]) : undefined,
  };
}
