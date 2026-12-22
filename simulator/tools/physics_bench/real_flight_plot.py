"""Draw the figures of docs/reference/real-flight.md. Grey is before the change, blue after, orange a real vehicle.

From simulator/, with Matplotlib installed (tools/sysid/requirements.txt):

    python -m tools.physics_bench.real_flight_plot trials <before> <after> <out>
    python -m tools.physics_bench.real_flight_plot pool <run.npz> <attitude.csv> <before.npz> <after.npz> <out>

``trials`` reads two output folders of real_flight.py. ``pool`` reads one recorded run (tools/pool_logs/dataset.py), the
attitude log of the same run from the raw data, and its sticks replayed on two versions of the simulator
(tools/pool_logs/replay.py). The recorded angles are the autopilot's own: the motion capture jumps by up to half a
degree when it loses a marker.
"""
import argparse
import csv
from pathlib import Path

import numpy as np

BEFORE, AFTER, REAL = "#9a9a9a", "#257de0", "#f47230"
INK, MUTED, GRID = "#191919", "#666666", "#e6e6e6"
FONTS = ["Noto Sans TC", "Noto Sans CJK TC", "WenQuanYi Zen Hei", "DejaVu Sans"]
MODELS = {"x1": "X1（暫定參數）", "bluerov2_heavy": "重載觀測型", "falcon": "輕作業型"}
STRINGS = {
    "before": "修改前", "after": "修改後", "real": "真機紀錄", "time": "時間 (s)", "surface": "水面",
    "surge": "滿桿前進，5 s 放桿：前進速度 (m/s)", "sway": "滿桿右移，5 s 放桿：側移速度 (m/s)",
    "yaw": "滿桿右轉，3 s 放桿：放桿後又轉的角度 (°)", "diagonal": "前進加右移滿桿，5 s 放桿：水平速度 (m/s)",
    "depth": "定深中滿桿下潛，4 s 放桿：放桿後又降的深度 (m)", "dive": "浪高 0.45 m，20 s 起滿桿下潛：深度 (m)",
    "hold": "0.7 節橫流中定點：離起點 (m)", "roll": "滿桿前進時的橫搖 (°)",
    "roll_deg": "橫搖 (°)", "pitch_deg": "俯仰 (°)", "yaw_deg": "航向 (°)",
    "pool": "同一段搖桿：真機紀錄與模擬（各自減去平均與緩慢變化）",
}


def read(path):
    with path.open(encoding="utf-8") as stream:
        rows = csv.reader(stream)
        names = next(rows)
        return dict(zip(names, np.array([[float(cell or "nan") for cell in row] for row in rows]).T))


def since(series, time, moment):
    """The series minus its value at one moment."""
    return series - series[np.searchsorted(time, moment)]


def heading(data):
    return since(np.unwrap(data["yaw_deg"], period=360.0), data["time_s"], 3.0)


# key: (trial, series of one trace, time span, value span or None)
PANELS = {
    "surge": ("surge", lambda d: d["surge_m_s"], (0, 10), None),
    "sway": ("sway", lambda d: d["sway_m_s"], (0, 10), None),
    "yaw": ("yaw", heading, (2.8, 6), (-6, 38)),
    "diagonal": ("diagonal", lambda d: np.hypot(d["surge_m_s"], d["sway_m_s"]), (0, 10), None),
    "depth": ("depth_release", lambda d: since(d["depth_m"], d["time_s"], 4.0), (3.8, 9), (-.15, .9)),
    "dive": ("dive_waves", lambda d: d["depth_m"], (14, 26), None),
    "hold": ("current_hold", lambda d: np.hypot(d["north_m"], d["east_m"]), (0, 30), None),
    "roll": ("surge", lambda d: d["roll_deg"], (0, 5), (-1.5, 1.5)),
}


def pyplot():
    import matplotlib
    matplotlib.use("Agg")
    from matplotlib import pyplot as plt
    plt.rcParams.update({
        "font.family": "sans-serif", "font.sans-serif": FONTS, "axes.unicode_minus": False, "font.size": 9,
        "text.color": INK, "axes.labelcolor": MUTED, "xtick.color": MUTED, "ytick.color": MUTED,
        "axes.edgecolor": GRID, "axes.spines.top": False, "axes.spines.right": False, "axes.grid": True,
        "grid.color": GRID, "grid.linewidth": .8, "axes.axisbelow": True, "lines.linewidth": 1.6,
        "lines.solid_capstyle": "round", "savefig.facecolor": "white",
    })
    return plt


def span(axis, x, y):
    axis.set_xlim(*x)
    if y is not None:
        axis.set_ylim(*y)


def trials(before, after, out, model, plt):
    figure, axes = plt.subplots(4, 2, figsize=(9, 9.6), layout="constrained")
    for axis, (name, (trial, series, times, values)) in zip(axes.flat, PANELS.items()):
        old, new = read(before / f"{model}_{trial}.csv"), read(after / f"{model}_{trial}.csv")
        if name == "dive":
            axis.plot(new["time_s"], new["surface_m"], color=INK, lw=.8, label=STRINGS["surface"])
            axis.legend(frameon=False, loc="lower left", labelcolor=INK)
        axis.plot(old["time_s"], series(old), color=BEFORE)
        axis.plot(new["time_s"], series(new), color=AFTER)
        axis.set_title(STRINGS[name], loc="left", fontsize=9.5, color=INK)
        span(axis, times, values)
        if name in ("dive", "depth"):
            axis.invert_yaxis()
    for axis in axes[-1]:
        axis.set_xlabel(STRINGS["time"])
    legend(figure, plt, MODELS[model], ((STRINGS["before"], BEFORE), (STRINGS["after"], AFTER)))
    figure.savefig(out / f"real-flight-{model.replace('_', '-')}.png", dpi=110)
    plt.close(figure)


def legend(figure, plt, title, entries):
    handles = [plt.Line2D([], [], color=color, lw=2, label=label) for label, color in entries]
    figure.legend(handles=handles, title=title, loc="outside upper left", ncols=len(entries), frameon=False,
                  labelcolor=INK, alignment="left")


def wobble(time, angles, seconds):
    """The first ``seconds`` of roll, pitch and heading in degrees, without their mean and slow trend."""
    inside = (time >= 0) & (time < seconds)
    time, angles = time[inside], np.degrees(np.unwrap(angles[inside], axis=0))
    flat = np.isfinite(angles).all(axis=1)
    trend = np.polynomial.polynomial.polyfit(time[flat], angles[flat], 2)
    return time, angles - np.polynomial.polynomial.polyval(time, trend).T


def pool(recorded, attitude, before, after, out, start, seconds, plt):
    figure, axes = plt.subplots(3, 3, figsize=(9, 5.4), sharex=True, sharey="col", layout="constrained")
    run, log = np.load(recorded), read(attitude)
    begin = run["time"][0] + start
    angles = np.stack([log[name] for name in ("roll", "pitch", "yaw")], axis=1)
    sources = [("real", REAL, log["time"] - run["autopilot_lag"] - begin, angles)]
    for path, label, color in ((before, "before", BEFORE), (after, "after", AFTER)):
        flown = np.load(path)
        sources.append((label, color, flown["time"] - begin, flown["euler"]))
    for row, (label, color, time, angles) in zip(axes, sources):
        time, angles = wobble(time, angles, seconds)
        for axis, series in zip(row, angles.T):
            axis.plot(time, series, color=color, lw=1.2)
        row[0].set_ylabel(STRINGS[label])
    for axis, name in zip(axes[0], ("roll_deg", "pitch_deg", "yaw_deg")):
        axis.set_title(STRINGS[name], loc="left", fontsize=9.5, color=INK)
    for axis in axes[-1]:
        axis.set_xlabel(STRINGS["time"])
        axis.set_xlim(0, seconds)
    figure.suptitle(STRINGS["pool"], x=.01, ha="left", fontsize=10, color=INK)
    figure.savefig(out / "real-flight-pool.png", dpi=110)
    plt.close(figure)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    flown = commands.add_parser("trials")
    logged = commands.add_parser("pool")
    for name in ("before", "after", "out"):
        flown.add_argument(name, type=Path)
    for name in ("recorded", "attitude", "before", "after", "out"):
        logged.add_argument(name, type=Path)
    flown.add_argument("--models", default="x1,bluerov2_heavy")
    logged.add_argument("--start", type=float, default=0.0)
    logged.add_argument("--seconds", type=float, default=20.0)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    plt = pyplot()
    if args.command == "pool":
        pool(args.recorded, args.attitude, args.before, args.after, args.out, args.start, args.seconds, plt)
        return
    for model in args.models.split(","):
        trials(args.before, args.after, args.out, model, plt)


if __name__ == "__main__":
    main()
