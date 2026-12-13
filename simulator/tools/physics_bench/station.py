"""Compare identical manual RC pulses with and without station lock, including simulated sensor feedback."""
import csv
from dataclasses import replace
from functools import partial

import numpy as np

from qysim.world import CurrentProfile
from .at_controls import RELEASE, still_water
from .cases import DT, benchmark_simulator

AFTER = round(10 / DT)
SLOW_M_S = 0.05
STRINGS = {
    "state": "Expected unlocked manual thrust, depth hold, connected tether and requested station setting.",
    "numeric": "Incomplete or non-finite trial samples.",
    "control": "Station lock changed the response while the pilot was driving.",
    "header": "Simulated east current (kn) | PWM | station lock | release speed (m/s) | 2 s / 10 s excursion (m)",
}


def scenario(kn):
    flow = CurrentProfile(surface_kn=kn, mid_kn=kn, bottom_kn=kn, turbulence=0,
                          surface_dir=90, mid_dir=90, bottom_dir=90)
    return replace(still_water(), current=flow)


def trial(kn, pwm, enabled):
    sim = benchmark_simulator(partial(scenario, kn))
    rows = []
    for step in range(1, RELEASE + AFTER + 1):
        if step in (1, RELEASE + 1):
            sim.apply_viewer_rc({"rc_lock": 0, "assist": 0, "profile": "normal", "keep_depth": 1, "left_switch": 0,
                                 "station_lock": enabled, "right_ud": pwm if step == 1 else 1500})
        sim.step()
        control = sim.controller
        status = control.station.status
        if (sim.rc.rc_lock or sim.tether.broken or control.assist_level or control.depth_hold is None
                or (status != "off") != enabled):
            raise ValueError(STRINGS["state"])
        vehicle = sim.vehicle
        north, east, depth = vehicle.s.pos
        vn, ve, vd = vehicle.world_velocity()
        # Manual mode has no velocity-loop saturation flag. Measure the common allocator demand before scaling.
        demand = vehicle.B_pinv @ (control.last_wrench * vehicle.authority) / vehicle.p.thruster_max
        rows.append(dict(time_s=step * DT, pwm=sim.rc.right_ud, pilot=sim.last_pilot["surge"],
                         north_m=north, east_m=east, depth_m=depth, vn_m_s=vn, ve_m_s=ve, vd_m_s=vd,
                         depth_change_m=depth - sim.scenario.start_pos[2], sensor_depth_m=sim.sensors.frame.depth,
                         depth_target_m=control.depth_hold, gland_N=sim.tether.tension_rov,
                         allocation_peak=max(abs(demand)), power_limited=int(sim.power.limited),
                         dvl=sim.sensors.frame.dvl_status, station_lock=status))
    return rows


def motion(rows):
    return np.array([(r["north_m"], r["east_m"], r["depth_m"], r["vn_m_s"], r["ve_m_s"], r["vd_m_s"]) for r in rows])


def summarize(rows):
    state = motion(rows)
    if len(rows) != RELEASE + AFTER or not np.isfinite(state).all():
        raise ValueError(STRINGS["numeric"])
    # The last driven tick is the origin. Durations count only the neutral ticks after it.
    coast = state[RELEASE - 1:]
    offsets = coast[:, :2] - coast[0, :2]
    distance = np.linalg.norm(offsets, axis=1)
    speed = np.linalg.norm(coast[:, 3:5], axis=1)
    slow = np.flatnonzero(speed[1:] < SLOW_M_S) + 1
    status = np.array([r["station_lock"] for r in rows[RELEASE:]])
    # The controller can be holding (or thrust-limited) while the vehicle is still braking.
    # Reject a transient speed zero on reversal, and require at least one second of evidence.
    fast = np.flatnonzero(speed[1:] >= SLOW_M_S) + 1
    settled = int(fast[-1]) + 1 if len(fast) else 1
    sustained = len(speed) - settled >= round(1 / DT)
    tail = distance[-round(2 / DT):]
    dvl = np.array([r["dvl"] for r in rows])
    saturated = np.array([r["allocation_peak"] for r in rows]) > 1.0
    return dict(
        release_m_s=speed[0], release_vn_m_s=coast[0, 3], slow_s=slow[0] * DT if len(slow) else None,
        slow_m=distance[slow[0]] if len(slow) else None, end_m_s=speed[-1],
        drift_2s_m=distance[round(2 / DT)], drift_10s_m=distance[-1], peak_drift_m=max(distance),
        east_10s_m=offsets[-1, 1], depth_peak_m=max(abs(r["depth_change_m"]) for r in rows),
        settle_s=settled * DT if sustained else None, settle_m=distance[settled] if sustained else None,
        tail_peak_m=max(tail), tail_rms_m=np.sqrt(np.mean(tail ** 2)),
        holding_s=np.count_nonzero(status == "holding") * DT, limited_s=np.count_nonzero(status == "limited") * DT,
        drive_saturated_s=np.count_nonzero(saturated[:RELEASE]) * DT,
        release_saturated_s=np.count_nonzero(saturated[RELEASE:]) * DT,
        power_limited_s=sum(r["power_limited"] for r in rows) * DT,
        dvl_locked_s=np.count_nonzero(dvl == "locked") * DT, dvl_coasting_s=np.count_nonzero(dvl == "coasting") * DT,
        dvl_lost_s=np.count_nonzero(dvl == "lost") * DT)


def write_table(path, rows):
    with path.open("w", encoding="utf8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)


def run(out):
    out.mkdir(parents=True, exist_ok=True)
    summary = []
    print(STRINGS["header"])
    for kn in (0, .7):
        for pwm in (2000, 1750):
            manual = trial(kn, pwm, False)
            locked = trial(kn, pwm, True)
            if not np.array_equal(motion(manual[:RELEASE]), motion(locked[:RELEASE])):
                raise ValueError(STRINGS["control"])
            for mode, rows in (("manual", manual), ("station", locked)):
                stats = summarize(rows)
                summary.append(dict(east_kn=kn, pulse_pwm=pwm, mode=mode, **stats))
                write_table(out / f"station_{kn}kn_{pwm}_{mode}.csv", rows)
                print(f"{kn} | {pwm} | {mode} | {stats['release_m_s']:.3f} | "
                      f"{stats['drift_2s_m']:.3f} / {stats['drift_10s_m']:.3f}", flush=True)
    write_table(out / "station_summary.csv", summary)
    return 0
