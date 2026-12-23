"""Seven cable scenes that put two versions of the solver side by side: the pull on the vehicle, tick by tick.

    python tools/tether_scenes.py run new.npz
    python tools/tether_scenes.py run old.npz --solver <simulator folder of another checkout>
    python tools/tether_scenes.py run fine.npz --pieces 400
    python tools/tether_scenes.py table old.npz new.npz fine.npz
    python tools/tether_scenes.py plot picture.png old.npz new.npz fine.npz

The vehicle is a point with thrust and quadratic drag, so that only the cable differs between two files. ``--pieces``
cuts the cable evenly and very finely, and shortens the step to suit: a reference for the same equations, far too slow
for a dive. Results and what they mean: docs/reference/tether-improvement.md. Plotting needs matplotlib.
"""
import argparse
import math
import sys
import time
from pathlib import Path

import numpy as np

STEP_S = 0.01
KNOT = 0.514444
LEVEL = np.array([1.0, 0.0, 0.0, 0.0])
STILL = np.zeros(3)
HARDEST_PULL_N = 300.0          # above anything these scenes reach
WET_MASS = 0.144                # cable and the water it carries along sideways, kg/m
# columns of a stored scene
TIME, TENSION, SPOOL_TENSION, FORCE, PLACE, PIECES, EXTRA = 0, 1, 2, slice(3, 6), slice(6, 9), 9, 10
TITLES = {"cross": "橫流 0.5 m/s，50 m 纜", "hold": "定點，左右晃動 0.15 m", "stop": "拉到底：0.5 m/s，10 m 纜",
          "back": "先退 6 m 再前進（鬆→緊）", "corner": "繞過半徑 0.5 m 的樁再拉開",
          "waves": "浮在 0.6 m／5 s 的浪上", "payout": "放到 330 m"}


class Bench:
    """The scenes, run by the solver of one checkout."""

    def __init__(self, solver, pieces=0):
        sys.path.insert(0, str(solver))
        from qysim import flow, tether, world
        self.flow = flow
        self.tether = tether
        self.world = world
        self.pieces = pieces

    def water(self, east=0.0, obstacles=(), wave=None):
        """60 m of water with an even current to the east, without turbulence."""
        water = self.world.World(60.0)
        water.obstacles = list(obstacles)
        speed = east / KNOT
        water.current = self.flow.CurrentProfile(speed, 90.0, speed, 90.0, speed, 90.0, turbulence=0.0)
        if wave is not None:
            water.current.wave = wave
        return water

    def cable(self, water, spool, gland, length, reel="hold"):
        settings = {"density": 1025.0, "snag_hook_tension_n": 1e9, "reel_mode": reel}
        make = self.tether.TetherParams.with_overrides
        if self.pieces:
            settings.update(segments=self.pieces, max_segments=2 * self.pieces, min_segment_m=0.02,
                            substeps=steps_for(length / self.pieces))
            if hasattr(self.tether.TetherParams, "strumming"):
                settings["strumming"] = True
            make = self._plain
        line = self.tether.Tether(water, np.array(spool), np.array(gland), length, make(settings), gland_body=STILL)
        line.layout([spool, gland])
        line.length = length
        return line

    def _plain(self, settings):
        return self.tether.TetherParams(**settings)

    def cross(self):
        """Cross current on 50 m of cable, both ends held 40 m apart."""
        gland = [40.0, 0.0, 12.0]
        line = self.cable(self.water(0.5), [0.0, 0.0, 2.0], gland, 50.0)
        return lead(line, gland, 60.0, hold_still)

    def hold(self):
        """Station keeping on 110 m of cable in 0.25 m/s: the vehicle sways 0.15 m every 6 s."""
        gland = [100.0, 0.0, 15.0]
        line = self.cable(self.water(0.25), [0.0, 0.0, 2.0], gland, 110.0)
        return lead(line, gland, 60.0, sway)

    def stop(self):
        """0.5 m/s into the end of 10 m of cable, 12 N of thrust held on."""
        gland = [8.5, 0.0, 15.0]
        line = self.cable(self.water(), [0.0, 0.0, 15.0], gland, 10.0)
        return fly(line, gland, 14.0, np.array([12.0, 0.0, 0.0]), 20.0)

    def back(self):
        """6 m back into the slack of 60 m of cable, then ahead again."""
        gland = [58.0, 0.0, 15.0]
        line = self.cable(self.water(0.1), [0.0, 0.0, 5.0], gland, 60.0)
        return lead(line, gland, 45.0, back_and_ahead)

    def corner(self):
        """Round a pile 15 m out: a free vehicle turns a right angle and pulls on with 45 N."""
        pile = self.world.Cylinder("pile", (15.0, 0.8, 0.0), (15.0, 0.8, 60.0), 0.5)
        gland = [18.0, 0.0, 15.0]
        line = self.cable(self.water(0.0, [pile]), [0.0, 0.0, 15.0], gland, 18.36, reel="free")
        return fly(line, gland, 60.0, np.array([0.0, 45.0, 0.0]), 60.0, ramp_s=1.0)

    def waves(self):
        """32 m of slack floating cable from a vessel's stern in regular waves, 0.6 m high every 5 s."""
        wave = self.flow.AiryWave(0.6, 5.0, 0.0)
        water = self.water(0.03, wave=wave)
        spool = np.zeros(3)
        gland = [20.0, 0.0, 6.0]
        line = self.cable(water, spool, gland, 32.0)
        line.x[1:-1, 1] += 0.1 * np.sin(np.linspace(0.0, 9.0, len(line.x) - 2))       # not exactly in one plane

        def out_of_the_water(_now):
            return float((wave.surface_down(line.x, water.current._clock, 60.0) - line.x[:, 2]).max())
        return lead(line, gland, 120.0, hold_still, spool, out_of_the_water)

    def payout(self):
        """0.6 m/s away from a freely turning reel in 0.2 m/s of cross current."""
        gland = [28.0, 0.0, 20.0]
        line = self.cable(self.water(0.2), [0.0, 0.0, 2.0], gland, 36.0, reel="free")
        return lead(line, gland, 480.0, run_out, extra=lambda _now: line.length)


def steps_for(piece_m):
    """Substeps of one tick, so that a shake runs along at most half a piece in each. At a whole piece the explicit
    sideways motion becomes unstable, which showed as a second pull of 230 N in the taut stop."""
    shake = math.sqrt(HARDEST_PULL_N / WET_MASS)
    return max(10, math.ceil(STEP_S * shake / (0.5 * piece_m)))


def hold_still(_now):
    return STILL


def sway(now):
    turn = 2.0 * math.pi / 6.0
    return np.array([0.0, 0.15 * turn * math.cos(turn * now) if now > 20.0 else 0.0, 0.0])


def back_and_ahead(now):
    if 3.0 < now < 18.0:
        return np.array([-0.4, 0.0, 0.0])
    if 22.0 < now < 37.0:
        return np.array([0.4, 0.0, 0.0])
    return STILL


def run_out(now):
    return np.array([0.6 * min(1.0, now / 2.0), 0.0, 0.0])


def _row(line, now, place, extra):
    return [now, line.tension_rov, line.tension_spool, *line.force_on_rov, *place, len(line.l0),
            extra(now) if extra else 0.0]


def lead(line, gland, seconds, velocity, fairlead=None, extra=None):
    """The vehicle end is led with velocity(time). Returns one row per tick, see the column names above."""
    place = np.array(gland)
    options = {} if fairlead is None else {"fairlead_end": fairlead}
    rows = []
    for tick in range(round(seconds / STEP_S)):
        now = tick * STEP_S
        speed = velocity(now)
        line.step(STEP_S, now, place, LEVEL, speed, **options)
        rows.append(_row(line, now, place, extra))
        place = place + speed * STEP_S
    return np.array(rows)


def fly(line, gland, seconds, thrust, mass, drag=45.0, ramp_s=0.0):
    """The vehicle end is a free body in level flight: full thrust after ramp_s, drag in N/(m/s)^2."""
    place = np.array(gland)
    speed = np.zeros(3)
    rows = []
    for tick in range(round(seconds / STEP_S)):
        now = tick * STEP_S
        line.step(STEP_S, now, place, LEVEL, speed)
        push = thrust * min(1.0, now / ramp_s) if ramp_s else thrust
        speed = speed + STEP_S * (push + line.force_on_rov - drag * np.linalg.norm(speed) * speed) / mass
        speed[2] = 0.0
        place = place + speed * STEP_S
        rows.append(_row(line, now, place, None))
        if line.broken:
            break
    return np.array(rows)


def run(target, solver, pieces, names):
    bench = Bench(solver, pieces)
    out = {}
    for name in names:
        start = time.process_time()
        out[name] = getattr(bench, name)()
        spent = time.process_time() - start
        print(f"{name:7s} {len(out[name])} ticks, {spent / len(out[name]) * 1e6:.0f} us per tick", flush=True)
    np.savez_compressed(target, **out)


def summary(rows):
    """Mean pull, its spread, highest pull, largest change of the force in one tick: over the second half, the
    highest pull over the whole scene."""
    late = rows[len(rows) // 2:]
    jump = np.linalg.norm(np.diff(late[:, FORCE], axis=0), axis=1)
    return late[:, TENSION].mean(), late[:, TENSION].std(), rows[:, TENSION].max(), jump.max()


def table(files):
    stored = [np.load(name) for name in files]
    print("scene    " + "   ".join(f"{Path(name).stem:>36s}" for name in files))
    for name in TITLES:
        cells = []
        for data in stored:
            if name in data.files:
                mean, spread, peak, jump = summary(data[name])
                cells.append(f"{mean:7.2f} +-{spread:6.2f} max{peak:6.1f} jump{jump:6.2f}")
            else:
                cells.append(" " * 36)
        print(f"{name:8s} " + "   ".join(cells))


def plot(target, files):
    """One panel per scene: tension at the vehicle. Files in the order old, new, reference (the wide pale line)."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams.update({"font.family": ["WenQuanYi Zen Hei", "DejaVu Sans"], "axes.unicode_minus": False,
                         "font.size": 10, "text.color": "#191919", "axes.labelcolor": "#666666",
                         "xtick.color": "#666666", "ytick.color": "#666666", "axes.edgecolor": "#c9c9c9"})
    looks = [("改前", "#f47230", 1.2, 2), ("改後", "#257de0", 1.5, 3), ("參考解（400 段）", "#bdbdbd", 5.0, 1)]
    stored = [np.load(name) for name in files]
    figure, axes = plt.subplots(4, 2, figsize=(11, 12.5), constrained_layout=True)
    for panel, (name, title) in zip(axes.flat, TITLES.items()):
        for data, (label, colour, width, layer) in zip(stored, looks):
            if name in data.files:
                rows = data[name]
                panel.plot(rows[:, TIME], rows[:, TENSION], color=colour, linewidth=width, zorder=layer, label=label)
        panel.set_title(title, loc="left", fontsize=11)
        panel.set_xlabel("時間 (s)")
        panel.set_ylabel("載具端張力 (N)")
        panel.set_ylim(bottom=0.0)
        panel.grid(color="#e6e6e6", linewidth=0.7)
        panel.spines[["top", "right"]].set_visible(False)
    legend = axes.flat[-1]
    legend.axis("off")
    legend.legend(*axes.flat[0].get_legend_handles_labels(), loc="center left", frameon=False, fontsize=12)
    figure.savefig(target, dpi=110, facecolor="#ffffff")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("action", choices=("run", "table", "plot"))
    parser.add_argument("files", nargs="+")
    parser.add_argument("--solver", default=str(Path(__file__).resolve().parents[1]))
    parser.add_argument("--pieces", type=int, default=0)
    parser.add_argument("--scenes", default=",".join(TITLES))
    args = parser.parse_args()
    if args.action == "run":
        run(args.files[0], args.solver, args.pieces, args.scenes.split(","))
    elif args.action == "table":
        table(args.files)
    else:
        plot(args.files[0], args.files[1:])


if __name__ == "__main__":
    main()
