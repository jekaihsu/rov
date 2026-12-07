# Cold open check: make the leg C snag reliable on slow machines

## What was wrong

`simulator/tools/browser_cold_open_smoke.py` sometimes failed at the snag step on slow machines: the scripted
pilot flew all the way past leg B and the tether never caught on leg C's 12 m anode.

The cause is in the check's pilot, not the physics. I flew the check's own `crab()` pilot offline against
`qysim.engine.Simulator`, with a slower control loop and a delayed state read to stand in for a slow page. At a
0.3 s loop with 0.1 s of lag it snagged every time. At 0.6 s / 0.3 s and 1.0 s / 0.5 s it reached leg B without a
snag in 8 of 8 cases. The tether's position against the anode shows why:

1. **Depth.** `DEPTH` was 12.0 m but `hold_depth()` had a 0.6 m deadband, so the vehicle never left its 11.5 m
   start depth. The anode spans about 11.1–12.8 m. While the vehicle hovers at the photo spot, the point where the
   tether touches the anode creeps up. In a failing run it went from 12.0 m to 10.3 m, past the anode's top end.
   After that, going north takes the tether over the anode and round the leg, which can't snag. Any extra time
   at the spot makes this more likely, and that is what a slow host adds. `docs/design/cold-open/README.md` §5
   already notes that the snag depends on both depth and time.
2. **Turning onto the track.** The step that puts the vehicle on the west-face track used `settle=True`, which
   means "stop and face north first". With a coarse control loop the bang-bang pilot never gets under the
   0.25 m/s stop threshold. It sloshed back and forth by the anode for up to the step's 40 s limit. In an 8×
   throttled browser run the transit took 22–30 s instead of about 6 s.

## What changed (only `simulator/tools/browser_cold_open_smoke.py`)

- The pilot now holds **12.2 m**: on the anode, a little below its middle, with a 0.15 m deadband.
- `hold_depth()` now allows for the vehicle's own vertical speed, using the same `LEAD_S` look-ahead that
  `crab()` uses for surge and sway. With depth keeping on, the vertical control moves the depth set-point. A pilot
  that holds the key until the depth reads right winds the set-point past the target, and on a slow loop the
  overshoot grows. One offline run without the look-ahead ended up at 8.45 m.
- The turn onto the west-face track no longer waits for a full stop (`settle` dropped). It still turns and steps
  onto the track where the vehicle is. The heading is brought to north during the next legs, which already hold
  `heading=0`.
- New option `--cpu-throttle N` uses CDP `Emulation.setCPUThrottlingRate` to slow the page down, so you can
  rehearse a slow machine on purpose. The default is 1, which leaves behaviour unchanged.

The physics, scenario, protocol and viewer are unchanged. This change only alters how the check flies.

## How it was verified

Offline batch: the check's pilot against the real physics, with a configurable control period and lag (the
script is not committed). Cases: seeds 42, 7 and 3; holds of 10 s and 30 s at the photo spot; control loops of
(0.3 s, 0.1 s), (0.6 s, 0.3 s) and (1.0 s, 0.5 s). A case passes when the vehicle snags on exactly
`J leg C anode 12m` well short of leg B.

| pilot | passed |
|---|---|
| original (11.5 m, settle on the turn) | 4/12 (seeds 42 and 7 only; every 0.6 s and 1.0 s case missed) |
| settle dropped only | 12/18 |
| 12.2 m + look-ahead depth taps, settle kept | 14/18 |
| **this PR** (12.2 m + look-ahead taps + no settle) | **17/18** |

The one miss left is the harshest case: a 1.0 s loop, a 0.5 s lag and a 30 s hold. In the browser the hold
(`payoff`) is about 5 s.

Browser runs:

```
cd simulator
python tools/run_browser_checks.py browser_cold_open_smoke
#   browser_cold_open_smoke  PASS  199.0   (keyboard + PlayStation pad)
#   keyboard: transit starts at 12.33 m, snag on J leg C anode 12m at north -0.72, 5.2 s into the transit
#   pad:      transit starts at 12.19 m, snag at north 0.02, 5.4 s into the transit

python tools/browser_cold_open_smoke.py --pad none --cpu-throttle 8          # PASS, transit -> incident 4.4 s
python tools/browser_cold_open_smoke.py --pad playstation --cpu-throttle 8   # PASS, transit -> incident 11.4 s
#   (the two above ran in parallel against their own servers)

# 8x throttle plus four busy-loop processes on a 4-core host:
python tools/browser_cold_open_smoke.py --pad both --cpu-throttle 8
#   Cold open browser check passed: none, playstation (transit -> snag 7.7 s / 7.5 s)

cd .. && python tools/run_checks.py --changed --base HEAD    # all quick-tier checks exit 0
```

For comparison, the original pilot at 8× throttle also passed in the browser, but its transit took 22 s
(snag at 11.78 m). It wallowed beside the anode first, which is the margin that runs out on slower machines.

## Open points

- I could not make the original pilot fail in the browser on demand on this host; my throttled runs of it passed.
  The failure was reproduced offline with the same pilot logic and the real physics, and the browser traces show
  the same symptoms (11.5 m depth, a long wallow before the transit). Whether the fix holds on the slow machines
  that reported the failure is not yet confirmed there.
- In one 8× throttled run, the original pilot timed out earlier, waiting for the `move` hint in the opening, under
  `ROV_BROWSER_TIMEOUT_SCALE` auto-scaling. That is a different beat and is not addressed here.
- The pilot now frames the photo from 12.2 m instead of 11.5 m, so screenshot `04-photo-payoff` changes slightly.

## Follow-up (not in scope)

- `docs/design/cold-open/README.md` §5 lists depth as a known fragile point. The time the tether takes to creep off
  the anode while the vehicle hovers is a property of the scenario, so a player who lingers at 11.5 m can still
  miss the incident. That is a design question for the scenario, not for this check.

🤖 Generated with [Claude Code](https://claude.com/claude-code)

https://claude.ai/code/session_01N551KvbdBxcrbkmK8ahKZc
