"""Irregular, directional sea: a fixed set of small Airy waves that together follow a wave spectrum.

    from .sea import IrregularSea
    CurrentProfile(..., wave=IrregularSea(significant_m=0.5, peak_s=6.0, direction_deg=75))

Same interface as ``flow.AiryWave``. The components have equal energy, so wave groups, crests from several directions
and occasional high waves follow by themselves. The orbital motion of each component dies out with its own depth.

    spectrum    JONSWAP; peak enhancement 2.1 as measured in the middle and northern Taiwan Strait
                (Zhang & Tzang 2023, Proc. EWTEC 15, paper 539)
    directions  cos^2s with s = 10 at the peak, for wind waves (Goda 2008, https://doi.org/10.2183/pjab/84.374)

A float that follows the water drifts along with the waves (Stokes drift), because it samples the orbital velocity on
its own path. The mean flow at a fixed point stays zero, so nothing is added for it.
"""
from __future__ import annotations

import functools
import math
from dataclasses import dataclass

import numpy as np

from .flow import wave_number
from ._flow_accel import sea_surface as _compiled_surface, sea_velocity as _compiled_sea, waterplane

COMPONENTS = 24
PEAKEDNESS = 2.1                 # JONSWAP gamma
SPREADING = 10.0                 # s at the spectral peak
LOWEST, HIGHEST = 0.6, 3.0       # part of the spectrum that is modelled, in peak frequencies
STILL = 12.0                     # orbital motion smaller than exp(-STILL) of that at the surface counts as zero
LEVELS = 256                     # depths at which the orbital speeds are tabulated, closest together at the surface


def jonswap(ratio, peakedness: float = PEAKEDNESS) -> np.ndarray:
    """Spectral density (arbitrary scale) at a frequency given in peak frequencies."""
    ratio = np.asarray(ratio, float)
    width = np.where(ratio <= 1.0, 0.07, 0.09)
    peak = np.exp(-0.5 * ((ratio - 1.0) / width) ** 2)
    return ratio ** -5.0 * np.exp(-1.25 * ratio ** -4.0) * peakedness ** peak


def spreading(ratio) -> np.ndarray:
    """Exponent s of the cos^2s spread of directions: narrowest at the peak (Goda 2008)."""
    ratio = np.asarray(ratio, float)
    return SPREADING * np.where(ratio <= 1.0, ratio ** 5.0, ratio ** -2.5)


@dataclass(frozen=True)
class IrregularSea:
    """Wind sea with significant height ``significant_m`` and peak period ``peak_s``, running toward ``direction_deg``.

    ``seed`` chooses the realisation; ``CurrentProfile.reseed`` sets it to the scenario's.
    """

    significant_m: float
    peak_s: float
    direction_deg: float
    peakedness: float = PEAKEDNESS
    seed: int = 0

    def __post_init__(self):
        if not all(math.isfinite(v) for v in (self.significant_m, self.peak_s, self.direction_deg, self.peakedness)):
            raise ValueError("wave parameters must be finite")
        if self.significant_m < 0 or self.peak_s <= 0 or self.peakedness < 1.0:
            raise ValueError("waves require nonnegative height, positive period and peakedness of at least 1")

    def as_dict(self, depth: float | None = None) -> dict:
        """The fields of a regular wave (significant height, peak period), and what makes it a sea."""
        out = {"height_m": self.significant_m, "period_s": self.peak_s, "direction_deg": self.direction_deg,
               "irregular": True, "peakedness": self.peakedness, "seed": self.seed}
        if depth is not None:
            out["components"] = np.round(self.components(depth), 7).tolist()
        return out

    @property
    def height_m(self) -> float:
        """Largest crest-to-trough height that can occur: all components in step."""
        return 2.0 * COMPONENTS * self._amplitude

    @property
    def _amplitude(self) -> float:
        return self.significant_m / 4.0 * math.sqrt(2.0 / COMPONENTS)

    def reseeded(self, seed: int) -> "IrregularSea":
        """This sea in the realisation ``seed``. Read once here, so that its loops compile while the scene loads."""
        sea = IrregularSea(self.significant_m, self.peak_s, self.direction_deg, self.peakedness, int(seed))
        sea.surface_down([[0.0, 0.0]], 0.0)
        waterplane(sea.components(), 0.0, 0.0, 0.0, 0.0, 1.0, 1.0)
        return sea

    def components(self, depth: float = math.inf) -> np.ndarray:
        """(n, 6) amplitude m, angular frequency, wave number rad/m, direction north and east, phase."""
        return _components(self, float(depth) if depth and depth > 0 else math.inf)

    def surface_down(self, points, time_s, depth: float = math.inf, *, with_normals=False):
        """Free-surface down coordinate (m) per NE or NED point, optionally with unit normals into water."""
        read = _compiled_surface if _compiled_surface is not None else sea_surface_reference
        P = np.ascontiguousarray(np.atleast_2d(np.asarray(points, float)))
        down, north, east = read(P, self.components(depth), float(time_s))
        if not with_normals:
            return down
        normals = np.column_stack((-north, -east, np.ones(len(P))))
        return down, normals / np.linalg.norm(normals, axis=1)[:, None]

    def velocity(self, points, time_s, depth: float = math.inf, compiled: bool = True):
        """NED orbital velocity (m/s) at points, at ``time_s`` on the profile clock, over ``depth`` metres of water."""
        depth = float(depth) if depth and depth > 0 else math.inf
        reach, speeds = _orbits(self, depth)
        P = np.ascontiguousarray(np.atleast_2d(np.asarray(points, float)))
        read = _compiled_sea if compiled and _compiled_sea is not None else sea_velocity_reference
        return read(P, _components(self, depth), speeds, reach, float(time_s), depth)


@functools.lru_cache(maxsize=32)
def _components(sea: IrregularSea, depth: float) -> np.ndarray:
    """Equal-energy bins of the spectrum with one random frequency, direction and phase each."""
    rng = np.random.default_rng((abs(sea.seed), 0x5EA))
    ratio = np.linspace(LOWEST, HIGHEST, 4001)
    energy = np.cumsum(jonswap(ratio, sea.peakedness))
    place = (np.arange(COMPONENTS) + rng.uniform(0.0, 1.0, COMPONENTS)) / COMPONENTS
    ratio = np.interp(place * energy[-1], energy, ratio)
    share = rng.permutation((np.arange(COMPONENTS) + 0.5) / COMPONENTS)
    angles = np.linspace(-math.pi, math.pi, 721)
    turn = np.empty(COMPONENTS)
    for i, s in enumerate(spreading(ratio)):
        spread = np.cumsum(np.cos(0.5 * angles) ** (2.0 * s))
        turn[i] = np.interp(share[i] * spread[-1], spread, angles)
    bearing = math.radians(sea.direction_deg) + turn
    omega = math.tau / sea.peak_s * ratio
    k = [wave_number(float(w), depth) for w in omega]
    parts = np.stack([np.full(COMPONENTS, sea._amplitude), omega, k, np.cos(bearing), np.sin(bearing),
                      rng.uniform(0.0, math.tau, COMPONENTS)], axis=1)
    parts.setflags(write=False)
    return parts


@functools.lru_cache(maxsize=32)
def _orbits(sea: IrregularSea, depth: float) -> tuple:
    """(depth covered m, (levels, 2, components) horizontal and vertical orbital speed at sqrt(z / covered) steps)."""
    amplitude, omega, k = _components(sea, depth).T[:3]
    reach = min(depth, STILL / float(k.min()))
    z = reach * (np.arange(LEVELS + 1) / LEVELS)[:, None] ** 2
    decay = amplitude * omega * np.exp(-k * z) / -np.expm1(-2.0 * k * depth)
    image = np.exp(-2.0 * k * (depth - z))
    speeds = np.stack([decay * (1.0 + image), decay * (1.0 - image)], axis=1)
    speeds.setflags(write=False)
    return reach, speeds


def sea_surface_reference(points, parts, time_s):
    """Down coordinate of the surface and its slope to north and east at each point (compiled: ``sea_surface``)."""
    amplitude, omega, k, north, east, start = parts.T
    phase = points[:, :1] * (k * north) + points[:, 1:2] * (k * east) - omega * time_s + start
    slope = np.sin(phase) * (amplitude * k)
    return -np.cos(phase) @ amplitude, slope @ north, slope @ east


def sea_velocity_reference(points, parts, speeds, reach, time_s, depth):
    """NumPy reference of ``_flow_accel.sea_velocity``; z is clamped to the water column as in ``flow.AiryWave``."""
    _, omega, k, north, east, start = parts.T
    z = np.minimum(np.maximum(points[:, 2], 0.0), depth)
    place = np.sqrt(np.minimum(z / reach, 1.0)) * (len(speeds) - 1)
    level = np.minimum(place.astype(int), len(speeds) - 2)
    part = (place - level)[:, None]
    phase = points[:, :1] * (k * north) + points[:, 1:2] * (k * east) - omega * time_s + start
    wet = (z <= reach)[:, None]
    along = (speeds[level, 0] * (1.0 - part) + speeds[level + 1, 0] * part) * np.cos(phase) * wet
    up = (speeds[level, 1] * (1.0 - part) + speeds[level + 1, 1] * part) * np.sin(phase) * wet
    return np.stack([along @ north, along @ east, -up.sum(axis=1)], axis=1)
