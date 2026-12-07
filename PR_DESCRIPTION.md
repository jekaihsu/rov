# Cold-open smoke: make the tether snag reliable on slow machines

## What was done

`simulator/tools/browser_cold_open_smoke.py` sometimes failed at the snag step on slow hosts. The scripted pilot
reached leg B without the tether catching on leg C's anode (`assert state['beat'] == 'incident'`).

Only the smoke's scripted pilot changes. The physics, the scenario (`qysim/cold_open.py`), the director
(`viewer/story/cold_open.js`) and every assertion stay as they are.

### Root cause

I reproduced the failure offline. A Python replica of the smoke's pilot (the same `crab` logic, keyboard
all-or-nothing or analog pad) flew the real `Simulator('cold_open_jacket')`, with a configurable control period and
command latency. Two factors combine:

1. **The pilot never got down to the anode's depth.** `hold_depth` only acted outside ±0.6 m of `DEPTH = 12.0`.
   The vehicle starts at 11.5 m (`cold_open.START`), so it flew the whole dive at 11.5 m. While the vehicle waits
   at the photo spot, the tether slowly drifts up leg C: the closest cable point to the anode rose from about
   12.9 m to 10.3 m over about a minute. From 11.5 m the tether then passes over the top of the anode
   (11.1 m) and does not hook. It still wraps the leg, which is not snaggable, so the vehicle reaches leg B.
   With zero control lag, a 50–70 s wait at the photo spot was enough to miss at 11.5 m. At 12.0 m (±0.25 m) it
   hooked for every wait length tried (5–70 s, two seeds).
2. **A lagging pilot waits much longer at the photo spot.** The payoff hold (`crab(..., settle=True)` in 5 s
   chunks) and the turn onto the west-face track (`settle=True`) both wait until the vehicle has stopped. With
   0.5–1 s of command latency, the bang-bang keyboard pilot keeps overshooting, so "settled" never comes. That
   used up the 40 s limits and pushed the start of the transit from about 30 s to about 62 s sim time. That is
   factor 1's failure window. The weaving also brushes the tether against the anode.

### Changes (test pilot only)

- `DEPTH_BAND = 0.25`: the pilot now holds the anode's depth, which the script already declared as its target
  (`DEPTH = 12.0`). It no longer stays at the start depth.
- Payoff: hands off while the crew talks. The pilot corrects back towards the photo spot only once the current has
  set the vehicle more than `HOLD_RADIUS = 1.2` m off it. It does not wait to settle.
- Turn onto the west-face track: the same `crab` to the vehicle's own northing, without `settle=True`. The
  existing reason for not going back south still holds.

## How it was verified

Offline replica sweep: seeds 1 and 2; control period 0.25 / 0.6 / 1.2 s; latency 0 / 0.5 / 1.0 s; keyboard and pad;
36 runs per variant. The replica is a scratch tool and is not committed.

| pilot | snag | reached leg B without a snag | other |
|---|---|---|---|
| original | 18 | **13** | 5 hit the anode at the photo spot |
| depth band only (original holding) | 26 | 4 | 6 hit the anode at the photo spot |
| this PR (depth band + loose payoff hold + no settle on the turn) | 30 | **0** | 2 stalled near −2.5 m north without a snag (1 s lag, crab time limits); 4 hit the anode on the replica's approach |

Every row uses the same 36-run grid, and every missed run in the "original" row is the reported symptom: the vehicle
ends 11–14 m north, past leg B, with no snag. Most "hit the anode" runs (all 4 in this PR's row) come from the
replica's simplified photo approach, which slides straight in. The real smoke uses `steer` / `face` / `crab` for
that approach, and this PR does not change it.

Browser (this host):

```
cd simulator
python tools/run_browser_checks.py browser_cold_open_smoke
#   browser_cold_open_smoke  PASS  197.7   (keyboard + PlayStation pad)
#   traces: snag at north -0.38 (keyboard) / 0.02 (pad), depth 12.0 m; backing out frees it; relief reached
```

I also ran a temporary wrapper (not committed) that sets Chromium CPU throttling to 6× via CDP
(`Emulation.setCPUThrottlingRate`):

```
fixed script, keyboard:        PASS 128.1 s
fixed script, PlayStation pad: PASS 104.8 s
```

Unit tests:

```
cd simulator && python -m unittest tests.test_cold_open      # Ran 7 tests ... OK
python tools/run_checks.py --changed --base HEAD             # all checks code 0
cd simulator && python -m unittest discover -s tests         # Ran 668 tests in 615.9s  OK
```

## Open issues

- **The browser failure is not reproduced on this host.** The original script also passed here: 3 runs under 6
  busy loops, and once with 6× CPU throttling. The root cause and the improvement come from the offline replica,
  which uses the real server physics with emulated control latency. On a slower host, the evidence that this fixes
  it is that replica plus the throttled browser passes.
- The snag now happens at 12.0 m instead of 11.5 m. The beat order, `SNAG_ANODE`, the "short of leg B" check and
  the back-out release all still hold in the browser traces.
- Under extreme lag (1 s or more), the replica pilot can still hit the anode on approach. This PR does not cover
  that.

## Follow-up

- If slow hosts keep failing, attach `output/cold-open/trace-*.jsonl`. Every sample records pos, sim_time and
  touching, which shows whether the miss was over the anode (z) or wide of it.

🤖 Generated with [Claude Code](https://claude.com/claude-code)

https://claude.ai/code/session_01N551KvWzPehrgFCndLRDLt
