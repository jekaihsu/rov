"""Compiled twins of the two array routines that every vehicle runs on every tick.

Six motors and six hull stations are too few for NumPy: each call costs more than its arithmetic. ``physics.py``
keeps the NumPy formulas as the reference (``uneven_flow_reference``, ``flow_factor_reference``) and uses them when
Numba is missing. These loops repeat the same arithmetic; only the order of the sums inside a matrix product may
differ, so both agree to round-off (``tests/test_vehicle_accel.py``). Fast-math is off. ``out`` is written in place.
"""
import math

try:
    from numba import njit
except ImportError:
    njit = None


def _uneven_flow(points, flows, current, rotation, velocity, omega, linear, quadratic, astern, oblique, out):
    """``Vehicle.uneven_flow_reference``: force and moment in ``out``. ``astern`` is the surge coefficient astern."""
    out[:] = 0.0
    count = points.shape[0]
    for i in range(count):
        x, y, z = points[i, 0], points[i, 1], points[i, 2]
        north, east, down = flows[i, 0] - current[0], flows[i, 1] - current[1], flows[i, 2] - current[2]
        # The water at this station moves past the mean flow by ``extra``; the station itself moves at ``own``.
        extra_x = north * rotation[0, 0] + east * rotation[1, 0] + down * rotation[2, 0]
        extra_y = north * rotation[0, 1] + east * rotation[1, 1] + down * rotation[2, 1]
        extra_z = north * rotation[0, 2] + east * rotation[1, 2] + down * rotation[2, 2]
        own_x = velocity[0] + (omega[1] * z - omega[2] * y)
        own_y = velocity[1] + (omega[2] * x - omega[0] * z)
        own_z = velocity[2] + (omega[0] * y - omega[1] * x)
        met_x, met_y, met_z = own_x - extra_x, own_y - extra_y, own_z - extra_z
        whole_own = oblique * math.sqrt(own_x * own_x + own_y * own_y + own_z * own_z)
        whole_met = oblique * math.sqrt(met_x * met_x + met_y * met_y + met_z * met_z)
        rest = 1.0 - oblique
        drag_own = (astern if own_x < 0.0 else quadratic[0]) * own_x * (whole_own + rest * abs(own_x))
        drag_met = (astern if met_x < 0.0 else quadratic[0]) * met_x * (whole_met + rest * abs(met_x))
        fx = (linear[0] * extra_x + (drag_own - drag_met)) / count
        fy = (linear[1] * extra_y + (quadratic[1] * own_y * (whole_own + rest * abs(own_y))
                                     - quadratic[1] * met_y * (whole_met + rest * abs(met_y)))) / count
        fz = (linear[2] * extra_z + (quadratic[2] * own_z * (whole_own + rest * abs(own_z))
                                     - quadratic[2] * met_z * (whole_met + rest * abs(met_z)))) / count
        out[0] += fx
        out[1] += fy
        out[2] += fz
        out[3] += y * fz - z * fy
        out[4] += z * fx - x * fz
        out[5] += x * fy - y * fx


def _flow_factor(axes, arms, velocity, omega, hub_flow, current, rotation, shaft, rated, bore, kt_slope, hull_loss,
                 wake_loss, forward_wake, reverse_wake, immersion, out):
    """``Vehicle.flow_factor_reference``. ``hub_flow`` and ``immersion`` have no rows when they do not apply."""
    count = shaft.shape[0]
    local, partly = hub_flow.shape[0] > 0, immersion.shape[0] > 0
    for i in range(count):
        ax, ay, az = axes[i, 0], axes[i, 1], axes[i, 2]
        inflow = ax * velocity[0] + ay * velocity[1] + az * velocity[2]
        inflow += arms[i, 0] * omega[0] + arms[i, 1] * omega[1] + arms[i, 2] * omega[2]
        if local:
            north, east, down = hub_flow[i, 0] - current[0], hub_flow[i, 1] - current[1], hub_flow[i, 2] - current[2]
            inflow -= (ax * (north * rotation[0, 0] + east * rotation[1, 0] + down * rotation[2, 0])
                       + ay * (north * rotation[0, 1] + east * rotation[1, 1] + down * rotation[2, 1])
                       + az * (north * rotation[0, 2] + east * rotation[1, 2] + down * rotation[2, 2]))
        turning = shaft[i]
        side = 1.0 if turning > 0.0 else (-1.0 if turning < 0.0 else 0.0)
        advance = side * inflow / (max(abs(turning), 1e-12) * rated[i] * bore[i])
        wake = 0.0
        for j in range(count):
            source = shaft[j] * math.sqrt(immersion[j]) if partly else shaft[j]
            if source > 0.0:
                wake += forward_wake[i, j] * source
            elif source < 0.0:
                wake -= reverse_wake[i, j] * source
        gain = min(max(1.0 - kt_slope * max(advance, 0.0), 0.0), 1.0)
        out[i] = gain * max(0.0, 1.0 - (hull_loss + wake_loss * wake))


uneven_flow = flow_factor = None
if njit is not None:
    uneven_flow = njit(cache=True)(_uneven_flow)
    flow_factor = njit(cache=True)(_flow_factor)
