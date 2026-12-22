"""Same stick inputs, flown before and after a flight-model change.

Every trial sends complete RC packets to the live simulator (sensors, power, tether, controller and hull) and
records what the pilot would see. From simulator/:

    python -m tools.physics_bench.real_flight --out output/real_flight [--models x1,falcon] [--trials yaw,dive_waves]

Copy this file into an older checkout to fly the same inputs there, then compare the two ``summary.json`` files
(docs/reference/real-flight.md). These are simulations. No sea-trial or pool observation is involved.
"""
import argparse
import csv
import json
import math
from dataclasses import replace
from functools import partial
from pathlib import Path

import numpy as np

from qysim import scenarios
from qysim.engine import Simulator
from qysim.flow import AiryWave
from qysim.sensors import SensorConfig
from qysim.world import CurrentProfile

from .at_controls import still_water
from .cases import DT, SEED

MODELS = ("x1", "bluerov2_heavy", "falcon")
WAVE = AiryWave(0.45, 4.0, 75)
CURRENT_KN = 0.7
FULL = 2000
DOWN = 1000
NEUTRAL = {"right_ud": 1500, "right_wave": 1500, "left_wave": 1500, "left_lr": 1500, "left_ud": 1500}
MANUAL = {"rc_lock": 0, "assist": 0, "profile": "normal", "keep_depth": 0, "left_switch": 0, "station_lock": False}
STRINGS = {
    "trial": "Unknown trial",
    "state": "The tether parted or the state became non-finite.",
    "out": "Directory for 100 Hz traces and summary.json",
}


def site(depth=12.0, wave=None, east_kn=0.0, tether_m=30.0):
    """Open water without scenery or turbulence. Only the requested wave and steady east set are present."""
    flow = CurrentProfile(surface_kn=east_kn, mid_kn=east_kn, bottom_kn=east_kn, turbulence=0,
                          surface_dir=90, mid_dir=90, bottom_dir=90)
    flow.wave = wave
    return replace(still_water(), start_pos=(0.0, 0.0, depth), current=flow, tether_length=tether_m)


def build(factory, model):
    """The pinned scenario stands in for open_water while the simulator loads it, as in cases.py."""
    live = scenarios.LIBRARY["open_water"]
    scenarios.LIBRARY["open_water"] = factory
    try:
        return Simulator(seed=SEED, sensor_config=SensorConfig(ideal=False), support_vessel=False, model_id=model)
    finally:
        scenarios.LIBRARY["open_water"] = live


def waterline(sim):
    """Down coordinate of the free surface above the vehicle origin."""
    profile = sim.world.current
    if profile.wave is None:
        return 0.0
    return float(profile.wave.surface_down(sim.vehicle.s.pos[None, :], profile._clock, sim.world.seabed_depth)[0])


def fly(factory, model, seconds, packets, reel=None):
    """Apply ``packets`` ((time_s, fields), ...) on top of neutral manual control. One row per tick."""
    sim = build(factory, model)
    if reel is not None:
        sim.tether.reel.command(reel)
    schedule = {round(start / DT): fields for start, fields in packets}
    rows = []
    for tick in range(round(seconds / DT)):
        if tick in schedule:
            sim.apply_viewer_rc({**NEUTRAL, **MANUAL, **schedule[tick]})
        sim.step()
        s = sim.vehicle.s
        if sim.tether.broken or not np.isfinite(np.r_[s.pos, s.vel, s.omega, s.q]).all():
            raise ValueError(STRINGS["state"])
        rows.append(observe(sim))
    return {key: np.array([row[key] for row in rows]) for key in rows[0]}


def observe(sim):
    vehicle = sim.vehicle
    s = vehicle.s
    roll, pitch, yaw = np.degrees(vehicle.euler)
    vn, ve, vd = vehicle.world_velocity()
    row = dict(time_s=round(sim.t, 2), north_m=s.pos[0], east_m=s.pos[1], depth_m=s.pos[2], surface_m=waterline(sim),
               roll_deg=roll, pitch_deg=pitch, yaw_deg=yaw, vn_m_s=vn, ve_m_s=ve, vd_m_s=vd,
               surge_m_s=s.vel[0], sway_m_s=s.vel[1], heave_m_s=s.vel[2],
               yaw_rate_deg_s=math.degrees(s.omega[2]), gland_N=sim.tether.tension_rov,
               supply_w=sim.power.demand_w, limited=int(sim.power.limited))
    hold = sim.controller.depth_hold
    row["depth_hold_m"] = math.nan if hold is None else hold
    for index, value in enumerate(s.thrust):
        row[f"thrust{index + 1}_N"] = value
    return row


# ── metrics ──────────────────────────────────────────────────────────────
def at(data, second):
    return max(0, round(second / DT) - 1)


def window(data, start, stop):
    return slice(round(start / DT), round(stop / DT))


def rise(series, dt=DT, fraction=0.9):
    """Seconds until a series first reaches ``fraction`` of its final sample."""
    target = fraction * abs(series[-1])
    hits = np.flatnonzero(np.abs(series) >= target)
    return float((hits[0] + 1) * dt) if len(hits) else math.nan


def first(condition, scale=DT):
    hits = np.flatnonzero(condition)
    return float(hits[0] * scale) if len(hits) else math.nan


def reversals(data, start, stop, floor_n=0.0):
    """Thruster force sign changes per second and thruster, ignoring forces within ``floor_n`` of zero."""
    keys = [key for key in data if key.startswith("thrust")]
    total = 0
    for key in keys:
        force = data[key][window(data, start, stop)]
        sign = np.sign(force[np.abs(force) > floor_n])
        total += int(np.count_nonzero(np.diff(sign)))
    return total / (stop - start) / len(keys)


def chatter(data, start, stop):
    """RMS tick-to-tick change of thruster force, N."""
    keys = [key for key in data if key.startswith("thrust")]
    force = np.column_stack([data[key][window(data, start, stop)] for key in keys])
    return float(np.sqrt(np.mean(np.diff(force, axis=0) ** 2)))


def peak_to_peak(data, key, start, stop):
    return float(np.ptp(data[key][window(data, start, stop)]))


def straight(data, key, position, drive=5.0):
    """Speed at the end of the drive, t90 and the glide after the stick is centred."""
    speed = data[key]
    end = at(data, drive)
    glide = data[position][end:] - data[position][end]
    return dict(speed_m_s=speed[end], speed_1s_m_s=speed[at(data, 1)], t90_s=rise(speed[:end + 1]),
                half_speed_s=first(np.abs(speed[end:]) <= 0.5 * abs(speed[end])),
                glide_2s_m=glide[round(2 / DT)], glide_5s_m=glide[-1],
                pitch_drive_deg=float(np.max(np.abs(data["pitch_deg"][:end]))),
                roll_drive_deg=float(np.max(np.abs(data["roll_deg"][:end]))),
                heading_change_deg=float(np.max(np.abs(np.unwrap(data["yaw_deg"], period=360.0)))),
                supply_w=float(data["supply_w"][end]))


# ── trials ───────────────────────────────────────────────────────────────
def axis_step(channel, pulse, key, position, model):
    data = fly(site, model, 10, [(0, {channel: pulse}), (5, {})])
    return data, straight(data, key, position)


def surge(model):
    return axis_step("right_ud", FULL, "surge_m_s", "north_m", model)


def surge_half(model):
    return axis_step("right_ud", 1750, "surge_m_s", "north_m", model)


def astern(model):
    return axis_step("right_ud", DOWN, "surge_m_s", "north_m", model)


def sway(model):
    return axis_step("right_wave", FULL, "sway_m_s", "east_m", model)


def descend(model):
    return axis_step("left_wave", DOWN, "vd_m_s", "depth_m", model)


def ascend(model):
    return axis_step("left_wave", FULL, "vd_m_s", "depth_m", model)


def diagonal(model):
    data = fly(site, model, 10, [(0, {"right_ud": FULL, "right_wave": FULL}), (5, {})])
    end = at(data, 5)
    speed = np.hypot(data["surge_m_s"], data["sway_m_s"])
    glide = np.hypot(data["north_m"][end:] - data["north_m"][end], data["east_m"][end:] - data["east_m"][end])
    return data, dict(speed_m_s=speed[end], surge_m_s=data["surge_m_s"][end], sway_m_s=data["sway_m_s"][end],
                      half_speed_s=first(speed[end:] <= 0.5 * speed[end]), glide_2s_m=float(glide[round(2 / DT)]))


def yaw(model):
    """Full yaw for 3 s, then hands off. The snap-back is the turn undone after the largest overshoot."""
    data = fly(site, model, 7, [(0, {"left_lr": FULL}), (3, {})])
    heading = np.unwrap(data["yaw_deg"], period=360.0)
    end = at(data, 3)
    after = heading[end:] - heading[end]
    return data, dict(rate_deg_s=data["yaw_rate_deg_s"][end], t90_s=rise(data["yaw_rate_deg_s"][:end + 1]),
                      overshoot_deg=float(after.max()), final_deg=float(after[-1]),
                      snap_back_deg=float(after.max() - after[-1]),
                      peak_reverse_rate_deg_s=float(-data["yaw_rate_deg_s"][end:].min()))


def turn(model):
    """Full ahead for 4 s, add full yaw for 3 s, then centre both sticks."""
    data = fly(site, model, 11, [(0, {"right_ud": FULL}), (4, {"right_ud": FULL, "left_lr": FULL}), (7, {})])
    heading = np.unwrap(data["yaw_deg"], period=360.0)
    end = at(data, 7)
    slip = np.degrees(np.arctan2(data["sway_m_s"], data["surge_m_s"]))
    speed = np.hypot(data["surge_m_s"], data["sway_m_s"])
    after = heading[end:] - heading[end]
    return data, dict(entry_m_s=speed[at(data, 4)], speed_m_s=speed[end], yaw_rate_deg_s=data["yaw_rate_deg_s"][end],
                      slip_deg=float(slip[end]), peak_slip_deg=float(np.max(np.abs(slip[at(data, 4):end + 1]))),
                      roll_deg=float(np.max(np.abs(data["roll_deg"][at(data, 4):end]))),
                      overshoot_deg=float(after.max()), final_deg=float(after[-1]))


def depth_surge(model):
    """Depth hold on, full ahead for 5 s and release: how well the hold survives the surge."""
    data = fly(site, model, 10, [(0, {"right_ud": FULL, "keep_depth": 1}), (5, {"keep_depth": 1})])
    offset = data["depth_m"] - 12.0
    return data, dict(peak_offset_m=float(offset[np.argmax(np.abs(offset))]), end_offset_m=float(offset[-1]),
                      pitch_deg=float(np.max(np.abs(data["pitch_deg"]))), surge_m_s=data["surge_m_s"][at(data, 5)])


def depth_release(model):
    """Depth hold on, full descent for 3 s and release: does it stop where the pilot let go?"""
    data = fly(site, model, 9, [(0, {"keep_depth": 1}), (1, {"left_wave": DOWN, "keep_depth": 1}),
                                (4, {"keep_depth": 1})])
    end = at(data, 4)
    after = data["depth_m"][end:] - data["depth_m"][end]
    return data, dict(rate_m_s=data["vd_m_s"][end], run_on_m=float(after.max()), final_m=float(after[-1]),
                      setpoint_lead_m=float(data["depth_hold_m"][end] - data["depth_m"][end]))


def reversal(model):
    """Full ahead for 4 s, then full astern."""
    data = fly(site, model, 8, [(0, {"right_ud": FULL}), (4, {"right_ud": DOWN})])
    start = at(data, 4)
    keys = [key for key in data if key.startswith("thrust")]
    lead = max(keys, key=lambda key: abs(data[key][start]))
    signed = data[lead][start:] * np.sign(data[lead][start])
    stop = first(data["surge_m_s"][start:] <= 0)
    index = start + round(stop / DT)
    return data, dict(speed_m_s=data["surge_m_s"][start], thrust_zero_s=first(signed <= 0),
                      thrust_90_s=first(signed <= 0.9 * signed[-1]), stop_s=stop,
                      stop_m=float(data["north_m"][index] - data["north_m"][start]))


def idle_hold(model):
    """Depth hold, sticks centred, still water."""
    data = fly(site, model, 20, [(0, {"keep_depth": 1})])
    rms = np.sqrt(np.mean([data[k][window(data, 10, 20)] ** 2 for k in data if k.startswith("thrust")]))
    return data, dict(depth_pp_m=peak_to_peak(data, "depth_m", 10, 20), yaw_pp_deg=peak_to_peak(data, "yaw_deg", 10, 20),
                      thrust_rms_N=float(rms), reversals_hz=reversals(data, 10, 20), chatter_N=chatter(data, 10, 20))


def current_hold(model):
    """Station lock and depth hold in a steady cross set."""
    held = {"keep_depth": 1, "station_lock": True}
    data = fly(partial(site, east_kn=CURRENT_KN), model, 30, [(0, held)])
    offset = np.hypot(data["north_m"], data["east_m"])
    settled = window(data, 15, 30)
    centre = np.array([data["north_m"][settled].mean(), data["east_m"][settled].mean()])
    wander = np.hypot(data["north_m"][settled] - centre[0], data["east_m"][settled] - centre[1])
    return data, dict(peak_m=float(offset.max()), wander_rms_m=float(np.sqrt(np.mean(wander ** 2))),
                      depth_pp_m=peak_to_peak(data, "depth_m", 15, 30),
                      reversals_hz=reversals(data, 15, 30), chatter_N=chatter(data, 15, 30))


def attitude_metrics(data, start, stop):
    span = window(data, start, stop)
    heading = np.unwrap(data["yaw_deg"], period=360.0)
    return dict(pitch_mean_deg=float(data["pitch_deg"][span].mean()),
                pitch_peak_deg=float(np.max(np.abs(data["pitch_deg"][span]))),
                roll_peak_deg=float(np.max(np.abs(data["roll_deg"][span]))),
                heading_peak_deg=float(np.max(np.abs(heading[span] - heading[0]))),
                heading_rms_deg=float(np.std(heading[span])), gland_mean_N=float(data["gland_N"][span].mean()),
                gland_peak_N=float(data["gland_N"][span].max()))


def taut_stop(model):
    """Full ahead into the end of 15 m of cable on a braked reel, from 8 m deep, and on against it."""
    data = fly(partial(site, 8.0, tether_m=15.0), model, 14, [(0, {"right_ud": FULL, "keep_depth": 1})], "hold")
    return data, dict(reached_m=float(data["north_m"].max()), **attitude_metrics(data, 4, 14))


def cross_tow(model):
    """Half ahead for 25 s with 40 m of cable out in a steady 0.7 kn side current."""
    data = fly(partial(site, east_kn=CURRENT_KN, tether_m=40.0), model, 25,
               [(0, {"right_ud": 1750, "keep_depth": 1})], "hold")
    return data, dict(speed_m_s=float(data["surge_m_s"][-1]), **attitude_metrics(data, 10, 25))


def float_metrics(data, start, stop):
    span = window(data, start, stop)
    draught = data["depth_m"][span] - data["surface_m"][span]
    return dict(depth_mean_m=float(data["depth_m"][span].mean()), depth_pp_m=float(np.ptp(data["depth_m"][span])),
                below_surface_mean_m=float(draught.mean()), below_surface_pp_m=float(np.ptp(draught)),
                roll_pp_deg=peak_to_peak(data, "roll_deg", start, stop),
                pitch_pp_deg=peak_to_peak(data, "pitch_deg", start, stop))


def float_calm(model):
    """Motors locked, released half a metre down."""
    data = fly(partial(site, 0.5, tether_m=12.0), model, 40, [(0, {"rc_lock": 1})])
    arrive = np.flatnonzero(data["depth_m"] <= 0.05)
    return data, dict(rise_s=float(data["time_s"][arrive[0]]) if len(arrive) else math.nan,
                      **float_metrics(data, 30, 40))


def float_waves(model):
    data = fly(partial(site, 0.5, WAVE, tether_m=12.0), model, 60, [(0, {"rc_lock": 1})])
    return data, float_metrics(data, 36, 60)


def dive(model, wave=None):
    """Motors locked afloat for 20 s, then full down for 10 s."""
    data = fly(partial(site, 0.2, wave, tether_m=25.0), model, 30, [(0, {"rc_lock": 1}), (20, {"left_wave": DOWN})])
    start = at(data, 20)
    depth = data["depth_m"][start:]
    reach = {f"to_{metres:g}m_s": first(depth >= metres) for metres in (0.5, 1.0, 3.0)}
    return data, dict(start_m=float(depth[0]), **reach, depth_10s_m=float(depth[-1]),
                      pitch_deg=float(np.max(np.abs(data["pitch_deg"][start:]))))


def dive_calm(model):
    return dive(model)


def dive_waves(model):
    return dive(model, WAVE)


def surface_run(model):
    """Afloat for 10 s, then full ahead for 5 s along the surface."""
    data = fly(partial(site, 0.2, tether_m=25.0), model, 15, [(0, {"rc_lock": 1}), (10, {"right_ud": FULL})])
    start = at(data, 10)
    return data, dict(speed_m_s=data["surge_m_s"][-1], north_5s_m=float(data["north_m"][-1] - data["north_m"][start]),
                      max_depth_m=float(data["depth_m"][start:].max()),
                      pitch_deg=float(np.max(np.abs(data["pitch_deg"][start:]))))


def wave_hold(model, depth):
    """Depth hold under the same wave, sticks centred."""
    data = fly(partial(site, depth, WAVE, tether_m=12.0), model, 40, [(0, {"keep_depth": 1})])
    span = (20, 40)
    return data, dict(depth_pp_m=peak_to_peak(data, "depth_m", *span), roll_pp_deg=peak_to_peak(data, "roll_deg", *span),
                      pitch_pp_deg=peak_to_peak(data, "pitch_deg", *span), north_pp_m=peak_to_peak(data, "north_m", *span),
                      east_pp_m=peak_to_peak(data, "east_m", *span), reversals_hz=reversals(data, *span))


def wave_hold_1m(model):
    return wave_hold(model, 1.0)


def wave_hold_4m(model):
    return wave_hold(model, 4.0)


TRIALS = {fn.__name__: fn for fn in (
    surge, surge_half, astern, sway, descend, ascend, diagonal, yaw, turn, depth_surge, depth_release, reversal,
    idle_hold, current_hold, taut_stop, cross_tow, float_calm, float_waves, dive_calm, dive_waves, surface_run,
    wave_hold_1m, wave_hold_4m)}


def write_trace(path, data):
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(data)
        writer.writerows(zip(*[np.round(values, 6).tolist() for values in data.values()]))


def run(out, models, names):
    out.mkdir(parents=True, exist_ok=True)
    path = out / "summary.json"
    summary = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    for model in models:
        for name in names:
            data, metrics = TRIALS[name](model)
            write_trace(out / f"{model}_{name}.csv", data)
            summary.setdefault(name, {})[model] = {key: round(float(value), 4) for key, value in metrics.items()}
            print(model, name, json.dumps(summary[name][model]), flush=True)
            path.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", type=Path, default=Path("output/real_flight"), help=STRINGS["out"])
    parser.add_argument("--models", default=",".join(MODELS))
    parser.add_argument("--trials", default=",".join(TRIALS))
    args = parser.parse_args()
    names = args.trials.split(",")
    unknown = [name for name in names if name not in TRIALS]
    if unknown:
        parser.error(f"{STRINGS['trial']}: {', '.join(unknown)}")
    run(args.out, args.models.split(","), names)


if __name__ == "__main__":
    main()
