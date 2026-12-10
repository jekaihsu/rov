"""Measure complete vehicle contact steps at representative surfaces (fixed inputs, warmed geometry).

Impact cases restart every sample from the same clear pose, so every sample is a new onset.
Sustained cases keep one vehicle pressed on a surface (resting on the bed, scraping a wall or a
ship side) as in normal piloting. CPU time is the calling thread's; wall time also includes
scheduling and GC pauses, which are listed separately (count, then generation:ms of the longest).
``--legacy`` times World.vehicle_contact (the penalty wrench used before PD) for the same poses, so
the same file can be copied into an older checkout and run there.
"""
import argparse
import gc
from pathlib import Path
import sys
import time

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from qysim import scenarios
from qysim.physics import Vehicle, q_from_axis_angle, q_matrix, q_mul
from qysim.world import ShipHull, World


class GcWatch:
    """Record the generation and duration of every garbage collection while installed."""

    def __init__(self):
        self.pauses = []
        self.started = 0

    def __call__(self, phase, info):
        if phase == "start":
            self.started = time.perf_counter_ns()
        else:
            self.pauses.append((info["generation"], (time.perf_counter_ns() - self.started) / 1e6))


def build(site):
    sc = scenarios.build(site, 7)
    world = World(sc.seabed_depth)
    world.obstacles = sc.obstacles
    world.configure_habitat(sc.biome, 7, keep_clear=[sc.start_pos, sc.spool_pos])
    world.configure_silt(scenarios.silt_seabed_type(sc.biome, sc.seabed_type), sc.bnl_height_m, sc.bnl_mg_l)
    return world


def make_step(world, vehicle, legacy):
    """Return (step(start, q0, t), hull) resolving the motion that already moved the vehicle."""
    if legacy:
        spheres = [(centre, vehicle.definition.hull_radius) for centre in vehicle.definition.hull_centres]

        def legacy_step(start, q0, t):
            s = vehicle.s
            world.vehicle_contact(t, s.pos, s.q, s.vel, s.omega, vehicle_id="bench", hull_spheres=spheres)
        return legacy_step, None
    from qysim.hull_contact import HullContact
    hull = HullContact(vehicle)

    def swept_step(start, q0, t):
        hull.resolve(world, vehicle, start, q0, .01, t, "bench")
    return swept_step, hull


def sample(step, prepare, samples):
    """Time ``samples`` calls after 20 warm-up calls. Returns (cpu ms, wall ms, gc pauses)."""
    for i in range(20):
        step(*prepare(i))
    gc.collect()
    watch = GcWatch()
    gc.callbacks.append(watch)
    cpu, wall = [], []
    try:
        for i in range(samples):
            args = prepare(20 + i)
            before, before_cpu = time.perf_counter_ns(), time.thread_time_ns()
            step(*args)
            cpu.append((time.thread_time_ns() - before_cpu) / 1e6)
            wall.append((time.perf_counter_ns() - before) / 1e6)
    finally:
        gc.callbacks.remove(watch)
    return np.array(cpu), np.array(wall), watch.pauses


def impact(site, start, end, legacy, samples):
    world = build(site)
    vehicle = Vehicle()
    step, hull = make_step(world, vehicle, legacy)

    def prepare(i):
        vehicle.s.pos = end.copy()
        vehicle.s.vel = (end - start) / .01
        vehicle.s.omega.fill(0.)
        if hull is not None:
            hull.active.clear()
            hull.last_touch.clear()
        return start, vehicle.s.q, i * .01
    return sample(step, prepare, samples)


def sustained(site, pos, velocity_world, yaw_rate, legacy, samples):
    """Keep moving at ``velocity_world`` (NED m/s) with a yaw rate, pressed on a surface."""
    world = build(site)
    vehicle = Vehicle()
    vehicle.s.pos = np.asarray(pos, float)
    step, _hull = make_step(world, vehicle, legacy)
    velocity = np.asarray(velocity_world, float)

    def prepare(i):
        s = vehicle.s
        start, q0 = s.pos.copy(), s.q.copy()
        s.omega[:] = (0., 0., yaw_rate)
        s.q = q_mul(q0, q_from_axis_angle(s.omega, abs(yaw_rate) * .01))
        s.vel = velocity @ q_matrix(s.q)
        s.pos = start + velocity * .01
        return start, q0, i * .01
    return sample(step, prepare, samples)


def cases():
    ship = next(o for o in scenarios.build("hull_inspection", 7).obstacles if isinstance(o, ShipHull))
    side = ship.hp["beam"] / 2
    wreck = scenarios.build("korean_castle", 7).obstacles[0]
    jacket = scenarios.build("jacket_inspection", 7).obstacles[0]
    pool = scenarios.build("tutorial_pool", 7)
    middle = (np.array(jacket.p0) + jacket.p1) / 2
    yield "impact", "open_water", ((0, 0, 4), (.01, 0, 4))
    yield "impact", "tutorial_pool", ((11.55, 0, 4), (11.60, 0, 4))
    yield "impact", "jacket_inspection", (middle - [1.06, 0., 0.], middle - [.99, 0., 0.])
    yield "impact", "aquaculture_pen", ((5.56, 1., 4.), (5.66, 1., 4.))
    yield "impact", "hull_inspection", (ship.world_point((0, side + .35, 2)), ship.world_point((0, side + .25, 2)))
    yield "impact", "korean_castle", (wreck.world_point((75, -9.9, 6)), wreck.world_point((75, -9.6, 6)))
    # Deliberately invalid initial pose below the floor inside the pile: embedded recovery.
    yield "embedded", "jacket_inspection", (jacket.p1, jacket.p1)
    # Sustained contact: slow descent onto the pool floor, scrape along the north wall while
    # turning, and slide along the ship's parallel midbody.
    yield "rest_bed", "tutorial_pool", ((2., -1.7, pool.seabed_depth - .19), (0., 0., .05), 0.)
    yield "scrape_wall", "tutorial_pool", ((11.53, -3., 4.), (.03, .5, 0.), .3)
    along, into = ship.R[:, 0], -ship.R[:, 1]
    yield "scrape_hull", "hull_inspection", (ship.world_point((0, side + .295, 2)), .5 * along + .03 * into, 0.)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--legacy", action="store_true", help="time World.vehicle_contact instead of HullContact")
    parser.add_argument("--samples", type=int, default=300)
    args = parser.parse_args()
    print("kind         site               cpu mean  cpu p95  cpu max  wall p95  wall max  gc count gen:max ms")
    for kind, site, spec in cases():
        if kind in ("impact", "embedded"):
            start, end = spec
            cpu, wall, pauses = impact(site, np.asarray(start, float), np.asarray(end, float),
                                       args.legacy, args.samples)
        else:
            pos, velocity, yaw = spec
            cpu, wall, pauses = sustained(site, pos, velocity, yaw, args.legacy, args.samples)
        longest = max(pauses, key=lambda pause: pause[1], default=None)
        gcs = f"{len(pauses)} {longest[0]}:{longest[1]:.1f}" if longest else "0"
        print(f"{kind:12} {site:18} {cpu.mean():8.3f} {np.percentile(cpu, 95):8.3f} {cpu.max():8.3f} "
              f"{np.percentile(wall, 95):9.3f} {wall.max():9.3f}  {gcs}")


if __name__ == "__main__":
    main()
