# Onboarding: tell manual-mode pilots why the ROV keeps gliding, and offer the braking assist

## Why

New players say the ROV feels sluggish and slow to stop. I measured still-water step responses with
`simulator/tests/flight_assist_metrics.py`: full surge, then release.

| Vehicle | Manual (assist 0): time / distance to stop | Assisted `normal` profile |
|---|---|---|
| X1 (default) | **7.66 s / 2.33 m** | 0.93 s / 0.58 m |
| BlueROV2 Heavy | 3.52 s / 0.97 m | 0.69 s / 0.30 m |
| Falcon | 1.19 s / 0.24 m | 0.85 s / 0.41 m |

Assisted flight already stops in under a second. The sluggish feel comes from **manual flight**, and a first-time
player on the web and desktop builds lands there: with no stored setting, `createFidelity()` picks the `real` preset
(`assistLevel: 0`). Only the Steam edition starts in `assisted`. In manual, releasing the stick cuts thrust and the X1
glides on water drag alone. Nothing on screen says why, or that velocity assist (`F` / the bound pad button) brakes
for you.

## What changed

A new first-time onboarding tip, `coast`, in `viewer/play/onboarding_model.js` and `viewer/play/onboarding.js`:

- **When it fires:** the vehicle is unlocked and flown by the pilot (not paused, not SDK remote control), assist is
  0, all four sticks are centred, and horizontal ground speed is above `COAST_SPEED` (0.3 m/s). Like the other tips,
  it waits the usual 0.9 s before appearing and shows once per browser profile.
- **What it says:** letting go doesn't brake. In manual the sticks are thrust, so the vehicle glides until drag
  stops it. To stop sooner, give a short push the other way, or turn on velocity assist.
- **Key hint:** it shows the bound key or pad button for the assist action, labelled "Velocity assist (press once)".
  The assist cycles 0 → 1 → 2, so one press goes from manual to velocity assist. The line is left out when a USB
  hand controller is flying, because the key hints would be wrong for it.
- The `coast` tip is added to the onboarding save whitelist (`viewer/saves/registry.js`), so the "seen" flag
  survives a reload.
- Strings are in all four locales (zh-Hant source, zh-Hans, en, ja). The i18n parity test passes.

With real physics, after a full-stick release in manual the X1 stays above 0.3 m/s for about 2.0 s, so the tip
appears. BlueROV2 Heavy stays above it for about 0.9 s, which is borderline. The Falcon stops in about 0.4 s and gets
no tip, which is fine because it doesn't glide. With velocity assist on, the tip never fires.

## What I deliberately did not change

- **Vehicle physics (drag, mass, thrust).** These are sourced per-vehicle parameters, and legacy reference tests
  check them bit for bit. Making the hull stop faster would make the simulator less realistic, not more
  responsive.
- **Assisted flight profiles.** I tried higher acceleration and jerk limits for `normal`. Within the existing
  acceptance limits (Falcon reverse travel < 0.03 m, strict cine < normal < sport ordering), the best result was
  X1 stopping in 0.89 s instead of 0.93 s. That's too small for anyone to feel, so I left the profiles alone.
- **The default preset for new web/desktop players.** Starting everyone without a stored setting in `assisted` would
  fix the feel most directly: the X1 would stop in 0.9 s instead of 7.7 s. But `real` as the default is an explicit,
  tested product decision (`tests/test_fidelity.mjs`, "real is the default preset and matches the real vehicle"), and
  the game-design notes record it ("Steam 版預設 `assisted`，內部版預設 `real`"). **Recommendation:** if these
  players are consumer players rather than trainees, change their edition's default to `assisted`, or add the
  planned first-launch "your experience" question that maps beginners to `assisted`. Either needs an owner decision.
  This PR doesn't make it.

## Tests

- `tests/test_onboarding.mjs`: new test covering when `coast` fires: gliding in manual fires it; slow drift,
  vertical-only motion, a deflected stick, assist on, locked, and remote control don't. It also checks that the seen
  flag persists across a reload.
- `cd simulator && python -m unittest discover -s tests`
- `cd simulator && node --test tests/*.mjs`
