"""Per-subsystem timings for one room step, plus the slowest steps and a cProfile dump.

The wall-clock series is ``Room.step`` only (fixed 0.01 s). State build and JSON encode are
timed on the same ticks but are not added to that series: the viewer sends them at 30 Hz on the
physics lock, so they are reported separately. Nested buckets (flow inside tether, SDF inside
contact) are inclusive and are not meant to be summed.

Usage (from ``simulator/``):
    PYTHONHASHSEED=0 python tools/physics_bench/profile_subsystems.py --output /tmp/y3.json
"""
import argparse
import cProfile
import io
import json
import pstats
import sys
import time
from collections import defaultdict
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from qysim.engine import Simulator
from qysim.room import Room
from qysim.sensors import SensorSuite, raycast_many
from qysim.server import dumps
from qysim.tether import Tether
from qysim.tether_contact import build as build_contacts
from qysim.hull_contact import HullContact
from qysim.world import Box, FieldMesh, ShipHull, World
from qysim import tether_contact


class Meter:
    """Accumulates inclusive milliseconds for the tick currently running."""

    def __init__(self):
        self.totals = defaultdict(float)
        self.echo = 0
        self.sdf_peak = 0.0
        self.sdf_who = ""

    def reset(self):
        self.totals.clear()
        self.echo = 0
        self.sdf_peak = 0.0
        self.sdf_who = ""

    def add(self, bucket, seconds):
        self.totals[bucket] += seconds * 1000.0


METER = Meter()


def _wrap(fn, bucket, marker=None):
    def wrapped(*args, **kwargs):
        started = time.perf_counter()
        try:
            result = fn(*args, **kwargs)
        finally:
            elapsed = time.perf_counter() - started
            METER.add(bucket, elapsed)
            if marker == "sdf" and elapsed * 1000.0 >= METER.sdf_peak:
                METER.sdf_peak = elapsed * 1000.0
                owner = args[0] if args else None
                METER.sdf_who = type(owner).__name__ if owner is not None else bucket
            if marker == "echo":
                METER.echo += 1
        return result
    wrapped._y3_wrapped = True
    return wrapped


def _patch(obj, name, bucket, marker=None):
    current = getattr(obj, name)
    if getattr(current, "_y3_wrapped", False):
        return
    setattr(obj, name, _wrap(current, bucket, marker))


def _install():
    _patch(World, "current_at_many", "flow")
    _patch(World, "vehicle_contact", "vehicle_contact")
    _patch(HullContact, "resolve", "vehicle_contact")      # the engine's swept contact (PD #151)
    _patch(World, "sdf_many", "sdf_many")
    _patch(World, "step", "ecology")
    _patch(FieldMesh, "sdf_many", "sdf_field", "sdf")
    _patch(ShipHull, "sdf_many", "sdf_hull", "sdf")
    _patch(Box, "sdf_many", "sdf_box", "sdf")
    _patch(Tether, "step", "tether")
    _patch(SensorSuite, "step", "sensors")
    _patch(SensorSuite, "_sample_echo", "echo", "echo")
    if not getattr(raycast_many, "_y3_wrapped", False):
        import qysim.sensors as sensors
        sensors.raycast_many = _wrap(raycast_many, "raycast")
    if not getattr(build_contacts, "_y3_wrapped", False):
        tether_contact.build = _wrap(build_contacts, "contact_build")


def _percentile(values, fraction):
    if not values:
        return 0.0
    ordered = np.sort(np.asarray(values, float))
    index = min(len(ordered) - 1, int(round((len(ordered) - 1) * fraction)))
    return float(ordered[index])


def _summary(values):
    data = np.asarray(values, float)
    return {
        "mean_ms": float(data.mean()) if len(data) else 0.0,
        "p95_ms": _percentile(values, 0.95),
        "max_ms": float(data.max()) if len(data) else 0.0,
    }


def _make_room(scenario, players, tether_m):
    room = Room(Simulator(scenario, seed=42), "benchmark")
    room.capacity = max(players, room.capacity)
    models = ("x1", "bluerov2_heavy", "falcon")
    for index in range(players):
        model = models[index % len(models)]
        player = room.join(model, model_id=model)
        sim = room.vehicles[player.vehicle_id]
        sim.rc_physical.rc_lock = 0
        sim.rc_physical.keep_depth = 1
        sim.rc_physical.right_ud = 1580
        if tether_m is not None:
            length = float(tether_m)
            sim.tether.length = length
            gland = sim.vehicle.s.pos.copy()
            sim.tether.x = sim.tether._bight(sim.tether.spool, gland, length, len(sim.tether.l0))
            sim.tether.v[:] = 0.0
            sim.tether._reset_flow_nodes()
            sim.tether._contacts = None
    return room


def _surface_point(obstacle):
    """A world point about a metre outside a wreck mesh or a parametric hull.

    Sitting on the skin and holding full thrust stretches a tether segment without bound
    (the contact builder then tries to sample that segment). The echo rays still see the hull.
    """
    if isinstance(obstacle, FieldMesh):
        field = obstacle.F
        near = np.argwhere((field > obstacle.thickness) & (field < obstacle.thickness + 0.35))
        if len(near) == 0:
            near = np.argwhere(field < 1.0)
        chosen = near[len(near) // 2]
        local = obstacle.lo + obstacle.h * chosen.astype(float)
        point = obstacle.world_point(local)
        centre = np.asarray(obstacle.origin, dtype=float)
    else:
        local = np.array([0.0, obstacle.hp["beam"] / 2.0 + 0.35, obstacle.hp["draft"] * 0.5])
        point = obstacle.world_point(local)
        centre = np.asarray(obstacle.center, dtype=float)
    outward = point - centre
    scale = float(np.linalg.norm(outward))
    if scale < 1e-6:
        outward = np.array([0.0, 1.0, 0.0])
        scale = 1.0
    return point + outward / scale * 1.2


def _place_against_hull(room):
    """Park every vehicle just off the hull, nose toward it, with depth hold on."""
    world = room.primary.world
    hulls = [item for item in world.obstacles if isinstance(item, (FieldMesh, ShipHull))]
    if not hulls:
        return False
    point = np.asarray(_surface_point(hulls[0]), dtype=float)
    for sim in room.vehicles.values():
        delta = point - sim.vehicle.s.pos
        sim.vehicle.s.pos[:] = point
        sim.tether.translate(delta)
        sim.rc_physical.right_ud = 1520
        sim.rc_physical.keep_depth = 1
    for _ in range(30):
        room.step(0.01)
    for sim in room.vehicles.values():
        span = np.linalg.norm(np.diff(sim.tether.x, axis=0), axis=1)
        if not np.isfinite(span).all() or float(np.max(span)) > 30.0:
            raise RuntimeError("tether segment exploded while parking beside the hull")
    return True


def _reason(row):
    notes = []
    if row["echo"]:
        notes.append("echo raycast")
    if row["refreshes"]:
        notes.append(f"tether contact refresh x{row['refreshes']}")
    if row["sdf_peak_ms"] >= 1.0:
        notes.append(f"{row['sdf_who']} sdf {row['sdf_peak_ms']:.2f} ms")
    dominant = max(
        ("tether", "sensors", "flow", "vehicle_contact", "contact_build", "ecology", "vehicle"),
        key=lambda name: row[name],
    )
    notes.append(f"largest bucket {dominant} {row[dominant]:.2f} ms")
    return "; ".join(notes)


def _empty_row():
    return {
        "wall": 0.0,
        "vehicle": 0.0,
        "tether": 0.0,
        "vehicle_contact": 0.0,
        "contact_build": 0.0,
        "flow": 0.0,
        "sensors": 0.0,
        "ecology": 0.0,
        "serialize": 0.0,
        "sdf_many": 0.0,
        "sdf_field": 0.0,
        "sdf_hull": 0.0,
        "sdf_box": 0.0,
        "raycast": 0.0,
        "echo": 0,
        "refreshes": 0,
        "sdf_peak_ms": 0.0,
        "sdf_who": "",
        "bytes": 0,
    }


def _patch_vehicles(room):
    for sim in room.vehicles.values():
        _patch(sim.vehicle, "step", "vehicle")


def run_case_patched(scenario, players, ticks, warmup, tether_m, against_hull, profile):
    _install()
    room = _make_room(scenario, players, tether_m)
    _patch_vehicles(room)
    for _ in range(warmup):
        room.step(0.01)
    if against_hull:
        _place_against_hull(room)
        _patch_vehicles(room)
    rows = []
    profiler = cProfile.Profile() if profile else None
    if profiler is not None:
        profiler.enable()
    for tick in range(ticks):
        METER.reset()
        started = time.perf_counter()
        room.step(0.01)
        wall = (time.perf_counter() - started) * 1000.0
        serial_started = time.perf_counter()
        payload = dumps(room.state())
        serial_ms = (time.perf_counter() - serial_started) * 1000.0
        refreshes = sum(int(sim.tether.last_batch_refreshes) for sim in room.vehicles.values())
        row = _empty_row()
        row.update({
            "tick": tick,
            "wall": wall,
            "serialize": serial_ms,
            "bytes": len(payload.encode("utf-8")),
            "echo": METER.echo,
            "refreshes": refreshes,
            "sdf_peak_ms": METER.sdf_peak,
            "sdf_who": METER.sdf_who,
        })
        for name in (
            "vehicle", "tether", "vehicle_contact", "contact_build", "flow", "sensors",
            "ecology", "sdf_many", "sdf_field", "sdf_hull", "sdf_box", "raycast",
        ):
            row[name] = float(METER.totals.get(name, 0.0))
        rows.append(row)
    if profiler is not None:
        profiler.disable()
    return _pack(scenario, players, ticks, warmup, tether_m, against_hull, room, rows, profiler)


def _pack(scenario, players, ticks, warmup, tether_m, against_hull, room, rows, profiler):
    keys = (
        "wall", "vehicle", "tether", "vehicle_contact", "contact_build", "flow", "sensors",
        "ecology", "serialize", "sdf_many", "sdf_field", "sdf_hull", "sdf_box", "raycast",
    )
    subsystems = {key: _summary([row[key] for row in rows]) for key in keys}
    contact = [row["vehicle_contact"] + row["contact_build"] for row in rows]
    subsystems["contact"] = _summary(contact)
    worst = sorted(rows, key=lambda row: row["wall"], reverse=True)[:10]
    worst_out = []
    for row in worst:
        item = {key: row[key] for key in row if key != "bytes"}
        item["why"] = _reason(row)
        worst_out.append(item)
    profile_text = ""
    if profiler is not None:
        stream = io.StringIO()
        pstats.Stats(profiler, stream=stream).sort_stats("cumulative").print_stats(25)
        profile_text = stream.getvalue()
    lengths = [round(sim.tether.length, 2) for sim in room.vehicles.values()]
    nodes = [int(len(sim.tether.x)) for sim in room.vehicles.values()]
    return {
        "scenario": scenario,
        "players": players,
        "ticks": ticks,
        "warmup": warmup,
        "tether_m": tether_m,
        "against_hull": against_hull,
        "seed": 42,
        "obstacles": len(room.primary.world.obstacles),
        "tether_lengths_m": lengths,
        "tether_nodes": nodes,
        "state_bytes_mean": float(np.mean([row["bytes"] for row in rows])),
        "subsystems": subsystems,
        "worst": worst_out,
        "profile": profile_text,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", required=True)
    parser.add_argument("--ticks", type=int, default=600)
    parser.add_argument("--warmup", type=int, default=120)
    parser.add_argument("--profile", action="store_true")
    parser.add_argument("--cases", default="standard",
                        help="standard, hull, or a comma list scenario:players[:hull][:tether]")
    args = parser.parse_args()
    if args.cases == "standard":
        specs = [
            ("open_water", 1, False, None),
            ("coral_reef", 1, False, None),
            ("coral_reef", 3, False, None),
            ("incident_wreck", 3, False, None),
            ("wreck_survey", 1, False, None),
            ("wreck_survey", 3, False, None),
            ("wreck_survey", 3, True, 120.0),
            ("hull_inspection", 3, False, None),
            ("hull_inspection", 3, True, 120.0),
            ("jacket_inspection", 3, False, None),
            ("harbor_inspection", 3, False, None),
            ("aquaculture_pen", 3, False, None),
            ("korean_castle", 3, False, None),
            ("korean_castle", 3, True, 120.0),
            ("open_water", 3, False, 120.0),
        ]
    elif args.cases == "hull":
        specs = [
            ("wreck_survey", 3, True, 120.0),
            ("hull_inspection", 3, True, 120.0),
            ("korean_castle", 3, True, 120.0),
        ]
    else:
        specs = []
        for piece in args.cases.split(","):
            bits = piece.split(":")
            players = 3
            against_hull = False
            tether_m = None
            for bit in bits[1:]:
                if bit == "hull":
                    against_hull = True
                elif "." in bit:
                    tether_m = float(bit)
                else:
                    players = int(bit)
            specs.append((bits[0], players, against_hull, tether_m))
    results = []
    for scenario, players, against_hull, tether_m in specs:
        label = f"{scenario} x{players} hull={against_hull} tether={tether_m}"
        print(f"running {label}", flush=True)
        result = run_case_patched(
            scenario, players, args.ticks, args.warmup, tether_m, against_hull, args.profile)
        wall = result["subsystems"]["wall"]
        print(
            f"  wall mean {wall['mean_ms']:.3f} p95 {wall['p95_ms']:.3f} max {wall['max_ms']:.3f}"
            f"  serialize p95 {result['subsystems']['serialize']['p95_ms']:.3f}",
            flush=True,
        )
        if result["worst"]:
            print(f"  worst: {result['worst'][0]['why']}", flush=True)
        results.append(result)
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(results, indent=2), encoding="utf-8")
    print(f"wrote {output}", flush=True)


if __name__ == "__main__":
    main()
