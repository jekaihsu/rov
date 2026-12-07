# Cold-open smoke: make the leg B snag reliable on slow hosts

## Problem

On slow machines, `simulator/tools/browser_cold_open_smoke.py` sometimes fails at the snag step: the scripted
pilot reaches leg B without the tether catching on leg C's anode. The radio then says `noSnag` and
`assert state['beat'] == 'incident'` fails.

## Cause

I reproduced the failure headlessly, driving the engine with the smoke's own pilot logic and a configurable
control-loop period, and in the browser with CDP CPU throttling. Two things combine.

1. **Bang-bang station-keeping hunts when the loop is slow.** `crab(..., settle=True)` holds a stick for a
   whole loop iteration. At a 0.25 s loop that is fine. At about 1 s or more (a busy host: several page round
   trips per iteration, plus screenshots), the vehicle overshoots by a metre or more and hunts back and forth
   beside leg C through the photo, the payoff hold and the stop-start 3 m transit legs. That hunting drags
   the tether about, sometimes hooking and releasing the anode before the transit starts.
2. **The tether rises while the vehicle waits at the anode.** In the engine, the slack cable by leg C sits
   at about the anode's depth (12 m) around 40 s into the dive and at about 10.5 m by about 110 s. A slow
   pilot starts the run north late, at 11.5 m (the bottom of the ±0.6 m band around `DEPTH`), and pulls the
   cable past above the anode without touching it. With a perfect fast pilot, waiting 30 s before the run
   still snags, but waiting 60 s misses.

## Change (smoke script only; no game, physics or scenario changes)

- **Taps near the target.** Inside `NEAR_M` of a spot, `crab` holds a correction for `PULSE_S` of wall
  time and then centres the stick. How far a correction moves the vehicle then no longer depends on how
  long the loop takes. `face` taps yaw within 30° of the heading in the same way. Large corrections are
  still held.
- **One continuous run north** (`run_north`) replaces the stop-start 3 m legs. Surge stays on at `CRUISE`
  the whole way. Cross-track and heading drift are corrected with taps, or held when large (over 1 m or
  15°, with surge paused while the bow is more than 15° off). The pilot flies through a hook that lets go
  at once, and stops when the tether hand calls the incident, as before.
- **The run goes half a metre under the anode (`RUN_DEPTH = 12.5`).** Before the run, a single `crab`
  turns the bow north, settles within 0.2 m of that depth and lines up on the track abeam of the vehicle,
  so the run starts as soon as it can. The last half metre of depth change is taps, because the depth hold
  carries the vehicle on past a held stick. The usual `DEPTH` hold elsewhere is unchanged, and photo and
  back-out settling still ignore depth.
- **Fewer page round trips per iteration.** A pad's axes are written in one `evaluate` (`Pilot.axes`), and
  `ensure_unlocked` reuses the state the loop already read. The run north and tapping iterations take no
  contact-sheet screenshots, which stall the loop, so the contact sheet has fewer frames from the transit.

The assertions are unchanged: a snag on `J leg C anode 12m`, short of leg B, held with hands off, and
freed by backing out after the call.

## Testing

- `cd simulator && python -m unittest discover -s tests`: see the result below.
- `python tools/run_browser_checks.py browser_cold_open_smoke` (keyboard + PlayStation): **PASS** (210 s).
  The catches were at north −3.6 and −1.7, 308 N and 138 N.
- The same smoke with the page CPU throttled ×4 (CDP `Emulation.setCPUThrottlingRate`) on a busy host:
  **PASS** on both pads.
- A harsher run, with CPU ×6 and 300 ms added to every `page.evaluate` (pilot loop median 0.6 s
  keyboard, 1.45 s pad):
  - **after this change: PASS on both pads.** The PlayStation catch was at north −4.7, 140 N, and it was
    freed by backing out.
  - **before (the original script): FAIL on the PlayStation pad at the snag step.** The transit ran its
    full 85 s, the radio said `noSnag`, and the vehicle ended at 10.1 m depth.
- Headless emulation of the pilot against the engine (seeds 1, 3, 7, 11; extra waits of 8, 45 and 75 s
  before the transit; loop periods 0.25 s and 1.0 s). With the run at 12.5 m, every completed run snagged
  and the hook held through the hands-off watch. At 12.0 m, runs that started after about 90 s of dive
  missed, and at 12.25 m some missed or let go. With the original pilot, none of 12 runs at loop periods
  of 1.0–1.5 s snagged.

## Notes and residual risk

- The physics shows a real player who lingers a minute or more at the anode at 11.5 m will also not get the
  snag; the story then ends via `noSnag`. That is a scenario design question (the tether's rise, or the
  `TETHER_LENGTH` and current set-up in `qysim/cold_open.py`) and is out of scope here.
- On the slowest loops, catches come earlier (north −4 to −5, against about −1 to −3.5 on a fast host), but
  they still held in every run.
- The browser runs here are single runs per configuration, not a flake-rate study. The emulation sweeps are
  the broader evidence.
