"""Fly the simulator with the thumbs of a real pilot, then measure both with the same ruler.

The recorded stick positions of the pool logs go into the live simulator as RC packets (sensors, power and controller
included, still water). The result is written in the format of ``dataset.py``, so ``handling.py`` reads the real vehicle
and the simulated one with identical code. The cable is left out: the recorded one pulled about 0.3 N while slack, and
the simulated vehicle, flown open loop, would run off and drag it along.

    python -m tools.pool_logs.replay <folder with npz from dataset.py> <out folder> [--model x1] [--runs free_circle]
    python -m tools.pool_logs.replay <folder> <out folder> --compare        # table, needs the replayed runs

The recorded vehicle is a small six-thruster one with its own autopilot. A difference is a reason to look, not proof
of an error: another vehicle has another mass, another motor size and another stick curve.
"""
import argparse
import json
import sys
from dataclasses import replace
from pathlib import Path

import numpy as np

from qysim import scenarios
from qysim.engine import Simulator
from qysim.physics import q_rot, q_to_euler
from qysim.sensors import SensorConfig
from qysim.world import CurrentProfile

from ..physics_bench.cases import SEED, pinned_open_water_scenario
from . import handling

STEP_S = 0.01
PER_SAMPLE = 2                  # the logs are 50 Hz, the simulator runs at 100 Hz
CHANNELS = {"surge": "right_ud", "sway": "right_wave", "heave": "left_wave", "yaw": "left_lr"}
START_DEPTH_M = 15.0
STRINGS = {"locked": "The vehicle was locked during the replay."}


def site():
    """Deep still water without obstacles: the simulated vehicle may wander where the real one had walls."""
    return replace(pinned_open_water_scenario(), start_pos=(0.0, 0.0, START_DEPTH_M), start_pitch_deg=0,
                   start_depth_hold=False, current=CurrentProfile(turbulence=0))


def simulator(model):
    """Simulator loads scenarios by key, so the still-water site stands in for open_water while it is built."""
    live = scenarios.LIBRARY["open_water"]
    scenarios.LIBRARY["open_water"] = site
    try:
        return Simulator(seed=SEED, sensor_config=SensorConfig(ideal=False), support_vessel=False, model_id=model)
    finally:
        scenarios.LIBRARY["open_water"] = live


def no_cable(*_arguments, **_keywords):
    """Stands in for ``Tether.step``: the wrench of a cable that does not pull."""
    return np.zeros(6)


def packet(stick):
    """The same thumb travel on this simulator's sticks: the log's full range is 1100-1900, ours 1000-2000."""
    value = {name: int(round(1500 + 500 * stick[handling.STICK[axis]])) for axis, name in CHANNELS.items()}
    return {"rc_lock": 0, "assist": 0, "keep_depth": 1, "left_switch": 0, **value}


def fly(run, model):
    sim = simulator(model)
    sim.tether.step = no_cable
    command = (run["stick"] - 1500.0) / 400.0
    count = len(command)
    out = {name: np.zeros((count, 3)) for name in ("position", "velocity", "body_velocity", "euler", "body_rate")}
    previous = None
    for i in range(count):
        values = packet(command[i])
        if values != previous:
            sim.apply_viewer_rc(values)
            previous = values
        for _ in range(PER_SAMPLE):
            sim.step()
        state = sim.vehicle.s
        if sim.rc.rc_lock:
            raise RuntimeError(STRINGS["locked"])
        out["position"][i] = state.pos
        out["velocity"][i] = q_rot(state.q, state.vel)
        out["body_velocity"][i] = state.vel
        out["body_rate"][i] = state.omega
        out["euler"][i] = q_to_euler(state.q)
    out["euler"][:, 2] = np.unwrap(out["euler"][:, 2])
    time = run["time"]
    nothing = np.zeros(count)
    return {**out, "time": time, "stick": run["stick"], "tension_time": time, "tension_horizontal": nothing,
            "tension_vertical": nothing, "tension_lag": np.array(0.0), "model": np.array(model)}


def flatten(report):
    return {(group, name): value for group, values in report.items() for name, value in values.items()}


def compare(real_folder, simulated):
    """Rows of (quantity, real vehicle, one column per replayed model) over the runs that every folder has."""
    shared = [name for name in handling.available(real_folder)
              if all(name in handling.available(folder) for folder in simulated)]
    columns = [("real vehicle", flatten(handling.measure(real_folder, shared)))]
    for folder in simulated:
        columns.append((Path(folder).name, flatten(handling.measure(folder, shared))))
    names = list(columns[0][1])
    return [name for name, _ in columns], [(key, [column.get(key, {}) for _, column in columns]) for key in names]


def show(headers, rows):
    print("quantity".ljust(44) + "".join(name.rjust(30) for name in headers))
    for (group, name), values in rows:
        cells = []
        for value in values:
            text = "-" if not value.get("events") else (
                f"{value['median']:.3g} ({value['p10']:.3g}..{value['p90']:.3g}) n{value['events']}")
            cells.append(text.rjust(30))
        print(f"{group} {name}".ljust(44) + "".join(cells))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("logs", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--model", default="x1")
    parser.add_argument("--runs", default=",".join(handling.RUNS))
    parser.add_argument("--compare", action="store_true")
    args = parser.parse_args(argv)
    if args.compare:
        folders = sorted(path for path in args.out.iterdir() if path.is_dir())
        headers, rows = compare(args.logs, folders)
        show(headers, rows)
        table = [{"quantity": " ".join(key), **dict(zip(headers, values))} for key, values in rows]
        (args.out / "compare.json").write_text(json.dumps(table, indent=1), encoding="utf-8")
        return 0
    target = args.out / args.model
    target.mkdir(parents=True, exist_ok=True)
    for name in args.runs.split(","):
        run = np.load(args.logs / f"{name}.npz")
        result = fly(run, args.model)
        np.savez_compressed(target / f"{name}.npz", **result)
        far = np.linalg.norm(result["position"][:, :2], axis=1).max()
        print(name, f"wandered {far:.1f} m", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
