"""The vehicle's own hull as its cable sees it.

The cable is clamped on the hull, so a slack loop falls across it and a pull from ahead or below bends over its edge.
Without contact the cable passed through the vehicle, and the pull always acted at the clamp. Here the hull is the
same rounded slab that ``hull_contact.HullContact`` covers with balls. ``_cable_accel._own_hull`` keeps the cable
outside it in every substep and adds up the push on the vehicle, which acts where the cable lies rather than at the
clamp. That holds for any part of the cable: a vehicle that climbs into a slack loop meets it ten metres along.

Water next to the hull moves with it. The drag of a cable lying there is part of the hull's own drag, so the current
that the cable feels fades out towards the surface (``shelter``).
"""
from __future__ import annotations

import math

import numpy as np

from ._cable_accel import (HULL_CENTRE, HULL_FIRST_NODE, HULL_FORWARD, HULL_GLAND_RADIUS, HULL_HALF_LENGTH,
                           HULL_HALF_WIDTH, HULL_RADIUS, HULL_REACH, HULL_RIGHT, HULL_SIZE, HULL_SPIN, HULL_VELOCITY,
                           njit)

NEAR_M = 0.12               # a tick checks every point that starts this close to the hull
STRETCHED = 1.02            # no piece is longer than this many times its rest length
CLEAR = np.empty(0)         # what the solver gets when nothing is near


def hull_slab(definition) -> tuple[float, float, float]:
    """(half length, half width, rounding radius) of a vehicle, the two pontoons of ``HullContact`` as one slab."""
    half_length = max(abs(centre[0]) for centre in definition.hull_centres)
    return half_length, 0.52 * definition.hull_radius, 0.78 * definition.hull_radius


def _apart(x, i, position, axes, half_length, half_width):
    """Distance (m) of piece ``i`` from the flat core of the hull: perpendiculars dropped back and forth, from the
    middle of the piece."""
    start = np.zeros(3)
    step = np.zeros(3)
    square = 0.0
    for k in range(3):
        for axis in range(3):
            start[k] += (x[i, axis] - position[axis]) * axes[axis, k]
            step[k] += (x[i + 1, axis] - x[i, axis]) * axes[axis, k]
        square += step[k] ** 2
    s = 0.5
    away = 0.0
    for _ in range(4):
        away = 0.0
        ahead = 0.0
        for k in range(3):
            half = half_length if k == 0 else (half_width if k == 1 else 0.0)
            place = start[k] + s * step[k]
            core = min(max(place, -half), half)
            away += (place - core) ** 2
            ahead += (core - start[k]) * step[k]
        s = min(max(ahead / max(square, 1e-12), 0.0), 1.0)
    return math.sqrt(away)


apart = _apart if njit is None else njit(cache=True)(_apart)


def _describe(x, l0, position, axes, velocity, spin, half_length, half_width, radius, gland_radius, margin, out):
    """Fill the solver's hull description. False when no part of the cable is within ``margin`` metres of the hull.

    The solver looks at the cable from the farthest near piece to the clamp. Without a limit along the cable, a slack
    loop that the vehicle climbs into cannot pass through it."""
    n = len(l0)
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
    limit = radius + margin
    around = math.sqrt(half_length ** 2 + half_width ** 2) + limit
    for i in range(n):
        square = 0.0
        for axis in range(3):
            square += (x[i, axis] - position[axis]) ** 2
        if square > (around + STRETCHED * l0[i]) ** 2:
            continue
        if apart(x, i, position, axes, half_length, half_width) <= limit:
            out[HULL_FIRST_NODE] = i
            return True
    return False


def _shelter(x, hull, reach, water):
    """Let the ``water`` (N, 3) at nodes near the hull move along with it: fully at the surface, not at all beyond
    ``reach`` metres."""
    for i in range(int(hull[HULL_FIRST_NODE]), len(x)):
        along = 0.0
        beside = 0.0
        square = 0.0
        for axis in range(3):
            arm = x[i, axis] - hull[HULL_CENTRE + axis]
            along += arm * hull[HULL_FORWARD + axis]
            beside += arm * hull[HULL_RIGHT + axis]
            square += arm ** 2
        above = square - along ** 2 - beside ** 2
        away = math.sqrt(max(above, 0.0) + max(abs(along) - hull[HULL_HALF_LENGTH], 0.0) ** 2
                         + max(abs(beside) - hull[HULL_HALF_WIDTH], 0.0) ** 2) - hull[HULL_RADIUS]
        carried = 1.0 - min(max(away / reach, 0.0), 1.0)
        for axis in range(3):
            after, last = (axis + 1) % 3, (axis + 2) % 3
            surface = hull[HULL_VELOCITY + axis] \
                + hull[HULL_SPIN + after] * (x[i, last] - hull[HULL_CENTRE + last]) \
                - hull[HULL_SPIN + last] * (x[i, after] - hull[HULL_CENTRE + after])
            water[i, axis] += carried * (surface - water[i, axis])


describe = _describe if njit is None else njit(cache=True)(_describe)
carry_water = _shelter if njit is None else njit(cache=True)(_shelter)


class OwnHull:
    def __init__(self, slab: tuple[float, float, float], gland_body, shelter_m: float):
        """``shelter_m``: distance from the hull (m) at which the cable feels the full current again."""
        self.half_length, self.half_width, self.radius = slab
        self.shelter_m = shelter_m
        limit = np.array([self.half_length, self.half_width, 0.0])
        gland = np.asarray(gland_body, float)
        self.edge_m = float(np.linalg.norm(np.abs(gland[:2]) + limit[:2])) + 0.5 * math.pi * self.radius
        self.gland_radius = min(float(np.linalg.norm(gland - np.clip(gland, -limit, limit))), self.radius)

    def grading(self, segment_rad: float) -> tuple[float, float]:
        """(length of the pieces that can bend over the hull's edge, metres of cable that can lie on the hull).

        ``segment_rad``: turn that one piece may span on the rounded edge."""
        return segment_rad * self.radius, self.edge_m

    def prepare(self, x, l0, position, axes, velocity, spin) -> np.ndarray:
        """Hull description for the solver at the start of a tick, or ``CLEAR`` when no cable is near it.

        ``axes``: columns are the body axes in NED. ``velocity`` and ``spin`` are NED."""
        out = np.zeros(HULL_SIZE)
        if describe(x, l0, position, axes, velocity, spin, self.half_length, self.half_width, self.radius,
                    self.gland_radius, max(NEAR_M, self.shelter_m), out):
            return out
        return CLEAR

    def shelter(self, x, hull, water) -> np.ndarray:
        """Water velocity at the nodes with the hull's own water taken into account (a copy)."""
        water = np.array(water)
        carry_water(x, hull, self.shelter_m, water)
        return water
