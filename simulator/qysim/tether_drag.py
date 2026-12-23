"""How the cable's cross-flow drag coefficient changes with speed and with strumming.

The solver's ``cd_normal`` is one number. Two published effects are put on top of it here, as a factor per node that
is worked out once per tick (docs/reference/tether-improvement.md gives the sources and what is assumed):

Reynolds number
    A smooth cylinder's drag coefficient follows about 1 + 10 Re^(-2/3) up to Re 2e5 (White, Viscous Fluid Flow).
    The factor is that curve divided by its value at ``REFERENCE_RE``, so ``cd_normal`` keeps its meaning at the
    speeds where it was fitted. It only matters below some 5 cm/s, where it adds damping to a nearly still cable.

Strumming
    Vortices shed at f = St U / D shake a taut cable across the flow, and a shaking cable drags more. For the whole
    cable the mean drag grows by 1 + 1.043 (2 y / D)^0.65 with the rms amplitude y (Vandiver 1983, as quoted by
    Jhingran, Jaiswal and Vandiver, OMAE2008-57803). How far it shakes depends on how alike the flow is along the
    cable (Vandiver's shear fraction):

    * even flow: the whole cable locks on to one mode and reaches about half a diameter rms (Castine tidal tests,
      drag coefficient 2.4-3.2)
    * sheared or turbulent flow: waves of many modes run along the cable and spoil the lock-on. Long cables off
      St. Croix then showed a drag coefficient of about 1.5 where a still cylinder has 1.2

    A slack cable has about ten times the damping of a taut one (Ramberg and Griffin 1977, in the review used here)
    and hardly shakes. Strumming takes some ten shedding cycles to build up and stops when the flow lets go.

None of this has been measured on the X1's cable. Every number is in ``X1_TETHER_PARAMETERS`` as an estimate.
"""
from __future__ import annotations

import math

import numpy as np

from ._cable_accel import njit

VISCOSITY = 1.19e-6            # sea water at about 14 degC, m2/s
STROUHAL = 0.2
REFERENCE_RE = 2000.0          # about 0.25 m/s on a 9.5 mm cable
CREEP_SPEED = 1e-3             # below this the drag is too small to matter; keeps Re^(-2/3) finite


def reynolds_factor(speed: float, diameter: float) -> float:
    """Drag coefficient at ``speed`` across the cable, relative to the reference speed."""
    re = max(speed, CREEP_SPEED) * diameter / VISCOSITY
    return (1.0 + 10.0 * re ** (-2.0 / 3.0)) / (1.0 + 10.0 * REFERENCE_RE ** (-2.0 / 3.0))


def strumming_factor(rms_over_diameter: float) -> float:
    """Mean drag of a cable shaking with that rms amplitude, relative to a still one."""
    return 1.0 + 1.043 * (2.0 * max(rms_over_diameter, 0.0)) ** 0.65


def _drag_factors(x, v, water, tension, ms, ma, lw, dt, diameter, shaken, even, uneven, taut_low, taut_high,
                  even_shear, cycles, factor):
    """Fill ``factor`` for every node and advance ``shaken``, the rms amplitude in diameters.

    ``lw``: cable length per node; ``ms`` and ``ma``: its mass and added mass. ``taut``: how many times faster a
    shake runs along the cable than the water crosses it, sqrt(T / m) / U. Between ``taut_low`` and ``taut_high`` the
    cable goes from slack to taut."""
    n = len(tension)
    count = n + 1
    normal = np.empty(count)
    fastest = 0.0
    for j in range(count):
        left = max(0, j - 1)
        right = min(n, j + 1)
        tx = x[right, 0] - x[left, 0]
        ty = x[right, 1] - x[left, 1]
        tz = x[right, 2] - x[left, 2]
        scale = 1.0 / max(tx * tx + ty * ty + tz * tz, 1e-18)
        rx = water[j, 0] - v[j, 0]
        ry = water[j, 1] - v[j, 1]
        rz = water[j, 2] - v[j, 2]
        along = (rx * tx + ry * ty + rz * tz) * scale
        nx = rx - along * tx
        ny = ry - along * ty
        nz = rz - along * tz
        normal[j] = math.sqrt(nx * nx + ny * ny + nz * nz)
        fastest = max(fastest, normal[j])
    # Shear fraction over the part that can feed the shaking: the spread of the flow across the cable where it is
    # at least half the fastest, each node counting for its own length of cable.
    total = 0.0
    first = 0.0
    second = 0.0
    for j in range(count):
        if normal[j] < 0.5 * fastest or fastest <= 0.0:
            continue
        weight = lw[j]
        total += weight
        first += weight * normal[j]
        second += weight * normal[j] * normal[j]
    spread = 0.0
    if total > 0.0:
        mean = first / total
        spread = 2.0 * math.sqrt(max(second / total - mean * mean, 0.0)) / max(fastest, 1e-9)
    locked = min(max(1.5 - spread / even_shear, 0.0), 1.0)
    reach = uneven + (even - uneven) * locked
    reference = 1.0 + 10.0 * REFERENCE_RE ** (-2.0 / 3.0)
    for j in range(count):
        speed = max(normal[j], CREEP_SPEED)
        pull = 0.5 * (tension[max(j - 1, 0)] + tension[min(j, n - 1)])
        wave = math.sqrt(pull * lw[j] / (ms[j] + ma[j]))
        taut = min(max((wave / speed - taut_low) / (taut_high - taut_low), 0.0), 1.0)
        goal = reach * taut * taut * (3.0 - 2.0 * taut)
        rate = STROUHAL * speed / (diameter * cycles)
        shaken[j] += (goal - shaken[j]) * (1.0 - math.exp(-rate * dt))
        still = (1.0 + 10.0 * (speed * diameter / VISCOSITY) ** (-2.0 / 3.0)) / reference
        factor[j] = still * (1.0 + 1.043 * (2.0 * shaken[j]) ** 0.65) if shaken[j] > 0.0 else still
    return spread


drag_factors = _drag_factors if njit is None else njit(cache=True)(_drag_factors)


class CableDrag:
    """Strumming state of one cable, one value per node. ``Tether`` keeps it aligned when nodes change."""

    def __init__(self, params, count: int):
        self.p = params
        self.shaken = np.zeros(count)
        self.shear = 0.0

    def factors(self, x, v, water, tension, ms, ma, lw, dt: float) -> np.ndarray:
        """Factor on ``cd_normal`` for this tick."""
        p = self.p
        factor = np.empty(len(x))
        self.shear = drag_factors(x, v, water, tension, ms, ma, lw, dt, p.diameter, self.shaken, p.strum_even,
                                  p.strum_uneven, p.strum_taut_low, p.strum_taut_high, p.strum_even_shear,
                                  p.strum_cycles, factor)
        return factor
