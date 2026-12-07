# Cold-open smoke: fly to leg B in one steady run so the tether reliably snags on slow hosts

## Summary

`simulator/tools/browser_cold_open_smoke.py` sometimes failed at the snag step on slow machines: the scripted
pilot reached leg B (north ≈ 13 m) with the beat still `transit` and no hook on `J leg C anode 12m`.

**Cause.** Two parts of the snag step asked `crab()` to *settle* (be on the spot **and** almost stopped):
the station-keeping during the payoff radio, and the "side-step onto the leg-B track facing north" before the
run north. `crab()` brakes by aiming `LEAD_S` seconds ahead of the vehicle's velocity. When the page loop is slow
(and the controls arrive late), that turns into a limit cycle: the vehicle hunts back and forth around the photo
spot for tens of seconds and never settles. That jostling swings the tether about leg C, so it no longer bends
round the south-west corner and across the anode. The later run north (3 m legs with a stop at each) then slides
past without hooking.

**Fix (smoke script only; no game or physics change).**

- Payoff hold: correct only a drift of more than 1 m, without `settle`, so the pilot never hunts for a resting
  point.
- Transit: a new `follow_north()` replaces the settle step and the stop-and-go legs. It flies one continuous run
  along the line due south of leg B's photo spot (the same track as before). It steers at a point
  `CARROT_M = 3 m` ahead on the line, turns onto north on the way, never goes astern, damps the side-step with
  the vehicle's sway speed, and uses the same quarter-stick dead band as `crab()` (keys are all-or-nothing).
- Fallback: if a run reaches leg B without a snag, the pilot backs south past the anode and runs north once more
  (well inside the director's 85 s `transitLimit`). It prints `no snag on the first run north; …` so a run that
  needed it is visible in the log. None of the runs below needed it.

The incident assertions are unchanged: the beat is `incident`, the only snag is `J leg C anode 12m`, and the
vehicle is held short of leg B.

## Testing

- **Python sim replay of the browser pilot** (the smoke's control laws driving `Simulator('cold_open_jacket')`
  through the RC sticks, with a configurable control period and command latency). Seeds 42/7/3/11, period
  0.4–2.5 s, latency 0.2–0.8 s, keys and pad:
  - old pilot: **13 of 36** runs flew to north ≈ 13 m without a snag;
  - new pilot: **56 of 56** snagged on the first run north, 4–11 s into transit, at north ≤ 1.5 m (the
    assertion needs < 3.9 m).
- **Real browser** (`browser_cold_open_smoke.py` against a local `qysim.server`, software GL):
  - Normal loop: keyboard passed with the host also running the unit suite. PlayStation pad passed with 4
    extra busy-loop processes on the 4 CPUs.
  - Slow loop emulated by raising `STEER_DT` to 1.2 s:
    - old script, `STEER_DT` slowed for the whole run, keyboard: **failed at the snag step**, the same way as
      reported (`pos` north 13.19, `beat: transit`, `snags: []`);
    - old script, `STEER_DT` slowed from the payoff on, pad: passed, but transit took 17 s of hunting;
    - new script, `STEER_DT` slowed from the payoff on: **passed for both keyboard and pad**, incident about
      6.7 s into transit.
- `cd simulator && python -m unittest discover -s tests`: 668 tests: 658 pass, 7 are skipped and 3 fail. The 3 failures
  (`test_geom_accel` ×2, `test_flow_bundle` ×1) also fail on the untouched base commit in this container, because
  the native acceleration kernel is unavailable here. This PR changes no code they exercise.

## Notes / follow-ups

- With the loop slowed for the *whole* run (`STEER_DT` = 1.2 s), the new script timed out earlier, at the photo
  step, before reaching the snag. The photo approach still uses `crab(..., settle=True)`, which can hunt the same
  way, and the director's 110 s approach limit ran out. That is outside the reported snag-step flake, and only
  showed up under this exaggerated emulation, so this PR leaves it alone. If it shows up on real slow hosts,
  the same remedy applies: don't require settling.

🤖 Generated with [Claude Code](https://claude.com/claude-code)

https://claude.ai/code/session_01N551KuC74BAUgWmVyMjWn9
