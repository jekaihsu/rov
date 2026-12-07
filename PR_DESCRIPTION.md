# Snappier flight for new players: the assisted preset now uses the `sport` profile

## Problem

New players say the ROV feels sluggish and slow to stop.

## What I measured

Still water, assist level 2 (the `assisted` preset), 4 s stick push then release, measured with real vehicle dynamics. "Stop" means the time until speed is under 0.05 m/s.

| Model | Profile | Speed at ½ stick | Stop after ½ stick | Speed at full stick | Stop after full stick |
|---|---|---:|---:|---:|---:|
| x1 | normal | 0.43 m/s | 0.58 s | 1.20 m/s | 0.92 s |
| x1 | **sport** | **0.81 m/s** | 0.63 s | 1.62 m/s | **0.76 s** |
| bluerov2_heavy | normal | 0.28 m/s | 0.50 s | 0.78 m/s | 0.68 s |
| bluerov2_heavy | **sport** | **0.52 m/s** | 0.56 s | 1.05 m/s | **0.61 s** |
| falcon | normal | 0.28 m/s | 0.55 s | 0.79 m/s | 0.84 s |
| falcon | **sport** | **0.53 m/s** | 0.60 s | 1.07 m/s | **0.72 s** |

With `normal`, the 1.5 stick exponent means half stick gives only about 35% of the profile's top speed (18% of the vehicle's), so small inputs feel dead. The 0.35 acceleration fraction also limits how hard it brakes. `sport` uses linear sticks and 0.9 acceleration authority, so the ROV reacts to partial stick and stops sooner after a full-speed run.

The biggest "slow to stop" effect is in manual thrust (the `real` preset): with no assist, the x1 coasts for about 7.7 s and 2.3 m after a full-speed release. That is the real vehicle's drag and is intentionally pinned (see below).

## Change

- `simulator/viewer/fidelity.js`: the `assisted` preset now defaults `flightProfile` to `sport` instead of `normal`. The `real` preset is unchanged. `flightProfile` is still a preset-neutral preference, so players can cycle back to `normal` or `cine` and the preset is not marked custom.
- `simulator/PROTOCOL.md`: notes the new assisted default.
- `simulator/tests/test_fidelity.mjs`: asserts the assisted preset's profile.

No controller, physics or protocol behaviour changes. The `sport` profile's tuning and acceptance bounds were already tested (it reaches 90% speed within 0.9 s and brakes within 1.0 s).

## Trade-offs and choices not made

- **Top speed goes up about 35%** in the assisted preset (0.52 → 0.70 of vehicle vmax). That could make tight work, such as harbour piles or cages, harder for beginners. If playtests show this, the next step is a dedicated beginner profile with `sport` response but `normal` top speed. That would need changes to the engine's profile check, `PROTOCOL.md`, the input cycler, the HUD pill and its strings.
- **`normal` was not retuned.** The frozen sensor-layer regression (`tests/test_sensors.py`, against `tests/legacy_sensor_controller_reference.py`) compares assisted `normal` flight byte for byte. Retuning it would mean editing that frozen reference.
- **Manual (`real` preset) was not touched.** It is the realism baseline and is checked byte for byte against `tests/legacy_controller_reference.py`. `real` is also still the default preset for non-Steam builds, so web players start in manual and keep the long coast. Defaulting new players to `assisted`, or adding an onboarding hint to turn on flight assist, is a product decision for a follow-up.

## Testing

- Python suite (`cd simulator && python -m unittest discover -s tests`): all 85 test modules pass, with `requirements.txt` and `requirements-fast.txt` installed. The modules were run in parallel batches because a single serial run takes more than 30 minutes here. That includes the byte-for-byte regressions `test_flight_assist` and `test_sensors`.
- `node --test simulator/tests/*.mjs`: 480 pass, 0 fail

🤖 Generated with [Claude Code](https://claude.com/claude-code)

https://claude.ai/code/session_01N551KvFppncz7BZA6DBSjJ
