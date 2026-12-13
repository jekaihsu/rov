"""Repeatable PH1 component experiments and a piloted wet pickup using the live simulator.

From simulator/: python -m tools.physics_bench.vehicle_trials
All stations, currents and objects are controlled numerical fixtures. No sea-trial observations.
"""
import json

import numpy as np

from qysim.engine import Simulator, hull_flow_points
from qysim.operations import arm_points
from qysim.physics import Vehicle, q_rot
from qysim.trim import RHO_FRESH, RHO_REF, assemble, equipment_parts

DT = .01


def wet_inertia():
    vehicle = Vehicle()
    vehicle.s.pos[2] = 10.
    tool = equipment_parts(('gripper',))
    vehicle.trim_load = assemble(vehicle.p, RHO_REF, tool, 'keel')
    vehicle.step(1e-7, np.zeros_like(vehicle.shaft), np.array([0., 0., 0., 0., 1., 0.]))
    return {
        'pitch_inertia_kg_m2': float(vehicle.mass_matrix[4, 4]),
        'pitch_accel_rad_s2': float(vehicle.s.omega[1] / 1e-7),
    }


def cross_flow():
    vehicle = Vehicle()
    vehicle.s.pos[2] = 10.
    points = hull_flow_points(vehicle.definition)
    flows = np.zeros_like(points)
    flows[:2, 1] = [.65, -.65]
    vehicle.current_points = points, flows
    vehicle.step(1e-7, np.zeros_like(vehicle.shaft))
    return float(vehicle.mass_matrix[5, 5] * vehicle.s.omega[2] / 1e-7)


def thrust_test(density, jet):
    sim = Simulator('open_water', seed=42)
    vehicle = sim.vehicle
    vehicle.s.pos[2] = 10.
    vehicle.trim_load = assemble(vehicle.p, density, (), 'keel')
    hub = vehicle.s.pos + q_rot(vehicle.s.q, vehicle.disks[-1])

    def local_flow(points, time):
        water = np.zeros_like(points)
        inside = np.linalg.norm(points - hub, axis=1) < .025
        water[inside] = -jet * q_rot(vehicle.s.q, vehicle.axes[-1])
        return water

    sim.world.current_at_many = local_flow
    vehicle.current_ned = sim._sample_flow(vehicle.s)
    vehicle.shaft[-1] = 1.
    vehicle.step(DT, vehicle.shaft.copy())
    return float(vehicle.s.thrust[-1])


def wet_pickup():
    """Seed a sample in closed jaws, slew the arm, open and let the shared world step it."""
    sim = Simulator('open_water', seed=42, model_id='falcon')
    vehicle = sim.vehicle
    arm = sim.operations
    point = arm_points(arm.joints)[-1]
    position = vehicle.s.pos + q_rot(vehicle.s.q, point)
    item = dict(id='sample', label='sample', mass=4., buoyancy_kg=3.5, radius=.12, held_by=None,
                pos=position, vel=np.zeros(3))
    sim.world.work_objects = {'sample': item}
    arm.grip = arm.grip_target = 0.
    sim.apply_viewer_rc({'rc_lock': 0, 'keep_depth': 1, 'assist': 0})
    yaw_inertia = vehicle.mass_matrix[5, 5]
    sim.step()
    if arm.held != 'sample':
        raise RuntimeError('No sample captured')
    extra_inertia = float(vehicle.mass_matrix[5, 5] - yaw_inertia)
    arm.command({'action': 'arm', 'joints': [60., -15., 30., -15.], 'grip': 0.})
    max_gap = 0.
    release = None
    for tick in range(250):
        if tick == 50:
            arm.command({'action': 'arm', 'grip': 1.})
        sim.step()
        tip = vehicle.s.pos + q_rot(vehicle.s.q, arm_points(arm.joints)[-1])
        if arm.held:
            max_gap = max(max_gap, float(np.linalg.norm(item['pos'] - tip)))
        elif release is None:
            relative = item['vel'] - vehicle.world_velocity()
            release = {'time_s': sim.t, 'relative_speed_m_s': float(np.linalg.norm(relative))}
        if sim.tether.broken or not np.isfinite(item['pos']).all():
            raise RuntimeError('Invalid pickup trajectory')
    if release is None or release['time_s'] < 1. or arm.held or item['held_by']:
        raise RuntimeError('Unexpected release timing')
    return {'extra_yaw_inertia_kg_m2': extra_inertia, 'max_hold_gap_m': max_gap,
            'release': release, 'final_depth_m': float(item['pos'][2])}


def run():
    return {
        'grabber': wet_inertia(),
        'jet_yaw_moment_nm': cross_flow(),
        'salt_thrust_n': thrust_test(RHO_REF, 0.),
        'fresh_thrust_n': thrust_test(RHO_FRESH, 0.),
        'local_inflow_thrust_n': thrust_test(RHO_REF, 1.2),
        'pickup': wet_pickup(),
    }


if __name__ == '__main__':
    print(json.dumps(run(), allow_nan=False, indent=2))
