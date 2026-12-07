# Cold-open smoke: make the scripted pilot catch the tether on a slow host

## Problem

`simulator/tools/browser_cold_open_smoke.py` sometimes failed at the snag step on slow machines. The scripted
pilot reached leg B and the tether never caught on leg C's anode, so `assert state['beat'] == 'incident'`
failed.

The snag physics is fine (`tests/test_cold_open.py` catches it every time with a steady pilot). The problem was
the script's pilot. Server physics runs in real time, but the page loop (state read → sticks → `STEER_DT` wait)
gets much slower on a busy host, from about 0.5 s to several seconds per look. Three parts of the flight did not
cope with that:

1. **The transit used fixed waypoints 3 m apart with no lead.** At cruise the vehicle covers about 1.4 m/s, so a
   slow loop overshoots a waypoint, and `crab` then reverses south toward it. Flying back south past the anode is
   the back-out that unhooks the tether (`tether_snag.py` "release"). The pilot zig-zagged north and south and
   reached leg B without a hook.
2. **The turn north limit-cycled.** A key is all or nothing (0.6 deflection). Held for a whole slow look, it
   swung the bow past north and back (the replica trace shows 342° ↔ 35°) until `face` timed out, and the
   vehicle drifted while it swung (in one replica run it ended up inside the jacket).
3. **The payoff station-keeping chased the photo spot to 0.6 m with `settle`.** On a slow loop it overshot and
   could park the vehicle against leg C before the turn.

## Changes (only `browser_cold_open_smoke.py`; no game, physics or scenario changes)

- **`Helm`**: measures the page's look interval from the server's `sim_time` and the yaw rate between looks.
  Steering then uses where the vehicle will be one look later.
- **`crab`**: the `lead` it allows for the vehicle's way is now at least one measured look. With `lead=0`,
  behaviour is unchanged.
- **`face`**: the pilot bumps the yaw control and lets go before looking again, steering on the predicted
  heading. It takes a `band` argument; the default stays 6°.
- **`run_north`** (new) replaces the waypoint legs in the transit. It always heads north along leg B's track line
  and never goes south. Surge and sway share one scale, so a few degrees of heading error don't matter, and the
  cross-track correction looks one look ahead. Like the old code, it stops pushing while the tether is hooked, so
  it doesn't part the termination, and it carries on if the hook lets go.
- **Transit**: the pilot turns north on the spot, accepting ±15°, then runs `run_north`.
- **Payoff hold**: the pilot stays hands-off and only corrects once the vehicle has drifted more than 1.5 m from
  the photo spot, with no `settle`.

All of the check's assertions are unchanged: snag on `J leg C anode 12m`, short of leg B, holds hands-off,
freed by backing out after the call, and so on.

## Verification

- **Replica harness (not committed):** calls the script's real `snag()` and `back_out()` against the in-process
  `Simulator`, with a simulated page that adds loop delay and state/command lag. Keyboard and pad were both run,
  over seeds 3/7/11/42, with payoff holds of 6–15 s.
  - Before the change: a slow loop (≈3 s per look, 1 s lag) reached north 13.9 m with no snag, overshooting
    the waypoints and backing south.
  - After the change: all 8 configurations snag on the anode and hold, from a fast loop up to ≈3 s per look
    with 1 s lag; the 4 that were also run through `back_out` free on the way back.
- **Real browser:** `python tools/run_browser_checks.py browser_cold_open_smoke` passes for both keyboard and
  PlayStation pad. It also passes on a deliberately starved host (4 busy-loop processes on 4 cores while the
  unit suite runs).
- **Unit tests:** `cd simulator && python -m unittest discover -s tests` gives 668 run, 7 skipped, 2 failures
  and 1 error. All three are in `test_geom_accel` (`test_kernel_available`, `test_packed_distance_matches_numpy`)
  and `test_flow_bundle` (`test_bundle_matches_separate_calls`), and they fail the same way on the unmodified
  base commit: the native accel kernels are not available in the container I ran this in. No test imports the
  smoke script, and every other test passes.
