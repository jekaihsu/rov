"""Load the public pool recording of a small ROV and its tether into one clock and one frame.

Source (CC BY 4.0): J. Khanmeh, B. Wehbe, E. Simetti, G. Indiveri, "Tracking data of a Remotely Operated Vehicle
and its tether using a motion capture system and a tension sensor", Scientific Data 13:35, 2025,
doi 10.1038/s41597-025-06347-0. Files: doi 10.5281/zenodo.17360027 (rov_tether_dataset_v3.zip, 223 MB).

The files are not part of this repository. Unpack them, then run from ``simulator/``:

    python -m tools.pool_logs.dataset <folder with "limited cable" and "unlimited cable"> <output folder>

Each run becomes one compressed npz at ``RATE`` Hz. Frames: NED metres, with north = capture x, east = -capture y and
down = still-water surface minus capture z; body axes are FRD. The capture tracks the marker plate on top of the
vehicle, not its centre of gravity. The autopilot data (stick, thruster PWM, IMU) and the tension logger have clocks of
their own in the files. The autopilot's offset is recovered per run from the yaw rate, which both record, and is
already applied. The tension logger's offset comes from the jerks of the taut cable. It is only stored
(``tension_lag``), because runs with a free reel have no jerks to find it from: read the tension at
``time + tension_lag``.
"""
import io
import math
import re
import sys
from pathlib import Path

import numpy as np
from scipy.signal import find_peaks, savgol_filter

RATE = 50.0                     # Hz of the cleaned arrays
CAPTURE_RATE = 250.0            # Hz of the motion capture
MAX_GAP_S = 0.25                # longest capture dropout bridged by interpolation
SMOOTH_S = 0.22                 # Savitzky-Golay window for position and attitude derivatives
MAX_LAG_S = 3.0                 # search range for the autopilot and tension clocks
WATER_DENSITY = 1006.5          # kg/m3 from the published 2.06 S/m, 22.7 degC (about 12 g/kg salt)
GRAVITY = 9.81
SURFACE_PRESSURE = 101325.0     # Pa; the ambient value is not published, so the surface height is +-0.1 m
CAPTURE_TO_NED = np.diag([1.0, -1.0, -1.0])
PULLEY_CAPTURE = np.array([3.299, -8.510, 8.459])   # published; the taut length agrees within +-0.2 m
JERK_N = 15.0                   # a taut-cable jerk in the tension record
CORNERS = ("front_left", "front_right", "origin", "back_right")
STICKS = ("pitch", "roll", "heave", "yaw", "surge", "sway")   # RC input channels 1-6 of the autopilot


def read_csv(path):
    """Column name -> float array. Empty cells become NaN."""
    text = Path(path).read_text(encoding="utf-8", errors="strict")
    head, body = text.split("\n", 1)
    body = re.sub(r"(?<=,)(?=[,\r\n])|(?<=,)$", "nan", body)
    values = np.loadtxt(io.StringIO(body), delimiter=",", ndmin=2)
    return {name.strip(): values[:, k] for k, name in enumerate(head.split(","))}


def columns(table, names):
    return np.stack([table[name] for name in names], axis=1)


def bridged(time, values, at, max_gap=MAX_GAP_S):
    """Interpolate each column of ``values`` at ``at``; NaN inside dropouts longer than ``max_gap``."""
    values = np.asarray(values, float).reshape(len(time), -1)
    out = np.full((len(at), values.shape[1]), np.nan)
    for k in range(values.shape[1]):
        good = np.isfinite(values[:, k]) & np.isfinite(time)
        if good.sum() < 2:
            continue
        t = time[good]
        out[:, k] = np.interp(at, t, values[good, k])
        right = np.clip(np.searchsorted(t, at), 1, len(t) - 1)
        hole = (t[right] - t[right - 1] > max_gap) | (at < t[0]) | (at > t[-1])
        out[hole, k] = np.nan
    return out


def smooth_derivative(values, order):
    """Savitzky-Golay value (order 0) or first derivative (order 1) at ``RATE``; NaN runs are kept as NaN."""
    window = int(round(SMOOTH_S * RATE)) | 1
    out = np.full_like(values, np.nan)
    good = np.isfinite(values).all(axis=1)
    edges = np.flatnonzero(np.diff(np.r_[False, good, False].astype(int)))
    for start, stop in zip(edges[::2], edges[1::2]):
        if stop - start > window:
            out[start:stop] = savgol_filter(values[start:stop], window, 2, deriv=order, delta=1 / RATE, axis=0)
    return out


def triad(corners):
    """Rotation matrices (n, 3, 3), columns = FRD axes in NED, from the marker plate corners."""
    forward = (corners["front_right"] - corners["back_right"]) @ CAPTURE_TO_NED
    right = (corners["front_right"] - corners["front_left"]) @ CAPTURE_TO_NED
    x = forward / np.linalg.norm(forward, axis=1)[:, None]
    right = right - (right * x).sum(axis=1)[:, None] * x
    y = right / np.linalg.norm(right, axis=1)[:, None]
    return np.stack([x, y, np.cross(x, y)], axis=2)


def euler_matrix(roll, pitch, yaw):
    """FRD to NED rotation for arrays of angles, radians."""
    cr, sr, cp, sp, cy, sy = (f(a) for a in (roll, pitch, yaw) for f in (np.cos, np.sin))
    return np.stack([np.stack([cy*cp, cy*sp*sr - sy*cr, cy*sp*cr + sy*sr], -1),
                     np.stack([sy*cp, sy*sp*sr + cy*cr, sy*sp*cr - cy*sr], -1),
                     np.stack([-sp, cp*sr, cp*cr], -1)], -2)


def matrix_euler(rotation):
    """(roll, pitch, yaw) columns, radians."""
    return np.stack([np.arctan2(rotation[..., 2, 1], rotation[..., 2, 2]),
                     np.arcsin(np.clip(-rotation[..., 2, 0], -1, 1)),
                     np.arctan2(rotation[..., 1, 0], rotation[..., 0, 0])], -1)


def mean_rotation(rotations):
    u, _, vt = np.linalg.svd(np.mean(rotations, axis=0))
    return u @ np.diag([1, 1, np.linalg.det(u @ vt)]) @ vt


def clock_lag(time, signal, other_time, other, step=0.02):
    """Seconds to add to ``time`` to read ``other`` at the same instant, and the correlation reached."""
    best = (-2.0, 0.0)
    for lag in np.arange(-MAX_LAG_S, MAX_LAG_S + step / 2, step):
        probe = np.interp(time + lag, other_time, other, left=np.nan, right=np.nan)
        good = np.isfinite(probe) & np.isfinite(signal)
        if good.sum() < 200:
            continue
        best = max(best, (float(np.corrcoef(signal[good], probe[good])[0, 1]), float(lag)))
    return best[1], best[0]


def tension_clock(time, pulled_back, tension_time, tension, step=0.02):
    """Seconds to add to ``time`` to read the tension at the same instant, and how far that lag stands out (z-score).

    ``pulled_back`` is the vehicle's acceleration towards the pulley. At the right lag it peaks together with the
    jerks. Without jerks the answer is (0, 0).
    """
    spacing = max(1, int(round(1.0 / np.median(np.diff(tension_time)))))
    jerks, _ = find_peaks(tension, height=JERK_N, distance=spacing)
    if len(jerks) < 10:
        return 0.0, 0.0
    lags = np.arange(-MAX_LAG_S, MAX_LAG_S + step / 2, step)
    mean = np.array([np.nanmean(np.interp(tension_time[jerks] - lag, time, pulled_back, left=np.nan, right=np.nan))
                     for lag in lags])
    best = int(np.argmax(mean))
    elsewhere = mean[np.abs(lags - lags[best]) > 0.6]
    return float(lags[best]), float((mean[best] - elsewhere.mean()) / elsewhere.std())


def surface_height(pose_time, height, pressure_time, pressure):
    """Capture z of the still-water surface from the vehicle's pressure sensor."""
    depth = (pressure - SURFACE_PRESSURE) / (WATER_DENSITY * GRAVITY)
    return float(np.nanmedian(np.interp(pressure_time, pose_time, height) + depth))


def clean_run(folder):
    """One synchronised run as a dict of arrays. See the module header for frames."""
    folder = Path(folder)
    corner = read_csv(folder / "qtm_rov.csv")
    pose, attitude = read_csv(folder / "pose.csv"), read_csv(folder / "attitude.csv")
    rc_in, rc_out = read_csv(folder / "rc-in.csv"), read_csv(folder / "rc-out.csv")
    battery, pressure = read_csv(folder / "battery.csv"), read_csv(folder / "pressure2.csv")
    tension, tether = read_csv(folder / "tension.csv"), read_csv(folder / "qtm_tether.csv")

    start = math.ceil(max(corner["time"][0], pose["time"][0], attitude["time"][0]) + 1)
    stop = min(corner["time"][-1], pose["time"][-1], attitude["time"][-1], tension["time"][-1]) - 1
    time = np.arange(start, stop, 1 / RATE)

    # Attitude: the marker plate gives the fast motion, the autopilot gives where level is.
    plate = {name: bridged(corner["time"], columns(corner, [f"rov_{name}_{axis}" for axis in "xyz"]), time)
             for name in CORNERS}
    seen = triad(plate)
    angles = matrix_euler(seen)
    good = np.isfinite(angles).all(axis=1)
    yaw = np.full(len(time), np.nan)
    yaw[good] = np.unwrap(angles[good, 2])
    yaw_rate = smooth_derivative(yaw[:, None], 1)[:, 0]
    imu_yaw = np.unwrap(attitude["yaw"])
    lag, lag_score = clock_lag(time, yaw_rate, attitude["time"], np.gradient(imu_yaw, attitude["time"]))
    imu = np.stack([np.interp(time + lag, attitude["time"], attitude[k]) for k in ("roll", "pitch")], 1)
    level = euler_matrix(imu[:, 0], imu[:, 1], np.where(good, angles[:, 2], 0.0))
    mount = mean_rotation(np.einsum("nji,njk->nik", seen[good], level[good]))
    rotation = seen @ mount
    angles = matrix_euler(rotation)
    angles[good, 2] = np.unwrap(angles[good, 2])

    surface = surface_height(pose["time"], pose["pos_z"], pressure["time"] - lag, pressure["press_abs"])
    origin = np.array([0.0, 0.0, surface])

    def to_ned(points):
        return points @ CAPTURE_TO_NED + origin

    position = to_ned(bridged(pose["time"], columns(pose, ("pos_x", "pos_y", "pos_z")), time))
    velocity = smooth_derivative(position, 1)
    body_velocity = np.einsum("nji,nj->ni", rotation, velocity)
    angle_rate = smooth_derivative(angles, 1)
    roll, pitch = angles[:, 0], angles[:, 1]
    body_rate = np.stack([angle_rate[:, 0] - np.sin(pitch) * angle_rate[:, 2],
                          np.cos(roll) * angle_rate[:, 1] + np.sin(roll) * np.cos(pitch) * angle_rate[:, 2],
                          -np.sin(roll) * angle_rate[:, 1] + np.cos(roll) * np.cos(pitch) * angle_rate[:, 2]], 1)

    labels = [name[:-2] for name in tether if name.endswith("_x")]
    nodes = np.stack([to_ned(bridged(tether["time"], columns(tether, [f"{label}_{axis}" for axis in "xyz"]), time))
                      for label in labels], axis=1)

    def held(table, names):
        """Commands are held between autopilot packets, not interpolated."""
        index = np.clip(np.searchsorted(table["time"], time + lag, side="right") - 1, 0, len(table["time"]) - 1)
        return columns(table, names)[index]

    pull = columns(tension, list(tension)[1:3])
    block = max(1, int(round(1 / RATE / np.median(np.diff(tension["time"][:2000])))))
    whole = len(pull) // block * block
    pull = pull[:whole].reshape(-1, block, 2).mean(axis=1)
    pull_time = tension["time"][:whole].reshape(-1, block).mean(axis=1)
    to_pulley = to_ned(PULLEY_CAPTURE) - position
    to_pulley /= np.linalg.norm(to_pulley, axis=1)[:, None]
    pulled_back = (smooth_derivative(velocity, 1) * to_pulley).sum(axis=1)
    pull_lag, pull_score = tension_clock(time, pulled_back, pull_time, np.hypot(pull[:, 0], pull[:, 1]))

    return {
        "time": time, "position": position, "velocity": velocity, "body_velocity": body_velocity,
        "euler": angles, "body_rate": body_rate, "rotation": rotation,
        "stick": held(rc_in, [f"channel{k}" for k in range(1, 7)]),
        "pwm": held(rc_out, [f"channel{k}" for k in range(1, 7)]),
        "voltage": np.interp(time + lag, battery["time"], battery["voltages_01"]),
        "tension_time": pull_time, "tension_horizontal": pull[:, 0], "tension_vertical": pull[:, 1],
        "tension_lag": np.array(pull_lag), "tension_lag_score": np.array(pull_score),
        "tether_arclength": np.array([int(label[1:]) / 10.0 for label in labels]), "tether_nodes": nodes,
        "autopilot_lag": np.array(lag), "autopilot_lag_score": np.array(lag_score),
        "surface_capture_z": np.array(surface), "plate_mount": mount, "pulley": to_ned(PULLEY_CAPTURE),
    }


def find_runs(root):
    return sorted(path.parent for path in Path(root).glob("*/*/qtm_rov.csv"))


def run_name(folder):
    return ("free_" if folder.parent.name.startswith("unlimited") else "fixed_") + folder.name


def main(argv):
    if len(argv) != 2:
        print(__doc__)
        return 2
    target = Path(argv[1])
    target.mkdir(parents=True, exist_ok=True)
    for folder in find_runs(argv[0]):
        run = clean_run(folder)
        np.savez_compressed(target / f"{run_name(folder)}.npz", **run)
        tracked = np.isfinite(run["body_velocity"]).all(axis=1).mean()
        print(f"{run_name(folder):18s} {run['time'][-1] - run['time'][0]:6.1f} s  tracked {100 * tracked:3.0f} %  "
              f"autopilot clock {float(run['autopilot_lag']):+.2f} s (r {float(run['autopilot_lag_score']):.3f})  "
              f"tension clock {float(run['tension_lag']):+.2f} s (z {float(run['tension_lag_score']):.1f})  "
              f"surface z {float(run['surface_capture_z']):.2f} m  markers {len(run['tether_arclength'])}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
