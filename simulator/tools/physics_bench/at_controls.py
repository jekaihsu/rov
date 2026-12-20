"""Physical RC input to tethered, six-DOF vehicle motion, for comparison with still-water runs."""
import csv
from dataclasses import replace

import numpy as np

from qysim.world import CurrentProfile
from .cases import DT, COAST_WINDOW_S, benchmark_simulator, pinned_open_water_scenario, trace
from .report import write_csv

# The default layout is an independent expectation of the viewer/RC contract. No inverse shaping.
CHANNELS = {"surge": "right_ud", "sway": "right_wave", "heave": "left_wave", "yaw": "left_lr"}
PULSES = (2000, 1000, 1750, 1250)
DRIVE_S = 5
RELEASE = round(DRIVE_S / DT)
END = RELEASE + round(COAST_WINDOW_S / DT)
STRINGS = {
    "overwrite": "Observation file would be overwritten by RC output.",
    "sampling": "Yaw sampling is too sparse to resolve turns of 180 degrees or more.",
    "sample": "Expected axis,pulse_pwm,time_s,position,unit for a known RC trial, in m or deg.",
    "clock": "Need finite samples at 0, 5 and after 5 s, strictly increasing within [0, 7] s.",
    "state": "Expected connected, unlocked manual control in still water.",
    "sign": "Vehicle did not move in commanded direction.",
    "header": "Simulated RC response | rate at 5 s | t90 | net displacement in 2 s after release",
}


def still_water():
    # Build before the tether settles. At the normal 2 m spawn, full heave would hit the surface.
    return replace(pinned_open_water_scenario(), start_pos=(0, 0, 12), start_pitch_deg=0,
                   start_depth_hold=False, current=CurrentProfile(turbulence=0))


def unit(axis):
    return "deg" if axis == "yaw" else "m"


def trial(axis, pwm):
    """Each row records the packet applied during the tick ending at time_s. Tick zero is at rest."""
    sim = benchmark_simulator(still_water)
    channel = CHANNELS[axis]
    linear = axis != "yaw"
    component = ("surge", "sway", "heave", "yaw").index(axis)
    start = sim.vehicle.s.pos.copy()
    rows = np.zeros((END + 1, 6))
    rows[0, 1] = getattr(sim.rc, channel)
    rows[0, 5] = sim.tether.tension_rov
    for step in range(1, END + 1):
        if step in (1, RELEASE + 1):
            sim.apply_viewer_rc({"rc_lock": 0, "assist": 0, "keep_depth": 0, "left_switch": 0,
                                 channel: pwm if step == 1 else 1500})
        sim.step()
        if (sim.rc.rc_lock or sim.tether.broken or sim.controller.assist_level or sim.controller.depth_hold is not None
                or np.any(sim.vehicle.current_ned)):
            raise ValueError(STRINGS["state"])
        position = sim.vehicle.s.pos[component] - start[component] if linear else sim.yaw
        rate = sim.vehicle.world_velocity()[component] if linear else 0
        rows[step] = (step * DT, getattr(sim.rc, channel), sim.last_pilot[axis], position, rate, sim.tether.tension_rov)

    position, rate = rows[:, 3], rows[:, 4]
    if not linear:
        # A heading trace crosses ±180°. Body r alone is not the heading rate when the hull pitches.
        position[:] = np.degrees(np.unwrap(position))
        rate[1:] = np.diff(position) / DT
    direction = np.sign(pwm - 1500) * (-1 if axis == "heave" else 1)
    if direction * rate[RELEASE] <= 0:
        raise ValueError(STRINGS["sign"])
    reached = np.flatnonzero(direction * rate[:RELEASE + 1] >= .9 * abs(rate[RELEASE]))
    delta = position[RELEASE:] - position[RELEASE]
    suffix = unit(axis)
    return trace(f"rc_{axis}_{pwm}", ("time_s", "pwm", "pilot", "offset_" + suffix, "rate_" + suffix + "_s", "gland_N"),
                 rows, rate_5s=rate[RELEASE], t90_s=reached[0] * DT, rate_7s=rate[-1], delta_2s=delta[-1],
                 peak_delta_2s=direction * max(direction * delta), peak_gland_N=max(rows[:, 5]))


def observations(path):
    """Read one contiguous run per axis and pulse. Never interpolate across missing observations."""
    groups = {}
    with path.open(encoding="utf-8-sig", newline="") as source:
        for row in csv.DictReader(source):
            try:
                axis = row["axis"]
                pwm = int(row["pulse_pwm"])
                if axis not in CHANNELS or pwm not in PULSES or row["unit"] != unit(axis):
                    raise ValueError
                sample = (float(row["time_s"]), float(row["position"]))
            except (KeyError, ValueError, TypeError) as error:
                raise ValueError(STRINGS["sample"]) from error
            groups.setdefault((axis, pwm), []).append(sample)
    if not groups:
        raise ValueError(STRINGS["sample"])
    for key, samples in groups.items():
        t, pos = np.asarray(samples).T
        if (not np.isfinite(samples).all() or np.any(np.diff(t) <= 0) or t[0] != 0
                or DRIVE_S not in t or not DRIVE_S < t[-1] <= END * DT):
            raise ValueError(STRINGS["clock"])
        if key[0] == "yaw":
            pos = np.unwrap(pos, period=360.0)
        groups[key] = t, pos - pos[0]
    return groups


def residuals(result, observed):
    """Re-zero at release to isolate the glide error from the displacement accumulated under thrust."""
    time, position = observed
    predicted = np.interp(time, result.rows[:, 0], result.rows[:, 3])
    if "offset_deg" in result.columns and np.any(abs(np.diff(predicted)) >= 180):
        raise ValueError(STRINGS["sampling"])
    error = predicted - position
    index = np.searchsorted(time, DRIVE_S)
    held = error[1:index + 1]
    coast = error[index + 1:] - error[index]
    return {"drive_rmse": np.sqrt(np.mean(held ** 2)), "release_rmse": np.sqrt(np.mean(coast ** 2))}


def run(out, observed_path=None):
    reference = observations(observed_path) if observed_path else {}
    outputs = [out / "rc_summary.csv"]
    outputs.extend(out / f"rc_{axis}_{pwm}.csv" for axis in CHANNELS for pwm in PULSES)
    if observed_path and any(observed_path.samefile(path) for path in outputs if path.exists()):
        raise ValueError(STRINGS["overwrite"])
    out.mkdir(parents=True, exist_ok=True)
    summaries = []
    print(STRINGS["header"])
    for axis, channel in CHANNELS.items():
        for pwm in PULSES:
            result = trial(axis, pwm)
            write_csv(out / (result.name + ".csv"), result.columns, result.rows)
            metrics = result.metrics
            sample = reference.get((axis, pwm))
            errors = residuals(result, sample) if sample else {"drive_rmse": None, "release_rmse": None}
            summaries.append(dict(axis=axis, channel=channel, pulse_pwm=pwm, unit=unit(axis), **metrics, **errors))
            print(f"{axis} {pwm} | {metrics['rate_5s']:.3f} {unit(axis)}/s | {metrics['t90_s']:.2f} s"
                  f" | {metrics['delta_2s']:.3f} {unit(axis)}", flush=True)
    with (out / "rc_summary.csv").open("w", encoding="utf8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=summaries[0].keys())
        writer.writeheader()
        writer.writerows(summaries)
    return 0
