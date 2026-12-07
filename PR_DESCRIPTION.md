# Assisted preset: new players start on the `sport` flight profile

## Problem

New players say the ROV feels sluggish and slow to stop.

## What I found (measured, `simulator/tests/flight_assist_metrics.py`, still water, full surge then release)

| X1 (provisional params) | top speed | 0 → 90 % | release → < 0.05 m/s | stop distance |
|---|---|---|---|---|
| manual (`real` preset) | 2.32 m/s | 0.60 s | **7.66 s** | 2.33 m |
| assist, `normal` profile (current `assisted` default) | 1.20 m/s | 0.74 s | 0.93 s | 0.58 m |
| assist, `sport` profile | 1.62 m/s | 0.54 s | 0.77 s | 0.57 m |

BlueROV2 Heavy and Falcon show the same ordering (normal → sport: rise 0.58 → 0.47 s / 0.77 → 0.59 s,
stop 0.69 → 0.62 s / 0.85 → 0.69 s).

- The long coast-down only happens in **manual** mode. That is the vehicle's physics. AGENTS.md treats it
  as the acceptance baseline ("真實模式是預設，也是驗收基準"; "不得為了好玩改動物理真實性"), so I did **not**
  touch physics, drag, thrust, or the `real` preset.
- Under assist, the `normal` profile uses a 1.5 stick exponent and 35 % of thrust authority for the
  acceleration/brake ramp. With the default keyboard gain of 60 %, a keyboard player cruises at only
  `0.6^1.5 ≈ 46 %` of the normal speed limit (about 0.56 m/s on the X1). The ramps also respond
  more slowly than `sport`.

## What changed

- `simulator/viewer/fidelity.js`: the `assisted` preset now defaults `flightProfile` to `sport` (was
  `normal`). This uses the existing T01 profile (linear stick, 90 % authority for the ramps), so it is
  an assist-layer change only. `real` keeps `normal`. The item stays `presetNeutral`, so players can still
  pick cine/normal/sport, and a player who already saved a profile keeps that choice.
- `simulator/PROTOCOL.md`: the paragraph that describes the viewer's preset defaults now mentions the new
  profile. The wire format is unchanged and the field is still optional.
- `simulator/tests/test_fidelity.mjs`: one new assertion that the `assisted` preset resolves to `sport`.
  No existing assertions were changed or relaxed.

Who this reaches: Steam-edition players (the `assisted` preset is the default only when
`window.rovDesktop?.edition === 'steam'`), plus anyone who picks the assisted preset. Internal training
builds still default to `real`: manual thrust and the real coast-down.

### Why not retune `normal` instead

`tests/test_sensors.py` compares the engine bit-for-bit against a frozen reference
(`tests/legacy_sensor_controller_reference.py`), and that reference has its own copy of `PROFILES`.
Changing `normal` would mean editing that frozen fixture to make the test pass. That goes against the
"don't relax existing tests" rule, and it would also change the feel for every existing assisted user and
for anything that sends `profile:"normal"`.

## How I verified it

```
$ node --test simulator/tests/test_fidelity.mjs simulator/tests/test_assist_pill.mjs
# tests 21  # pass 21  # fail 0

$ python tools/run_checks.py --changed --base HEAD
all Node/CJS checks code 0. The browser step failed only because the container was missing
websockets/playwright (environment, not code); after installing them the browser checks below pass.

$ cd simulator && ROV_CHROMIUM=/opt/pw-browsers/chromium-1243/chrome-linux64/chrome \
    python tools/run_browser_checks.py browser_smoke browser_menu_smoke
browser_smoke       PASS  38.9
browser_menu_smoke  PASS  34.7
2/2 passed.

$ cd simulator && python -m unittest discover -s tests
Ran 668 tests in 575.967s
OK
(with numba installed; also ran tests.test_flight_assist tests.test_sensors on their own: 32 tests OK,
including the frozen bitwise sensor/controller regression)
```

The numbers in the table above come from `tests/flight_assist_metrics.measure(model, profile)`.
`test_flight_assist.test_profile_order_and_ten_second_step` already checks that `sport` rises and stops
faster than `normal` on all three vehicles.

No screenshots: nothing visible changes apart from the flight-profile pill reading 運動 instead of 標準 by default.

## Open questions and trade-offs

- **The assumption to confirm:** I'm assuming "new players" means the Steam/assisted audience. If the
  complaints come from internal trainees in `real` mode, then the slow stop is the intended real behaviour.
  The fix there is training content (teach counter-thrust, and in T12 chapter 1 introduce manual mode after
  assist 2), not this change.
- `sport` raises the top speed (X1 1.20 → 1.62 m/s) as well as making the controls quicker. On the Falcon,
  `sport` already used 100 % of thrust authority in the step test, and it backs up about 0.15 m after a hard
  stop (versus 0.02 m on `normal`). The `limited` pill may show briefly during hard manoeuvres on that
  vehicle. This needs playtesting: if `sport` feels twitchy, the next step is a dedicated beginner
  profile, which would be a contract change (AGENTS.md assist contract plus a new T01-style task).
- The no-playtest-data caveat: I picked this without first-movement or stop-time telemetry from real
  new players. `docs/store/README.md` asks for that kind of playtest data, so it should confirm the change.

## Follow-ups

- The default keyboard gain (`kbGain` 0.6) combined with any assist profile still caps keyboard cruise
  speed. It's worth checking in a playtest, but it is a shared input preference that also affects `real`
  mode, so I left it alone.
- `tools/run_checks.py --changed` crashes when `origin/main` isn't fetched; it could fall back to `main`
  or print a clear hint.

🤖 Generated with [Claude Code](https://claude.com/claude-code)

https://claude.ai/code/session_01N551KvM27cTG2ModnqQKFp
