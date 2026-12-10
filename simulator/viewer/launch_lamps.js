// Lamps at launch for scenarios that ask for them (scenario.start_lamps, the pilot's LED switch 0-2). A deep,
// dark site is entered with the lamps on, as a pilot switches them on during the descent. The switch is set
// once per control generation until the server echoes it; after that the lamps are the pilot's.

export function installLaunchLamps({rc, readOnly = false}) {
  let generation = null;
  let done = false;

  function update(state, world) {
    const wanted = Number(world?.scenario?.start_lamps) || 0;
    if (readOnly || !state || !wanted) return;
    if (generation !== state.control_generation) {
      generation = state.control_generation;
      done = false;
    }
    if (done) return;
    if ((state.rc?.right_switch || 0) === wanted) {
      done = true;
      return;
    }
    rc.right_switch = wanted;
  }

  return {update};
}
