# Flight assist: brake harder on stick release (X1, BlueROV2 Heavy)

## Why

New players say the ROV feels sluggish and slow to stop. With flight assist on (the `assisted` preset,
which is the retail/Steam default), the controller used the same acceleration limit to stop as to start.
Releasing the stick at full speed in the `normal` profile took 0.93 s and 0.58 m to stop on X1.

## What changed

`simulator/qysim/controller.py`: the assist velocity reference can now decelerate toward rest at up to
**1.6×** the profile's acceleration limit, capped at 0.9 of authority/mass. Speeding up is unchanged.
- The jerk bound is the same, so braking still ramps in smoothly. When braking ends, the limit eases back
  to the normal value no faster than the jerk limit, so acceleration never jumps.
- Only vehicles that actively hold pitch and roll get the harder brake. Falcon trims pitch and roll
  passively. In testing, braking it harder made it rock ±15° and roll back about 3.5 cm, past the
  acceptance limit. Falcon's behaviour is **exactly unchanged**.
- Manual mode (`assist: 0`) is untouched. The existing bitwise legacy regression still passes.
- No physics, drag, or vehicle parameters changed.

Also: a new test, `test_release_brakes_harder_than_launch`, and a short note in `PROTOCOL.md`.

## Results (still water, full stick for 10 s then release; `tests/flight_assist_metrics.py`)

| Vehicle | Profile | Stop time before → after | Stop distance before → after |
|---|---|---|---|
| X1 | cine | 1.32 s → 1.01 s | 0.53 m → 0.41 m |
| X1 | normal | 0.93 s → 0.80 s | 0.58 m → 0.49 m |
| X1 | sport | 0.77 s (unchanged) | 0.57 m |
| BlueROV2 Heavy | cine | 0.89 s → 0.74 s | 0.25 m → 0.21 m |
| BlueROV2 Heavy | normal | 0.69 s → 0.64 s | 0.30 m → 0.27 m |
| BlueROV2 Heavy | sport | 0.62 s (unchanged) | 0.33 m |
| Falcon | all | unchanged | unchanged |

Rollback after stopping stays under 1 cm on X1 and Heavy. Peak thruster demand is unchanged (normal X1 0.49).
Sport was already at the 0.9 cap, so it is unchanged. The required ordering cine > normal > sport still holds.

## Not changed, and worth a decision

The largest "slow to stop" effect is in **manual** mode (the `real` preset). That is the default for
browser and training builds. With no assist, X1 coasts for about **7.7 s and 2.3 m** after release, and
Heavy for about 3.5 s. That coast comes from the vehicle's water drag. This PR leaves it alone on purpose:
- `docs/rov-dynamics-research.md` says not to rescale the dynamics without calibration.
- `fidelity.js` requires the `real` preset not to exceed the real vehicle, and
  `tests/test_fidelity.mjs` pins `real` as the default.

If the new players are on browser builds, the bigger fix is a product call. One option: start players
with no saved setting in the `assisted` preset. Training mode already forces `real` through
`training/fidelity_guard.js`. Another option: point new players to "飛行輔助" in onboarding.

## Testing

- `cd simulator && python -m unittest discover -s tests`: see the commit for the result.
- `python -m unittest tests.test_flight_assist`: 12 tests pass.

🤖 Generated with [Claude Code](https://claude.com/claude-code)

https://claude.ai/code/session_01N551KussiYQi6LjBLeRLi9
