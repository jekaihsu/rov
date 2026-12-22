"""The vehicle's own hull as its cable sees it.

The cable is clamped on the hull, so a slack loop falls across it and a pull from ahead or below bends over its edge.
Without contact the cable passed through the vehicle, and the pull always acted at the clamp. Here the hull is the
same rounded slab that ``hull_contact.HullContact`` covers with balls. ``_cable_accel._own_hull`` keeps the last
metres of cable outside it in every substep and adds up the push on the vehicle, which acts where the cable lies
rather than at the clamp.
"""
from __future__ import annotations

import numpy as np

from ._cable_accel import (HULL_CENTRE, HULL_FIRST_NODE, HULL_FORWARD, HULL_GLAND_RADIUS, HULL_HALF_LENGTH,
                           HULL_HALF_WIDTH, HULL_RADIUS, HULL_REACH, HULL_RIGHT, HULL_SIZE, HULL_SPIN, HULL_VELOCITY,
                           njit)

CABLE_REACH_M = 2.0         # cable this close to the clamp, measured along it, is checked against the hull
NEAR_M = 0.12               # a tick starts looking once a point is this close to the hull
CLEAR = np.empty(0)         # what the solver gets when nothing is near


def hull_slab(definition) -> tuple[float, float, float]:
    """(half length, half width, rounding radius) of a vehicle, the two pontoons of ``HullContact`` as one slab."""
    half_length = max(abs(centre[0]) for centre in definition.hull_centres)
    return half_length, 0.52 * definition.hull_radius, 0.78 * definition.hull_radius


def _describe(x, l0, position, axes, velocity, spin, half_length, half_width, radius, gland_radius, out):
    """Fill the solver's hull description. False when no node near the clamp, or middle of a piece, is close."""
    n = len(l0)
    first = n - 1
    walked = l0[first]
    while first > 0 and walked < CABLE_REACH_M:
        first -= 1
        walked += l0[first]
    limit = (radius + NEAR_M) ** 2
    near = False
    for point in range(2 * (n - first)):
        i = first + point // 2
        s = 0.5 * (point % 2)
        away = 0.0
        for k in range(3):
            along = 0.0
            for axis in range(3):
                along += ((1.0 - s) * x[i, axis] + s * x[i + 1, axis] - position[axis]) * axes[axis, k]
            half = half_length if k == 0 else (half_width if k == 1 else 0.0)
            away += (along - min(max(along, -half), half)) ** 2
        if away <= limit:
            near = True
            break
    if not near:
        return False
    for axis in range(3):
        out[HULL_CENTRE + axis] = position[axis]
        out[HULL_FORWARD + axis] = axes[axis, 0]
        out[HULL_RIGHT + axis] = axes[axis, 1]
        out[HULL_VELOCITY + axis] = velocity[axis]
        out[HULL_SPIN + axis] = spin[axis]
    out[HULL_HALF_LENGTH] = half_length
    out[HULL_HALF_WIDTH] = half_width
    out[HULL_RADIUS] = radius
    out[HULL_GLAND_RADIUS] = gland_radius
    out[HULL_REACH] = NEAR_M
    out[HULL_FIRST_NODE] = first
    return True


describe = _describe if njit is None else njit(cache=True)(_describe)


class OwnHull:
    def __init__(self, slab: tuple[float, float, float], gland_body):
        self.half_length, self.half_width, self.radius = slab
        limit = np.array([self.half_length, self.half_width, 0.0])
        gland = np.asarray(gland_body, float)
        self.gland_radius = min(float(np.linalg.norm(gland - np.clip(gland, -limit, limit))), self.radius)

    def prepare(self, x, l0, position, axes, velocity, spin) -> np.ndarray:
        """Hull description for the solver at the start of a tick, or ``CLEAR`` when no cable is near it.

        ``axes``: columns are the body axes in NED. ``velocity`` and ``spin`` are NED."""
        out = np.zeros(HULL_SIZE)
        if describe(x, l0, position, axes, velocity, spin, self.half_length, self.half_width, self.radius,
                    self.gland_radius, out):
            return out
        return CLEAR
