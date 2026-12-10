"""Measure how far the bench moves across BLAS kernels and apply the stability rules for bands and curves.

Step 1, once per kernel (the environment selects the kernel; reference BLAS needs a NumPy built against it):

    OPENBLAS_CORETYPE=Haswell OPENBLAS_NUM_THREADS=1 python cross_kernel.py run <dir>/Haswell_1

Step 2, compare every saved run with one base run (normally the machine's default kernel):

    python cross_kernel.py compare <dir> --base default

The comparison prints, per case, the largest relative change of each scalar metric and the largest
full-trace deviation of each curve column as a fraction of its curve tolerance. It then applies the rules
that regenerate.py documents: the room between the base value and the nearer band edge must be at least
STABLE_MARGIN times the measured spread, and a curve column stays point by point only while its deviation is within STABLE_FRACTION of
its tolerance. Columns that break the rule must be listed in bands.json "statistics_only_columns" and
covered by scalar statistics instead. The command exits non-zero when bands.json does not follow the rules.
"""
import argparse
import json
from pathlib import Path
import sys

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tools.physics_bench.report import HERE, REFERENCES

STABLE_MARGIN = 10.0
STABLE_FRACTION = 0.1


def run(path):
    """Run every case except timing and save full rows and metrics."""
    from tools.physics_bench.cases import cases

    arrays = {}
    metrics = {}
    for result in cases():
        if result.name == "timing":
            continue
        arrays[result.name] = result.rows
        metrics[result.name] = {key: float(value) for key, value in result.metrics.items()}
    np.savez_compressed(path.with_suffix(".npz"), **arrays)
    path.with_suffix(".json").write_text(json.dumps(metrics), encoding="utf8")


def curve_tolerance(config, name):
    """Absolute pointwise tolerance per column, as report.check computes it."""
    ref = np.loadtxt(REFERENCES / (name + ".csv"), delimiter=",", skiprows=1)
    columns = (REFERENCES / (name + ".csv")).read_text(encoding="utf8").splitlines()[0].split(",")[1:]
    limits = config["curve_peak_fraction"] * np.max(abs(ref[:, 1:]), axis=0) + config["curve_abs_floor"]
    return columns, limits


def spreads(directory, base):
    """Per case: max relative metric change and max column deviation / tolerance over all runs."""
    config = json.loads((HERE / "bands.json").read_text(encoding="utf8"))
    runs = sorted(p.stem for p in directory.glob("*.npz"))
    rows = {tag: np.load(directory / (tag + ".npz")) for tag in runs}
    metrics = {tag: json.loads((directory / (tag + ".json")).read_text(encoding="utf8")) for tag in runs}
    table = {}
    for name in rows[base].files:
        columns, limits = curve_tolerance(config, name)
        entry = {"metrics": {}, "columns": {}}
        for metric, value in metrics[base][name].items():
            per_run = {tag: abs(metrics[tag][name][metric] - value) for tag in runs}
            entry["metrics"][metric] = (value, per_run)
        for index, column in enumerate(columns):
            per_run = {}
            for tag in runs:
                deviation = np.max(abs(rows[tag][name][:, index + 1] - rows[base][name][:, index + 1]))
                per_run[tag] = float(deviation / limits[index])
            entry["columns"][column] = per_run
        table[name] = entry
    return config, runs, table


def violations(config, table):
    """List rule breaks: unstable pointwise columns and scalar bands too narrow for the spread."""
    problems = []
    skipped = config.get("statistics_only_columns", {})
    for name, entry in table.items():
        for column, per_run in entry["columns"].items():
            worst = max(per_run.values())
            if worst > STABLE_FRACTION and column not in skipped.get(name, []):
                problems.append(f"{name}.{column}: pointwise deviation {worst:.3g} of tolerance")
        for metric, (value, per_run) in entry["metrics"].items():
            low, high = config["cases"][name][metric]
            # A lower edge of exactly 0 is the floor of a non-negative quantity (a maximum of an absolute
            # value, an energy gain, a fraction), not a band edge a numerical spread could cross.
            room = high - value if low == 0 else min(value - low, high - value)
            worst = max(per_run.values())
            if room < STABLE_MARGIN * worst:
                problems.append(f"{name}.{metric}: band room {room:.3g} is under {STABLE_MARGIN:g} x spread {worst:.3g}")
    return problems


def compare(directory, base):
    config, runs, table = spreads(directory, base)
    for name, entry in table.items():
        parts = [f"{m}={max(v.values()) / max(abs(x), 1e-300):.2g}rel" for m, (x, v) in entry["metrics"].items()]
        parts += [f"{c}={max(v.values()):.2g}tol" for c, v in entry["columns"].items()]
        print(name + ": " + ", ".join(parts))
    print("runs:", ", ".join(runs))
    problems = violations(config, table)
    for problem in problems:
        print("RULE:", problem)
    return int(bool(problems))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    run_parser = sub.add_parser("run")
    run_parser.add_argument("path", type=Path)
    compare_parser = sub.add_parser("compare")
    compare_parser.add_argument("directory", type=Path)
    compare_parser.add_argument("--base", default="default")
    args = parser.parse_args()
    if args.command == "run":
        run(args.path)
        return 0
    return compare(args.directory, args.base)


if __name__ == "__main__":
    sys.exit(main())
