// Split unpaused simulation time from time actually at the controls. An automatic spawn hold can unlock
// the motors, turn on lamps and hold depth before anyone has moved a stick. None is proof of a handover.
import { CHANNELS } from '../input/actions.js';

const MAX_STEP_S = 1;
const PWM_DEADBAND = 10; // qysim/rc.py pwm_to_unit: 0.02 of 500 PWM counts.

function localControl(state) {
  return !state.remote_control && !state.input_latched && !state.tether?.broken &&
    (state.locked === false || (state.locked == null && state.rc?.rc_lock === 0)) &&
    (!state.procedure?.active || state.procedure.phase === 'diving');
}

function command(rc) {
  return rc?.record === 1 || CHANNELS.some(function outsideDeadband(channel) {
    const pwm = rc?.[channel];
    return Number.isFinite(pwm) && Math.abs(pwm - 1500) >= PWM_DEADBAND;
  });
}

export function createPilotClock() {
  let last = null;
  let engaged = false;

  function shutter(state) {
    if (localControl(state) && !state.paused) engaged = true;
  }

  function advance(state) {
    const t = Number(state.t) || 0;
    const reset = last === null || t < last - 0.5;
    const dt = reset || state.paused ? 0 : Math.min(MAX_STEP_S, Math.max(0, t - last));
    last = t;
    if (reset || !localControl(state)) engaged = false;
    if (!state.paused && localControl(state) && command(state.rc)) engaged = true;
    // Observing a stationary subject can legitimately require neutral sticks. No idle timeout or speed floor.
    return { dt, pilot: engaged ? dt : 0 };
  }

  return { advance, shutter };
}
