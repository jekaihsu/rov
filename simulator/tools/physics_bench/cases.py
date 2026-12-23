"""Offline 100 Hz trials using production hull, allocator, controller, cable and contact solvers."""
from dataclasses import dataclass, replace
from time import perf_counter_ns, thread_time_ns

import numpy as np

from qysim.controller import FlightController
from qysim.engine import Simulator
from qysim import scenarios
from qysim.hull_contact import HullContact
from qysim.physics import KNOT, Vehicle
from qysim.sensors import SensorConfig
from qysim.tether import Tether
from qysim.world import CurrentProfile, Cylinder, World
from .reference import scalar_response

DT = 0.01
SEED = 1947
# Before PA (#153) yaw rate crossed 0.02 rad/s just after 7 s of full surge, so the
# step response is read in the first 4 s. The window is kept so the metrics stay comparable.
SURGE_WINDOW_S = 4.0
COAST_WINDOW_S = 2.0
FULL_SPEED_S = 60.0
PITCH_LIMIT_DEG = 3.0
YAW_RATE_LIMIT = 0.02
# coupled_stability thrust cycle in steps: 4 s of thrust and 6 s of hold, alternating forward and reverse.
SNAP_CYCLE = 1000
# Spec limits above stay in bands.json. PA (#153) brought full_speed inside them, so no case
# is an expected failure. A future known failure is listed here with its note.
EXPECTED_FAILURES = {}


@dataclass
class Trace:
    name: str
    columns: tuple
    rows: np.ndarray
    metrics: dict


def trace(name, columns, rows, **metrics):
    rows = np.asarray(rows)
    if not np.isfinite(rows).all() or not np.isfinite(list(metrics.values())).all():
        raise ValueError(f"{name}: non-finite observation")
    return Trace(name, columns, rows, metrics)


def hull():
    v = Vehicle()
    v.s.pos[2] = 20
    v.seabed_depth = 100
    return v


def kinetic(v):
    return 0.5 * (v.M @ (v.s.vel ** 2) + v.I @ (v.s.omega ** 2))


def surge_and_coast():
    """Full surge for 4 s, then a 2 s coast, both before yaw runs away.

    speed_4s is the mean forward speed over the last second of the window.
    t90_s is the first sample at 90% of that mean. decel_2s is the mean
    forward deceleration over the two seconds after the stick is released.
    """
    # von Benzon 2022 Table A1; Eq. 19 dominant pole approximation from Q2.
    force, linear, quad, mass = 85, 13.7, 141, 19.86
    vehicle = hull()
    motors = vehicle.allocate(np.eye(6)[0])
    analogue = scalar_response(force, linear, quad, mass, 0.076, SURGE_WINDOW_S, DT)
    rows = []
    for index, analogue_speed in enumerate(analogue):
        vehicle.step(DT, motors)
        rows.append(((index + 1) * DT, vehicle.s.vel[0], analogue_speed))
    speed = np.asarray(rows)[:, 1]
    speed_4s = float(speed[-100:].mean())
    reached = np.flatnonzero(speed >= 0.9 * speed_4s)
    if reached.size == 0:
        raise ValueError("surge: did not reach 90% of the 4 s speed")
    t90_s = (int(reached[0]) + 1) * DT
    yield trace(
        "surge",
        ("time_s", "body_m_s", "analogue_m_s"),
        rows,
        speed_4s=speed_4s,
        t90_s=t90_s,
    )
    yield coast_after(vehicle, motors)


def coast_after(vehicle, motors):
    """Coast from the vehicle state already reached at the end of the surge window."""
    initial_speed = float(vehicle.s.vel[0])
    origin = float(vehicle.s.pos[0])
    zeros = np.zeros_like(motors)
    count = int(round(COAST_WINDOW_S / DT))
    rows = [(0.0, initial_speed, 0.0)]
    for index in range(count):
        vehicle.step(DT, zeros)
        rows.append(((index + 1) * DT, vehicle.s.vel[0], vehicle.s.pos[0] - origin))
    samples = np.asarray(rows)
    speed = samples[:, 1]
    distance = samples[:, 2]
    decel_2s = (initial_speed - float(speed[-1])) / COAST_WINDOW_S
    return trace(
        "coast",
        ("time_s", "speed_m_s", "distance_m"),
        rows,
        decel_2s=decel_2s,
        speed_1s=float(speed[100]),
        distance_2s=float(distance[-1]),
    )


def steps():
    # von Benzon 2022 Table A1; Eq. 19 dominant pole approximation from Q2.
    yield from surge_and_coast()
    for axis, name, force, linear, quad, mass in (
        (1, "sway", 85, 0, 217, 20.62),
        (2, "heave", 120, 33, 190, 32.18),
        (5, "yaw", 20, 0, 1.5, .592),
    ):
        v = hull()
        motors = v.allocate(np.eye(6)[axis])
        rows = []
        for i, analogue in enumerate(scalar_response(force, linear, quad, mass, .076, 8, DT)):
            v.step(DT, motors)
            speed = v.s.vel[axis] if axis < 3 else v.s.omega[2]
            rows.append(((i + 1) * DT, speed, analogue))
        values = np.array(rows)[:, 1]
        steady = values[-100:].mean()
        rise = (np.flatnonzero(values >= 0.632 * steady)[0] + 1) * DT
        unit = "rad_s" if axis == 5 else "m_s"
        yield trace(name, ("time_s", "body_" + unit, "analogue_" + unit), rows, steady=steady, rise63_s=rise)


def controlled(name):
    v = hull()
    c = FlightController(v)
    target = 1 if name == "depth" else np.pi / 4
    c.depth_hold = 21 if name == "depth" else 20
    if name == "station":
        v.current_ned[1] = 0.4
    rows = []
    for i in range(1500):
        motors = c.update(DT, {}, "A", False, True, target if name == "heading" else 0,
                          assist=2 if name == "station" else 0, dvl_valid=True)
        v.step(DT, motors)
        if name == "station":
            value = np.linalg.norm(v.s.pos[:2])
        elif name == "depth":
            value = v.s.pos[2] - 20
        else:
            value = v.euler[2]
        rows.append(((i + 1) * DT, value))
    values = np.asarray(rows)[:, 1]
    if name == "station":
        return trace(name, ("time_s", "horizontal_error_m"), rows, peak_m=max(values),
                     rms_m=np.sqrt(np.mean(values ** 2)), final_m=values[-1])
    outside = np.flatnonzero(abs(values - target) > .05 * target)
    settled = (outside[-1] + 2) * DT if outside.size else DT
    if settled > rows[-1][0] - 1:
        raise ValueError(f"{name}: did not remain within 5% for the last second")
    return trace(name, ("time_s", "displacement_m" if name == "depth" else "heading_rad"), rows,
                 overshoot_pct=max(0., 100 * (max(values) / target - 1)), settling_s=settled,
                 final_error=target - values[-1])


def turning():
    v = hull()
    c = FlightController(v)
    rows = []
    for i in range(1600):
        pilot = {"yaw": .6, "surge": 0 if i < 800 else .5}
        motors = c.update(DT, pilot, "A", False, True)
        v.step(DT, motors)
        rows.append(((i + 1) * DT, *v.s.pos[:2], v.euler[2]))
    t, n, e, heading = np.asarray(rows).T
    rate = np.gradient(np.unwrap(heading), DT)
    radius = np.hypot(np.gradient(n, DT), np.gradient(e, DT))[-100:] / abs(rate[-100:])
    return trace("turn", ("time_s", "north_m", "east_m", "heading_rad"), rows,
                 pivot_rad_s=rate[699:799].mean(), underway_radius_m=radius.mean())


def bollard():
    v = hull()
    motors = v.allocate(np.eye(6)[0])
    rows = []
    for i in range(200):
        v.step(DT, motors)
        rows.append(((i + 1) * DT, (v.B @ v.s.thrust)[0]))
        v.s.pos[:] = (0, 0, 20)
        v.s.q[:] = (1, 0, 0, 0)
        v.s.vel.fill(0)
        v.s.omega.fill(0)
    return trace("bollard", ("time_s", "surge_reaction_N"), rows, steady_N=rows[-1][1])


def cable(length, current):
    v = hull()
    v.s.pos[:] = (4, 0, 3)
    w = World()
    knots = current / KNOT
    w.current = CurrentProfile(surface_kn=knots, mid_kn=knots, bottom_kn=knots, seed=SEED)
    gland = np.array(v.definition.gland_body)
    line = Tether(w, np.zeros(3), v.s.pos + gland, length, gland_body=gland)
    line.settle(2, v.s.pos, v.s.q)
    rows = []
    # The gauge reads the largest tension within a tick; ``pull`` is the force on the vehicle over the whole tick.
    pull = []
    for i in range(1000):
        w.current.step_gust(DT)
        v.current_ned = w.current_at(v.s.pos)
        wrench = line.step(DT, i * DT, v.s.pos, v.s.q, v.world_velocity())
        v.step(DT, np.zeros_like(v.s.thrust), wrench)
        rows.append(((i + 1) * DT, line.tension_rov, np.hypot(v.s.pos[0] - 4, v.s.pos[1])))
        pull.append(np.linalg.norm(wrench[:3]))
    if line.broken:
        raise ValueError("cable broke")
    data = np.asarray(rows)
    return trace(f"cable_{length}m_{current}ms", ("time_s", "gland_N", "drift_m"), rows,
                 peak_N=max(data[:, 1]), mean_N=data[:, 1].mean(), pull_mean_N=np.mean(pull), drift_m=data[-1, 2])


def impact(speed):
    """Unpowered head-on hit of a 0.4 m steel pile through the swept hull contact (PD #151).

    Incident energy is read before the first step that touches, rebound and loss after the first
    step that is clear again. contact_N is the step's normal impulse over the step length.
    """
    v = hull()
    w = World()
    w.obstacles = [Cylinder("pile", (1, 0, 0), (1, 0, 30), .4)]
    contact = HullContact(v)
    v.s.vel[0] = speed
    s = v.s
    zeros = np.zeros_like(s.thrust)
    incident = None
    rebound = None
    rows = []
    for i in range(200):
        start, q0 = s.pos.copy(), s.q.copy()
        energy = kinetic(v)
        v.step(DT, zeros, hull_contact=True)
        contact.resolve(w, v, start, q0, DT, (i + 1) * DT, "bench")
        if contact.active and incident is None:
            incident = energy
        if incident is not None and rebound is None and not contact.active:
            rebound = -v.world_velocity()[0]
            loss = 1 - kinetic(v) / incident
        rows.append(((i + 1) * DT, v.world_velocity()[0], kinetic(v), contact.impulse_ns / DT))
    if rebound is None or rebound <= 0:
        raise ValueError("no completed rebound")
    return trace(f"pile_{speed}ms", ("time_s", "north_m_s", "kinetic_J", "contact_N"), rows,
                 rebound_m_s=rebound, loss_fraction=loss)


def stability():
    v = hull()
    v.s.vel[0] = 1.5
    v.p.net_buoyancy = 0  # unforced horizontal coast; no gravitational work
    rows = []
    energy0 = kinetic(v)
    last = energy0
    growth = 0.
    zeros = np.zeros_like(v.s.thrust)
    with np.errstate(over="raise", invalid="raise", divide="raise"):
        for i in range(60000):
            v.step(DT, zeros)
            state = v.s
            if not np.isfinite(np.r_[state.pos, state.q, state.vel, state.omega, state.accel, state.thrust]).all():
                raise ValueError(f"non-finite state at step {i}")
            energy = kinetic(v)
            growth = max(growth, energy - last)
            last = energy
            rows.append(((i + 1) * DT, energy, state.pos[0]))
    return trace("stability", ("time_s", "kinetic_J", "north_m"), rows, max_gain_J=growth,
                 residual_fraction=last / energy0, distance_m=state.pos[0])


# The bench flies the same manoeuvre against the reviewed references, not the current scenery. open_water's
# layout is pinned as it was when the references were taken (PB, #150): no obstacles, one school of 12 at
# each checkpoint, launch at (0, 0, 2) heading north on 30 m of tether. Scene dressing added to the live
# scenario later (a mooring, more fish) changes the cable's contact and the random draws, and the coupled
# case is chaotic in layout, so it would move the references without any physics change
# (docs/physics/bench.md, pinned scene). live_open_water() flies the scenario as shipped.
PINNED_OPEN_WATER = {
    "obstacles": (),
    "fish_schools": ((9, 0, 4), (17, 5, 5), (10, 11, 5), (1, 6, 4)),
    "school_count": 12,
    "start_pos": (0, 0, 2),
    "start_heading_deg": 0,
    "tether_length": 30.0,
}


def pinned_open_water_scenario():
    """Build the live open_water scenario with the bench's pinned layout."""
    live = scenarios.open_water()
    pin = PINNED_OPEN_WATER
    schools = [{"home": home, "count": pin["school_count"]} for home in pin["fish_schools"]]
    return replace(live, obstacles=list(pin["obstacles"]), fish_schools=schools, start_pos=pin["start_pos"],
                   start_heading_deg=pin["start_heading_deg"], tether_length=pin["tether_length"])


def benchmark_simulator(scenario_factory=None, *, support_vessel=None):
    # The recorded tank/RC comparisons pin the upper end. Live sites use their normal deployment.
    if scenario_factory is not None and support_vessel is None:
        support_vessel = False
    if scenario_factory is None:
        return Simulator(seed=SEED, sensor_config=SensorConfig(ideal=False), support_vessel=support_vessel)
    # Simulator loads scenarios by key, so the pinned factory stands in for open_water while it is built.
    live = scenarios.LIBRARY["open_water"]
    scenarios.LIBRARY["open_water"] = scenario_factory
    try:
        return Simulator(seed=SEED, sensor_config=SensorConfig(ideal=False), support_vessel=support_vessel)
    finally:
        scenarios.LIBRARY["open_water"] = live


def open_water(pinned=True):
    sim = benchmark_simulator(pinned_open_water_scenario if pinned else None)
    sim.apply_viewer_rc({"rc_lock": 0, "keep_depth": 1, "assist": 2})
    return sim


def live_open_water():
    """open_water as shipped, scene dressing included. Not banded; see coupled_run()."""
    return open_water(pinned=False)


def coupled_run(sim, steps=60000):
    """Fly the coupled thrust-and-hold cycle; raise on a non-finite or invalid state."""
    rows = np.empty((steps, 5))
    with np.errstate(over="raise", invalid="raise", divide="raise"):
        for i, row in enumerate(rows):
            # Four seconds of thrust alternating with six seconds holding in current.
            if i % 1000 in (0, 400):
                channel = 1600 if i % 2000 < 1000 else 1400
                sim.apply_viewer_rc({"right_ud": channel if i % 1000 == 0 else 1500}, partial=True)
            sim.step()
            s = sim.vehicle.s
            cable = sim.tether
            if not (np.isfinite(cable.x).all() and np.isfinite(cable.v).all() and
                    np.isfinite(np.r_[s.pos, s.vel, s.omega, s.accel, s.q, s.thrust]).all()):
                raise ValueError(f"non-finite coupled state at step {i}")
            if cable.broken or abs(np.linalg.norm(s.q) - 1) > 1e-8:
                raise ValueError(f"invalid coupled state at step {i}")
            row[:] = ((i + 1) * DT, kinetic(sim.vehicle), s.pos[2], np.linalg.norm(s.pos[:2]), cable.tension_rov)
    return rows


def coupled_stability():
    rows = coupled_run(open_water())
    # Hull energy and gland tension are compared through window statistics, not point by point:
    # after about 8 s the tether-and-hold loop amplifies floating-point order differences between
    # BLAS kernels into tension spikes at different ticks (docs/physics/bench.md, cross-CPU table).
    kinetic_j = rows[:, 1]
    gland_n = rows[:, 4]
    # The whole-run tension peak and its time are not used: several late snap spikes are within a few
    # percent of each other and their heights depend on that amplified rounding, so the maximum jumps
    # between them. The peaks of the first forward and the first reverse thrust cycle differ by nothing and by
    # 0.3 % between kernels (bench.md, "張力統計改版" and "飛行模型與纜線換版").
    forward = gland_n[:SNAP_CYCLE]
    reverse = gland_n[SNAP_CYCLE:2 * SNAP_CYCLE]
    # The RMS is taken over one-second means. Now and then the vehicle uses up the slack beside it and the last
    # piece pulls 3 to 5 N for about three ticks. How high depends on rounding, and those few ticks move the RMS of
    # the raw reading by 0.9 % between BLAS kernels, too much for a 5 % band.
    seconds = gland_n.reshape(-1, round(1 / DT)).mean(axis=1)
    return trace("coupled_stability", ("time_s", "hull_kinetic_J", "depth_m", "excursion_m", "gland_N"),
                 rows, peak_J=max(kinetic_j), mean_J=float(np.mean(kinetic_j)),
                 max_excursion_m=max(rows[:, 3]), rms_excursion_m=float(np.sqrt(np.mean(rows[:, 3] ** 2))),
                 mean_N=float(np.mean(gland_n)), rms_1s_N=float(np.sqrt(np.mean(seconds ** 2))),
                 snap_fwd_N=float(np.max(forward)), snap_fwd_time_s=float(rows[np.argmax(forward), 0]),
                 snap_rev_N=float(np.max(reverse)))


def full_speed():
    """Hold full surge for 60 s and record pitch excursion and yaw rate.

    pitch_amp_deg is the maximum absolute pitch. yaw_rate is the maximum
    absolute yaw rate. Both must stay under PITCH_LIMIT_DEG and YAW_RATE_LIMIT.
    The limits are spec values and are not widened.
    """
    vehicle = hull()
    motors = vehicle.allocate(np.eye(6)[0])
    count = int(round(FULL_SPEED_S / DT))
    rows = np.empty((count, 4))
    with np.errstate(over="raise", invalid="raise", divide="raise"):
        for index in range(count):
            vehicle.step(DT, motors)
            state = vehicle.s
            if not np.isfinite(np.r_[state.pos, state.q, state.vel, state.omega]).all():
                raise ValueError(f"non-finite full-speed state at step {index}")
            rows[index, 0] = (index + 1) * DT
            rows[index, 1] = vehicle.euler[1]
            rows[index, 2] = state.omega[2]
            rows[index, 3] = state.vel[0]
    pitch_amp_deg = float(np.degrees(np.max(np.abs(rows[:, 1]))))
    yaw_rate = float(np.max(np.abs(rows[:, 2])))
    return trace(
        "full_speed",
        ("time_s", "pitch_rad", "yaw_rate_rad_s", "surge_m_s"),
        rows,
        pitch_amp_deg=pitch_amp_deg,
        yaw_rate=yaw_rate,
    )


def timing():
    sim = open_water()
    for _ in range(100):
        sim.step()
    rows = []
    for i in range(500):
        wall = perf_counter_ns()
        cpu = thread_time_ns()
        sim.step()
        rows.append(((i + 1) * DT, (thread_time_ns() - cpu) / 1e6, (perf_counter_ns() - wall) / 1e6))
    return trace("timing", ("time_s", "thread_ms", "wall_ms"), rows,
                 mean_cpu_ms=np.mean(np.asarray(rows)[:, 1]))


def cases():
    yield from steps()
    yield turning()
    for name in ("depth", "heading", "station"):
        yield controlled(name)
    yield bollard()
    for length in (6, 10):
        for current in (.25, .5):
            yield cable(length, current)
    for speed in (.6, 1.2):
        yield impact(speed)
    yield stability()
    yield coupled_stability()
    yield full_speed()
    yield timing()
