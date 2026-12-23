"""Which physical terms does a real small ROV need? Fit a grey-box model to pool logs and test it on unseen logs.

The recorded thruster PWM drives a surge, sway, yaw and pitch model from the recorded state. After ``HORIZON_S`` the
prediction is compared with the capture. Variants switch single terms on or off, so the change of the error on data
kept out of the fit says whether that term is real for this class of vehicle.

Heave and roll are not predicted: the autopilot's depth and roll loops drive them much faster than the 10 Hz PWM log
shows, so their thrust is not known. The captured heave speed, roll and roll rate enter as given motion instead.
The published bollard thrust is taken as exact, so every mass and drag here is relative to it. The coefficients belong
to the recorded vehicle (six thrusters, gripper, cable attached) and must not be copied to another one.

    python -m tools.pool_logs.greybox <folder with npz from dataset.py> [report.json]
"""
import json
import math
import sys
from pathlib import Path

import numpy as np
from numba import njit
from scipy.optimize import least_squares

from qysim.model_o import published_thrust

DT = 0.02
HORIZON_S = 3.0
STEPS = int(round(HORIZON_S / DT))
STRIDE_S = 1.0
LEAD = int(round(0.4 / DT))
# run name -> share of the run (from its start) used for fitting; the rest of it, and the other runs, are unseen
FIT_SHARE = {"free_circle": 0.6, "free_random": 0.6, "free_serpentine": 0.6}
UNSEEN_ONLY = ("fixed_12m", "fixed_13m", "fixed_10m")
SLACK_N = 1.5                   # locked-reel windows count only while the cable pulls less than this
NAMES = ("u", "v", "r", "q", "pitch")
SCALE = np.array([0.05, 0.05, 0.15, 0.15, 0.04])
ARM_X, ARM_Y = 0.156, 0.111     # horizontal thruster positions of the published standard frame, metres
C45 = math.sqrt(0.5)

# name: (start, low, high). Masses include added mass. FRD, moments about the CG.
PARAMS = {
    "mx": (20.0, 5, 90), "my": (28.0, 5, 120), "mz": (30.0, 5, 150), "iy": (0.4, 0.03, 4), "iz": (0.4, 0.03, 4),
    "x1": (10.0, 0, 150), "x2": (50.0, 0, 500), "y1": (15.0, 0, 200), "y2": (80.0, 0, 800),
    "n1": (0.5, 0, 10), "n2": (0.8, 0, 15), "m1": (0.5, 0, 10), "m2": (0.8, 0, 15),
    "restoring": (4.0, 0.1, 40), "pitch0": (0.0, -0.4, 0.4), "z_thruster": (0.05, -0.2, 0.3),
    "tau": (0.08, 0.01, 0.5), "plate_x": (0.0, -0.2, 0.2), "plate_z": (-0.1, -0.35, 0.05),
    # optional terms
    "advance": (0.0, 0, 12), "coupling": (0.0, 0, 1), "z_drag": (0.0, -0.4, 0.4), "x_side": (0.0, -0.4, 0.4),
    "turn_speed": (0.0, 0, 30), "latency": (0.0, 0, 0.3), "dead_n": (0.0, 0, 3),
}
INDEX = {name: k for k, name in enumerate(PARAMS)}
OPTIONAL = {
    "speed_loss": ("advance",),
    "drag_arm": ("z_drag", "x_side"),
    "diagonal_drag": ("coupling",),
    "turn_damping": ("turn_speed",),
    "latency": ("latency",),
    "extra_dead_band": ("dead_n",),
}


@njit(cache=True, fastmath=True)
def _window(p, state0, force, given, out):
    (mx, my, mz, iy, iz, x1, x2, y1, y2, n1, n2, m1, m2, restoring, pitch0, z_t, tau, plate_x, plate_z,
     advance, coupling, z_drag, x_side, turn_speed, latency, dead_n) = p
    u, v, c, b, pitch = state0
    a = given[0, 1]
    u -= b * plate_z
    v -= c * plate_x - a * plate_z
    steps = out.shape[0]
    lead = int(round(latency / DT))
    thrust = np.empty(4)
    for k in range(4):
        thrust[k] = force[LEAD - lead, k]
    blend = 1.0 - math.exp(-DT / tau)
    for i in range(steps):
        w, a, roll = given[i, 0] + b * plate_x, given[i, 1], given[i, 2]
        fx = fy = tn = 0.0
        for k in range(4):
            want = force[LEAD + i - lead, k]
            want = math.copysign(max(0.0, abs(want) - dead_n), want)
            thrust[k] += (want - thrust[k]) * blend
            sy = -C45 if k == 0 or k == 3 else C45
            px = ARM_X if k < 2 else -ARM_X
            py = ARM_Y if k == 0 or k == 2 else -ARM_Y
            inflow = C45 * (u + b * z_t - c * py) + sy * (v + c * px - a * z_t)
            t = thrust[k] - advance * math.sqrt(abs(thrust[k])) * inflow
            fx += C45 * t
            fy += sy * t
            tn += px * sy * t - py * C45 * t
        speed = math.sqrt(u * u + v * v + w * w)
        spin = math.sqrt(a * a + b * b + c * c)
        dx = -(x1 + x2 * (coupling * speed + (1 - coupling) * abs(u))) * u
        dy = -(y1 + y2 * (coupling * speed + (1 - coupling) * abs(v))) * v
        du = (fx + dx + my * v * c - mz * w * b) / mx
        dv = (fy + dy + mz * w * a - mx * u * c) / my
        db = (z_t * fx - (m1 + m2 * spin + turn_speed * speed) * b - restoring * math.sin(pitch - pitch0)
              + z_drag * dx - (mx - mz) * u * w) / iy
        dc = (tn - (n1 + n2 * spin + turn_speed * speed) * c + x_side * dy - (my - mx) * u * v) / iz
        u += du * DT
        v += dv * DT
        b += db * DT
        c += dc * DT
        pitch += (b * math.cos(roll) - c * math.sin(roll)) * DT
        out[i, 0] = u + b * plate_z
        out[i, 1] = v + c * plate_x - a * plate_z
        out[i, 2] = c
        out[i, 3] = b
        out[i, 4] = pitch


@njit(cache=True)
def simulate(p, states, forces, given, out):
    for k in range(states.shape[0]):
        _window(p, states[k], forces[k], given[k], out[k])


def windows(folder, unseen, names=None):
    """(initial states, thruster forces with lead-in, given motion, measured states, run name of each window)."""
    states, forces, given, truth, origin = [], [], [], [], []
    for name in names or tuple(FIT_SHARE) + (UNSEEN_ONLY if unseen else ()):
        run = np.load(Path(folder) / f"{name}.npz")
        velocity, rate, euler = run["body_velocity"], run["body_rate"], run["euler"]
        measured = np.c_[velocity[:, 0], velocity[:, 1], rate[:, 2], rate[:, 1], euler[:, 1]]
        extra = np.c_[velocity[:, 2], rate[:, 0], euler[:, 0]]
        good = np.isfinite(measured).all(axis=1) & np.isfinite(extra).all(axis=1)
        command = (run["pwm"][:, :4] - 1500.0) / 400.0
        force = np.array([published_thrust(c, float(v)) for c, v in zip(command, run["voltage"])])
        count = len(measured)
        cut = int(FIT_SHARE.get(name, 0.0) * count)
        begin, end = (cut, count) if unseen else (0, cut)
        pull = np.interp(run["time"] + run["tension_lag"], run["tension_time"],
                         np.hypot(run["tension_horizontal"], run["tension_vertical"]))
        for start in range(begin + LEAD, end - STEPS - 1, int(round(STRIDE_S / DT))):
            if not good[start:start + STEPS + 1].all():
                continue
            if name.startswith("fixed") and pull[max(0, start - 50):start + STEPS + 50].max() > SLACK_N:
                continue
            states.append(measured[start])
            forces.append(force[start - LEAD:start + STEPS])
            given.append(extra[start:start + STEPS])
            truth.append(measured[start + 1:start + STEPS + 1])
            origin.append(name)
    return np.array(states), np.array(forces), np.array(given), np.array(truth), np.array(origin)


def predict(vector, data):
    out = np.empty_like(data[3])
    simulate(vector, data[0], data[1], data[2], out)
    return out


def active(terms):
    optional = {name for group in OPTIONAL.values() for name in group}
    enabled = {name for term in terms for name in OPTIONAL[term]}
    return [name for name in PARAMS if name not in optional or name in enabled]


def fit(data, terms, start=None):
    names = active(terms)
    vector = np.array([value[0] for value in PARAMS.values()], float)
    if start is not None:
        vector = start.copy()
    for name in set(PARAMS) - set(names):
        vector[INDEX[name]] = PARAMS[name][0]
    index = np.array([INDEX[name] for name in names])
    low, high = (np.array([PARAMS[name][k] for name in names], float) for k in (1, 2))
    width = high - low

    def residual(x):
        trial = vector.copy()
        trial[index] = low + x * width
        error = (predict(trial, data) - data[3])[:, ::5] / SCALE
        return np.clip(np.nan_to_num(error, nan=1e3), -1e3, 1e3).ravel()

    first = np.clip((vector[index] - low) / width, 1e-4, 1 - 1e-4)
    solution = least_squares(residual, first, bounds=(0, 1), loss="soft_l1", x_scale=0.05, diff_step=1e-4, max_nfev=60)
    vector[index] = low + solution.x * width
    return vector


def summary(miss):
    rms = np.sqrt((miss ** 2).mean(axis=(0, 1)))
    path = np.linalg.norm(miss[:, :, :2].sum(axis=1) * DT, axis=1)
    return {**{name: float(value) for name, value in zip(NAMES, rms)}, "travel_m": float(np.sqrt((path ** 2).mean())),
            "score": float(np.sqrt(((miss / SCALE) ** 2).mean()))}


def errors(vector, data):
    """RMS prediction error over the horizon per channel.

    ``travel_m`` sums the surge and sway misses in the body axes. It is not the end-point miss in a turn: a wrong
    heading leaves it unchanged and shows in the yaw rate instead.
    """
    return summary(predict(vector, data) - data[3])


def unchanged(data):
    """Error of the naive guess that the motion simply goes on as it was, for scale."""
    guess = np.repeat(data[0][:, None], STEPS, axis=1)
    return summary(guess - data[3])


def main(argv):
    folder = argv[0]
    train, unseen = windows(folder, False), windows(folder, True)
    print(f"fit windows {len(train[0])}, unseen windows {len(unseen[0])}, horizon {HORIZON_S} s", flush=True)
    report = {"horizon_s": HORIZON_S, "windows": [len(train[0]), len(unseen[0])], "unchanged": unchanged(unseen)}
    line = "  ".join(f"{k} {{{k}:.3f}}" for k in (*NAMES, "travel_m", "score"))
    print("motion goes on".ljust(28), line.format(**report["unchanged"]), flush=True)
    basic = fit(train, ())
    everything = fit(train, tuple(OPTIONAL), basic)
    results = {"basic": basic}
    for term in OPTIONAL:
        results[f"basic + {term}"] = fit(train, (term,), basic)
    results["all terms"] = everything
    report["variants"] = {}
    for name, vector in results.items():
        report["variants"][name] = {"fit": errors(vector, train), "unseen": errors(vector, unseen),
                                    "parameters": {key: float(vector[k]) for key, k in INDEX.items()}}
        print(name.ljust(28), line.format(**report["variants"][name]["unseen"]),
              f" (fit {report['variants'][name]['fit']['score']:.3f})", flush=True)
    for name in ("basic", "all terms"):
        print(name, {k: round(v, 3) for k, v in report["variants"][name]["parameters"].items()})
    if len(argv) > 1:
        Path(argv[1]).write_text(json.dumps(report, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
