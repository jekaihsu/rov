"""Ocean flow building blocks shared by ``world.CurrentProfile``.

Every number marked "assumed" is a provisional simulator value from
``research_notes/洋流與波浪對ROV作業/`` or ``docs/reference/current-engine.md`` and must be replaced by
measurements when they exist.

Pieces
    TurbulenceField  large eddies: smooth anisotropic frozen turbulence from random Fourier modes (Matern-3/2
                     spectrum) advected with the depth-averaged mean current (Taylor hypothesis)
                     plus a slow eddy evolution. The state is integrated once per tick, so the
                     field and its time derivative are bounded and independent of the step size.
    EddyBand         smaller divergence-free eddies between two wavelengths, for the inertial range and for wakes.
    Tide             optional M2/S2 tidal modulation of the layer profile, rectilinear or rotary.
    bed_factor       log-law velocity reduction near the local seabed (biome roughness z0).
    StructureFlow    flow around the scene's structures and over its seabed: slender members (flow_members.py),
                     hulls, wrecks, blocks, terrain and quays (flow_solver.py), net pens.
"""

from __future__ import annotations

import functools
import math
from dataclasses import asdict, dataclass, field, fields
from typing import ClassVar

import numpy as np

from .physics import G, KNOT
from . import flow_members, flow_solver
from ._flow_accel import ambient as _compiled_ambient
from ._flow_accel import eddies as _compiled_eddies
from ._flow_accel import pen_flow as _compiled_pen
from ._flow_accel import wave_velocity as _compiled_wave
from ._flow_accel import walls as _compiled_walls

M2_PERIOD_S = 12.4206012 * 3600.0    # principal lunar semidiurnal constituent
S2_PERIOD_S = 12.0 * 3600.0          # principal solar semidiurnal constituent
TIDE_STARTS = ("peak_flood", "slack_before_ebb", "peak_ebb", "slack_before_flood")
KAPPA = 0.4                          # von Karman constant
# Soulsby (1990) roughness lengths via HR Wallingford SR 360, in metres. "rock" is an assumption
# (field values range up to ~10 cm on rough rocky beds).
BED_ROUGHNESS_M = {"mud": 0.0002, "sand": 0.0004, "rippled_sand": 0.006, "gravel": 0.003, "rock": 0.03}
# Seabed type assumed for each habitat biome (assumption, not a survey).
BIOME_BED = {"harbor": "mud", "seagrass": "rippled_sand", "reef": "rock", "temperate": "rippled_sand"}
DEFAULT_Z0 = BED_ROUGHNESS_M["rippled_sand"]
# Roughness length per site seabed type (silt.SEABED_TYPES, the same type the silt model and the viewer's seabed
# use), metres. Assumptions after Soulsby (1990): fluff and mud 0.2 mm, silt 1 mm, sand taken as rippled 6 mm
# (the previous default for every non-harbour site), gravel 10 mm, rock 30 mm.
SEABED_Z0 = {"fluff": 0.0002, "mud": 0.0002, "silt": 0.001, "sand": 0.006, "gravel": 0.01, "rock": 0.03}
# Fluid acceleration fed to the inertia terms is clipped to this magnitude (m/s^2). Natural
# currents and gusts stay far below it; it only guards instant host overrides.
MAX_FLUID_ACCEL = 3.0
FLUID_ACCEL_TAU = 0.05               # s, low-pass on the finite-difference flow acceleration

# streamwise : cross-stream : vertical turbulence ratios (Islay 1 : 0.75 : 0.55, open channel 0.71/0.55)
COMPONENT_RATIOS = np.array([1.0, 0.75, 0.55])
# Eddy strength over height, after the undisturbed ADCP record of Austin et al. 2025 (Rhyl Flats): sigma_u falls as
# exp(-height / depth) from the bed to the surface. The scenario's intensity applies at mid-depth.
EDDY_MID = 0.55                      # height / depth at which the profile is 1
EDDY_BED_M = 0.25                    # the eddies die out over this height above the bed (assumed)
# Share of the streamwise variance carried by isotropic eddies of 2.5-9 m with a -5/3 spectrum. With it f S(f) / U^2
# at f h / U = 2-4 is a third of its low-frequency plateau; the tidal ADCP record shows about half.
SMALL_SHARE = 0.22
SMALL_WAVES_M = (2.5, 9.0)
WAKE_WAVES_M = (1.0, 2.5)            # finer eddies, only present in wakes
LARGE_RATIOS = np.sqrt(COMPONENT_RATIOS ** 2 - SMALL_SHARE)


class FlowAccelerometer:
    """Filtered, bounded finite-difference acceleration of sampled flow velocities (per point).

    The turbulence and structure fields are smooth, so the difference quotient converges as dt
    shrinks; the low-pass and the clip only remove artefacts of instant external overrides.
    """

    def __init__(self):
        self.previous = None
        self.value = None

    def reset(self) -> None:
        """Forget the history (the sampled points jumped); the next update returns zero."""
        self.previous = None
        self.value = None

    def update(self, velocities: np.ndarray, dt: float) -> np.ndarray:
        v = np.array(velocities, float)
        if self.previous is None or self.previous.shape != v.shape or dt <= 0:
            self.previous, self.value = v, np.zeros_like(v)
            return self.value
        raw = (v - self.previous) / dt
        self.value = self.value + (raw - self.value) * min(1.0, dt / FLUID_ACCEL_TAU)
        norm = np.linalg.norm(self.value, axis=-1, keepdims=True)
        self.value = self.value * np.minimum(1.0, MAX_FLUID_ACCEL / np.maximum(norm, 1e-12))
        self.previous = v
        return self.value


def smoothstep(x):
    """C1 ramp 0..1 for x in 0..1 (clamped)."""
    x = np.clip(x, 0.0, 1.0)
    return x * x * (3.0 - 2.0 * x)


def cosine_ramp(x: float) -> float:
    """Raised-cosine ramp 0..1: zero slope at both ends, so injected changes have bounded acceleration."""
    x = min(1.0, max(0.0, x))
    return 0.5 - 0.5 * math.cos(math.pi * x)


def rotate_xy(v: np.ndarray, degrees: float) -> np.ndarray:
    """Rotate horizontal NED vectors (last axis) by a compass angle (clockwise seen from above)."""
    if not degrees:
        return v
    a = math.radians(degrees)
    c, s = math.cos(a), math.sin(a)
    out = np.array(v, float, copy=True)
    out[..., 0] = c * v[..., 0] - s * v[..., 1]
    out[..., 1] = s * v[..., 0] + c * v[..., 1]
    return out


# ── near-bed profile ─────────────────────────────────────────────────────────
def bed_reference_height(seabed: float) -> float:
    """Height above the bed at which the layer profile's bottom value applies (assumed)."""
    return float(min(3.0, max(1.0, 0.1 * seabed)))


def bed_factor(height, z0: float, h_ref: float):
    """Log-law ratio u(h)/u(h_ref) = ln(h/z0)/ln(h_ref/z0), 1 above h_ref and 0 at/below the bed."""
    z0 = max(float(z0), 1e-6)
    h = np.asarray(height, float)
    ratio = np.log(np.maximum(h, z0) / z0) / math.log(max(h_ref, 2 * z0) / z0)
    return np.where(h >= h_ref, 1.0, np.clip(ratio, 0.0, 1.0))


def turbulence_length(seabed: float) -> float:
    """Integral length scale (m): about half the water depth, 2..15 m (Islay 11-14 m; assumed)."""
    return float(min(15.0, max(2.0, 0.5 * seabed)))


# ── tide ─────────────────────────────────────────────────────────────────────
@dataclass
class Tide:
    """Optional tidal modulation. Layer speeds/directions of the profile are the flood flow at factor 1.

    rectilinear  speed factor m2*cos(w2 t + p2) + s2*cos(ws t + ps) + residual; negative = ebb, which
                 sets toward ``ebb_dir`` (default: reversed) scaled by ``ebb_ratio``.
    rotary       the same factor along the flood axis plus ``minor_ratio`` times the quadrature
                 (sin) terms across it, turning clockwise; never fully slack.
    ``start`` picks the time of tide at t = 0: one of TIDE_STARTS or hours after peak flood.
    ``time_scale`` > 1 runs the tide faster for classroom demonstrations (1 = real time).
    """
    kind: str = "rectilinear"
    m2: float = 1.0
    m2_phase_deg: float = 0.0
    s2: float = 0.0
    s2_phase_deg: float = 0.0
    flood_dir: float | None = None
    ebb_dir: float | None = None
    ebb_ratio: float = 1.0
    minor_ratio: float = 0.0
    residual: float = 0.0
    time_scale: float = 1.0
    start: object = "peak_flood"
    period_s: float | None = None  # override the principal constituent only

    @classmethod
    def from_dict(cls, data: dict) -> "Tide":
        """Validated construction from a protocol/scenario dict; unknown keys are rejected."""
        names = {f.name for f in fields(cls)}
        unknown = set(data) - names
        if unknown:
            raise ValueError(f"unknown tide fields {sorted(unknown)}")
        tide = cls(**data)
        tide.validate()
        return tide

    def validate(self) -> None:
        if self.kind not in ("rectilinear", "rotary"):
            raise ValueError("tide kind must be rectilinear or rotary")
        for name in ("m2", "m2_phase_deg", "s2", "s2_phase_deg", "ebb_ratio", "minor_ratio",
                     "residual", "time_scale"):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
                raise ValueError(f"tide {name} must be finite")
        if self.period_s is not None and (type(self.period_s) not in (int, float)
                                          or not math.isfinite(self.period_s) or not 1 <= self.period_s <= 604800):
            raise ValueError("tide period_s must be 1 second to 7 days")
        for name in ("flood_dir", "ebb_dir"):
            value = getattr(self, name)
            if value is not None and (not isinstance(value, (int, float)) or not math.isfinite(value)):
                raise ValueError(f"tide {name} must be finite or null")
        if not 0 <= self.m2 <= 2 or not 0 <= self.s2 <= 1 or not 0 <= self.ebb_ratio <= 2:
            raise ValueError("tide amplitudes out of range")
        if not 0 <= self.minor_ratio <= 1 or not -1 <= self.residual <= 1 or not 0 < self.time_scale <= 720:
            raise ValueError("tide ratios out of range")
        self.start_offset_s()

    def as_dict(self) -> dict:
        return {k: v for k, v in asdict(self).items() if k != "period_s" or v is not None}

    def _terms(self, tau):
        w2, ws = 2 * math.pi / (self.period_s or M2_PERIOD_S), 2 * math.pi / S2_PERIOD_S
        a2 = w2 * tau + math.radians(self.m2_phase_deg)
        as_ = ws * tau + math.radians(self.s2_phase_deg)
        major = self.m2 * np.cos(a2) + self.s2 * np.cos(as_) + self.residual
        minor = self.m2 * np.sin(a2) + self.s2 * np.sin(as_)
        return major, minor

    def start_offset_s(self) -> float:
        """Tide time (s) at simulation t = 0 for the requested ``start``."""
        start = self.start
        if isinstance(start, (int, float)) and not isinstance(start, bool):
            if not math.isfinite(start):
                raise ValueError("tide start must be finite")
            return self._peak_tau() + float(start) * 3600.0
        if start not in TIDE_STARTS:
            raise ValueError(f"tide start must be hours or one of {TIDE_STARTS}")
        tau = np.linspace(0.0, self.period_s or M2_PERIOD_S, 4097)
        major, _ = self._terms(tau)
        if start == "peak_flood":
            return float(tau[int(np.argmax(major))])
        if start == "peak_ebb":
            return float(tau[int(np.argmin(major))])
        rising = start == "slack_before_flood"
        sign = np.sign(major)
        idx = np.flatnonzero((sign[:-1] < 0) & (sign[1:] >= 0)) if rising else \
            np.flatnonzero((sign[:-1] > 0) & (sign[1:] <= 0))
        if len(idx) == 0:
            return float(tau[int(np.argmin(np.abs(major)))])
        i = int(idx[0])
        frac = major[i] / (major[i] - major[i + 1])
        return float(tau[i] + frac * (tau[i + 1] - tau[i]))

    def _peak_tau(self) -> float:
        tau = np.linspace(0.0, self.period_s or M2_PERIOD_S, 4097)
        return float(tau[int(np.argmax(self._terms(tau)[0]))])

    def transform(self, layers: np.ndarray, surface_dir: float, tau: float) -> np.ndarray:
        """Apply the tide at tide time ``tau`` to the (3, 3) flood layer vectors."""
        major, minor = self._terms(tau)
        major, minor = float(major), float(minor)
        if self.flood_dir is not None:
            layers = rotate_xy(layers, float(self.flood_dir) - surface_dir)
        if self.kind == "rotary":
            across = rotate_xy(layers, 90.0)
            return layers * major + across * self.minor_ratio * minor
        if major >= 0:
            return layers * major
        flood = surface_dir if self.flood_dir is None else float(self.flood_dir)
        ebb_offset = 180.0 if self.ebb_dir is None else float(self.ebb_dir) - flood
        return rotate_xy(layers, ebb_offset) * (-major) * self.ebb_ratio

    def info(self, tau: float) -> dict:
        """Compact stage summary for viewers: factor, flood/ebb and minutes to the next slack."""
        major, _ = self._terms(tau)
        horizon = self.period_s or 7 * 3600.0
        ahead = tau + np.linspace(0.0, horizon, 421)
        future, _ = self._terms(ahead)
        sign = np.sign(future)
        change = np.flatnonzero(sign[1:] != sign[:-1])
        minutes = None if self.kind == "rotary" or len(change) == 0 else round(float(change[0]) * horizon / 420 / 60, 0)
        stage = "slack" if abs(float(major)) < 0.02 else "flood" if float(major) > 0 else "ebb"
        return {"factor": round(float(major), 3), "stage": stage, "minutes_to_slack": minutes}


@functools.lru_cache(maxsize=64)
def wave_number(omega: float, depth: float = math.inf) -> float:
    """Linear dispersion ``omega^2 = g k tanh(k h)`` solved for k (rad/m); ``inf`` depth gives deep water."""
    deep = omega * omega / G
    if not math.isfinite(depth) or deep * depth > 20.0:
        return deep
    k = max(deep, omega / math.sqrt(G * depth))
    for _ in range(50):
        th = math.tanh(k * depth)
        residual = G * k * th - omega * omega
        slope = G * th + G * k * depth * (1.0 - th * th)
        step = residual / slope
        k -= step
        if abs(step) < 1e-14 * k:
            break
    return k


def wave_velocity_reference(points, omega, k, north, east, amplitude, time_s, depth):
    """NumPy reference of ``_flow_accel.wave_velocity``: Airy orbital velocity in NED.

    Horizontal amplitude a·omega·cosh k(h - z) / sinh kh and vertical a·omega·sinh k(h - z) / sinh kh, written
    with decaying exponentials so deep water (h = inf) reduces to a·omega·exp(-kz). z is clamped to the
    water column, so the vertical velocity vanishes at the bed and points above the mean surface read z = 0.
    """
    P = np.atleast_2d(np.asarray(points, float))
    phase = k * (north * P[:, 0] + east * P[:, 1]) - omega * time_s
    z = np.minimum(np.maximum(P[:, 2], 0.0), depth)
    carry = math.exp(-2.0 * k * depth)
    image = np.exp(-2.0 * k * (depth - z))
    decay = amplitude * np.exp(-k * z) / (1.0 - carry)
    horizontal = decay * (1.0 + image) * np.cos(phase)
    return np.stack([north * horizontal, east * horizontal, -decay * (1.0 - image) * np.sin(phase)], axis=1)


@dataclass(frozen=True)
class AiryWave:
    """Regular small-amplitude (linear Airy) wave. Direction is propagation toward, clockwise from north.

    Height is crest to trough. The wave number follows the finite-depth dispersion relation for the
    site's nominal water depth, which is the deep-water e^(-kz) decay when the depth exceeds half a wavelength
    (research_notes/洋流與波浪對ROV作業/currents_and_waves_physics.md §5). The mean velocity at a fixed point is zero;
    a float still drifts along (Stokes drift), because it samples the orbital velocity on its own path.
    ``sea.IrregularSea`` is a whole sea of such waves with the same interface.
    """

    height_m: float
    period_s: float
    direction_deg: float

    def __post_init__(self):
        if not all(math.isfinite(v) for v in (self.height_m, self.period_s, self.direction_deg)):
            raise ValueError("wave parameters must be finite")
        if self.height_m < 0 or self.period_s <= 0:
            raise ValueError("wave requires nonnegative height and positive period")

    def _components(self, depth):
        omega = math.tau / self.period_s
        depth = float(depth) if depth and depth > 0 else math.inf
        k = wave_number(omega, depth)
        bearing = math.radians(self.direction_deg)
        return depth, omega, k, math.cos(bearing), math.sin(bearing)

    def components(self, depth: float = math.inf) -> np.ndarray:
        """(1, 6) amplitude m, angular frequency, wave number rad/m, direction north and east, phase."""
        _, omega, k, north, east = self._components(depth)
        return np.array([[0.5 * self.height_m, omega, k, north, east, 0.0]])

    def surface_down(self, points, time_s, depth: float = math.inf, *, with_normals=False):
        """Free-surface down coordinate (m) per NE or NED point, optionally with unit normals into water."""
        _, omega, k, north, east = self._components(depth)
        p = np.atleast_2d(np.asarray(points, float))
        phase = k * (north * p[:, 0] + east * p[:, 1]) - omega * time_s
        z = -0.5 * self.height_m * np.cos(phase)
        if not with_normals:
            return z
        slope = 0.5 * self.height_m * k * np.sin(phase)
        normals = np.column_stack((-north * slope, -east * slope, np.ones_like(slope)))
        normals /= np.sqrt(1.0 + slope * slope)[:, None]
        return z, normals

    def velocity(self, points, time_s, depth: float = math.inf, compiled: bool = True):
        """NED orbital velocity (m/s) at points, at ``time_s`` on the profile clock, over ``depth`` metres of water."""
        depth, omega, k, north, east = self._components(depth)
        amplitude = 0.5 * self.height_m * omega
        P = np.ascontiguousarray(np.atleast_2d(np.asarray(points, float)))
        if compiled and _compiled_wave is not None:
            return _compiled_wave(P, omega, k, north, east, amplitude, float(time_s), depth)
        return wave_velocity_reference(P, omega, k, north, east, amplitude, float(time_s), depth)


# ── turbulence ───────────────────────────────────────────────────────────────
NO_WAKE = np.zeros((0, 2))


class TurbulenceField:
    """Frozen, smoothly evolving unit-variance turbulence with three independent components.

    Each component is ``sqrt(2/N) * sum cos(k_j . (x - D) / ell + psi_j + theta_j)``. Wave
    vectors follow a 3-D Student-t (3 dof) law, whose characteristic function is the Matern-3/2
    correlation: once differentiable, so the field and its time derivative stay bounded.
    ``D`` is the integrated advection displacement and ``theta`` the integrated eddy-evolution
    phase; both advance in ``advance`` with the midpoint rule, so results do not depend on dt.
    """

    MODES = 32
    K_MAX = 5.0                      # truncate the heavy tail of |k| * ell
    # ell = SCALE * L gives correlation 0.36 at the integral length L and integral scale ~0.92 L.
    SCALE = 0.8

    def __init__(self, seed: int = 0):
        rng = np.random.default_rng(int(seed) + 0x5EED)
        z = rng.standard_normal((3, self.MODES, 3))
        chi = rng.chisquare(3, (3, self.MODES))
        k = z * np.sqrt(3.0 / chi)[..., None]
        mag = np.linalg.norm(k, axis=2, keepdims=True)
        self.k = k * np.minimum(1.0, self.K_MAX / np.maximum(mag, 1e-9))
        self.psi = rng.uniform(0.0, 2 * math.pi, (3, self.MODES))
        self.evolve = rng.standard_normal((3, self.MODES))
        self.amp = math.sqrt(2.0 / self.MODES)
        self.displacement = np.zeros(3)
        self.theta = np.zeros((3, self.MODES))
        self.phase = self.psi.copy()
        self.phase_turns = self.phase / math.tau
        self._k_all = self.k.reshape(3 * self.MODES, 3).T.copy()
        self._turns = None

    def turns(self, ell: float) -> np.ndarray:
        """Wave vectors in turns per metre for the compiled loop, (3 axes, 3 components, modes)."""
        if self._turns is None or self._turns[0] != ell:
            # Contiguous, or the compiler cannot turn the loop over the modes into vector code.
            self._turns = (ell, np.ascontiguousarray(np.moveaxis(self.k, 2, 0) / (math.tau * ell)))
        return self._turns[1]

    def advance(self, dt: float, advect: np.ndarray, ell: float, sigma: float) -> None:
        """Integrate advection displacement and eddy evolution over ``dt`` (midpoint velocities)."""
        self.displacement = self.displacement + np.array([advect[0], advect[1], 0.0]) * dt
        rate = max(sigma, 0.02) / ell
        self.theta = self.theta + self.evolve * rate * dt
        self.phase = self.psi + self.theta
        self.phase_turns = self.phase / math.tau

    def unit(self, points: np.ndarray, ell: float) -> np.ndarray:
        """(N, 3) unit-variance fluctuations (u, v, w) at NED points, before frame rotation."""
        X = (np.asarray(points, float) - self.displacement) * (1.0 / ell)
        arg = X @ self._k_all + self.phase.ravel()
        return self.amp * np.cos(arg).reshape(len(X), 3, self.MODES).sum(axis=2)

    def unit_rate(self, points: np.ndarray, ell: float, advect: np.ndarray, sigma: float) -> np.ndarray:
        """Analytic time derivative of ``unit`` at fixed points (1/s), for bound checks and tests."""
        X = (np.asarray(points, float) - self.displacement) / ell
        adv = np.array([advect[0], advect[1], 0.0]) / ell
        rate = max(sigma, 0.02) / ell
        out = np.empty((len(X), 3))
        for c in range(3):
            arg = X @ self.k[c].T + (self.psi[c] + self.theta[c])
            omega = -(self.k[c] @ adv) + self.evolve[c] * rate
            out[:, c] = -self.amp * (np.sin(arg) * omega).sum(axis=1)
        return out

    def state(self) -> dict:
        return {"displacement": self.displacement.copy(), "theta": self.theta.copy()}


class EddyBand:
    """Divergence-free eddies between two wavelengths: 12 Fourier modes, k^(-5/3) spectrum, unit variance per axis.

    The wave vectors lie on the six axes of a randomly turned icosahedron, two per axis with crossed polarisation.
    That gives the same variance along every direction in spite of the few modes.
    """

    MODES = 12

    def __init__(self, seed: int, waves_m):
        rng = np.random.default_rng((int(seed), 0xEDD7, int(round(100 * waves_m[0]))))
        golden = (1.0 + math.sqrt(5.0)) / 2.0
        axes = np.array([[0, 1, golden], [0, 1, -golden], [1, golden, 0], [1, -golden, 0], [golden, 0, 1],
                         [-golden, 0, 1]]) / math.hypot(1.0, golden)
        turn, _ = np.linalg.qr(rng.standard_normal((3, 3)))
        axes = np.repeat(rng.permutation(axes) @ turn, 2, axis=0)
        shortest, longest = waves_m
        slot = (np.arange(self.MODES) + rng.uniform(0.0, 1.0, self.MODES)) / self.MODES
        turns = (longest / shortest) ** slot / longest
        size = turns ** (-1.0 / 3.0)
        first = np.cross(axes, rng.standard_normal(3))
        first /= np.linalg.norm(first, axis=1)[:, None]
        sideways = np.where((np.arange(self.MODES) % 2)[:, None] == 0, first, np.cross(axes, first))
        self.k = (axes * turns[:, None]).T                       # turns per metre, (3, modes)
        self.gain = (sideways * (size * math.sqrt(6.0 / float(np.sum(size * size))))[:, None]).T
        self.rate = 0.5 * rng.standard_normal(self.MODES) * turns   # turns per metre of eddy travel
        self.phase = rng.uniform(0.0, 1.0, self.MODES)

    def advance(self, dt: float, sigma: float) -> None:
        """Let the eddies turn over at their own speed (midpoint values, like ``TurbulenceField.advance``)."""
        self.phase = self.phase + self.rate * sigma * dt

    def unit(self, positions: np.ndarray) -> np.ndarray:
        """(N, 3) unit-variance NED velocities at points relative to the drifting water."""
        return np.cos(math.tau * (positions @ self.k + self.phase)) @ self.gain.T


@dataclass
class CurrentProfile:
    """Depth-varying current. Speeds in knots, directions in degrees the water flows toward.

    The ambient flow combines a three-layer mean profile, smooth anisotropic turbulence
    and an optional surface wave. Call ``step_gust`` exactly once per
    simulation tick: it advances the turbulence (advected with the depth-averaged current). All
    sampling methods read that state, so every consumer in a tick sees the same flow.

    Compatibility: ``sample``/``sample_many(positions, seabed, t)`` keep their signatures; ``t``
    is accepted but the field is evaluated at the profile clock that ``step_gust`` advances.
    """
    surface_kn: float = 0.0
    surface_dir: float = 90.0
    mid_kn: float = 0.0
    mid_dir: float = 90.0
    bottom_kn: float = 0.0
    bottom_dir: float = 90.0
    turbulence: float = 0.10          # streamwise turbulence intensity sigma_u / U (assumed default)
    gust_tau: float = 6.0             # legacy field, no longer used (integral time is now ~L/U)
    length_scale: float | None = None  # turbulence integral length (m); None = from water depth
    tide: Tide | None = None          # optional tidal modulation; None = steady profile (legacy)
    z0: float | None = None           # bed roughness length (m); None = from the biome / rippled sand
    seed: int = 0
    _clock: float = field(default=0.0, repr=False)
    _turb: object = field(default=None, repr=False)
    _seabed_hint: float = field(default=30.0, repr=False)
    _layer_cache: object = field(default=None, repr=False)
    use_compiled: ClassVar[bool] = True   # numba loops when available (NumPy is the reference)
    _inj: dict | None = field(default=None, repr=False)
    _tide_cache: object = field(default=None, repr=False)
    _travel: object = field(default=None, repr=False)
    _bands: object = field(default=None, repr=False)
    _band_tables: object = field(default=None, repr=False)

    wave: object = None                # AiryWave, sea.IrregularSea or None
    bypass_flow: bool = False
    # Optional density interface: the surface layer's current applies above it and changes to the mid layer's across
    # ``pycnocline_thickness_m``, the bottom value at the bed. None = the three layers blend linearly.
    pycnocline_m: float | None = None
    pycnocline_thickness_m: float = 2.0

    # ── layers and mean profile ───────────────────────────────────────────
    def layer(self, which: str) -> np.ndarray:
        kn, d = {"surface": (self.surface_kn, self.surface_dir), "mid": (self.mid_kn, self.mid_dir),
                 "bottom": (self.bottom_kn, self.bottom_dir)}[which]
        a = math.radians(d)
        return np.array([math.cos(a), math.sin(a), 0.0]) * kn * KNOT

    def _base_layers(self) -> np.ndarray:
        return np.array([self.layer("surface"), self.layer("mid"), self.layer("bottom")])

    def _layers(self) -> np.ndarray:
        """(3, 3) layer vectors (surface, mid, bottom) in effect now (cached per input values)."""
        injection = self.injection()
        tau = self.tide_time()
        key = (self.surface_kn, self.surface_dir, self.mid_kn, self.mid_dir, self.bottom_kn, self.bottom_dir,
               injection, id(self.tide), tau)
        if self._layer_cache is None or self._layer_cache[0] != key:
            scale, rotate, template = injection
            layers = rotate_xy(self._base_layers(), rotate) * scale
            if template:
                layers = layers + rotate_xy(self._template_layers(), rotate) * template
            if tau is not None:
                layers = self.tide.transform(layers, self.surface_dir + rotate, tau)
            average = (layers[0] + 2 * layers[1] + layers[2]) / 4
            self._layer_cache = (key, layers, average, np.linalg.norm(layers, axis=1))
        return self._layer_cache[1]

    # ── tide ──────────────────────────────────────────────────────────────
    def tide_time(self) -> float | None:
        """Tide time (s since an arbitrary M2 origin) at the profile clock; None without a tide."""
        if self.tide is None:
            return None
        cache = self._tide_cache
        if cache is None or cache[0] is not self.tide or cache[1] != self.tide.start:
            cache = (self.tide, self.tide.start, self.tide.start_offset_s())
            self._tide_cache = cache
        return cache[2] + self._clock * self.tide.time_scale

    def set_tide_start(self, start) -> None:
        """Choose the time of tide at the current clock (slack, peak or hours after peak flood)."""
        if self.tide is None:
            raise ValueError("this scenario has no tide")
        previous = self.tide.start
        self.tide.start = start
        try:
            offset = self.tide.start_offset_s()
        except ValueError:
            self.tide.start = previous
            raise
        self._tide_cache = (self.tide, start, offset - self._clock * self.tide.time_scale)

    def tide_info(self) -> dict | None:
        """{factor, stage flood|ebb, minutes_to_slack} or None without a tide."""
        tau = self.tide_time()
        return None if tau is None else self.tide.info(tau)

    # ── instructor injection ──────────────────────────────────────────────
    def _template_layers(self) -> np.ndarray:
        """Unit-surface-speed profile shape used when injecting into still water (assumed shape)."""
        a = math.radians(self.surface_dir)
        unit = np.array([math.cos(a), math.sin(a), 0.0]) * KNOT
        return np.array([unit, unit * 0.8, unit * 0.4])

    def injection(self) -> tuple[float, float, float]:
        """(profile scale, rotation deg, still-water template knots) in effect at the profile clock."""
        inj = self._inj
        if inj is None:
            return (1.0, 0.0, 0.0)
        k = cosine_ramp((self._clock - inj["start"]) / inj["ramp"])
        return tuple(float(a + (b - a) * k) for a, b in zip(inj["from"], inj["to"]))

    def inject(self, surface_kn: float, ramp_s: float = 60.0, rotate_deg: float = 0.0) -> None:
        """Ramp the profile to a surface speed of ``surface_kn`` while keeping its shape.

        The layers are multiplied, not overwritten (boundary layer and shear survive); a raised-cosine
        ramp over ``ramp_s`` seconds avoids unphysical jumps; ``rotate_deg`` turns every layer like a
        turning tide. Still water (surface < 0.05 kn) ramps in an assumed 1 : 0.8 : 0.4 profile.
        """
        start = self.injection()
        if self.surface_kn >= 0.05:
            target = (float(surface_kn) / self.surface_kn, float(rotate_deg), 0.0)
        else:
            target = (1.0, float(rotate_deg), float(surface_kn))
        self._inj = {"from": start, "to": target, "start": self._clock, "ramp": max(float(ramp_s), 1e-3)}

    def release(self, ramp_s: float = 60.0) -> None:
        """Ramp back to the configured profile."""
        self._inj = {"from": self.injection(), "to": (1.0, 0.0, 0.0), "start": self._clock,
                     "ramp": max(float(ramp_s), 1e-3)}

    def target_surface_knots(self) -> float:
        """Surface speed (knots) the current injection ramp is heading for."""
        scale, _, template = self._inj["to"] if self._inj else (1.0, 0.0, 0.0)
        return scale * self.surface_kn + template

    def surface_knots(self) -> float:
        """Effective surface-layer speed now (knots), including injections."""
        return float(np.linalg.norm(self._layers()[0])) / KNOT

    def layer_weights(self, depths, seabed: float) -> np.ndarray:
        """(N, 3) shares of the surface, mid and bottom layer vectors at depths below the surface."""
        z = np.asarray(depths, float)
        seabed = max(float(seabed), 1e-3)
        if self.pycnocline_m:
            deep = 0.5 + 0.5 * np.tanh(2.0 * (z - self.pycnocline_m) / max(self.pycnocline_thickness_m, 0.1))
            low = deep * np.clip((z - self.pycnocline_m) / max(seabed - self.pycnocline_m, 1e-3), 0.0, 1.0)
            return np.stack([1.0 - deep, deep - low, low], axis=-1)
        level = np.clip(z * 2.0 / seabed, 0.0, 2.0)
        low = np.maximum(level - 1.0, 0.0)
        top = np.maximum(1.0 - level, 0.0)
        return np.stack([top, 1.0 - low - top, low], axis=-1)

    def weight_key(self) -> tuple:
        """What ``layer_weights`` depends on besides its arguments."""
        return self.pycnocline_m, self.pycnocline_thickness_m

    def roughness(self, z0: float | None = None) -> float:
        """Bed roughness length (m): the caller's, else the profile's own, else rippled sand."""
        return float(z0 if z0 is not None else self.z0 if self.z0 is not None else DEFAULT_Z0)

    def ambient_many(self, depths, seabed: float, heights=None, z0: float | None = None):
        """(mean velocity (N, 3), streamwise eddy rms (N,), height above the bed (N,)) without structures.

        Three-layer interpolation over the nominal depth, then a log-law bed layer: the bottom
        layer value applies at ``bed_reference_height`` (1-3 m) above the bed and the speed falls
        as ln(h/z0) below it. ``heights`` are heights above the local seabed (default: nominal).
        The eddies follow the speed above the bed layer, because their energy does not vanish with ln(h/z0).
        """
        layers = self._layers()
        seabed = max(float(seabed), 1e-3)
        self._seabed_hint = seabed
        z = np.ascontiguousarray(depths, float)
        h = seabed - z
        if heights is not None:
            h[:] = heights
        roughness = self.roughness(z0)
        if self.use_compiled and _compiled_ambient is not None:
            mean, strength = _compiled_ambient(
                z, h, layers, seabed, roughness, bed_reference_height(seabed), float(self.pycnocline_m or 0.0),
                max(float(self.pycnocline_thickness_m), 0.1), float(self.turbulence), EDDY_MID, EDDY_BED_M)
            return mean, strength, h
        share = self.layer_weights(z, seabed)
        # Differences from the mid layer, so a uniform profile stays exactly uniform.
        outer = layers[1] + share[:, :1] * (layers[0] - layers[1]) + share[:, 2:] * (layers[2] - layers[1])
        mean = outer * bed_factor(h, roughness, bed_reference_height(seabed))[:, None]
        above = np.maximum(h, 0.0)
        strength = max(self.turbulence, 0.0) * np.linalg.norm(outer, axis=1) * np.exp(EDDY_MID - above / seabed) \
            * -np.expm1(-above / EDDY_BED_M)
        return mean, strength, h

    def mean_many(self, depths, seabed: float, heights=None, z0: float | None = None) -> np.ndarray:
        """Mean (turbulence-free) current at depths below the surface, NED m/s, shape (N, 3)."""
        return self.ambient_many(depths, seabed, heights, z0)[0]

    def mean_at(self, depth: float, seabed: float) -> np.ndarray:
        return self.mean_many([depth], seabed)[0]

    def depth_average(self, seabed: float | None = None) -> np.ndarray:
        """Depth-averaged mean current (advects the turbulence)."""
        self._layers()
        return self._layer_cache[2].copy()

    def reference_direction(self) -> np.ndarray:
        """Unit vector of the configured surface current."""
        a = math.radians(self.surface_dir)
        return np.array([math.cos(a), math.sin(a), 0.0])

    # ── turbulence ────────────────────────────────────────────────────────
    def reseed(self, seed: int) -> None:
        """Choose the turbulence and sea realisation (scenario seed); resets the turbulence state."""
        self.seed = int(seed)
        self._turb = None
        self._bands = None
        if hasattr(self.wave, "reseeded"):
            self.wave = self.wave.reseeded(self.seed)

    def _field(self) -> TurbulenceField:
        if self._turb is None:
            self._turb = TurbulenceField(self.seed)
        return self._turb

    def eddy_bands(self) -> tuple:
        """(small eddies present everywhere, finer eddies of the wakes)."""
        if self._bands is None:
            self._bands = (EddyBand(self.seed, SMALL_WAVES_M), EddyBand(self.seed, WAKE_WAVES_M))
        return self._bands

    def band_tables(self) -> tuple:
        """(wave vectors, phases, gains) of both eddy bands for the compiled loop, put together once per tick."""
        bands = self.eddy_bands()
        if self._band_tables is None or self._band_tables[0] is not bands[0].phase:
            stacked = (np.stack([getattr(band, name) for band in bands]) for name in ("k", "phase", "gain"))
            self._band_tables = (bands[0].phase, *stacked)
        return self._band_tables[1:]

    def turbulence_scales(self, seabed: float | None = None) -> tuple[float, float]:
        """(integral length L in m, model length ell in m) for this water depth."""
        seabed = self._seabed_hint if seabed is None else seabed
        L = float(self.length_scale) if self.length_scale else turbulence_length(seabed)
        return L, L * TurbulenceField.SCALE

    def layer_travel(self) -> np.ndarray:
        """Distance (m) the surface, mid and bottom layers have moved since the start: sets the shedding phase."""
        if self._travel is None:
            self._travel = np.zeros(3)
        return self._travel

    def step_gust(self, dt: float, rng: np.random.Generator | None = None) -> None:
        """Advance the flow state by ``dt`` (once per tick). ``rng`` is accepted for compatibility."""
        before, speeds = self.depth_average(), self._layer_cache[3]
        self._clock += dt
        after = self.depth_average()
        advect = 0.5 * (before + after)
        self._travel = self.layer_travel() + 0.5 * dt * (speeds + self._layer_cache[3])
        sigma = self.turbulence * float(np.linalg.norm(advect))
        _, ell = self.turbulence_scales()
        self._field().advance(dt, advect, ell, sigma)
        for band in self.eddy_bands():
            band.advance(dt, sigma)

    def eddies_many(self, positions: np.ndarray, mean: np.ndarray, strength: np.ndarray, heights: np.ndarray,
                    seabed: float, wake=None) -> np.ndarray:
        """Turbulent velocity at points: large and small ambient eddies plus the energy ``wake`` adds.

        ``mean``, ``strength`` and ``heights`` come from ``ambient_many``. ``wake`` is (N, 2), the variance per axis
        (m^2/s^2) added to the two eddy bands. All eddies together have the ratios ``COMPONENT_RATIOS`` along,
        across and vertical to the mean flow. Vertical motion fades out within 2 m of the surface and of the bed.
        """
        if self.turbulence <= 0 and wake is None:
            return np.zeros_like(mean)
        _, ell = self.turbulence_scales(seabed)
        large = self._field()
        direction = self.reference_direction()
        if self.use_compiled and _compiled_eddies is not None:
            return _compiled_eddies(
                np.ascontiguousarray(positions, float), mean, strength, heights, NO_WAKE if wake is None else wake,
                SMALL_SHARE, large.displacement, large.turns(ell), large.phase_turns, large.amp, LARGE_RATIOS,
                *self.band_tables(), direction[0], direction[1])
        return self.eddies_reference(positions, mean, strength, heights, ell, direction, wake)

    def eddies_reference(self, positions, mean, strength, heights, ell, direction, wake) -> np.ndarray:
        """NumPy reference of ``_flow_accel.eddies``."""
        large = self._field()
        small, fine = self.eddy_bands()
        speed = np.hypot(mean[:, 0], mean[:, 1])
        calm = speed < 1e-6
        ex = np.where(calm, direction[0], mean[:, 0] / np.where(calm, 1.0, speed))
        ey = np.where(calm, direction[1], mean[:, 1] / np.where(calm, 1.0, speed))
        unit = large.unit(positions, ell) * LARGE_RATIOS * strength[:, None]
        out = np.stack([ex * unit[:, 0] - ey * unit[:, 1], ey * unit[:, 0] + ex * unit[:, 1], unit[:, 2]], axis=1)
        wake = np.zeros((len(positions), 2)) if wake is None else wake
        energy = np.stack([SMALL_SHARE * strength ** 2 + wake[:, 0], wake[:, 1]], axis=1)
        size = np.sqrt(np.where(energy > 1e-10, energy, 0.0))
        drifting = positions - large.displacement
        out += size[:, :1] * small.unit(drifting) + size[:, 1:] * fine.unit(drifting)
        out[:, 2] *= np.clip(0.5 * np.minimum(positions[:, 2], heights), 0.0, 1.0)
        return out

    # ── sampling ──────────────────────────────────────────────────────────
    def sample_many(self, positions: np.ndarray, seabed: float, t: float = 0.0, bed=None,
                    z0: float | None = None) -> np.ndarray:
        """Ambient flow (mean profile, turbulence and optional wave) at NED points.

        Not obstacle-resolving; ``World.current_at_many`` adds structure effects and passes the
        local seabed depth per point (``bed``) and the biome roughness (``z0``). Without them the
        nominal flat seabed and the profile's own roughness are used.
        """
        p = np.atleast_2d(np.asarray(positions, float))
        heights = None if bed is None else np.asarray(bed, float) - p[:, 2]
        mean, strength, heights = self.ambient_many(p[:, 2], seabed, heights, z0)
        velocity = mean + self.eddies_many(p, mean, strength, heights, seabed)
        if self.wave is not None:
            velocity += self.wave.velocity(p, self._clock, seabed, self.use_compiled)
        return velocity

    def sample(self, position: np.ndarray, seabed: float, t: float = 0.0) -> np.ndarray:
        return self.sample_many(np.asarray(position)[None, :], seabed, t)[0]

    def at_many(self, depths: np.ndarray, seabed: float) -> np.ndarray:
        """Legacy: ambient flow on the vertical through the origin."""
        z = np.asarray(depths, float)
        return self.sample_many(np.stack([np.zeros_like(z), np.zeros_like(z), z], axis=1), seabed)

    def at(self, depth: float, seabed: float) -> np.ndarray:
        return self.at_many(np.array([depth], float), seabed)[0]

    def as_dict(self, depth: float | None = None):
        """Definition for clients; with the water depth (m) a sea also lists its waves, so it can be drawn exactly."""
        out = {k: getattr(self, k) for k in ("surface_kn", "surface_dir", "mid_kn", "mid_dir",
                                             "bottom_kn", "bottom_dir", "turbulence")}
        if self.tide is not None:
            out["tide"] = self.tide.as_dict()
        if self.wave is not None:
            out["wave"] = self.wave.as_dict(depth) if hasattr(self.wave, "as_dict") else asdict(self.wave)
        if self.bypass_flow:
            out["bypass_flow"] = True
        if self.pycnocline_m:
            out["pycnocline_m"] = self.pycnocline_m
            out["pycnocline_thickness_m"] = self.pycnocline_thickness_m
        return out


# ── structures ───────────────────────────────────────────────────────────────
# Net pens (current.bypass_flow). Scenario assumptions, not measurements.
PEN_SHELTER = 0.3           # peak speed loss inside and behind a single-net pen (assumed; reports give 10-40%)
PEN_SHOULDER = 0.18         # peak speed-up just outside the pen flanks (assumed)


def pen_envelope(obstacles: list):
    """(centre (N, E), radius m, net bottom depth m) of the ``pen_net`` panels, or None without a pen.

    Taken from the panels' horizontal bounds so a moved, resized or billowed pen keeps its bypass flow in place.
    One pen per scene: the bounds of several pens would merge into one envelope.
    """
    from .world import Box
    panels = [o for o in obstacles if isinstance(o, Box) and o.kind == "pen_net"]
    if not panels:
        return None
    lows = []
    highs = []
    for panel in panels:
        c, s = math.cos(math.radians(panel.yaw_deg)), math.sin(math.radians(panel.yaw_deg))
        hx, hy, hz = (float(v) for v in panel.half)
        reach = np.array([abs(c) * hx + abs(s) * hy, abs(s) * hx + abs(c) * hy, hz])
        centre = np.asarray(panel.center, float)
        lows.append(centre - reach)
        highs.append(centre + reach)
    low = np.min(lows, axis=0)
    high = np.max(highs, axis=0)
    centre = np.array([(low[0] + high[0]) / 2, (low[1] + high[1]) / 2])
    radius = float(max(high[0] - low[0], high[1] - low[1]) / 2)
    return centre, max(radius, 0.5), float(high[2])


def lengths(vectors) -> np.ndarray:
    """Length of each row."""
    return np.sqrt(np.einsum("ni,ni->n", vectors, vectors))


class StructureFlow:
    """Water flow around the world's obstacles and over its seabed (habitat props are ignored).

    Slender members of any orientation follow ``flow_members``: measured mean wake, travelling vortex street and wake
    eddies. Ship hulls, wrecks, blocks and an uneven seabed are solved by ``flow_solver``. A quay turns the current
    along its face. A net pen slows the water by a constant share. No water crosses a surface; inside solids the
    flow is zero. ``seabed`` is the nominal depth and ``terrain`` the world's ``SeabedTerrain``, if any.
    """

    use_compiled = True                  # numba loop when available; the NumPy path is the reference

    def __init__(self, obstacles: list, bypass_flow=False, seabed: float = 30.0, terrain=None):
        from .site_dressing import NO_WAKE_KINDS
        from .world import Cylinder, Wall
        # Habitat props and small snaggable seabed items (SnagFeature, kind "snag") are left out: the
        # latter sit inside the near-bed log layer, whose roughness length already stands for them. So are
        # the inspection-site fittings that sit in that layer or are too small to shed a wake (NO_WAKE_KINDS).
        skip = {"habitat", "snag"} | NO_WAKE_KINDS
        cylinders = [o for o in obstacles if isinstance(o, Cylinder) and o.kind not in skip]
        bodies, rods = flow_solver.large_bodies(obstacles, skip)
        self.n_cyl = len(cylinders)
        self.members = flow_members.MemberSet(
            cylinders + [Cylinder("slender block", start, end, radius) for start, end, radius in rods])
        self.solved = [flow_solver.BodyFlow(group, seabed) for group in flow_solver.group_bodies(bodies)]
        if terrain is not None and terrain.relief >= flow_solver.SMALLEST_RELIEF_M:
            self.solved.append(flow_solver.TerrainFlow(terrain, seabed))
        # (obstacle, centre, half size, yaw in radians, solid inside) of the large bodies.
        self.boxes = [(body.obstacle, body.centre, body.half, body.yaw, not body.plates) for body in bodies]
        self.pen = pen_envelope(obstacles) if bypass_flow else None
        self.walls = [o for o in obstacles if isinstance(o, Wall)]
        self.quay = self._quay()
        self._pack_walls()
        self._street = None

    def _quay(self):
        """((north, east, cos, sin) of the face, half length) of the scene's quay, or None.

        Only a wall of kind "quay" has land behind it that turns the current. Tank walls and backdrops just stop
        what runs into them (``_wall``).
        """
        if len(self.walls) != 1 or self.walls[0].kind != "quay":
            return None
        wall = self.walls[0]
        angle = math.radians(wall.normal_deg)
        return np.array([wall.point[0], wall.point[1], math.cos(angle), math.sin(angle)], float), 0.5 * wall.width

    def _pack_walls(self):
        """Arrays for the compiled wall loop. The obstacles stay for the NumPy path."""
        count = len(self.walls)
        self.wall_p = np.zeros((count, 3))
        self.wall_n = np.zeros((count, 3))
        self.wall_t = np.zeros((count, 3))
        self.wall_w = np.zeros(count)
        self.wall_top = np.zeros(count)
        for row, wall in enumerate(self.walls):
            angle = math.radians(wall.normal_deg)
            normal = np.array([math.cos(angle), math.sin(angle), 0.0])
            self.wall_p[row] = np.asarray(wall.point, dtype=float)
            self.wall_n[row] = normal
            self.wall_t[row] = np.array([-normal[1], normal[0], 0.0])
            self.wall_w[row] = float(wall.width)
            self.wall_top[row] = float(wall.top)

    @property
    def empty(self) -> bool:
        return not (self.members.count or self.solved or self.walls or self.pen is not None)

    def sample(self, points: np.ndarray, current: CurrentProfile, seabed: float, heights=None,
               z0: float | None = None) -> np.ndarray:
        """Water velocity at points: the ambient profile with wakes, eddies and waves around the structures."""
        points = np.ascontiguousarray(points, float)
        mean, strength, heights = current.ambient_many(points[:, 2], seabed, heights, z0)
        energy, surfaces = self._large_scale(points, mean, heights, current, seabed, current.roughness(z0))
        members = self.members
        if members.count:
            wake, added, reflection = self._member_flow(points, mean, seabed, *self._vortex_street(current, seabed))
            energy = added if energy is None else energy + added
        total = mean + current.eddies_many(points, mean, strength, heights, seabed, energy)
        orbital = None
        if current.wave is not None:
            orbital = current.wave.velocity(points, current._clock, seabed, current.use_compiled)
            total += orbital
        if members.count:
            undisturbed = lengths(mean) + 2.0 * strength
            if orbital is not None:
                undisturbed += lengths(orbital)
            total = self._reflect(total + wake, undisturbed, reflection)
        return self._boundaries(points, total, surfaces)

    def _vortex_street(self, current, seabed) -> tuple:
        """Mutual shelter and shedding phase of the members. All queries of a tick share them."""
        state = (current._layer_cache, current.layer_travel(), (float(seabed), current.seed, *current.weight_key()))
        known = self._street
        if known is None or known[0] is not state[0] or known[1] is not state[1] or known[2] != state[2]:
            known = (*state, self.members.shelter(current.depth_average()), self.members.cell_phase(current, seabed))
            self._street = known
        return known[3:]

    def apply(self, points: np.ndarray, velocity: np.ndarray, travel=0.0) -> np.ndarray:
        """Disturbed velocities at points in a steady ambient flow ``velocity``, without eddies or waves.

        ``travel`` is the distance (m) the water has run past the members, which sets the shedding phase.
        """
        points = np.ascontiguousarray(points, float)
        mean = np.array(velocity, float)
        north, east, _ = mean.mean(axis=0)
        speed, direction = math.hypot(north, east) / KNOT, math.degrees(math.atan2(east, north))
        uniform = CurrentProfile(speed, direction, speed, direction, speed, direction, 0.0)
        seabed = max([solved.seabed for solved in self.solved] + [30.0])
        _, surfaces = self._large_scale(points, mean, np.full(len(points), np.inf), uniform, seabed, DEFAULT_Z0)
        members = self.members
        total = mean
        if members.count:
            phase = members.phase_after(np.max(travel) * members.cell_rate, 0)
            shelter = members.shelter(uniform.depth_average())
            wake, _, reflection = self._member_flow(points, mean, seabed, shelter, phase)
            total = self._reflect(mean + wake, lengths(mean), reflection)
        return self._boundaries(points, total, surfaces)

    def _large_scale(self, points, mean, heights, current, seabed, roughness):
        """Change ``mean`` for hulls, wrecks, blocks, the seabed and a quay.

        Returns the energy of their wake eddies, (N, 2) or None, and the surfaces: (distance, normal, layer) each.
        """
        energy = np.zeros((len(points), 2)) if self.solved else None
        surfaces = []
        read = flow_solver.read_tables
        if self.use_compiled and flow_solver.read_loop is not None:
            read = flow_solver.read_loop
        for solved in self.solved:
            distance = np.full(len(points), flow_solver.FAR)
            normal = np.zeros((len(points), 3))
            read(points, heights, mean, energy, solved.place, *solved.nodes, *solved.tables(current), solved.geometry,
                 max(float(roughness), 1e-6), bed_reference_height(seabed), solved.small_share, distance, normal)
            if len(solved.geometry):
                surfaces.append((distance, normal, flow_solver.BODY_LAYER_M))
            for block in solved.blocks:
                surfaces.append((*self._block(points, block), flow_solver.BODY_LAYER_M))
            for wreck in solved.plates:
                surfaces.append((*self._plates(points, wreck), flow_solver.BODY_LAYER_M))
        if self.quay is not None:
            turn = flow_solver.quay_flow
            if self.use_compiled and flow_solver.quay_loop is not None:
                turn = flow_solver.quay_loop
            surfaces.append((*turn(points, mean, *self.quay), flow_solver.QUAY_LAYER_M))
        return energy, surfaces

    def _block(self, points, block):
        if self.use_compiled and flow_solver.block_loop is not None:
            angle = math.radians(block.yaw_deg)
            return flow_solver.block_loop(points, np.asarray(block.center, float), np.asarray(block.half, float),
                                          math.cos(angle), math.sin(angle))
        return block.sdf_many(points)

    def _plates(self, points, wreck):
        if self.use_compiled and flow_solver.plate_loop is not None:
            return flow_solver.plate_loop(points, wreck.F, wreck.lo, float(wreck.h), wreck.origin, wreck.R,
                                          wreck.thickness)
        return flow_solver.plate_surface(points, wreck)

    def _member_flow(self, points, mean, seabed, shelter, phase):
        """(wake velocity, wake eddy energy, terms for ``_reflect``) of the slender members."""
        if self.use_compiled and flow_members.member_loop is not None:
            m = self.members
            found = flow_members.member_loop(
                np.ascontiguousarray(points, float), mean, float(seabed), m.start, m.axis, m.length, m.radius, m.joint,
                m.sleeve, m.cells, m.first, m.small_share, shelter[0], shelter[1], phase, flow_members.SIGNAL,
                flow_members.SIGNAL_SLOPE)
        else:
            found = flow_members.member_flow(points, mean, seabed, self.members, shelter[0], shelter[1], phase)
        wake, matrix, mirrored, near_matrix, near_mirrored, energy, inside = found
        return wake, energy, (matrix, mirrored, near_matrix, near_mirrored, inside)

    def _reflect(self, incident, undisturbed, reflection):
        if self.use_compiled and flow_members.reflect_loop is not None:
            return flow_members.reflect_loop(incident, undisturbed, *reflection)
        return flow_members.reflect_members(incident, undisturbed, *reflection)

    def _boundaries(self, points: np.ndarray, velocity: np.ndarray, surfaces) -> np.ndarray:
        """Net pen, surfaces of the large bodies and walls."""
        V = velocity
        if self.pen is not None:
            V = self._pen(points, V)
        meet = flow_solver.meet_surface
        if self.use_compiled and flow_solver.surface_loop is not None:
            meet = flow_solver.surface_loop
        for distance, normal, layer in surfaces:
            V = meet(V, distance, normal, layer)
        if self.quay is not None or not self.walls:
            return V
        if self.use_compiled and _compiled_walls is not None:
            return _compiled_walls(points, V, self.wall_p, self.wall_n, self.wall_t, self.wall_w, self.wall_top)
        for wall in self.walls:
            V = self._wall(points, V, wall)
        return V

    def _pen(self, X, U):
        """Porous net-pen shelter and flank acceleration (NumPy reference of ``_flow_accel.pen_flow``).

        Lengths are in pen radii. Inside the net and in its lee the horizontal flow drops by up to
        ``PEN_SHELTER``; just outside the flanks it rises by up to ``PEN_SHOULDER``. The lee starts at the
        upstream net (a short porous-blocking ramp ahead of it) and fades out between two and three radii from
        the centre and over 2 m below the net bottom. Vertical velocity is left unchanged.
        """
        centre, radius, depth = self.pen
        if self.use_compiled and _compiled_pen is not None:
            return _compiled_pen(np.ascontiguousarray(X, dtype=np.float64), np.ascontiguousarray(U, dtype=np.float64),
                                 centre, radius, depth, PEN_SHELTER, PEN_SHOULDER)
        x = (X[:, 0] - centre[0]) / radius
        y = (X[:, 1] - centre[1]) / radius
        radial = np.hypot(x, y)
        speed = np.hypot(U[:, 0], U[:, 1])
        active = (radial < 3) & (X[:, 2] < depth + 2) & (speed != 0)
        safe = np.where(speed == 0, 1.0, speed)
        along = (x * U[:, 0] + y * U[:, 1]) / safe
        across = np.abs(x * U[:, 1] - y * U[:, 0]) / safe
        shelter = (1 - smoothstep((across - 0.8) / 0.25)) * smoothstep((along + 1.2) / 0.4)
        shoulder = np.exp(-((across - 1.05) / 0.2) ** 2 - along ** 2)
        fade = (1 - smoothstep(radial - 2)) * smoothstep((depth + 2 - X[:, 2]) / 2)
        factor = np.where(active, 1 + fade * (PEN_SHOULDER * shoulder - PEN_SHELTER * shelter), 1.0)
        V = U.copy()
        V[:, :2] *= factor[:, None]
        return V

    @staticmethod
    def _wall(X, U, wall):
        dist, normal = wall.sdf_many(X)
        if not np.any(dist < 3.0):
            return U
        n = normal
        un = np.einsum("ni,ni->n", U, n)
        tangential = U - un[:, None] * n
        layer = np.clip(np.maximum(dist, 0.0) / 2.0, 1e-3, 1.0) ** (1.0 / 7.0)
        into = np.minimum(un, 0.0) * np.clip(dist / 3.0, 0.0, 1.0)
        away = np.maximum(un, 0.0)
        V = tangential * layer[:, None] + (into + away)[:, None] * n
        V[dist <= 0.0] = 0.0
        near = dist < 3.0
        return np.where(near[:, None], V, U)
