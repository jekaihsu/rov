// Launch framing for scenarios that ask for it. After the server's lock latch clears, this turns depth
// hold on and leaves the motors free so the existing depth and attitude loops can hold the spawn pose.
// If a hitch drops that hold while the vehicle is still within 3 m, it is armed again. Past that, or once
// the pilot is flying the hold, the switches are left alone.
import {setAroundGlbParse} from './glb.js';

// Send the lock-then-unlock pair before a heavy world build, so the hold is already flying while the
// page is busy parsing a mesh. The server ignores an unlock until it has seen one locked packet.
export function primeSpawnHold({rc, offer, world, generation, readOnly = false}) {
  if (readOnly || !world?.scenario?.start_depth_hold || typeof offer !== "function") return;
  rc.keep_depth = 1;
  rc.rc_lock = 1;
  offer(generation);
  rc.rc_lock = 0;
  offer(generation);
}

export function installSpawnHold({rc, readOnly = false}) {
  let generation = null;
  let released = false;

  function update(state, world) {
    if (readOnly || !state || !world?.scenario?.start_depth_hold) return;
    if (generation !== state.control_generation) {
      generation = state.control_generation;
      released = false;
    }
    if (released) return;
    const start = world.start_pos;
    if (state.pos && start && Math.hypot(state.pos[0] - start[0], state.pos[1] - start[1]) > 3) {
      released = true;
      return;
    }
    if (!state.locked && state.keep_depth) return;
    rc.keep_depth = 1;
    rc.rc_lock = state.input_latched ? 1 : 0;
  }

  return {update};
}

// A mesh parse blocks the page, so the RC worker's hold expires and the failsafe locks the motors.
// Pause the existing sim clock across that parse. LOD fetches finish at different times, so unpause is
// deferred until no parse has started for a short gap. The body is not moved; time simply waits.
export function installSpawnLoadPause({send, readOnly = false, holdsLaunch, alreadyPaused, onResumed}) {
  let pending = 0;
  let gate = null;
  let resume = false;
  let resumeTimer = null;

  function clearResumeTimer() {
    if (resumeTimer == null) return;
    clearTimeout(resumeTimer);
    resumeTimer = null;
  }

  function finishPause() {
    resumeTimer = null;
    if (pending !== 0) return;
    gate = null;
    if (resume) send({type: "pause", value: false});
    resume = false;
    if (typeof onResumed === "function") onResumed();
  }

  setAroundGlbParse(async function aroundMeshParse(parse) {
    if (readOnly || typeof holdsLaunch !== "function" || !holdsLaunch()) return parse();
    clearResumeTimer();
    pending += 1;
    if (!gate) {
      resume = typeof alreadyPaused !== "function" || !alreadyPaused();
      if (resume) send({type: "pause", value: true});
      gate = new Promise((resolve) => {
        setTimeout(resolve, 100);
      });
    }
    await gate;
    try {
      return await parse();
    } finally {
      pending -= 1;
      if (pending === 0) {
        clearResumeTimer();
        resumeTimer = setTimeout(finishPause, 250);
      }
    }
  });
}
