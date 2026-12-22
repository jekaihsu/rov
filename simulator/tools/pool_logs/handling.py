"""Handling numbers a pilot would notice, read from the pool logs: starts, coasting, turns, depth and heading hold.

    python -m tools.pool_logs.handling <folder with npz from dataset.py> [report.json]

Only windows with a slack cable count. Each number is a median over events with its 10-90 % range, for the recorded
vehicle under its own autopilot (depth and heading hold on). Compare shapes and orders of magnitude, not values, with
a vehicle of another size.
"""
import json
import sys
from pathlib import Path

import numpy as np

RATE = 50
SLACK_N = 1.5
STICK = {"heave": 2, "yaw": 3, "surge": 4, "sway": 5}
# Above 2.5 Hz the capture shows more motion than the autopilot's own attitude: mostly capture noise, so not used.
BANDS_HZ = ((0.25, 1.0), (1.0, 2.5))
MOTIONS = ("roll deg/s", "pitch deg/s", "yaw deg/s", "surge cm/s", "sway cm/s", "heave cm/s")
RUNS = ("free_circle", "free_random", "free_serpentine", "fixed_9m", "fixed_10m", "fixed_12m", "fixed_13m")


def load(folder, name):
    run = dict(np.load(Path(folder) / f"{name}.npz"))
    run["command"] = (run["stick"] - 1500.0) / 400.0
    run["pull"] = np.interp(run["time"] + run["tension_lag"], run["tension_time"],
                            np.hypot(run["tension_horizontal"], run["tension_vertical"]))
    return run


def edges(command, high, low, before, after, release):
    """Indices where the stick has gone from held to centred (release) or from centred to held (start)."""
    held = np.abs(command) >= high
    centred = np.abs(command) <= low
    first, second = (held, centred) if release else (centred, held)
    found = []
    last = -10 ** 9
    for i in range(before, len(command) - after):
        # allow 0.3 s for the thumb to travel
        if first[i - before:i].all() and second[i + 15:i + after].all() and not first[i] and i - last > after // 2:
            found.append(i)
            last = i
    return found


def spread(values):
    values = np.asarray(values, float)
    if len(values) == 0:
        return {"events": 0}
    low, mid, high = np.percentile(values, [10, 50, 90])
    return {"events": len(values), "median": round(float(mid), 3), "p10": round(float(low), 3),
            "p90": round(float(high), 3)}


def quiet(run, i, before, after):
    return run["pull"][i - before:i + after].max() < SLACK_N


def coast(runs, axis, column):
    """Speed at release, distance travelled along the body axis in the next 2 s and time to 1/e of the speed."""
    speed, distance, fade = [], [], []
    for run in runs:
        velocity = run["body_velocity"][:, column]
        for i in edges(run["command"][:, STICK[axis]], 0.2, 0.03, 40, 110, True):
            piece = velocity[i:i + 100]
            if not np.isfinite(piece).all() or abs(piece[0]) < 0.25 or not quiet(run, i, 40, 110):
                continue
            sign = np.sign(piece[0])
            below = np.flatnonzero(sign * piece < abs(piece[0]) / np.e)
            speed.append(abs(piece[0]))
            distance.append(sign * piece.sum() / RATE)
            fade.append(below[0] / RATE if len(below) else 2.0)
    return {"speed_at_release_m_s": spread(speed), "distance_2s_m": spread(distance), "time_to_37pct_s": spread(fade)}


def starts(runs, axis, column, rate=False):
    """Time from the stick leaving centre to 63 % of the motion reached 1.8-2.2 s later."""
    rise, reached = [], []
    for run in runs:
        signal = run["body_rate"][:, column] if rate else run["body_velocity"][:, column]
        for i in edges(run["command"][:, STICK[axis]], 0.2, 0.03, 25, 110, False):
            piece = signal[i:i + 110]
            if not np.isfinite(piece).all() or not quiet(run, i, 25, 110):
                continue
            final = piece[90:].mean()
            if abs(final) < (0.3 if rate else 0.2):
                continue
            above = np.flatnonzero(np.sign(final) * piece > 0.63 * abs(final))
            rise.append(above[0] / RATE)
            reached.append(abs(np.degrees(final)) if rate else abs(final))
    return {"time_to_63pct_s": spread(rise), "deg_s" if rate else "speed_m_s": spread(reached)}


def yaw_release(runs):
    """Turn rate at release, angle turned after it, how far the heading swings back, and time to stay within 2 deg."""
    rate, turned, back, settle, stop = [], [], [], [], []
    for run in runs:
        heading = np.degrees(run["euler"][:, 2])
        for i in edges(run["command"][:, STICK["yaw"]], 0.2, 0.03, 20, 160, True):
            piece = heading[i:i + 150]
            start = run["body_rate"][i, 2]
            if not np.isfinite(piece).all() or not np.isfinite(start) or abs(np.degrees(start)) < 10:
                continue
            if not quiet(run, i, 20, 160):
                continue
            path = np.sign(start) * (piece - piece[0])
            rate.append(abs(np.degrees(start)))
            turned.append(path.max())
            stop.append(path.max() / abs(np.degrees(start)))
            back.append(path.max() - path[int(path.argmax()):].min())
            outside = np.flatnonzero(np.abs(piece - piece[-25:].mean()) > 2)
            settle.append((outside[-1] + 1) / RATE if len(outside) else 0.0)
    return {"rate_at_release_deg_s": spread(rate), "turned_after_release_deg": spread(turned),
            "turned_per_rate_s": spread(stop), "swing_back_deg": spread(back), "settle_within_2deg_s": spread(settle)}


def holds(runs):
    """Depth and heading wander while the matching stick is centred for at least 3 s (first second skipped)."""
    depth, depth_moving, heading = [], [], []
    for run in runs:
        for axis, signal in (("heave", run["position"][:, 2] * 100), ("yaw", np.degrees(run["euler"][:, 2]))):
            still = (np.abs(run["command"][:, STICK[axis]]) < 0.03) & np.isfinite(signal) & (run["pull"] < SLACK_N)
            marks = np.flatnonzero(np.diff(np.r_[0, still.astype(int), 0]))
            for start, stop in zip(marks[::2], marks[1::2]):
                if stop - start < 3 * RATE:
                    continue
                piece = signal[start + RATE:stop]
                value = float(np.sqrt(np.mean((piece - np.median(piece)) ** 2)))
                if axis == "yaw":
                    heading.append(value)
                    continue
                pushing = np.abs(run["command"][start + RATE:stop, STICK["surge"]]).mean() > 0.2
                (depth_moving if pushing else depth).append(value)
    return {"depth_rms_cm_hover_or_slow": spread(depth), "depth_rms_cm_surging": spread(depth_moving),
            "heading_rms_deg": spread(heading)}


def stretches(mask, shortest):
    marks = np.flatnonzero(np.diff(np.r_[0, mask.astype(int), 0]))
    return [(start, stop) for start, stop in zip(marks[::2], marks[1::2]) if stop - start >= shortest]


def band_rms(signal):
    """RMS of a detrended stretch in each of ``BANDS_HZ`` (Hann window, corrected for its power loss)."""
    index = np.arange(len(signal))
    flat = signal - np.polyval(np.polyfit(index, signal, 1), index)
    window = np.hanning(len(flat))
    power = 2 * np.abs(np.fft.rfft(flat * window)) ** 2 / (len(flat) * (window ** 2).sum())
    frequency = np.fft.rfftfreq(len(flat), 1 / RATE)
    return [float(np.sqrt(power[(frequency >= low) & (frequency < high)].sum())) for low, high in BANDS_HZ]


def wobble(runs):
    """Small motions that the pilot did not ask for: hands off, and straight ahead at half stick."""
    found = {}
    for run in runs:
        stick = run["command"]
        motion = np.c_[np.degrees(run["body_rate"]), 100 * run["body_velocity"]]
        usable = np.isfinite(motion).all(axis=1) & (run["pull"] < SLACK_N)
        if "pwm" in run:
            usable &= np.abs(run["pwm"] - 1500).max(axis=1) > 3        # motors stopped: resting on something
        centred = np.abs(stick) < 0.03
        hover = usable & centred[:, 2:].all(axis=1)
        ahead = (usable & centred[:, STICK["yaw"]] & centred[:, STICK["heave"]] & (stick[:, STICK["surge"]] > 0.4)
                 & (np.abs(stick[:, STICK["sway"]]) < 0.12))
        for name, mask, skip in (("hover", hover, RATE), ("ahead", ahead, 3 * RATE // 2)):
            for start, stop in stretches(mask, 4 * RATE):
                for column, axis in enumerate(MOTIONS):
                    for band, value in zip(BANDS_HZ, band_rms(motion[start + skip:stop, column])):
                        found.setdefault(f"{name} {axis} {band[0]}-{band[1]} Hz", []).append(value)
    return {name: spread(values) for name, values in found.items()}


def pitch_with_speed(runs):
    """Pitch (deg) while the surge stick is held at half and the speed is steady."""
    ahead, astern = [], []
    for run in runs:
        command = run["command"][:, STICK["surge"]]
        pitch = np.degrees(run["euler"][:, 1])
        for i in range(75, len(command) - 1, 50):
            piece = command[i - 75:i]
            if np.ptp(piece) > 0.05 or abs(piece.mean()) < 0.4 or run["pull"][i - 75:i].max() > SLACK_N:
                continue
            value = np.mean(pitch[i - 25:i])
            if np.isfinite(value):
                (ahead if piece.mean() > 0 else astern).append(value)
    return {"half_ahead_deg": spread(ahead), "half_astern_deg": spread(astern)}


def available(folder):
    return [name for name in RUNS if (Path(folder) / f"{name}.npz").exists()]


def measure(folder, names=None):
    runs = [load(folder, name) for name in names or available(folder)]
    return {"surge_start": starts(runs, "surge", 0), "surge_coast": coast(runs, "surge", 0),
            "sway_start": starts(runs, "sway", 1), "sway_coast": coast(runs, "sway", 1),
            "yaw_start": starts(runs, "yaw", 2, rate=True), "yaw_release": yaw_release(runs),
            "holds": holds(runs), "pitch_with_speed": pitch_with_speed(runs), "wobble": wobble(runs)}


def main(argv):
    report = measure(argv[0])
    for group, values in report.items():
        print(group)
        for name, value in values.items():
            print("   ", name.ljust(28), value)
    if len(argv) > 1:
        Path(argv[1]).write_text(json.dumps(report, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
