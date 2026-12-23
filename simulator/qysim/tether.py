"""Umbilical tether: lumped-mass cable from the topside reel to the ROV gland.

Model (research_notes/臍帶纜物理與收放文獻/, ranked gaps in simulators_and_current_model.md §Q4)
    * lumped masses joined by tension-only segments with the physical axial stiffness EA / l0 and
      near-critical internal damping, integrated implicitly along the cable (tether_solver.py), so
      stiffness no longer scales with deployed length (gap 3)
    * Morison drag split normal / tangential on the full local flow (World.current_at_many: ambient,
      turbulence, structure wakes) and Morison inertia of accelerating water (Froude-Krylov plus
      normal added mass), added mass normal to the cable only,
      mass and wet weight from one bulk density and diameter (gap 8)
    * a reel with drum inertia, brake and tender / motor rate commands; payout is passive in real
      practice, length enters at the spool end only (reel.py, gap 1)
    * optional moving fairlead with a substep-resolved reaction on the vessel (gap 5)
    * contact on nodes and on samples inside long segments, regularised Coulomb friction from the
      contact normal force, wraps for any cylinder orientation and the wreck field (tether_contact.py,
      gap 2); seabed and structure snags that tighten when pulled (tether_snag.py)
    * twist: net vehicle heading turns with a small restoring torque (gap 4)
    * failure: termination (gland) weak link below the cable strength, working-load warning,
      chafe accumulation on hard contact (gap 6)
    * options the simulator switches on (``TetherParams.with_overrides``) and the reference cases leave off: a mesh
      graded toward the vehicle with nodes held at corners (tether_mesh.py), a drag coefficient that depends on
      speed and strumming (tether_drag.py), slack pieces that push like slightly bowed columns instead of folding to
      a point (_cable_accel._push_columns), and contact with the vehicle's own hull (tether_hull.py)
X1 values are provisional (vehicles.py X1_TETHER_PARAMETERS); none is an X1 measurement.
"""

from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass, fields

import numpy as np

from . import tether_contact, tether_solver
from ._cable_accel import (COLUMN_ROWS, PROJECT_STEP_M, _own_hull as _own_hull_python, advance as _advance_compiled,
                           advance_batch_resume as _advance_batch, contact_valid as _valid_compiled,
                           columns, contact_velocity as _contact_compiled, integrate as _integrate_compiled,
                           own_hull as _own_hull_compiled, project as _project_compiled)
from .physics import G, RHO, cross3, q_matrix
from .reel import MIN_LENGTH_M, REEL_INV_MASS, Reel, ReelParams
from .tether_drag import CableDrag
from .tether_hull import CLEAR, OwnHull
from .tether_mesh import (NO_HULL, RECOVER_SPEED, SETTLE_SPEED, CableMesh, pick_samples, refine_bends,
                          spread_samples)
from .tether_snag import SnagParams, SnagTracker
from .vehicles import X1_PARAMETERS, X1_TETHER_PARAMETERS
from .vessel_contact import NO_PLANES, fairlead_drop, vessel_cable_contact
from .flow import FlowAccelerometer
from .world import World

# Rolling stream of solver events for clients (optional state.tether.events). Matches the radio-window
# length used by tether_ops so a late-joining viewer still sees the recent break / snag / stall / twist.
# Cap the in-memory queue itself — do not let it grow for the whole connection and only trim on send.
EVENT_LIMIT = 32
TWIST_WARN_TURNS = 2.0          # same console threshold as tether_ops (warning only; no extra force)
CANDIDATE_SLACK_M = 0.5         # the cable may move this far before its list of nearby obstacles is gathered again


class EventQueue(deque):
    """Bounded event deque that also counts every append for pilot-log cursor tracking."""

    def __init__(self, maxlen: int = EVENT_LIMIT):
        super().__init__(maxlen=maxlen)
        self.total = 0

    def append(self, item) -> None:  # noqa: ANN001 — event dicts from several solvers
        super().append(item)
        self.total += 1

    def extend(self, items) -> None:  # noqa: ANN001
        for item in items:
            self.append(item)

    def clear(self) -> None:
        super().clear()
        self.total = 0

GLAND_BODY = np.array(X1_PARAMETERS["gland_body"]["value"])     # tether strain-relief gland, rear of the hull
_FULLY_WET = np.empty((0, 2))
_PLAIN_DRAG = np.empty(0)           # no per-node factor on cd_normal
_NO_COLUMNS = np.empty((0, COLUMN_ROWS))        # slack pieces carry nothing
_NONE_HELD = np.empty(0, np.int64)


def submerged_lengths(rest, down):
    """Integrate the linear nodal weights over the wet part of each span, given signed immersion."""
    a, b = down[:-1], down[1:]
    fraction = np.ones_like(rest, dtype=float)
    fraction[(a < 0) & (b < 0)] = 0.
    crossing = (a < 0) != (b < 0)
    fraction[crossing] = np.maximum(a[crossing], b[crossing]) / np.abs(a[crossing] - b[crossing])
    # For a wet interval of fractional length f, the two shape functions integrate to f - f²/2 and f²/2.
    far = .5 * rest * fraction ** 2
    near = rest * fraction - far
    wet = np.zeros(len(down))
    wet[:-1] += np.where(a < 0., far, near)
    wet[1:] += np.where(a < 0., near, far)
    return wet


def _x1(key):
    return X1_TETHER_PARAMETERS[key]["value"]


@dataclass
class TetherParams:
    segments: int = _x1("segments")
    max_segments: int = _x1("max_segments")
    fine_segments: int = _x1("fine_segments")
    min_segment_m: float = _x1("min_segment_m")
    contact_sample_m: float = _x1("contact_sample_m")
    diameter: float = _x1("diameter")
    density: float = _x1("density")
    mass_per_m: float | None = None          # override of density * area (kg/m in air)
    wet_weight_per_m: float | None = None    # override of mass_per_m - RHO * area (kg/m, + sinks)
    added_mass_normal: float = _x1("added_mass_normal")
    ea: float = _x1("ea")
    damping_ratio: float = _x1("damping_ratio")
    cd_normal: float = _x1("cd_normal")
    cd_tangent: float = _x1("cd_tangent")
    max_length: float = _x1("max_length")
    breaking_n: float = _x1("breaking_n")
    termination_ratio: float = _x1("termination_ratio")
    working_load_ratio: float = _x1("working_load_ratio")
    reel_drum_mass_kg: float = _x1("reel_drum_mass_kg")
    reel_free_drag_n: float = _x1("reel_free_drag_n")
    reel_brake_hold_n: float = _x1("reel_brake_hold_n")
    reel_feed_rate: float = _x1("reel_feed_rate")
    reel_feed_force_n: float = _x1("reel_feed_force_n")
    reel_haul_rate: float = _x1("reel_haul_rate")
    reel_pull_cap_n: float = _x1("reel_pull_cap_n")
    reel_servo_tau: float = _x1("reel_servo_tau")
    auto_setpoint_n: float = _x1("auto_setpoint_n")
    auto_deadband_n: float = _x1("auto_deadband_n")
    auto_gain: float = _x1("auto_gain")
    auto_slack_rate: float = _x1("auto_slack_rate")
    stall_speed: float = _x1("stall_speed")
    stall_time: float = _x1("stall_time")
    reel_mode: str = "free"
    gj: float = _x1("gj")
    node_radius: float = _x1("node_radius")
    mu_static: float = _x1("mu_static")
    mu_kinetic: float = _x1("mu_kinetic")
    stribeck_v: float = _x1("stribeck_v")
    friction_regular_v: float = _x1("friction_regular_v")
    chafe_limit_j: float = _x1("chafe_limit_j")
    chafe_failure: bool = _x1("chafe_failure")
    snag_hook_tension_n: float = _x1("snag_hook_tension_n")
    snag_hook_speed: float = _x1("snag_hook_speed")
    snag_hook_angle_deg: float = _x1("snag_hook_angle_deg")
    snag_release_angle_deg: float = _x1("snag_release_angle_deg")
    snag_release_s: float = _x1("snag_release_s")
    snag_tighten_fraction: float = _x1("snag_tighten_fraction")
    snag_tighten_rate: float = _x1("snag_tighten_rate")
    snag_tighten_max: float = _x1("snag_tighten_max")
    snag_pin_stiffness: float = _x1("snag_pin_stiffness")
    snag_pin_damping: float = _x1("snag_pin_damping")
    snag_cooldown_s: float = _x1("snag_cooldown_s")
    substeps: int = _x1("substeps")
    contact_cache_m: float = _x1("contact_cache_m")
    accelerated: bool = _x1("accelerated")

    float_area: float = _x1("float_area")
    float_density: float = _x1("float_density")
    ei: float = _x1("ei")
    set_radius_m: float = _x1("set_radius_m")
    bend_damping_ratio: float = _x1("bend_damping_ratio")
    deck_drag_n: float = _x1("deck_drag_n")
    end_segment_m: float = _x1("end_segment_m")
    hull_segment_rad: float = _x1("hull_segment_rad")
    hull_shelter_m: float = _x1("hull_shelter_m")
    mesh_growth: float = _x1("mesh_growth")
    mesh_segments: int = _x1("mesh_segments")
    mesh_max_segments: int = _x1("mesh_max_segments")
    contact_segment_m: float = _x1("contact_segment_m")
    strum_even: float = _x1("strum_even")
    strum_uneven: float = _x1("strum_uneven")
    strum_even_shear: float = _x1("strum_even_shear")
    strum_taut_low: float = _x1("strum_taut_low")
    strum_taut_high: float = _x1("strum_taut_high")
    strum_cycles: float = _x1("strum_cycles")
    # Off by default: a bare TetherParams() is the plain solver of the published comparisons, with equal pieces that
    # carry nothing when slack and one drag coefficient. ``with_overrides`` switches all three on for the simulator.
    adaptive: bool = False
    strumming: bool = False
    columns: bool = False

    # ── derived values ────────────────────────────────────────────────────
    @property
    def area(self) -> float:
        return math.pi * (self.diameter / 2) ** 2 + self.float_area

    @property
    def mass(self) -> float:
        """Mass per metre in air (kg/m)."""
        if self.mass_per_m is not None:
            return self.mass_per_m
        return self.density * math.pi * (self.diameter / 2) ** 2 + self.float_density * self.float_area

    @property
    def wet_weight(self) -> float:
        """Net weight in sea water per metre (kg/m, positive sinks, negative floats)."""
        if self.wet_weight_per_m is not None:
            return self.wet_weight_per_m
        return self.mass - RHO * self.area

    @property
    def gland_breaking_n(self) -> float:
        return self.breaking_n * self.termination_ratio

    @property
    def warn_n(self) -> float:
        """Rated working load of the cable (replaces the former arbitrary 250 N warning)."""
        return self.breaking_n * self.working_load_ratio

    @property
    def gland_warn_n(self) -> float:
        return self.gland_breaking_n * self.working_load_ratio

    @property
    def internal_damping(self) -> float:
        """Segment damping c = zeta * sqrt(EA * w) in N s/m (MoorDyn BA rule, per unit strain rate * l)."""
        return self.damping_ratio * math.sqrt(self.ea * self.mass)

    def reel_params(self) -> ReelParams:
        return ReelParams(self.reel_drum_mass_kg, self.reel_free_drag_n, self.reel_brake_hold_n,
                          self.reel_feed_rate, self.reel_feed_force_n, self.reel_haul_rate,
                          self.reel_pull_cap_n, self.reel_servo_tau, self.auto_setpoint_n,
                          self.auto_deadband_n, self.auto_gain, self.auto_slack_rate,
                          self.stall_speed, self.stall_time, self.deck_drag_n)

    def snag_params(self) -> SnagParams:
        return SnagParams(self.snag_hook_tension_n, self.snag_hook_speed, self.snag_hook_angle_deg,
                          self.snag_release_angle_deg, self.snag_release_s, self.snag_tighten_fraction,
                          self.snag_tighten_rate, self.snag_tighten_max, self.snag_pin_stiffness,
                          self.snag_pin_damping, self.snag_cooldown_s)

    @classmethod
    def with_overrides(cls, overrides: dict | None) -> "TetherParams":
        """The cable the simulator flies with, plus a scenario's own values."""
        names = {f.name for f in fields(cls)}
        live = {"adaptive": True, "strumming": True, "columns": True}
        return cls(**{**live, **{k: v for k, v in (overrides or {}).items() if k in names}})


class Tether:
    def __init__(self, world: World, spool_ned: np.ndarray, rov_gland_ned: np.ndarray,
                 length: float | None = None, params: TetherParams | None = None, gland_body=None, hull=None):
        """``hull``: the vehicle's ``tether_hull.hull_slab``; the cable then stays outside the vehicle."""
        self.p = params or TetherParams()
        self.gland_body = np.asarray(GLAND_BODY if gland_body is None else gland_body, float)
        self.hull = hull
        self.own_hull = None if hull is None else OwnHull(hull, self.gland_body, self.p.hull_shelter_m)
        self.hull_force = np.zeros(3)           # push of the cable lying on the vehicle, N (NED)
        self.world = world
        self.spool = np.array(spool_ned, float)
        self.spool_velocity = np.zeros(3)
        self.force_on_spool = np.zeros(3)
        span = float(np.linalg.norm(rov_gland_ned - self.spool))
        total = min(self.p.max_length, length or max(5.0, span * 1.25))
        grading = NO_HULL if hull is None else self.own_hull.grading(self.p.hull_segment_rad)
        self.mesh = CableMesh(self.p, total, grading) if self.p.adaptive else None
        if self.mesh is not None:
            self.l0 = self.mesh.lengths(total)
            count = len(self.l0)
            self.l_nom = float(self.l0[0])
        else:
            count = max(1, int(round(total / max(total / self.p.segments, self.p.min_segment_m))))
            self.l_nom = total / count
            self.l0 = np.full(count, self.l_nom)
        self.x = self._bight(self.spool, np.asarray(rov_gland_ned, float), total, count)
        self.drag = CableDrag(self.p, count + 1) if self.p.strumming else None
        self.v = np.zeros_like(self.x)
        self.chafe = np.zeros(count)
        self.reel = Reel(self.p.reel_params(), self.p.mass, self.p.max_length, self.p.reel_mode)
        self.snags = SnagTracker(self.p.snag_params())
        self.broken = False
        self.break_reason = ""
        self.fracture = None
        self.tail = None
        self._on_gland = False
        self._settling = False                  # settle() relaxes the initial guess; it must not break the cable
        self.tension_rov = 0.0
        self.tension_spool = 0.0
        self.tension_max = 0.0
        self.force_on_rov = np.zeros(3)
        self.contact_nodes = 0
        self.snag_names: list[str] = []
        self.wraps: dict[str, float] = {}
        self.events = EventQueue(EVENT_LIMIT)
        self.turns = 0.0
        self._twist_warned = False
        self._heading = None
        self._seg_tension = np.zeros(count)
        self.last_batch_complete = False
        self.last_batch_refreshes = 0
        self._stepped = False
        self._laid_out = False
        self._cand: list[int] = []              # indices of the obstacles near the cable
        self._cand_box = None
        self._contacts = None
        self._contact_key = None
        self._wrap_contacts = None
        self._gaps = np.empty(0)
        self._touches = False
        self._flow_accel = FlowAccelerometer()      # filtered water acceleration at the nodes (fluid inertia)
        self._flow_asked = None                     # (nodes, picked nodes, sample points) handed out by flow_points
        self._clear = np.empty(0)                   # distance of nodes 1, 2, ... to the nearest surface, last seen

    # ── length and reel commands ──────────────────────────────────────────
    @property
    def length(self) -> float:
        """Deployed (unstretched) length."""
        return float(self.l0.sum())

    @length.setter
    def length(self, value: float) -> None:
        """Scenario / test set-up only: rescale every segment at once. Operators use the reel."""
        total = float(np.clip(value, MIN_LENGTH_M, self.p.max_length))
        self.l0 *= total / self.length

    @property
    def seg_len(self) -> float:
        return self.length / len(self.l0)

    @property
    def auto_payout(self) -> bool:
        return self.reel.mode == "auto"

    @auto_payout.setter
    def auto_payout(self, value: bool) -> None:
        """Legacy toggle: on = constant-tension controller, off = hold the current length."""
        self.reel.command("auto" if value else "hold")

    def payout(self, metres: float) -> None:
        """Legacy ``payout`` message: move the deployed length by ``metres`` at the reel's rate."""
        base = self.reel.target if self.reel.target is not None else self.length
        self.reel.request_length(base + metres, self.length)

    def reel_command(self, command: str) -> None:
        self.reel.command(command)

    def layout(self, points: list) -> None:
        """Lay the cable along a polyline (spool -> ... -> gland), e.g. pre-wrapped around a pile."""
        pts = np.asarray(points, float)
        seg = np.linalg.norm(np.diff(pts, axis=0), axis=1)
        s = np.concatenate([[0.0], np.cumsum(seg)])
        total = float(s[-1])
        length = min(self.p.max_length, total * 1.02)
        if self.mesh is not None:
            self.l0 = refine_bends(pts, s, self.mesh.lengths(length), self.p.mesh_max_segments)
            count = len(self.l0)
            self.l_nom = float(self.l0[0])
        else:
            count = self.p.segments
            self.l_nom = length / count
            self.l0 = np.full(count, self.l_nom)
        self.x = self._along(pts, s, self.l0)
        self.v = np.zeros_like(self.x)
        self.chafe = np.zeros(count)
        self._seg_tension = np.zeros(count)
        self.snags.clear()
        self._laid_out = True
        self._reset_flow_nodes()
        self._contacts = None

    @staticmethod
    def _along(points: np.ndarray, s: np.ndarray, rest: np.ndarray) -> np.ndarray:
        """Nodes on the polyline ``points`` (arc length ``s``), spaced in proportion to ``rest``."""
        share = np.concatenate([[0.0], np.cumsum(rest)])
        targets = share * (s[-1] / share[-1])
        targets[-1] = s[-1]
        return np.stack([np.interp(targets, s, points[:, k]) for k in range(3)], axis=1)

    def _bight(self, a: np.ndarray, b: np.ndarray, length: float, n: int, rest: np.ndarray | None = None) -> np.ndarray:
        """Nodes along a smooth slack curve of arc length ``length`` from ``a`` to ``b``.

        ``rest`` gives the rest lengths of the ``n`` pieces; by default those of this cable when it has ``n``.

        The excess cable hangs as a bight that sags a little and streams down-current (how a
        near-neutral umbilical actually lies), instead of being squeezed onto the straight line."""
        mid = 0.5 * (a + b)
        cur = self.world.current.mean_at(float(mid[2]), self.world.seabed_depth)
        side = np.array([cur[0], cur[1], 0.0])
        if np.linalg.norm(side) < 1e-3:                       # slack water: bow out sideways
            ab = b - a
            side = np.array([-ab[1], ab[0], 0.0])
            if np.linalg.norm(side) < 1e-6:
                side = np.array([0.0, 1.0, 0.0])
        side /= np.linalg.norm(side)
        if rest is None:
            rest = self.l0 if len(self.l0) == n else np.full(n, length / n)
        bow = side * 0.8 + np.array([0.0, 0.0, 0.6])          # downstream and a bit deeper
        bow /= np.linalg.norm(bow)
        tt = np.linspace(0.0, 1.0, 400)[:, None]

        def curve(h: float) -> np.ndarray:
            c = mid + bow * h
            return (1 - tt) ** 2 * a + 2 * (1 - tt) * tt * c + tt ** 2 * b

        def arc(h: float) -> float:
            return float(np.linalg.norm(np.diff(curve(h), axis=0), axis=1).sum())

        lo, hi = 0.0, max(1.0, length)
        if arc(0.0) >= length:
            pts = curve(0.0)
        else:
            while arc(hi) < length:
                hi *= 2
            for _ in range(40):
                h = 0.5 * (lo + hi)
                lo, hi = (h, hi) if arc(h) < length else (lo, h)
            pts = curve(0.5 * (lo + hi))
        # keep it out of the seabed and below the surface
        pts[:, 2] = np.clip(pts[:, 2], 0.0, self.world.seabed_depth - 0.05)
        seg = np.linalg.norm(np.diff(pts, axis=0), axis=1)
        s = np.concatenate([[0.0], np.cumsum(seg)])
        cable = self._along(pts, s, rest)
        drop = fairlead_drop(self.world.support_vessel, cable, length, self.p.node_radius, rest)
        if drop is not None:
            below = rest[len(drop) - 1:]
            hanging = self._bight(drop[-1], b, float(below.sum()), len(below), below)
            return np.vstack((drop[:-1], hanging))
        return cable

    def seat_training_wrap(self, rov_pos: np.ndarray, rov_q: np.ndarray) -> None:
        """Seat the instructor's geometric helix before the clock resumes.

        The initial guess may cross the skirt or ladder. Its transient contact projection is
        initialization work, not an overload or wear caused by the pilot. Preserve pilot history.
        """
        history = self.events
        self.events = EventQueue()
        drum = self.reel
        self.reel = Reel(self.p.reel_params(), self.p.mass, self.p.max_length, "hold")
        turns, warned, heading = self.turns, self._twist_warned, self._heading
        try:
            self.settle(.5, rov_pos, rov_q)
            self.chafe.fill(0.)
        finally:
            self.events = history
            self.reel = drum
            self.turns, self._twist_warned, self._heading = turns, warned, heading

    def settle(self, seconds: float, rov_pos: np.ndarray, rov_q: np.ndarray, dt: float = 0.01) -> None:
        """Let the cable relax in the current with the ROV held still and the reel braked."""
        mode, target = self.reel.mode, self.reel.target
        self.reel.command("hold")
        self._settling = True
        try:
            for _ in range(int(seconds / dt)):
                self.step(dt, 0.0, rov_pos, rov_q, np.zeros(3))
        finally:
            self._settling = False
        self.reel.command(mode)
        self.reel.target = target
        self.reel.state[0] = 0.0
        self.v[:] = 0.0
        self.events.clear()
        self.reel.events.clear()
        self.snags.clear()
        self.snags.events.clear()
        self.turns = 0.0
        self._twist_warned = False
        self._heading = None

    # ── discretisation ────────────────────────────────────────────────────
    def _node_masses(self):
        """Per-node structural mass, normal added mass and hydrodynamic length (half segments at ends)."""
        lw = np.zeros(len(self.l0) + 1)
        lw[:-1] += 0.5 * self.l0
        lw[1:] += 0.5 * self.l0
        ms = self.p.mass * lw
        ma = self.p.added_mass_normal * RHO * self.p.area * lw
        return np.maximum(ms, 1e-9), ma, lw

    def _water_loads(self, lw, fairlead_end):
        """Per-node wet length and net downward weight (N) at the same cadence as the flow samples."""
        wave = getattr(self.world.current, "wave", None)            # a plain current of the test tools has none
        amplitude = .5 * wave.height_m if wave is not None else 0.
        if self.x[:, 2].min() >= amplitude and (fairlead_end is None or fairlead_end[2] >= amplitude):
            return _FULLY_WET
        points = self.x
        if fairlead_end is not None:
            points = self.x.copy()
            points[0] = fairlead_end
        down = points[:, 2]
        if wave is not None:
            surface = wave.surface_down(points, self.world.current._clock, self.world.seabed_depth)
            down = down - surface
        if down.min() >= 0.:
            return _FULLY_WET
        wet = submerged_lengths(self.l0, down)
        weight = self.p.wet_weight * G * wet + self.p.mass * G * (lw - wet)
        return np.column_stack((wet, weight))

    def _at_corner(self, node: int) -> bool:
        """Whether the cable slides round a corner at ``node``. Both legs then run at the same speed u, so the node,
        which stands on the line halving the bend, carries u / cos(bend / 2) along that line."""
        return self.mesh is not None and bool((self.mesh.held == node).any())

    def _speed_along(self, node: int, along: np.ndarray) -> np.ndarray:
        """Velocity of the cable at ``node`` as the piece with direction ``along`` sees it."""
        v = self.v[node]
        return (v @ along) * along if self._at_corner(node) else v

    def _insert_node(self, seg: int, frac: float) -> None:
        """Split segment ``seg`` at ``frac`` (0 = spool-side node) without changing the cable shape."""
        self._contacts = None
        along = self.x[seg + 1] - self.x[seg]
        along /= max(float(np.linalg.norm(along)), 1e-9)
        vel = (1.0 - frac) * self._speed_along(seg, along) + frac * self._speed_along(seg + 1, along)
        self._edit_flow_nodes(lambda a: np.insert(a, seg + 1, (1.0 - frac) * a[seg] + frac * a[seg + 1], axis=0))
        if self.drag is not None:
            shaken = self.drag.shaken
            self.drag.shaken = np.insert(shaken, seg + 1, (1.0 - frac) * shaken[seg] + frac * shaken[seg + 1])
        if self.mesh is not None:
            self.mesh.node_added(seg + 1)
        point = (1.0 - frac) * self.x[seg] + frac * self.x[seg + 1]
        rest = self.l0[seg]
        self.x = np.insert(self.x, seg + 1, point, axis=0)
        self.v = np.insert(self.v, seg + 1, vel, axis=0)
        self.l0 = np.concatenate([self.l0[:seg], [frac * rest, (1.0 - frac) * rest], self.l0[seg + 1:]])
        self.chafe = np.insert(self.chafe, seg, self.chafe[seg])
        self._seg_tension = np.insert(self._seg_tension, seg, self._seg_tension[seg])

    def _edit_flow_nodes(self, edit) -> None:
        """Keep the per-node water-acceleration history aligned when nodes are inserted or removed."""
        meter = self._flow_accel
        if isinstance(meter, FlowAccelerometer) and meter.previous is not None and len(meter.previous) == len(self.x):
            meter.previous = edit(meter.previous)
            meter.value = edit(meter.value)

    def _reset_flow_nodes(self) -> None:
        """Nodes jumped (lay-out, teleport): restart the water-acceleration estimate instead of
        reading the jump as an acceleration of the water."""
        if isinstance(self._flow_accel, FlowAccelerometer):
            self._flow_accel.reset()
        if self.drag is not None:
            self.drag.shaken = np.zeros(len(self.x))
        if self.mesh is not None:
            self.mesh.forget()

    def split_segment(self, seg: int, frac: float) -> None:
        self._insert_node(seg, frac)

    def merge_at(self, node: int) -> None:
        self._remove_node(node)

    def _remove_node(self, node: int) -> None:
        """Merge the two segments that meet at interior ``node``.

        Its mass goes to its two neighbours and takes its momentum along, so the cable neither gains nor
        loses way; averaging two velocities can only lower the kinetic energy. A neighbour at a corner only takes
        up the difference in speed along the cable: the obstacle carries what the change of direction asks for."""
        self._contacts = None
        self._edit_flow_nodes(lambda a: np.delete(a, node, axis=0))
        half = 0.5 * self.l0
        for side, gained in ((node - 1, half[node]), (node + 1, half[node - 1])):
            own = (half[side - 1] if side > 0 else 0.0) + (half[side] if side < len(half) else 0.0)
            change = self.v[node] - self.v[side]
            if self._at_corner(side):
                along = self.x[node] - self.x[side]
                along /= max(float(np.linalg.norm(along)), 1e-9)
                speed = float(self.v[side] @ along)
                change = (change @ along) * (self.v[side] / speed if abs(speed) > 0.01 else along)
            self.v[side] += gained / (own + gained) * change
        if self.drag is not None:
            self.drag.shaken = np.delete(self.drag.shaken, node)
        if self.mesh is not None:
            self.mesh.node_removed(node)
        self.l0[node - 1] += self.l0[node]
        self.l0 = np.delete(self.l0, node)
        self.chafe[node - 1] = max(self.chafe[node - 1], self.chafe[node])
        self.chafe = np.delete(self.chafe, node)
        self._seg_tension[node - 1] = max(self._seg_tension[node - 1], self._seg_tension[node])
        self._seg_tension = np.delete(self._seg_tension, node)
        self.x = np.delete(self.x, node, axis=0)
        self.v = np.delete(self.v, node, axis=0)

    def _resegment(self) -> None:
        """Payout grows segment 0; split it when long, merge it when short, coarsen when too many."""
        if self.mesh is not None:
            self.l_nom = self.mesh.spool_piece(self.length)
        target = self.l_nom
        while self.l0[0] > 1.5 * target:
            self._insert_node(0, 1.0 - target / self.l0[0])
        shortest = 0.3 * target
        if self.mesh is not None and len(self.mesh.held) and self.mesh.held[0] == 1:
            shortest = min(shortest, 0.6 * self.p.contact_segment_m)        # the cable bends over something here
        while len(self.l0) > 1 and self.l0[0] < shortest:
            self._remove_node(1)
        if self.mesh is not None or len(self.l0) <= self.p.max_segments:
            return
        hooked = [h.s_rov for h in self.snags.hooks]
        while len(self.l0) > self.p.max_segments:
            n = len(self.l0)
            last = n - 1 - self.p.fine_segments
            if last <= 1:
                break
            pair = self.l0[1:last] + self.l0[2:last + 1]
            from_end = np.cumsum(self.l0[::-1])[::-1]          # rest length from node j to the gland
            order = np.argsort(pair, kind="stable")
            for k in order:
                node = int(k) + 2
                if not any(abs(from_end[node] - s) < 1e-6 for s in hooked):
                    self._remove_node(node)
                    break
            else:
                break

    # ── simulation ───────────────────────────────────────────────────────
    def step(self, dt: float, t_now: float, rov_pos: np.ndarray, rov_q: np.ndarray,
             rov_vel_world: np.ndarray, omega_body: np.ndarray | None = None, *,
             fairlead_end: np.ndarray | None = None) -> np.ndarray:
        """Advance the cable and return the body-frame wrench [F; M] applied to the ROV.

        fairlead_end is the vessel outlet's NED position at t + dt, held fixed when omitted.
        force_on_spool is the tick-mean line force on this outlet in world NED (N).
        """
        if fairlead_end is not None:
            fairlead_end = np.array(fairlead_end, float)
            if fairlead_end.shape != (3,) or not np.isfinite(fairlead_end).all():
                raise ValueError("fairlead_end must be a finite NED vector")
            if not math.isfinite(dt) or dt <= 0.0:
                raise ValueError("moving fairlead requires a positive finite step")
            self.spool_velocity = (fairlead_end - self.spool) / dt
        else:
            self.spool_velocity = np.zeros(3)
        self.force_on_spool = np.zeros(3)
        p = self.p
        axes = q_matrix(rov_q)                      # columns: body axes in NED
        lever = axes @ self.gland_body
        gland = rov_pos + lever
        rov_vel = np.array(rov_vel_world, float)
        spin = np.zeros(3) if omega_body is None else axes @ np.asarray(omega_body, float)
        gland_vel = rov_vel + cross3(spin, lever)
        h = dt / p.substeps
        reseated = self._reseat(gland)
        if self._on_gland or not self.broken:
            # Since the last tick the vehicle has gained speed, so its gland is not quite where this end was left. The
            # end covers that gap over the whole tick: within one substep it would be a jerk of 1 m/s for every
            # millimetre, and a taut cable answers with sqrt(EA m) = 92 N for each m/s.
            end = self.x[0 if self._on_gland else -1].copy()
            gland_vel = (gland + gland_vel * dt - end) / dt
            gland = end
        # Full local flow (ambient + turbulence + structure wakes) and its filtered rate of change.
        water = self._water(t_now, reseated)
        self._cur = water
        water_accel = self._flow_accel.update(water, dt)
        self._gather_obstacles()
        contacts = self._reuse_contacts()
        ms, ma, lw = self._node_masses()
        loads = self._water_loads(lw, fairlead_end)
        if len(loads):
            ma *= loads[:, 0] / lw
        column = _NO_COLUMNS
        if p.columns:
            column = np.empty((len(self.l0), COLUMN_ROWS))
            columns(self.l0, ms, lw, p.ei, p.set_radius_m, p.bend_damping_ratio, h, column)
        reel = self.reel.prepare(self.length)
        if self._on_gland:
            # Reverse the offcut so the solver's free end is the cut. The root is a moving eye, no drum.
            reel[REEL_INV_MASS] = 0.0
            self.spool = gland
        pin_seg, pin_s, pin_target, pin_k, pin_c, pin_cap = self.snags.pins(self.l0)
        pin_force = np.zeros(len(pin_seg))
        body = CLEAR
        if self.own_hull is not None and not self.broken:
            body = self.own_hull.prepare(self.x, self.l0, np.asarray(rov_pos, float), axes, rov_vel, spin)
            if len(body):
                water = self.own_hull.shelter(self.x, body, water)
        gain = _PLAIN_DRAG
        if self.drag is not None:
            gain = self.drag.factors(self.x, self.v, water, self._seg_tension, ms, ma, lw, dt)
        held = self.mesh.held if self.mesh is not None and not self.broken else _NONE_HELD
        reaction = np.zeros(6)
        tension = np.zeros(len(self.l0))
        args = (water, water_accel, ms, ma, lw, gland, gland_vel, h, reel, pin_seg, pin_s, pin_target, pin_k,
                pin_c, pin_cap, pin_force, tension, fairlead_end is not None, loads, gain, held, body, reaction, column)
        moving_hull = fairlead_end is not None or self._on_gland or self._settling
        hull = vessel_cable_contact(self, dt, ms, ma) if moving_hull else None
        complete = False
        if p.accelerated and _advance_batch is not None and p.contact_cache_m > 0:
            complete, f_rov, peaks, contacts = self._run_batch(contacts, *args, hull)
        self.last_batch_complete = bool(complete)
        self._stepped = True
        if not complete:
            f_rov, peaks, contacts = self._run_loop(contacts, *args, hull=hull)
        self.force_on_spool /= p.substeps
        if len(loads) and not self._on_gland:
            # The clamped end carries its share of the exposed span's weight directly.
            self.force_on_spool[2] += self.p.mass * G * (lw[0] - loads[0, 0])
        if fairlead_end is not None:
            self.spool = fairlead_end
            self.x[0] = fairlead_end
        self._seg_tension = tension
        self.tension_spool = float(tension[0])
        self.tension_rov = float(peaks[1])
        self.tension_max = float(peaks[0])
        self.reel.finish(dt, t_now)
        self._contacts = contacts
        self._clear = contacts.dist0[:contacts.node_count]
        was_connected = not self.broken
        self._peak_segment = int(peaks[2])
        self._update_metrics(contacts, pin_force, dt, t_now)
        if was_connected and self.broken and self.break_reason != "gland":
            self._separate()
        elif self.tail is not None:
            # Both halves were integrated as one line during the failure tick. Advance separately thereafter.
            self.tail.step(dt, t_now, rov_pos, rov_q, rov_vel_world, omega_body)
            self.tension_rov = self.tail.tension_rov
            self.tension_max = max(self.tension_max, self.tail.tension_max)
            self.events.extend(self.tail.events)
            self.tail.events.clear()
            f_rov = self.tail.force_on_rov
        if not self._on_gland:
            self._remesh(contacts)
        wrench = np.zeros(6)
        if self._on_gland:
            self.force_on_rov = f_rov
            return wrench
        if self.broken and not was_connected and self.tail is None:
            self.tension_rov = 0.0
        if self.broken and (was_connected or self.tail is None):
            self.force_on_rov = np.zeros(3)
            return wrench
        self.force_on_rov = f_rov
        moment = cross3(lever, f_rov)
        if not self.broken:
            moment[2] += self._twist_moment(axes[:, 0])
        self.hull_force = reaction[:3] / dt         # cable lying on the hull pushes it as well
        if len(body):
            self.force_on_rov = f_rov = f_rov + self.hull_force
            moment = moment + reaction[3:] / dt
        wrench[:3] = f_rov @ axes
        wrench[3:] = moment @ axes
        return wrench

    def flow_points(self) -> np.ndarray:
        """Where the water is sampled this tick. A room asks for these to sample all its vehicles in one call.

        Nodes that stand closer together than the water varies share samples (``tether_mesh.pick_samples``)."""
        points = self.x
        pick = None
        if self.mesh is not None:
            pick = np.empty(len(self.x), np.int64)
            pick = pick[:pick_samples(self.l0, self._clear, pick)]
            points = self.x[pick]
        self._flow_asked = self.x, pick, points
        return points

    def _water(self, t_now: float, moved: bool) -> np.ndarray:
        """Water velocity at every node. ``moved``: the nodes were shifted since ``flow_points`` was last asked."""
        asked = self._flow_asked
        if asked is not None and (moved or asked[0] is not self.x):
            self.world.take_bundled_current(asked[2])       # the room sampled nodes that are no longer there
            asked = None
        if asked is None:
            self.flow_points()
            asked = self._flow_asked
        self._flow_asked = None
        _, pick, points = asked
        water = self.world.current_at_many(points, t_now)
        if len(points) == len(self.x):
            return water
        out = np.empty_like(self.x)
        spread_samples(self.l0, pick, water, out)
        return out

    def _remesh(self, contacts) -> None:
        """Mesh changes after a tick. ``contacts`` and ``_gaps`` describe the arrays as they were stepped."""
        self._resegment()
        # no contacts: a snag or the reel has just changed the nodes, so look again next tick
        if self.mesh is not None and not self.broken and self._contacts is not None:
            self.mesh.update(self, contacts, self._gaps, self._touches)

    def translate(self, delta: np.ndarray) -> None:
        """Move the cable with a teleported vehicle: nodes 1..n shift by ``delta``, the spool stays.

        The spool segment takes up the change; if it got longer the extra rest length is treated as
        paid out (a teleport is not physical, and a stiff cable must not see it as a stretch)."""
        if self.broken:
            if self.tail is not None:
                self.tail.x += np.asarray(delta, float)
                self.tail._reset_flow_nodes()
            return
        self.x[1:] += np.asarray(delta, float)
        self.x[0] = self.spool
        self._reset_flow_nodes()
        span = float(np.linalg.norm(self.x[1] - self.x[0]))
        if span > self.l0[0]:
            self.l0[0] = min(span, self.l0[0] + max(self.p.max_length - self.length, 0.0))

    def _reseat(self, gland: np.ndarray) -> bool:
        """Teleport guard: if the gland is far from the cable end (scenario set-up, a vehicle placed
        by a test or tool), move the cable with it instead of feeding the jump to the stiff cable.

        Returns True when the nodes moved, so a flow sample taken just before this call is stale.
        """
        if self.broken:
            return False
        delta = gland - self.x[-1]
        if float(np.dot(delta, delta)) <= 0.05 ** 2:
            return False
        if not self._stepped and not self._laid_out:
            # never simulated: lay the default bight to where the gland really is
            self.x = self._bight(self.spool, gland, self.length, len(self.l0))
            self.v[:] = 0.0
            self._reset_flow_nodes()
            return True
        self.translate(delta)
        return True

    def _gather_obstacles(self) -> None:
        """Obstacles within about 3 m of the cable. Kept until the cable leaves the box they were gathered for."""
        lo, hi = self.x.min(axis=0), self.x.max(axis=0)
        bounds = self.world._bounds()               # a new object whenever the obstacle list changes
        box = self._cand_box
        if box is not None and box[0] is bounds and (lo >= box[1]).all() and (hi <= box[2]).all():
            return
        self._cand = self.world.near(lo, hi, 3.0 + CANDIDATE_SLACK_M)
        self._cand_box = bounds, lo - CANDIDATE_SLACK_M, hi + CANDIDATE_SLACK_M

    def _reuse_contacts(self):
        """Keep last tick's contact planes while every point is still well inside its cache distance.

        Same rule the substep loop uses, applied across ticks; the set is rebuilt whenever the
        segmentation, the broken state or the nearby obstacles change."""
        p = self.p
        key = (len(self.l0), self.broken, tuple(self._cand))
        cached = self._contacts
        if (cached is not None and p.contact_cache_m > 0 and self._contact_key == key and
                self._valid_reference(cached)):
            return cached
        self._contact_key = key
        return self._build_contacts()

    def _valid_reference(self, c) -> bool:
        compiled = self.p.accelerated and _valid_compiled is not None
        valid = _valid_compiled if compiled else tether_solver.contact_valid
        return bool(valid(self.x, c.seg, c.s, c.anchor, c.travel))

    def _build_contacts(self):
        p = self.p
        if self.mesh is None or self.broken:
            return tether_contact.build(self.world, self.x, self._cand, self.broken, p.node_radius,
                                        p.contact_sample_m, p.contact_cache_m)
        contacts = tether_contact.build(self.world, self.x, self._cand, self.broken, p.node_radius,
                                        p.contact_sample_m, p.contact_cache_m, p.contact_segment_m)
        contacts.surface = contacts.normal.copy()
        self.mesh.lean(self.x, contacts)
        return contacts

    def _solver_scalars(self):
        p = self.p
        diameter = math.sqrt(4.0 * p.area / math.pi)
        return (p.ea, p.internal_damping, diameter, p.cd_normal, p.cd_tangent,
                p.wet_weight * G, RHO, 2.0 * p.breaking_n)

    def _friction(self):
        p = self.p
        return p.node_radius, p.mu_static, p.mu_kinetic, p.stribeck_v, p.friction_regular_v

    def _recover_step(self, h: float) -> float:
        """Largest positional contact correction per substep."""
        if self.mesh is None:
            return PROJECT_STEP_M
        return (SETTLE_SPEED if self._settling else RECOVER_SPEED) * h

    def _run_batch(self, contacts, water, water_accel, ms, ma, lw, gland, gland_vel, h, reel, pin_seg, pin_s,
                   pin_target, pin_k, pin_c, pin_cap, pin_force, tension, moving, loads, gain, held, body, reaction,
                   column, hull=None):
        p = self.p
        f_rov = np.zeros(3)
        peaks = np.zeros(3)
        pin_peak = np.zeros(len(pin_seg))
        ea, damping, diameter, cdn, cdt, wet, rho, cap = self._solver_scalars()
        radius, mu_s, mu_k, v_s, v_reg = self._friction()
        most = self._recover_step(h)
        boat = NO_PLANES if hull is None else hull.arrays
        start = 0
        self.last_batch_refreshes = 0
        while start < p.substeps:
            c = contacts
            pending = _advance_batch(
                self.x, self.v, water, water_accel, self.l0, ms, ma, lw, self.spool, gland, gland_vel,
                self.broken, h, ea, damping, diameter, cdn, cdt, wet, rho, cap, reel,
                pin_seg, pin_s, pin_target, pin_k, pin_c, pin_cap, pin_force, tension,
                p.substeps, c.seg, c.s, c.anchor, c.dist0, c.normal, c.hard, c.travel,
                radius, mu_s, mu_k, v_s, v_reg, self.chafe, f_rov, peaks, start, pin_peak, p.ei, self._on_gland,
                self.spool_velocity, self.force_on_spool, moving, loads, boat, self._settling, gain, held, body,
                reaction, most, column)
            if pending == p.substeps:
                break
            # The batch yields when its contact planes have expired: query the scene, then finish the pending pass.
            self.last_batch_refreshes += 1
            contacts = self._build_contacts()
            c = contacts
            _contact_compiled(self.x, self.v, ms, ma, self.broken, h, c.seg, c.s, c.anchor, c.dist0,
                              c.normal, c.hard, radius, mu_s, mu_k, v_s, v_reg, self.chafe)
            if hull is not None:
                hull.resolve(self, h, pending)
            if len(body):
                _own_hull_compiled(self.x, self.v, ms, ma, h, pending, body, 0.5 * diameter, mu_s, mu_k, v_s, v_reg,
                                   reaction)
            _integrate_compiled(self.x, self.v, h, self.broken, held, self.l0, self.chafe)
            _project_compiled(self.x, self.broken, c.seg, c.s, c.anchor, c.dist0, c.normal, radius, most)
            start = pending + 1
        pin_force[:] = pin_peak
        return True, f_rov, peaks, contacts

    def _run_loop(self, contacts, water, water_accel, ms, ma, lw, gland, gland_vel, h, reel, pin_seg, pin_s,
                  pin_target, pin_k, pin_c, pin_cap, pin_force, tension, moving, loads, gain, held, body, reaction,
                  column, *, hull=None):
        """Substep loop that refreshes contact planes when they expire (reference geometry path)."""
        p = self.p
        compiled = p.accelerated and _advance_compiled is not None
        advance = _advance_compiled if compiled else tether_solver.advance
        valid = _valid_compiled if compiled else tether_solver.contact_valid
        contact = _contact_compiled if compiled else tether_solver.contact_velocity
        integrate = _integrate_compiled if compiled else tether_solver.integrate
        own_hull = _own_hull_compiled if compiled else _own_hull_python
        project = _project_compiled if compiled else tether_solver.project
        ea, damping, diameter, cdn, cdt, wet, rho, cap = self._solver_scalars()
        radius, mu_s, mu_k, v_s, v_reg = self._friction()
        most = self._recover_step(h)
        f_rov = np.zeros(3)
        peaks = np.zeros(3)
        pin_peak = np.zeros(len(pin_seg))
        spool_sum = None if self._on_gland else self.force_on_spool
        for step in range(p.substeps):
            # The implicit solve predicts h * relative velocity. Start both moving ends at the
            # beginning of the substep so the same displacement does not stretch the line twice.
            index = step if moving else step + 1
            point = gland + gland_vel * h * index
            root = point if self._on_gland else self.spool
            root_velocity = gland_vel if self._on_gland else None
            if moving:
                root_velocity = self.spool_velocity
                root = self.spool + root_velocity * h * step
            out = advance(self.x, self.v, water, water_accel, self.l0, ms, ma, lw, root, point, gland_vel,
                          self.broken, h, ea, damping, diameter, cdn, cdt, wet, rho, cap, reel, pin_seg, pin_s,
                          pin_target, pin_k, pin_c, pin_cap, pin_force, tension, p.ei, root_velocity, spool_sum, loads,
                          gain, column)
            if moving:
                self.x[0] = self.spool + root_velocity * h * (step + 1)
                if not self.broken:
                    self.x[-1] = gland + gland_vel * h * (step + 1)
            pin_peak = np.maximum(pin_peak, pin_force)
            f_rov += out / p.substeps
            load = float(tension.max())
            if load > peaks[0]:
                peaks[0] = load
                peaks[2] = int(tension.argmax())
            peaks[1] = max(peaks[1], float(tension[0 if self._on_gland else -1]))
            c = contacts
            if p.contact_cache_m <= 0 or not valid(self.x, c.seg, c.s, c.anchor, c.travel):
                contacts = self._build_contacts()
                c = contacts
            contact(self.x, self.v, ms, ma, self.broken, h, c.seg, c.s, c.anchor, c.dist0, c.normal, c.hard,
                    radius, mu_s, mu_k, v_s, v_reg, self.chafe)
            if hull is not None:
                hull.resolve(self, h, step)
            if len(body):
                own_hull(self.x, self.v, ms, ma, h, step, body, 0.5 * diameter, mu_s, mu_k, v_s, v_reg, reaction)
            integrate(self.x, self.v, h, self.broken, held, self.l0, self.chafe)
            project(self.x, self.broken, c.seg, c.s, c.anchor, c.dist0, c.normal, radius, most)
        pin_force[:] = pin_peak
        return f_rov, peaks, contacts

    def _twist_moment(self, forward: np.ndarray) -> float:
        """Count net heading turns (twist put into the tether) and return the restoring moment about the vertical.

        ``forward``: the vehicle's nose direction, NED.

        The far end never rotates (a reel slip ring passes power, it does not untwist the cable,
        shipboard_handling.md §6), so the twist the vehicle adds is its net heading change: by the
        rod identity Lk = Tw + Wr, loops formed while circling turn into twist once the cable is
        pulled straight [inferred]. Torque = GJ * twist angle / deployed length about the vertical.
        Buckham 2003 notes a twist-flexible termination behaves like GJ ~ 0 (cable_dynamics_models.md §2),
        so this is an upper estimate and stays small (0.016 N m per turn on 40 m)."""
        heading = math.atan2(forward[1], forward[0])
        if self._heading is not None:
            self.turns += ((heading - self._heading + math.pi) % (2 * math.pi) - math.pi) / (2 * math.pi)
        self._heading = heading
        return self.twist_torque_nm

    @property
    def twist_torque_nm(self) -> float:
        """Restoring moment about the vertical from the net twist (GJ * twist angle / deployed length)."""
        return -self.p.gj * 2 * math.pi * self.turns / max(self.length, MIN_LENGTH_M)

    def _update_metrics(self, contacts, pin_force, dt: float, t_now: float) -> None:
        p = self.p
        # settle() starts from a geometric guess; its first-step transients are not real loads
        breakable = not self._settling
        if breakable and not self.broken and self.tension_rov > p.gland_breaking_n:
            self._break(t_now, "gland", self.tension_rov)
        if breakable and not self.broken and self.tension_max > p.breaking_n:
            self._break(t_now, "cable", self.tension_max)
        if breakable and not self.broken and p.chafe_failure and self.chafe_fraction >= 1.0:
            self._break(t_now, "chafe", self.tension_max)
        self._gaps = tether_contact.gaps(contacts, self.x, p.node_radius, max(p.contact_cache_m, 0.0))
        touch = self._gaps < tether_contact.TOUCH_M
        # The first k contact points are nodes 1..k. Interior span samples follow them and
        # contribute to snag detection, but never to the count of touching nodes.
        k = contacts.node_count
        self._touches = bool(np.count_nonzero(touch))
        self.contact_nodes = int(np.count_nonzero(touch[:k])) if self._touches else 0
        self.snag_names = self._touched_names(contacts.obstacle[touch]) if self._touches else []
        if contacts is not self._wrap_contacts:
            # Cylinders can be wound without a touch, but empty candidate sets cannot report wraps.
            if self._cand:
                nodes = tether_contact.touching_nodes(contacts, touch, len(self.x))
                self.wraps = tether_contact.wrap_counts(self.world, self.x, self._cand, *nodes)
            else:
                self.wraps = {}
            self._wrap_contacts = contacts
        # An existing hook still has to unwind and run its release clock after losing contact.
        if self.snags.hooks or self.snag_names:
            self.snags.update(self, contacts, touch, pin_force, dt, t_now)
        self.events.extend(self.reel.events)
        self.reel.events.clear()
        self.events.extend(self.snags.events)
        self.snags.events.clear()
        # Warn past ±2 turns; re-arm below 1.75 so yaw jitter at the threshold does not repeat the event.
        twist_warning = abs(self.turns) > TWIST_WARN_TURNS or (self._twist_warned and abs(self.turns) > 1.75)
        if twist_warning and not self._twist_warned:
            self.events.append({"t": round(t_now, 2), "type": "tether_twist",
                                "turns": round(self.turns, 2)})
        self._twist_warned = twist_warning

    def _touched_names(self, obstacles) -> list[str]:
        return sorted({self.world.obstacles[i].name for i in set(obstacles.tolist()) if i >= 0})

    def _break(self, t_now: float, reason: str, tension: float) -> None:
        self.broken = True
        self.break_reason = reason
        segment = int(self.chafe.argmax()) if reason == "chafe" else self._peak_segment
        self._cut_segment = segment
        point = self.x[-1]
        distance = self.length
        if reason != "gland":
            point = 0.5 * (self.x[segment] + self.x[segment + 1])
            distance = float(self.l0[:segment].sum() + 0.5 * self.l0[segment])
        self.fracture = {"t": round(t_now, 2), "where": reason, "tension_n": round(tension, 1),
                         "point": np.round(point, 3).tolist(), "from_spool_m": round(distance, 3)}
        self.events.append({"type": "tether_break", **self.fracture})

    def _separate(self) -> None:
        """Duplicate the material point at the fracture. Keep strain and velocity, with no synthetic kick."""
        cut = self._cut_segment + 1
        self._insert_node(cut - 1, 0.5)
        tail = Tether(self.world, self.x[-1].copy(), self.x[cut], float(self.l0[cut:].sum()),
                      self.p, self.gland_body)
        tail.broken = True
        tail._on_gland = True
        tail.reel.command("hold")
        for name in ("l0", "chafe", "_seg_tension", "x", "v"):
            a = getattr(self, name)
            end = cut + int(name in ("x", "v"))
            setattr(tail, name, a[cut:][::-1].copy())
            setattr(self, name, a[:end].copy())
        # A hook is a material coordinate. Both material arrays now end at the cut, and on the
        # gland side both the order of the samples and the signed wrap direction have reversed.
        spool_hooks = []
        for hook in self.snags.hooks:
            if hook.s_rov < tail.length:
                hook.s_rov = tail.length - hook.s_rov
                hook.sense *= -1
                hook.approach = None
                tail.snags.hooks.append(hook)
            else:
                hook.s_rov -= tail.length
                spool_hooks.append(hook)
        self.snags.hooks = spool_hooks
        self.tail = tail
        self._reset_flow_nodes()
        tail._reset_flow_nodes()
        self._contacts = self._wrap_contacts = None
        # Offcut material cannot be paid out again from the drum.
        self.reel.max_length -= tail.length
        if self.reel.target is not None:
            # The tender's remaining move is relative to the drum. Subtract the lost piece from
            # both the requested deployed length and its range so a haul never turns into payout.
            target = self.reel.target - tail.length
            if target < self.length and self.length < MIN_LENGTH_M:
                self.reel.command("hold")
            else:
                self.reel.request_length(target, self.length)

    @property
    def chafe_fraction(self) -> float:
        return float(self.chafe.max() / self.p.chafe_limit_j) if len(self.chafe) else 0.0

    @property
    def over_working_load(self) -> bool:
        """Cable above its rated working load, or the gland above the termination's working load."""
        return self.tension_max > self.p.warn_n or self.tension_rov > self.p.gland_warn_n

    def state(self) -> dict:
        return {
            "nodes": np.round(self.x, 3).tolist(),
            **({"fracture": self.fracture} if self.fracture else {}),
            **({"tail_nodes": np.round(self.tail.x, 3).tolist(), "tail_length": round(self.tail.length, 3)}
               if self.tail is not None else {}),
            "length": round(self.length, 1),
            "tension_rov": round(self.tension_rov, 1),
            "tension_spool": round(self.tension_spool, 1),
            "tension_max": round(self.tension_max, 1),
            "warn": self.over_working_load,
            "broken": self.broken,
            "contact_nodes": self.contact_nodes,
            "snagged_on": self.snag_names,
            "wraps": self.wraps,
            "auto_payout": self.auto_payout,
            "max_length": self.reel.max_length,
            "reel": self.reel.state_dict(),
            "turns": round(self.turns, 2),
            "snags": self.snags.state() + (self.tail.snags.state() if self.tail is not None else []),
            "chafe": round(min(self.chafe_fraction, 1.0), 3),
            "working_load_n": round(self.p.warn_n, 1),
            "gland_working_load_n": round(self.p.gland_warn_n, 1),
            "break_reason": self.break_reason or None,
            # Optional: recent solver events. Absent on older hosts; clients that ignore it keep working.
            "events": list(self.events),
        }


# von Benzon 2022, Table A1; only measured diameter/mass and cited drag terms.
# Remaining solver settings are simulator estimates, not a reconstruction of
# the paper's axial stiffness (6.437e10 Pa) or complete inspection trajectory.
BENCHMARK_TETHER_PARAMETERS = {
    "diameter": .0075,
    "mass_per_m": .043,
    "cd_normal": 1.2,
    "cd_tangent": .01,
}
