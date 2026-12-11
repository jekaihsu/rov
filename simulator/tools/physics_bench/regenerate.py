"""Rewrite the bench reference curves and scalar bands from one run of the current physics.

Run from any directory after a reviewed physics change. The band rules are fixed here so a
regeneration is repeatable; they are documented in docs/physics/bench.md ("更新參考"):

- scalar metrics: reference value ± 5 %; times (names ending in "_s", not speeds in "_m_s") at least one 100 Hz tick;
- overshoot_pct: ± 0.5 percentage points; final_error: ± 0.001 (m or rad);
- spec limits and roundoff floors (full_speed, stability energy, timing) are never derived from a run;
- the ± 5 % must stay at least STABLE_MARGIN (10) times the cross-kernel spread that cross_kernel.py measures,
  and a curve column is compared point by point only while its cross-kernel deviation stays within
  STABLE_FRACTION (10 %) of its curve tolerance; otherwise it goes into "statistics_only_columns".

Before writing, every old band is compared with the new value and the moves are printed, so the
reviewer can check each one against docs/reference before committing the result.
"""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tools.physics_bench.cases import DT, cases
from tools.physics_bench.report import HERE, REFERENCES, checkpoints, write_csv

PERCENT = 0.05
FIXED = {
    ("stability", "max_gain_J"): [0, 1e-10],
    ("stability", "residual_fraction"): [0, 1e-8],
    ("timing", "mean_cpu_ms"): [0, 2],
    ("full_speed", "pitch_amp_deg"): [0, 3],
    ("full_speed", "yaw_rate"): [0, 0.02],
}


def band(case, metric, value):
    """Return the [low, high] band for one metric under the fixed rules above."""
    if (case, metric) in FIXED:
        return FIXED[(case, metric)]
    if metric == "overshoot_pct":
        half = 0.5
    elif metric == "final_error":
        half = 0.001
    elif metric.endswith("_s") and not metric.endswith("_m_s"):   # times; *_m_s are speeds
        half = max(PERCENT * abs(value), DT)
    else:
        half = PERCENT * abs(value)
    return [round(value - half, 9), round(value + half, 9)]


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--basis", required=True, help="commit and date the references are taken from")
    parser.add_argument("--dry-run", action="store_true", help="print band moves without writing")
    args = parser.parse_args()
    path = HERE / "bands.json"
    config = json.loads(path.read_text(encoding="utf8"))
    for result in cases():
        old = config["cases"][result.name]
        for metric, value in result.metrics.items():
            if metric in old:
                low, high = old[metric]
                flag = "" if low <= value <= high else "  MOVED beyond old band"
                print(f"{result.name}.{metric}: old [{low}, {high}] new {value:.9g}{flag}")
            else:
                print(f"{result.name}.{metric}: new metric {value:.9g}")
            old[metric] = band(result.name, metric, float(value))
        for metric in set(old) - set(result.metrics):
            del old[metric]
        if result.name != "timing" and not args.dry_run:
            write_csv(REFERENCES / (result.name + ".csv"), result.columns, checkpoints(result))
    config["basis"] = args.basis
    if not args.dry_run:
        path.write_text(json.dumps(config, indent=2, ensure_ascii=False) + "\n", encoding="utf8")


if __name__ == "__main__":
    main()
