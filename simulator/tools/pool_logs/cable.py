"""Pull the simulated cable along a recorded vehicle path and compare its shape and its jerks with the real one.

The locked-reel runs of the pool logs hold the path of the cable's end, up to 17 markers along the cable and the
tension at the pulley. Here the end of the solver's cable follows that path, the other end stays on the pulley, and
the reel is locked. Shape, moments of the taut stops and mean tension can then be compared directly.

    python -m tools.pool_logs.cable <folder with npz from dataset.py> [--runs fixed_9m,fixed_11m] [--json report.json]

Only the cable's own numbers were chosen for this recording (``pool_cable``): buoyancy and stiffness from the runs in
``TUNED``, all other runs were kept out. Drag, bending and the solver are those of the simulator. Peak forces of a
jerk are not a test: one centimetre of path error at the taut cable changes them by about their own size.
"""
import argparse
import json
import math
import sys
from pathlib import Path

import numpy as np
from scipy.signal import butter, sosfiltfilt

from qysim.tether import Tether, TetherParams
from qysim.world import CurrentProfile, World

from .dataset import RATE

STEP_S = 0.01
TUNED = ("fixed_6m", "fixed_10m", "fixed_12m")
# Where the cable leaves the pulley (NED), solved from the straight taut stretches; published: 3.299, 8.510, -0.808.
EXIT_POINT = (2.964, 8.187, -0.918)
POOL_DEPTH_M = 8.0
DIAMETER_M = 0.0076
WATER_DENSITY = 1025.0          # the solver's own, so that the cable below floats as the recorded one did
LEVEL = np.array([1.0, 0.0, 0.0, 0.0])
# Published geometry of the tension meter, mm: sensor to pulley centre 160 across and 285 up, pulley radius 54.
SENSOR_ANGLE = math.atan(285.0 / 160.0) - math.acos(54.0 / math.hypot(285.0, 160.0))
SLACK_READING_N = 1.0
TAUT_N = 8.0                    # a stop: a separate peak above this
STOP_APART_S = 0.4
MATCH_S = 0.5
SEEN_WITHIN_S = 0.15            # a sample counts when the first marker was seen this close to it ...
SETTLED_S = 1.5                 # ... and during this time before
SKIP_S = 5.0                    # the start shape of the cable is a guess
MARKER_SLACK_M = 0.05


def pool_cable():
    """The recording's cable: 7.6 mm, just buoyant."""
    return TetherParams(diameter=DIAMETER_M, mass_per_m=WATER_DENSITY * math.pi * 0.25 * DIAMETER_M ** 2,
                        wet_weight_per_m=-0.00375, ei=0.012, ea=4.3e4, reel_mode="hold", reel_brake_hold_n=1e6,
                        snag_hook_tension_n=1e9, breaking_n=1e6, max_length=60.0, adaptive=True)


def load(folder, name):
    with np.load(Path(folder) / f"{name}.npz", allow_pickle=False) as stored:
        return {key: stored[key] for key in stored.files}


def lowpass(values, cutoff, axis=0):
    return sosfiltfilt(butter(2, cutoff, fs=RATE, output="sos"), values, axis=axis)


def pulley_tension(horizontal, vertical):
    """Cable tension from the force on the pulley. A slack cable leaves the pulley at an unknown angle."""
    reaction = np.hypot(horizontal, vertical)
    half = np.clip(np.arctan2(vertical, horizontal) + SENSOR_ANGLE, 0.3, 1.5)
    return np.where(reaction > 3.0, reaction / (2.0 * np.sin(half)), reaction / 1.5)


def measured_tension(run):
    """Tension at the pulley on the clock of the capture, zeroed while the cable is slack."""
    horizontal, vertical = run["tension_horizontal"], run["tension_vertical"]
    slack = np.hypot(horizontal, vertical) < SLACK_READING_N
    if slack.any():
        horizontal = horizontal - np.median(horizontal[slack])
        vertical = vertical - np.median(vertical[slack])
    return np.interp(run["time"] + float(run["tension_lag"]), run["tension_time"], pulley_tension(horizontal, vertical))


def cable_end(run, cutoff=5.0):
    """(path of the first marker with gaps bridged by the vehicle's motion, which samples are measured)."""
    time, first = run["time"], run["tether_nodes"][:, 0]
    seen = np.isfinite(first[:, 0])
    offset = np.nanmedian(np.einsum("nji,nj->ni", run["rotation"], first - run["position"]), axis=0)
    guess = run["position"] + np.einsum("nij,j->ni", run["rotation"], offset)
    known = np.isfinite(guess[:, 0])
    path = np.empty_like(first)
    for axis in range(3):
        base = np.interp(time, time[known], guess[known, axis])
        path[:, axis] = base + np.interp(time, time[seen], first[seen, axis] - base[seen])
    at = np.flatnonzero(seen)
    after = np.clip(np.searchsorted(at, np.arange(len(time))), 0, len(at) - 1)
    before = np.maximum(after - 1, 0)
    away = np.minimum(np.abs(time[at[after]] - time), np.abs(time[at[before]] - time))
    window = np.ones(int(SETTLED_S * RATE))
    counted = np.convolve(away > SEEN_WITHIN_S, window)[:len(time)] == 0
    return lowpass(path, cutoff), counted


def taut_length(run, exit_point=EXIT_POINT, between=(12.0, 45.0)):
    """Cable from the first marker to the pulley, unloaded: its median while loaded, straight and steady; or NaN."""
    path, counted = cable_end(run, 4.0)
    tension = lowpass(measured_tension(run), 2.0)
    chord = np.asarray(exit_point) - path
    distance = np.linalg.norm(chord, axis=1)
    speed = np.gradient(lowpass(distance, 2.0), run["time"])
    offset = run["tether_nodes"] - path[:, None]
    along = np.einsum("nmi,ni->nm", offset, chord / distance[:, None])
    beside = np.sqrt(np.maximum((offset ** 2).sum(axis=2) - along ** 2, 0.0))
    bow = np.max(np.nan_to_num(beside), axis=1)
    calm = counted & (tension > between[0]) & (tension < between[1]) & (np.abs(speed) < 0.06) & (bow < 0.25)
    if calm.sum() < 25:
        return math.nan
    straight = distance[calm] + 8.0 * bow[calm] ** 2 / (3.0 * distance[calm])
    return float(np.median(straight)) / (1.0 + float(np.median(tension[calm])) / pool_cable().ea)


def drive(run, length, exit_point=EXIT_POINT):
    """(clock, cable at the markers' places, tension at the pulley) of the solver's cable on the recorded path."""
    time, nodes, places = run["time"], run["tether_nodes"], run["tether_arclength"]
    path, _ = cable_end(run)
    enough = np.isfinite(nodes[:, :, 0]).sum(axis=1) >= min(3, len(places))
    begin = int(np.flatnonzero(enough & np.isfinite(nodes[:, 0, 0]))[0])
    clock = np.arange(time[begin], time[-1], STEP_S)
    end = np.stack([np.interp(clock, time, path[:, axis]) for axis in range(3)], axis=1)
    pulley = np.array(exit_point, float)
    world = World(POOL_DEPTH_M)
    world.obstacles = []
    world.current = CurrentProfile(turbulence=0)
    cable = Tether(world, pulley, end[0], length, pool_cable(), gland_body=np.zeros(3))
    seen = [k for k in range(len(places) - 1, 0, -1) if np.isfinite(nodes[begin, k, 0])]
    cable.layout(np.array([pulley, *(nodes[begin, k] for k in seen), end[0]]))
    cable.length = length
    shape = np.empty((len(clock) - 1, len(places), 3))
    tension = np.empty(len(clock) - 1)
    for tick in range(len(clock) - 1):
        velocity = (end[tick + 1] - end[tick]) / STEP_S
        cable.step(STEP_S, tick * STEP_S, end[tick], LEVEL, velocity, fairlead_end=pulley)
        tension[tick] = cable.tension_spool
        arclength = np.concatenate([[0.0], np.cumsum(cable.l0[::-1])])
        for axis in range(3):
            shape[tick, :, axis] = np.interp(places - places[0], arclength, cable.x[::-1, axis])
    return clock[1:], shape, tension


def plausible(nodes, places):
    """Markers without swapped labels: two that lie farther apart than the cable between them cannot both be right."""
    out = nodes.copy()
    reach = np.abs(places[:, None] - places[None, :]) + MARKER_SLACK_M
    for row in out:
        while True:
            far = np.linalg.norm(row[:, None] - row[None, :], axis=2) > reach
            wrong = far.sum(axis=1)
            if not wrong.any():
                break
            row[int(wrong.argmax())] = np.nan
    return out


def taut_stops(time, tension):
    """Times of the separate peaks above ``TAUT_N``, strongest first when two are close together."""
    middle = tension[1:-1]
    peaks = np.flatnonzero((middle > TAUT_N) & (middle >= tension[:-2]) & (middle > tension[2:])) + 1
    kept = []
    for k in peaks[np.argsort(-tension[peaks])]:
        if all(abs(time[k] - other) > STOP_APART_S for other in kept):
            kept.append(float(time[k]))
    return np.array(sorted(kept))


def measure(run, exit_point=EXIT_POINT):
    """Shape error, taut stops and tension of one locked-reel run."""
    time = run["time"]
    length = taut_length(run, exit_point)
    clock, shape, simulated = drive(run, length, exit_point)
    _, counted = cable_end(run)
    use = counted & (time > clock[0] + SKIP_S) & (time < clock[-1])
    at = np.minimum(np.searchsorted(clock, time), len(clock) - 1)
    markers = plausible(run["tether_nodes"], run["tether_arclength"])
    miss = np.linalg.norm(shape[at] - markers, axis=2)[use, 1:]
    miss = miss[np.isfinite(miss)]
    tension = measured_tension(run)[use]
    simulated = np.interp(time, clock, simulated)[use]
    real, ours = taut_stops(time[use], tension), taut_stops(time[use], simulated)
    apart = np.array([np.abs(ours - stop).min() if len(ours) else np.inf for stop in real])
    return {"length_m": round(length, 2), "seconds": round(float(use.sum() / RATE), 1),
            "marker_error_median_mm": round(1000 * float(np.median(miss))),
            "marker_error_p90_mm": round(1000 * float(np.percentile(miss, 90))),
            "stops_real": len(real), "stops_simulated": len(ours), "stops_matched": int((apart < MATCH_S).sum()),
            "mean_tension_real_n": round(float(tension.mean()), 1),
            "mean_tension_simulated_n": round(float(simulated.mean()), 1)}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("logs", type=Path)
    parser.add_argument("--runs", default=",".join(f"fixed_{k}m" for k in range(5, 14)))
    parser.add_argument("--json", type=Path)
    args = parser.parse_args(argv)
    report = {}
    for name in args.runs.split(","):
        report[name] = measure(load(args.logs, name))
        kind = "tuned on" if name in TUNED else "unseen"
        numbers = "  ".join(f"{key} {value}" for key, value in report[name].items())
        print(name.ljust(10), kind.ljust(9), numbers, flush=True)
    if args.json:
        args.json.write_text(json.dumps(report, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
