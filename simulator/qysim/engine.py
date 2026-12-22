"""Simulator engine: one object owning the whole simulated ROV system.

Per step:  input source (physical RC or SDK remote) -> operation-mode mapping ->
autopilot (H_NAVI / V_NAVI / VCCM) -> flight controller -> tether + contact ->
6-DOF physics -> battery, camera, scoring.

``sdk_call(cls, method, args, kwargs)`` implements every public method of the
QYSea OpenSDK manage layer with the same return formats; the mock ``qysea``
package forwards to it over a local socket.
"""

from __future__ import annotations

import math
import os
import time
from dataclasses import dataclass, field

import numpy as np

from . import scenarios as sc_mod
from .controller import FlightController
from .navigation import GeoFrame, Navigator, wrap_pi
from .hull_contact import HullContact
from .physics import KNOT, THRUSTERS, Vehicle, q_from_euler, q_matrix, q_rot
from .rc import OPERATION_MODES, RCState, Shaping, ctrl_mode, pilot_command
from .tether import GLAND_BODY, Tether, TetherParams
from .tether_hull import hull_slab
from .tether_ops import TetherOperations
from .flow import FlowAccelerometer
from .world import World
from .vessel import SupportVessel
from .vessel_contact import resolve_vessel_contact
from .sensors import SensorConfig, SensorSuite
from .mission_modes import MissionRun, ensure_mission
from .motion_fits import WATERLINE_FITS
from .expedition import ensure_expedition
from .comms import CommsLink
from .power import PowerSystem
from .thermal import ThermalModel, water_temperature
from .unsteady import Unsteadiness
from .waterline import Waterline

MOTOR_FIELDS = {  # self-test field -> thruster index (see physics.THRUSTERS)
    "motor_left_front": 0, "motor_right_front": 1, "motor_left_rear": 2,
    "motor_right_rear": 3, "motor_left_middle": 4, "motor_right_middle": 5,
}
LED_LABEL = {0: "OFF", 1: "1", 2: "2"}


# Flow grid sent to the viewer (state.flow_field): 5 x 5 x 2 points, 6 m apart, centred on the
# vehicle (two levels 3 m above and below it), refreshed every 0.5 s of simulation time, in cm/s.
FLOW_GRID_SIZE = (5, 5, 2)
FLOW_GRID_STEP = (6.0, 6.0, 6.0)
FLOW_GRID_PERIOD_S = 0.5
# Finer grid around the vehicle's lens (state.flow_near, capability flow_near): 8 x 8 x 6 points, close enough for the
# eddies behind a pile. It covers the water in which the viewer draws particles.
FLOW_NEAR_SIZE = (8, 8, 6)
FLOW_NEAR_STEP = (0.8, 0.8, 0.8)
FLOW_NEAR_AHEAD_M = 0.4
STRINGS = {"camera_off": "Camera power unavailable"}


def hull_flow_points(definition) -> np.ndarray:
    """Body points where the flow is sampled: the ends of the hull along each axis.

    A sixth of the resistance at each end turns the hull as much as resistance spread evenly over its length.
    That holds on the real outline only. The contact capsules reach up to 1.8 times as far and would turn a small
    vehicle three times too hard in uneven flow.
    """
    hull = WATERLINE_FITS[definition.id]
    ahead, right = hull.length / 2, hull.beam / 2
    return np.array([[ahead, 0.0, 0.0], [-ahead, 0.0, 0.0], [0.0, right, 0.0], [0.0, -right, 0.0],
                     [0.0, 0.0, hull.top], [0.0, 0.0, hull.bottom]])


def ok(text="Success", code="200", **extra) -> dict:
    return {"status": "ok", "status_code": code, "text": text, **extra}


def err(text, code="400", **extra) -> dict:
    return {"status": "error", "status_code": code, "text": text, **extra}


@dataclass
class CameraState:
    work_mode: str = "NORMAL_VIDEO_MODE"
    params: dict = field(default_factory=dict)
    recording_since: float | None = None
    files: list = field(default_factory=list)      # dicts: path, name, size, time, create_time, pose
    counter: int = 1


def _body_to_world(q: np.ndarray) -> np.ndarray:
    """Rotation matrix of the body->world quaternion [w, x, y, z]."""
    w, x, y, z = (float(v) for v in q)
    return np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - w * z), 2 * (x * z + w * y)],
                     [2 * (x * y + w * z), 1 - 2 * (x * x + z * z), 2 * (y * z - w * x)],
                     [2 * (x * z - w * y), 2 * (y * z + w * x), 1 - 2 * (x * x + y * y)]])


def bundle_vehicle_flows(world, vehicles) -> None:
    """One flow sample for every tether, hull, loose object and school this tick.

    The tether sample uses the nodes as they stand. If ``Tether.step`` then seats a jumped
    gland, it drops this block and samples the moved nodes itself.
    """
    bundle = getattr(world, "bundle_currents", None)
    if bundle is None:
        return
    arrays = []
    for sim in vehicles:
        tether = getattr(sim, "tether", None)
        query = getattr(sim, "flow_query_points", None)
        if tether is None or not callable(query):
            continue
        arrays.append(tether.flow_points())
        if getattr(tether, "tail", None) is not None:
            arrays.append(tether.tail.flow_points())
        arrays.append(query())
    for ob in getattr(world, "work_objects", {}).values():
        if ob["held_by"] is not None or ob.get("anchored"):
            continue
        arrays.append(ob["pos"])
    for school in getattr(world, "fish_schools", []):
        arrays.append(school["pos"])
    if arrays:
        bundle(arrays)


def vehicle_world_source(sim) -> dict:
    """A vehicle as seen by ``World.step``: pose, mean thrust and per-thruster jets for the silt model."""
    v, s = sim.vehicle, sim.vehicle.s
    layout = getattr(v, "_jet_layout", None)
    if layout is None:
        positions = np.array([pos for _, pos, _ in v.thrusters], float)
        axes = np.array([axis for _, _, axis in v.thrusters], float)
        rating = getattr(v, "rating", np.ones(len(axes)))
        layout = (positions, axes / np.linalg.norm(axes, axis=1)[:, None], rating)
        v._jet_layout = layout
    rotation = _body_to_world(s.q)
    outlets = s.pos + layout[0] @ rotation.T
    # Water leaves opposite to the force the thruster puts on the vehicle. The wash follows the
    # propeller's own thrust at its shaft speed, not the force left after installation losses.
    efflux = v.efflux_thrust() if hasattr(v, "efflux_thrust") else s.thrust
    jets = -np.where(efflux < 0, -1.0, 1.0)[:, None] * (layout[1] @ rotation.T)
    magnitude = np.abs(efflux) * layout[2]
    source = {"id": sim.vehicle_id, "light": sim.rc.right_switch, "pos": s.pos, "vel": v.world_velocity(),
              "thrust": float(magnitude.mean() / v.p.thruster_max),
              "jets": list(zip(outlets, jets, magnitude.tolist()))}
    tether = getattr(sim, "tether", None)
    if tether is not None:
        source["tether"] = (tether.x, tether.v, tether.p.node_radius)
        if getattr(tether, "tail", None) is not None:
            source["tail"] = (tether.tail.x, tether.tail.v, tether.p.node_radius)
    return source


def advance_support_vessel(world, vehicles, dt):
    """One shared hull per world. Apply all previous-step fairlead loads before stepping any line."""
    vessel = world.support_vessel
    if vessel is None:
        return
    force = np.zeros(3)
    for sim in vehicles:
        if not sim.paused and (not sim.procedure.supported or sim.procedure.in_sling):
            force += sim.tether.force_on_spool
    vessel.step(dt, world, force)


class Simulator:
    def __init__(self, scenario: str = "open_water", seed: int | None = None, rate_hz: float = 100.0,
                 model_id: str = "x1", vehicle_id: str = "default", shared_world=None,
                 sensor_config: SensorConfig | None = None, *, support_vessel: bool | None = None):
        # Ideal sensor runs retain the legacy fixed boundary by default for exact replay.
        self._moving_launch = support_vessel
        self.dt = 1.0 / rate_hz
        # Realistic sensors are the default; QYSIM_SENSORS=ideal restores perfect, truth-valued sensors.
        ideal = os.environ.get("QYSIM_SENSORS", "").strip().lower() == "ideal"
        self.sensor_config = sensor_config or SensorConfig(ideal=ideal)
        self.model_id = model_id
        self.vehicle_id = vehicle_id
        self.appearance = {"sticker": "none"}
        self.load_scenario(scenario, seed, shared_world=shared_world)

    # ── setup ─────────────────────────────────────────────────────────────
    def load_scenario(self, key: str, seed: int | None = None, *, shared_world=None, instructor=None) -> None:
        mission_mode = getattr(getattr(getattr(self, "world", None), "mission_run", None), "mode", "scenario_training")
        sc = sc_mod.build(key, seed)
        if shared_world is not None:
            instructor = getattr(shared_world, "instructor_course", None)
        if instructor:
            from .campaign.custom import configure
            configure(sc, instructor)
        self.rng = np.random.default_rng(sc.seed)
        self.current_rng = np.random.default_rng(sc.seed)
        self.scenario = sc
        self.t = 0.0
        self.paused = False
        self.world = shared_world if shared_world is not None else World(sc.seabed_depth)
        if shared_world is None:
            if instructor:
                self.world.instructor_course = instructor
            self.world.obstacles = list(sc.obstacles)
            self.world.current = sc.current
            self.world.current.reseed(sc.seed or 0)
            clear = [sc.habitat_origin or sc.start_pos, sc.spool_pos]
            clear.extend(o.point for o in sc.objectives if o.point is not None)
            self.world.configure_habitat(getattr(sc, "biome", "temperate"), sc.seed or 0, keep_clear=clear,
                                         schools=getattr(sc, "fish_schools", None),
                                         patches=getattr(sc, "habitat_patches", None))
            from .inspection_finds import populate
            populate(self.world, sc.key)
            self.world.configure_silt(sc_mod.silt_seabed_type(sc.biome, sc.seabed_type), sc.bnl_height_m, sc.bnl_mg_l)
            self.world.visibility_m = sc.visibility_m
            # Optional escape-hole attractor for the torn-pen emergency (presentation; soft school bounds).
            aqua = sc.summary().get("aquaculture") or {}
            escape = aqua.get("escape") if isinstance(aqua, dict) else None
            hole_id = escape.get("hole_id") if isinstance(escape, dict) else None
            hole = next((h for h in (aqua.get("holes") or []) if h.get("id") == hole_id), None)
            self.world.escape_hole = None if hole is None else list(hole["pos"])
            enabled = not self.sensor_config.ideal if self._moving_launch is None else self._moving_launch
            # The mortality recovery crew stands on the pen walkway, even though their spool is at z=0.
            afloat = (not sc.enclosed and sc.biome != "pool" and "pool" not in sc.key
                      and sc.key != "aquaculture_pen_inside" and abs(sc.spool_pos[2]) <= 1e-6)
            self.world.support_vessel = SupportVessel(sc.spool_pos, sc.start_pos) if enabled and afloat else None
        self.vessel = self.world.support_vessel
        self.geo = GeoFrame()
        self.vehicle = Vehicle(model_id=self.model_id)
        from .trim import scenario_trim
        self.vehicle.trim_load = scenario_trim(self.vehicle, sc)
        self.vehicle.unsteady = Unsteadiness(self.vehicle, sc.seed, self.vehicle_id, self.dt)
        self.vehicle.waterline = Waterline(self.vehicle)
        self.hull_contact = HullContact(self.vehicle)
        self._flow_accel = FlowAccelerometer()
        self._flow_points = hull_flow_points(self.vehicle.definition)
        self._water_stations = np.vstack((self._flow_points, self.vehicle.disks))
        self._flow_grid = None
        self._flow_near = None
        self._flow_grid_seq = getattr(self, "_flow_grid_seq", 0)
        self.vehicle.seabed_depth = sc.seabed_depth
        self.vehicle.s.pos = np.array(sc.start_pos, float)
        self.vehicle.s.q = q_from_euler(0.0, math.radians(sc.start_pitch_deg), math.radians(sc.start_heading_deg))
        self._spawn_framing_released = False
        self._has_flown = False
        self.launch_position = self.vehicle.s.pos.copy()
        self.health = np.ones(len(self.vehicle.thrusters))
        self.controller = FlightController(self.vehicle)
        self.nav = Navigator(self.geo)
        self.rc_physical = RCState()
        self.rc_physical.right_switch = int(getattr(sc, "start_lamps", 0))
        self.rc_sdk = RCState()
        self.input_latched = False
        self.control_generation = getattr(self, "control_generation", 0) + 1
        self.remote_control = False
        self.operation_mode = "ROV_USA"
        self.shaping = Shaping()
        self.camera = CameraState()
        self.battery = 100.0
        self.link = CommsLink(getattr(sc, "link", None))
        self.power = PowerSystem(self.model_id)
        self.thermal = ThermalModel(len(self.vehicle.thrusters), float(sc.start_pos[2]))
        self._thermal_warnings = set()
        self.leak = False
        self.on_deck = False
        self.dvl_switches: dict = {}
        self.arm = "close"
        gland = self.vehicle.s.pos + q_rot(self.vehicle.s.q, np.asarray(self.vehicle.definition.gland_body))
        outlet = self.vessel.spool if self.vessel is not None else sc.spool_pos
        self.tether = Tether(self.world, np.array(outlet, float), gland, sc.tether_length,
                             TetherParams.with_overrides(sc.tether), self.vehicle.definition.gland_body,
                             hull_slab(self.vehicle.definition))
        if sc.prewrap:
            self._prewrap(sc.prewrap)
        # let the cable take its natural shape in the current before the clock starts
        self.tether.settle(2.0, self.vehicle.s.pos, self.vehicle.s.q)
        self.tether_ops = TetherOperations(self.world)
        self.scorer = sc_mod.Scorer(sc)
        self._prev_buttons = {"record": 0, "photo": 0}
        self.damage_events: list[dict] = []
        self.log: list[dict] = []
        self._seen_tether_events = 0
        self._logged_tether = None
        self._silt_out_logged = False
        self._power_trip_logged = False
        self.tool_wrench = np.zeros(6)
        from .operations import VehicleOperations
        self.operations = VehicleOperations(self)
        self.sensors = SensorSuite(self, self.sensor_config)
        from .procedure import Procedure
        self.procedure = Procedure(self)
        if not hasattr(self.world, "mission_run"):
            self.world.mission_run = MissionRun(self, mission_mode)
        self._log("scenario", f"載入情境 {sc.name}")

    def _hold_spawn_framing(self, locked: bool, keep_depth: bool, pilot: dict, heading: float | None) -> None:
        """Keep a depth-hold launch looking at its subject until the pilot flies away from that pose.

        The motors still start locked. Once depth hold is on and the sticks are centred, the existing
        attitude and depth loops servo the spawn quaternion and the spawn depth. Nothing here changes
        the controller or the vehicle model; it only refreshes set-points the loops already track.
        """
        scenario = self.scenario
        if not getattr(scenario, "start_depth_hold", False) or self._spawn_framing_released:
            return
        if (self.remote_control or heading is not None or (not locked and not keep_depth)
                or (locked and self._has_flown)):
            self._spawn_framing_released = True
            return
        moved = any(abs(float(pilot.get(axis, 0.0))) > 0.02 for axis in ("heave", "pitch", "yaw", "roll"))
        if moved:
            self._spawn_framing_released = True
            return
        offset = self.vehicle.s.pos - self.launch_position
        if float(np.linalg.norm(offset[:2])) > 3.0:
            self._spawn_framing_released = True
            return
        if locked or not keep_depth:
            return
        self.controller.depth_hold = float(scenario.start_pos[2])
        self.controller.q_hold = q_from_euler(
            0.0, math.radians(scenario.start_pitch_deg), math.radians(scenario.start_heading_deg))

    def _freeze_spawn_pose(self, locked: bool, keep_depth: bool) -> None:
        """Hold the launch pose through the motor lock, before depth hold is armed.

        Thrusters stay at zero while locked. Without this, a hitch that delays the unlock lets buoyancy
        and the righting moment erase the framing before the existing loops can track it. Once depth hold
        is on, those loops take over and this does nothing.
        """
        if self._spawn_framing_released or not getattr(self.scenario, "start_depth_hold", False):
            return
        if not locked:
            self._has_flown = True
            return
        state = self.vehicle.s
        state.q = q_from_euler(
            0.0, math.radians(self.scenario.start_pitch_deg), math.radians(self.scenario.start_heading_deg))
        state.omega[:] = 0.0
        state.pos[:] = self.launch_position
        state.vel[:] = 0.0

    def _prewrap(self, cfg: dict) -> None:
        """Lay the cable around a pile: spool -> helix (~``turns``) -> ROV, ending on the ROV's side
        of the pile so the last run never passes through it."""
        pile = next(o for o in self.world.obstacles if o.name == cfg["pile"])
        c = np.asarray(pile.p0, float)
        r = pile.radius + 0.08
        d = float(cfg.get("depth", 10.0))
        turns = float(cfg.get("turns", 1.0))
        spool = self.tether.spool.copy()
        gland = self.vehicle.s.pos + q_rot(self.vehicle.s.q, GLAND_BODY)
        a0 = math.atan2(spool[1] - c[1], spool[0] - c[0])
        a1 = math.atan2(gland[1] - c[1], gland[0] - c[0])
        sweep = 2 * math.pi * math.floor(turns) + (a1 - a0) % (2 * math.pi)
        pts = [spool, np.array([c[0] + r * 1.5 * math.cos(a0), c[1] + r * 1.5 * math.sin(a0), d - 1.0])]
        n = 64
        for k in range(1, n + 1):
            a = a0 + sweep * k / n
            pts.append(np.array([c[0] + r * math.cos(a), c[1] + r * math.sin(a), d - 1.0 + 1.0 * k / n]))
        pts.append(gland)
        self.tether.layout(pts)

    # Pilot-log lines. ``stamp`` uses the same wall-clock form as photo ``create_time``
    # (`%Y/%m/%d %H:%M:%S`); assumption — no public X1 App dive-log sample was available.
    _TETHER_LOG = {
        "tether_snag": lambda e: f"勾纏：{e.get('obstacle', '')}",
        "tether_snag_tightened": lambda e: f"勾纏收緊：{e.get('obstacle', '')}",
        "tether_snag_released": lambda e: f"勾纏脫開：{e.get('obstacle', '')}",
        "tether_break": lambda e: f"斷纜（{e.get('where', '')}）",
        "reel_stall": lambda e: "絞車失速",
        "tether_twist": lambda e: f"扭轉警示（{e.get('turns', 0):+.1f} 圈）",
    }

    def _log(self, kind: str, text: str) -> None:
        self.log.append({"t": round(self.t, 2), "kind": kind, "text": text,
                         "stamp": time.strftime("%Y/%m/%d %H:%M:%S")})
        self.log = self.log[-200:]

    def _log_tether_and_environment(self) -> None:
        """Write tether solver events and silt-out / power-trip edges into the pilot log."""
        events = self.tether.events
        total = getattr(events, 'total', len(events))
        # Fresh tether (procedure relaunch) or a reset queue: start the cursor again.
        if self.tether is not self._logged_tether or self._seen_tether_events > total:
            self._logged_tether = self.tether
            self._seen_tether_events = 0
        new = total - self._seen_tether_events
        if new > 0:
            # The queue may have dropped older entries; log whatever is still buffered.
            for event in list(events)[-new:]:
                formatter = self._TETHER_LOG.get(event.get("type"))
                if formatter:
                    self._log("tether", formatter(event))
            self._seen_tether_events = total
        visibility = self.camera_turbidity()["visibility_m"]
        # Log below 0.5 m; re-arm only once it clears 0.6 m so a pilot hovering at the edge is not spammed.
        silt_out = visibility < 0.5 or (self._silt_out_logged and visibility < 0.6)
        if silt_out and not self._silt_out_logged:
            self._log("silt", "揚沙全白")
        self._silt_out_logged = silt_out
        tripped = bool(self.power.tripped)
        if tripped and not self._power_trip_logged:
            self._log("power", "電源跳脫")
        self._power_trip_logged = tripped

    # ── derived state ─────────────────────────────────────────────────────
    @property
    def rc(self) -> RCState:
        return self.rc_sdk if self.remote_control else self.rc_physical

    @property
    def battery_percent(self) -> float:
        """Legacy battery reading. Tether-powered vehicles have no battery and always report 100."""
        return 100.0 if self.power.tether else self.battery

    @property
    def yaw(self) -> float:
        return self.vehicle.euler[2]

    @property
    def depth(self) -> float:
        return float(self.vehicle.s.pos[2])

    @property
    def surface_depth(self) -> float:
        """Depth below the water surface as it is now. Afloat in a swell ``depth`` goes up and down, this does not."""
        profile = self.world.current
        if profile.wave is None or not profile.wave.height_m:
            return self.depth
        crest = profile.wave.surface_down(self.vehicle.s.pos, profile._clock, self.world.seabed_depth)
        return self.depth - float(crest[0])

    def latlng(self) -> tuple[float, float]:
        p = self.vehicle.s.pos
        return self.geo.to_geo(p[0], p[1])

    # ── main step ─────────────────────────────────────────────────────────
    def _follow_support(self):
        """Attach the guide without paying out, wearing or breaking a paused or carried tether."""
        line = self.tether
        line.spool[:] = self.vessel.spool
        line.x[0] = line.spool
        line.spool_velocity[:] = self.vessel.spool_velocity
        line.v[0] = line.spool_velocity
        line.force_on_spool.fill(0.)

    def step(self, dt: float | None = None, *, update_world: bool = True) -> None:
        dt = dt or self.dt
        if self.paused:
            # An instructor can freeze one vehicle while the room and shared boat keep moving.
            if not update_world and self.vessel is not None:
                self._follow_support()
            return
        v, s = self.vehicle, self.vehicle.s
        self.world.visibility_m = self.scenario.visibility_m
        self.link.step(self, dt)
        if update_world and self.vessel is not None:
            self.world.current.step_gust(dt, self.current_rng)
            advance_support_vessel(self.world, (self,), dt)
        # Opt-in deployment procedure: on deck or on the recovery line the hull is supported, not flown.
        self.procedure.step(dt)
        lifted_from = s.pos.copy() if self.procedure.in_sling else None
        if self.procedure.deck_step(dt):
            if self.procedure.in_sling:
                # The lifting strop supports the ROV. Its umbilical remains in the water.
                self.sensors.step(dt, self)
                # Both ends must traverse exactly this tick, including on release.
                travel = (s.pos - lifted_from) / dt
                self.tether.step(dt, self.t - dt, lifted_from, s.q, travel, s.omega,
                                 fairlead_end=self.vessel.spool)
            elif self.vessel is not None:
                self._follow_support()
            return
        measured = self.sensors.step(dt, self)     # None with ideal sensors: consumers read truth as before
        # The simulated vehicle link decides which command actually reaches the vehicle.
        rc = self.link.command_rc(self.rc)
        locked = rc.rc_lock == 1 or self.tether.broken
        mode = ctrl_mode(rc)
        pilot = pilot_command(rc, self.operation_mode, self.shaping)
        keep_depth = bool(rc.keep_depth)

        heading = None
        assist = 0 if self.remote_control else rc.assist
        failsafe = self.link.failsafe_command(self)
        if failsafe is not None:
            self._spawn_framing_released = True
            locked, mode, assist, keep_depth = False, "A", 0, True
            pilot = {k: 0.0 for k in ("surge", "sway", "heave", "roll", "pitch", "yaw")}
            pilot["heave"] = failsafe["heave"]
            if failsafe["depth"] is not None:
                self.controller.depth_hold = failsafe["depth"]
        elif not locked and (self.nav.mode != "IDLE" or self.nav.hold is not None):
            if measured is None:
                out = self.nav.step(dt, s.pos, self.yaw, v.world_velocity(), pilot, v.p.vmax[0])
            elif not measured.dvl_valid and self.nav.mode != "VCCM" and not self.nav.paused:
                out = self.nav.dvl_lost(pilot)
            else:
                out = self.nav.step(dt, measured.pos, measured.yaw, measured.vel_world, pilot, v.p.vmax[0])
            if out is not None:
                # Navigation can issue only a depth target while waiting for bottom lock.
                self._spawn_framing_released = True
                assist = 0
                pilot = {**{k: 0.0 for k in ("surge", "sway", "heave", "roll", "pitch", "yaw")}, **out.cmd}
                heading = out.heading
                if out.depth is not None:
                    keep_depth = True
                    self.controller.depth_hold = out.depth
                    pilot["heave"] = 0.0
                mode = "A"

        self._hold_spawn_framing(locked, keep_depth, pilot, heading)
        self.last_pilot = pilot                    # final command (pilot or autopilot), for recordings
        if update_world:
            if self.vessel is None:
                self.world.current.step_gust(dt, self.current_rng)
            bundle_vehicle_flows(self.world, (self,))
        v.current_ned = self._sample_flow(s)
        v.current_accel_ned = self._flow_accel.update(v.current_ned, dt)
        operation_wrench = self.operations.step(dt)
        keep_depth = keep_depth or self.operations.altitude is not None
        v.seabed_depth = self.world.depth_at(s.pos)
        # Provisional simulated bottom-lock window, not a calibrated sensor model.
        altitude = v.seabed_depth - s.pos[2]
        dvl_valid = bool(0.1 <= altitude <= 100.0 and np.all(np.isfinite(v.world_velocity())))
        if measured is not None:
            dvl_valid = measured.dvl_valid
        station = (rc.station_lock and measured is not None and not self.remote_control and not self.input_latched and
                   failsafe is None and self.nav.mode == "IDLE" and self.nav.hold is None)
        thr = self.controller.update(dt, pilot, mode, locked, keep_depth, heading, assist,
                                     rc.profile, dvl_valid=dvl_valid, measured=measured, station_lock=station)
        if measured is not None:
            # Only the command travels. A hot driver or a lost supply acts on the motors at once.
            thr = v.unsteady.received(thr)
        thr = thr * self.health
        requested = thr * self.thermal.thrust_scale
        thr = self.power.apply(self, requested, rc)
        outlet = self.vessel.spool if self.vessel is not None else None
        w_tether = self.tether.step(dt, self.t, s.pos, s.q, v.world_velocity(), s.omega, fairlead_end=outlet)
        # A break during this same tick opens the topside supply before the shaft update.
        if self.power.tether and self.tether.broken and self.power.lights_on:
            thr = self.power.apply(self, requested, rc)
        was_recording = self.camera.recording_since is not None
        self._buttons(rc)
        if was_recording != (self.camera.recording_since is not None):
            thr = self.power.apply(self, requested, rc)
        if not self.power.lights_on:
            self.camera.recording_since = None
        n_events = len(self.world.events)
        start, q0 = s.pos, s.q
        self.tether_ops.step(dt, self.tether, s.pos, self.yaw)     # observer only: radio, scoring
        # The thrust map reads the loaded bus only. power.voltage() is the open-circuit
        # estimate in state.power.voltage_v; using it here would stack that estimate on
        # any command limit. apply() publishes bus_v when a supply model has one.
        bus = getattr(self.power, "bus_v", None)
        if bus is not None:
            v.supply_voltage = float(bus)
        if measured is not None:
            thr = v.unsteady.turned(thr)
        v.step(dt, thr, w_tether + self.tool_wrench + operation_wrench, hull_contact=True)
        self.hull_contact.resolve(self.world, v, start, q0, dt, self.t, self.vehicle_id)
        if self.vessel is not None:
            resolve_vessel_contact(self, dt)
        self._freeze_spawn_pose(locked, keep_depth)
        self.operations.sync_held()
        if update_world:
            self.world.step(dt, vehicles=[self.world_source()])
            from .operations import step_objects
            step_objects(self.world, dt, self.t)
        self._damage(n_events)
        self._thermal(dt)
        self._log_tether_and_environment()

        if not self.power.tether:
            used_ah = self.power.current_a * dt / 3600.0
            self.battery = max(0.0, self.battery - 100.0 * used_ah / self.power.values["capacity_ah"])
        self.t += dt
        self.scorer.update(dt, self)
        ensure_mission(self).update(self, dt)
        if self.world.mission_run.mode == "expedition":
            ensure_expedition(self).update(self, dt)

    _THERMAL_TEXT = {"dry_run": "馬達離水運轉超過 30 秒", "motor_hot": "馬達溫度過高",
                     "electronics_hot": "電子艙溫度過高"}

    def _thermal(self, dt: float) -> None:
        self.thermal.step(self, dt)
        warnings = set(self.thermal.warnings())
        for code in sorted(warnings - self._thermal_warnings):
            self._log("thermal", self._THERMAL_TEXT[code])
        self._thermal_warnings = warnings

    def camera_turbidity(self) -> dict:
        """Suspended sediment and black-target visibility at the onboard camera (optional state field)."""
        s = self.vehicle.s
        point = s.pos + q_rot(s.q, np.asarray(self.vehicle.definition.camera_body, float))
        concentration = self.world.silt_concentration_at(point)
        field = self.world.silt_field
        visibility = 4.8 / field.attenuation_from_concentration(concentration, self.scenario.visibility_m)
        return {"mg_l": round(concentration, 3), "visibility_m": round(visibility, 3),
                "c": round(4.8 / visibility, 4)}

    def world_source(self) -> dict:
        return vehicle_world_source(self)

    def flow_query_points(self) -> np.ndarray:
        """One query for the reference point, hull extremes and individual thruster hubs.

        The room samples this array once per tick together with the tether and the loose objects.
        """
        s = self.vehicle.s
        query = np.empty((1 + len(self._water_stations), 3))
        query[0] = s.pos
        query[1:] = s.pos + self._water_stations @ q_matrix(s.q).T
        self._hull_flow_query = query
        return query

    def _sample_flow(self, s) -> np.ndarray:
        """Sample ambient water separately for the hull and propeller disks."""
        query = getattr(self, "_hull_flow_query", None)
        if query is None:
            query = self.flow_query_points()
        self._hull_flow_query = None
        flows = self.world.current_at_many(query, self.t)
        first_disk = 1 + len(self._flow_points)
        self.vehicle.current_points = (self._flow_points, flows[1:first_disk])
        self.vehicle.disk_current_ned = flows[first_disk:]
        # Sample the same regular wave as the support hull, at each actual propeller hub.
        profile = self.world.current
        self.vehicle.disk_surface = None
        wave = profile.wave
        if wave is not None and wave.height_m and s.pos[2] < self.vehicle._full_immersion_depth + wave.height_m:
            self.vehicle.disk_surface = wave.surface_down(
                query[first_disk:], profile._clock, self.world.seabed_depth, with_normals=True)
        hull = self.vehicle.waterline
        hull.surface = None
        if wave is not None and wave.height_m and s.pos[2] < hull.clear_depth + wave.height_m:
            hull.surface = wave.surface_down(
                hull.places(s.pos, q_matrix(s.q)), profile._clock, self.world.seabed_depth)
        return flows[0]

    @property
    def camera_powered(self):
        return self.power.lights_on and not (self.power.tether and self.tether.broken)

    def _buttons(self, rc: RCState) -> None:
        for name in ("record", "photo"):
            val = getattr(rc, name)
            if val and not self._prev_buttons[name] and self.camera_powered:
                if name == "photo":
                    self._take_photo()
                else:
                    if self.camera.recording_since is None:
                        self._start_record()
                    else:
                        self._stop_record()
            self._prev_buttons[name] = val

    # thruster index by (hull zone, side) for impact damage
    _ZONE_THRUSTER = {("front", "port"): 0, ("front", "stbd"): 1, ("rear", "port"): 2,
                      ("rear", "stbd"): 3, ("mid", "port"): 4, ("mid", "stbd"): 5}

    def _damage(self, first_new: int) -> None:
        """A severe impact damages the thruster nearest the impact point (55% of remaining thrust)."""
        for ev in self.world.events[first_new:]:
            if getattr(ev, "vehicle_id", "default") != self.vehicle_id:
                continue
            if ev.severity != "severe":
                continue
            zone = ev.where.split("-")[0]
            side = ev.where.split("-")[1] if "-" in ev.where else ("stbd" if self.rng.random() < 0.5 else "port")
            idx = min(self._ZONE_THRUSTER[(zone, side)], len(self.health) - 1)
            self.health[idx] = max(0.2, self.health[idx] * 0.55)
            name = self.vehicle.thrusters[idx][0]
            self.damage_events.append({"t": ev.t, "thruster": name, "health": round(float(self.health[idx]), 2)})
            self._log("damage", f"{name} 受損，推力剩 {self.health[idx] * 100:.0f}%")

    # ── camera ─────────────────────────────────────────────────────────────
    def _new_file(self, prefix: str, ext: str, duration: int = 0) -> dict:
        n = self.camera.counter
        self.camera.counter += 1
        name = f"{prefix}{n:04d}.{ext}"
        lat, lng = self.latlng()
        f = {"path": f"sd/DCIM/100MEDIA/{name}", "name": name, "size": 3_400_000 if ext == "JPG" else 45_000_000,
             "time": duration, "create_time": time.strftime("%Y/%m/%d %H:%M:%S"),
             "pose": {"n": float(self.vehicle.s.pos[0]), "e": float(self.vehicle.s.pos[1]),
                      "depth": self.depth, "yaw": math.degrees(self.yaw) % 360, "lat": lat, "lng": lng}}
        self.camera.files.append(f)
        return f

    def _take_photo(self) -> dict:
        f = self._new_file("SING", "JPG")
        ensure_mission(self).photo(self)
        from .aquaculture import photo
        photo(self)
        self._log("photo", f"拍照 {f['name']} @ {self.depth:.1f} m")
        return f

    def _start_record(self) -> None:
        self.camera.recording_since = self.t
        self._log("record", "開始錄影")

    def _stop_record(self) -> None:
        if self.camera.recording_since is None:
            return
        dur = int(self.t - self.camera.recording_since)
        self.camera.recording_since = None
        f = self._new_file("NORM", "MP4", dur)
        self._log("record", f"停止錄影 {f['name']} ({dur}s)")

    # ── telemetry in SDK formats ───────────────────────────────────────────
    def sdk_status(self) -> dict:
        roll, pitch, yaw = self.sensors.attitude(self)
        rc = self.rc
        dist, alt = self.sensors.sdk_ranges(self)
        vb = self.sensors.dvl_body_velocity(self)
        depth = self.sensors.depth(self)
        dvl = lambda p: {f"{p}_Xspeed": round(float(vb[0]), 3), f"{p}_Yspeed": round(float(vb[1]), 3),
                         f"{p}_Zspeed": round(float(vb[2]), 3), f"{p}_Altitude": round(alt, 2)}
        bat = int(round(self.battery_percent))
        return {
            "status": "ok", "status_code": "", "text": "Success",
            "Battery": f"Left: {bat}, Right: {bat}",
            "Temp": int(round(water_temperature(self.depth))),
            "Depth": round(depth, 2),
            "Compass": int(round(math.degrees(yaw) % 360)),
            "Rov_Attitude_Angle": {"Pitch": int(round(math.degrees(pitch))), "Yaw": int(round(math.degrees(yaw) % 360)),
                                   "Roll": int(round(math.degrees(roll)))},
            "RC_Switch_Status": {"RC_Lock": "lock" if rc.rc_lock else "unlock",
                                 "Depth_Keeping": "ON" if rc.keep_depth else "OFF",
                                 "Record": "ON" if rc.record else "OFF", "Photo": "ON" if rc.photo else "OFF",
                                 "Rov_Ctrl_Limit": "Custom" if self.shaping.custom else "Normal",
                                 "Rov_Operation_Mode": self.operation_mode, "Rov_Ctrl_Mode": ctrl_mode(rc),
                                 "LED": LED_LABEL.get(rc.right_switch, "OFF")},
            "Sonar_Application_Status": {"Laser_Status": "ON" if str(self.dvl_switches.get(
                                             "QYRovParameterManage.microdvl_laser_switch", "OFF")).upper() in ("ON", "TRUE", "1") else "OFF",
                                         "Distance_Lock_Status": "OFF", "Blind_Detect_Status": "OFF",
                                         "Altitude_Lock_Status": "OFF"},
            "Distance": round(dist, 2), "Altitude": round(alt, 2),
            "Accessories_Status": {k: "OffLine" for k in (
                "Manipulator_Status", "Water_Sampler_Status", "Mud_Sampler_Status", "DL_Status", "AL_Status",
                "SL_Status", "DL_AL_Status", "DL_SL_Status", "AL_SL_Status", "Laser_Status", "Laser_DL_Status",
                "Laser_AL_Status", "Laser_DL_AL_Status", "Image_Sonar_Status", "QCamera_Status", "pH_Sensor_Status",
                "Salt_Sensorr_Status", "NTU_Sensor_Status", "Do_Sensor_Status", "OPSS_Status", "Metal_Detector_Status")}
                                  | {"DVL_Status": "OnLine" if self.sensors.dvl_online(self) else "OffLine"},
            "A50DVL": {f"A50DVL_{k}": "" for k in ("Xspeed", "Yspeed", "Zspeed", "Altitude")},
            "QDVL": dvl("QDVL"),
            "MicroDVL": dvl("MicroDVL"),
            "QCamDVL": {**{f"QCamDVL_{k}": "" for k in ("Xspeed", "Yspeed", "Zspeed", "Altitude")},
                        "station_lock_status": 0, "fpvc_status": 0, "installation_direction_status": 0,
                        "q_led_status": 0, "q_laser_status": 0},
            "rov_type": "X1",
        }

    def hf_status(self, which: str) -> dict:
        s = self.vehicle.s
        roll, pitch, yaw = self.sensors.attitude(self)
        depth = self.sensors.depth(self)
        ts = int(time.time() * 1000)
        if which == "50hz":
            omega = s.omega if self.sensors.ideal else self.sensors.frame.omega
            specific = s.accel - q_rot(np.array([s.q[0], -s.q[1], -s.q[2], -s.q[3]]), np.array([0, 0, 9.81]))
            return {"status": "ok", "status_code": "", "type": "50hz", "data": {
                "timestamp": ts,
                "acceleration": {k: round(float(val), 2) for k, val in zip("xyz", specific)},
                "gyroscope": {k: round(math.degrees(float(val)), 2) for k, val in zip("xyz", omega)},
                "quaternion": {k: float(val) for k, val in zip("wxyz", self.sensors.quaternion(self))},
                "depth": int(round(depth * 100))}}
        lat, lng = self.sensors.latlng(self)
        body_velocity = self.sensors.dvl_body_velocity(self)
        return {"status": "ok", "status_code": "", "type": "10hz", "data": {
            "timestamp": ts,
            "velocity": {k: int(round(float(val) * 100)) for k, val in zip("xyz", body_velocity)},
            "longitude": lng, "latitude": lat,
            "attitude": {"pitch": round(math.degrees(pitch), 2), "roll": round(math.degrees(roll), 2),
                         "yaw": round(math.degrees(yaw) % 360, 2)},
            "depth": int(round(depth * 100))}}

    # ── SDK dispatch ──────────────────────────────────────────────────────
    def sdk_call(self, cls: str, method: str, args: list, kwargs: dict):
        fn = getattr(self, f"_sdk_{cls}__{method}", None)
        if fn is None:
            return self._sdk_generic(cls, method, args, kwargs)
        return fn(*args, **kwargs)

    def _sdk_generic(self, cls, method, args, kwargs):
        """Setters without simulated effect are accepted and remembered; getters echo them back."""
        key = f"{cls}.{method[4:] if method.startswith(('set_', 'get_')) else method}"
        store = self.camera.params if cls.startswith("QYCamera") or cls.startswith("QyCamera") else self.dvl_switches
        if method.startswith("set_"):
            store[key] = args[-1] if args else kwargs
            return ok()
        if method.startswith("get_"):
            val = store.get(key)
            return ok(str(val) if val is not None else "Default")
        return ok()

    # QYRovControllerManage — set_* return None like the real SDK
    def _sdk_QYRovControllerManage__set_remote_control_status(self, status):
        on = str(status).upper() in ("ON", "TRUE", "1")
        if on and not self.remote_control:
            # take over with the physical RC's current switches, sticks centred
            self.rc_sdk = RCState(**{**self.rc_physical.as_dict(), "left_ud": 1500, "left_lr": 1500,
                                     "right_ud": 1500, "right_lr": 1500, "left_wave": 1500, "right_wave": 1500})
        self.controller.reset_assist()
        self.remote_control = on
        self._log("sdk", f"遠端控制 {'ON（實體遙控器停用）' if on else 'OFF（交還遙控器）'}")
        return ok()

    def _rc_set(self, attr, value):
        if attr in ("left_ud", "left_lr", "right_ud", "right_lr", "left_wave", "right_wave"):
            self.rc_sdk.set_channel(attr, value)
        else:
            setattr(self.rc_sdk, attr, int(value))
        return None

    def _sdk_QYRovControllerManage__set_left_joystick_up_down(self, value): return self._rc_set("left_ud", value)
    def _sdk_QYRovControllerManage__set_left_joystick_left_right(self, value): return self._rc_set("left_lr", value)
    def _sdk_QYRovControllerManage__set_right_joystick_up_down(self, value): return self._rc_set("right_ud", value)
    def _sdk_QYRovControllerManage__set_right_joystick_left_right(self, value): return self._rc_set("right_lr", value)
    def _sdk_QYRovControllerManage__set_left_wave_left_right(self, value): return self._rc_set("left_wave", value)
    def _sdk_QYRovControllerManage__set_right_wave_left_right(self, value): return self._rc_set("right_wave", value)
    def _sdk_QYRovControllerManage__set_rc_lock_button(self, value): return self._rc_set("rc_lock", value)
    def _sdk_QYRovControllerManage__set_keep_depth_button(self, value): return self._rc_set("keep_depth", value)
    def _sdk_QYRovControllerManage__set_left_switch(self, value): return self._rc_set("left_switch", value)
    def _sdk_QYRovControllerManage__set_right_switch(self, value): return self._rc_set("right_switch", value)
    def _sdk_QYRovControllerManage__set_record_button(self, value): return self._rc_set("record", value)
    def _sdk_QYRovControllerManage__set_photo_button(self, value): return self._rc_set("photo", value)

    # QYRovParameterManage
    def _sdk_QYRovParameterManage__set_rov_controller_operation(self, operation_mode):
        if operation_mode not in OPERATION_MODES:
            return err("Please pass in the correct parameters")
        self.operation_mode = operation_mode
        return ok()

    def _sdk_QYRovParameterManage__set_throttle_curvature_and_limit(self, curvature, limitation):
        self.shaping.throttle_curvature, self.shaping.throttle_limit, self.shaping.custom = int(curvature), int(limitation), True
        return ok()

    def _sdk_QYRovParameterManage__get_throttle_curvature_and_limit(self):
        return ok(f"curvature={self.shaping.throttle_curvature}, limitation={self.shaping.throttle_limit}")

    def _sdk_QYRovParameterManage__set_rotate_curvature_and_limit(self, curvature, limitation):
        self.shaping.rotate_curvature, self.shaping.rotate_limit, self.shaping.custom = int(curvature), int(limitation), True
        return ok()

    def _sdk_QYRovParameterManage__get_rotate_curvature_and_limit(self):
        return ok(f"curvature={self.shaping.rotate_curvature}, limitation={self.shaping.rotate_limit}")

    def _v6p_only(self, *a, **k):
        return err("Wrong ROV model or parameter")

    _sdk_QYRovParameterManage__set_V6P_led_scale = _v6p_only
    _sdk_QYRovParameterManage__get_V6P_led_scale = _v6p_only
    _sdk_QYRovParameterManage__set_distance_lock_switch = _v6p_only
    _sdk_QYRovParameterManage__set_altitude_lock_switch = _v6p_only
    _sdk_QYRovParameterManage__set_blind_detect_switch = _v6p_only
    _sdk_QYRovParameterManage__set_V6P_laser_switch = _v6p_only

    def _sdk_QYRovParameterManage__set_rov_posture_original(self):
        _, _, yaw = self.sensors.attitude(self)
        self.controller.q_hold = q_from_euler(0.0, 0.0, yaw)
        return ok()

    def _sdk_QYRovParameterManage__get_rov_version(self): return ok("X1-SIM 1.2.1")
    def _sdk_QYRovParameterManage__get_wifi_version(self): return ok("RC-WIFI-SIM 1.0")
    def _sdk_QYRovParameterManage__get_rov_sn(self): return ok("X1SIM00001")

    # QYRovCalibrationManage
    def _sdk_QYRovCalibrationManage__check_cal_status(self):
        if getattr(self, "_cal_until", 0.0) > self.t:
            return ok("Calibration in progress")
        return ok("Cal Done" if getattr(self, "_cal_started", False) else "Not calibration status")

    def _start_cal(self):
        self._cal_started, self._cal_until = True, self.t + 5.0
        return ok()

    _sdk_QYRovCalibrationManage__start_horizontal_gyro_acce_cal = _start_cal
    _sdk_QYRovCalibrationManage__start_vertical_gyro_acce_cal = _start_cal
    _sdk_QYRovCalibrationManage__start_horizontal_mag_cal = _start_cal
    _sdk_QYRovCalibrationManage__start_vertical_mag_cal = _start_cal

    def _sdk_QYRovCalibrationManage__reboot_rov(self):
        self.rc_physical.rc_lock = self.rc_sdk.rc_lock = 1
        self._log("sdk", "ROV 重新開機（電機上鎖）")
        return ok()

    # QYRovAddOnsManage
    def _sdk_QYRovAddOnsManage__set_arm_status(self, status, speed=1):
        self.arm = str(status)
        self.operations.grip_target = 1.0 if str(status).lower() == "open" else 0.0
        return ok()

    # QYRovCheckManage
    def _sdk_QYRovCheckManage__ego_self_test(self):
        # Housing and motor-driver temperatures come from the thermal model; leak 1 means dry.
        data = {"temp": int(round(self.thermal.housing_c)), "humi": 22,
                "mos_temp": int(round(self.thermal.mos_reading_c)), "exit_upper": 0, "exit_lower": 0,
                "network_5v": 1, "network_3v3": 1, "network_switch": 1, "network_plc": 1, "network_current": 1,
                "spi_flash_comm": 1, "spi_flash_ctrl": 1, "leak": 0 if self.leak else 1, "led_left": 1, "led_right": 1,
                "press": 1, "mag": 1, "six_axis": 1, "temp_humi_temp": 1, "temp_humi_humi": 1, "temp_humi_mos": 1,
                "battery_l_status": 1 if self.battery_percent > 5 else 0,
                "battery_r_status": 1 if self.battery_percent > 5 else 0,
                "bat_leak_l": 1, "bat_leak_r": 1}
        for fname, idx in MOTOR_FIELDS.items():
            data[fname] = 1 if idx < len(self.health) and self.health[idx] > 0.6 else 0
        return {"status": "ok", "status_code": "200", "text": data}

    # QYSDKInfoManage
    def _sdk_QYSDKInfoManage__get_sdk_info(self): return ok("QY_SDK_SIM_V1.2.1")

    # QYRovRealTimeStatusManage / QyRovHighFreqRealTimeStatusManage
    def _sdk_QYRovRealTimeStatusManage__connect_to_rov(self): return ok()
    def _sdk_QYRovRealTimeStatusManage__get_rov_status(self): return self.sdk_status()
    def _sdk_QYRovRealTimeStatusManage__disconnect_rov(self): return None

    def _sdk_QyRovHighFreqRealTimeStatusManage__connect_to_rov(self):
        return {"status": "ok", "status_code": "", "type": "status", "data": "Success"}

    def _sdk_QyRovHighFreqRealTimeStatusManage__get_rov_status(self, which="10hz"):
        return self.hf_status(which)

    def _sdk_QyRovHighFreqRealTimeStatusManage__disconnect_rov(self): return None

    # QYRovNavigationManage
    def _sdk_QYRovNavigationManage__connect(self): return ok("Success", "200")
    def _sdk_QYRovNavigationManage__disconnect(self): return None

    def _sdk_QYRovNavigationManage__init_dr(self, lat=None, lng=None):
        if (lat is None) != (lng is None):
            return err("Please pass in the correct parameters", "400", lat=0, lng=0, yaw=0)
        if self.nav.mode != "IDLE":
            return err("ROV busy", "202", lat=0, lng=0, yaw=0)
        self.nav.init_dr(self.sensors.position(self), lat, lng)
        la, ln = self.sensors.latlng(self)
        return {"status": "ok", "status_code": "100", "text": "", "lat": la, "lng": ln,
                "yaw": round(math.degrees(self.sensors.heading(self)) % 360, 2)}

    def _sdk_QYRovNavigationManage__get_navigation_status(self):
        base = {"lat": 0, "lng": 0, "yaw": 0, "dr_ver": 1, "auto_move_status": 0, "auto_move_lm": None}
        if not self.nav.dr_initialized:
            return {"status": "error", "status_code": "201", "text": "Position not initialized", **base}
        la, ln = self.sensors.latlng(self)
        ams = {"H_NAVI": 1, "V_NAVI": 2}.get(self.nav.mode, 0)
        lm = None
        if self.nav.mode == "V_NAVI":
            lm = {"index": self.nav.route_i, "total": len(self.nav.route), **self.nav.v_params}
        return {"status": "ok", "status_code": "100", "text": "", "lat": la, "lng": ln,
                "yaw": round(math.degrees(self.sensors.heading(self)) % 360, 2), "dr_ver": 1,
                "auto_move_status": ams, "auto_move_lm": lm}

    def _sdk_power(self) -> dict:
        """Battery models keep the original three keys. Tether models report type "tether", legacy
        battery_cap_1/2 = 100 for old clients, and optional supply fields."""
        bat = int(self.battery_percent)
        power = {"type": "tether" if self.power.tether else "battery", "battery_cap_1": bat, "battery_cap_2": bat}
        if self.power.tether:
            state = self.power.state(self)
            power.update({key: state[key] for key in ("available_w", "demand_w", "limited", "tripped")})
        return power

    def _sdk_QYRovNavigationManage__get_rov_data(self, req_types=None):
        types = req_types or ["rov", "gps", "dvl", "uqps", "micro_dvl", "usbl"]
        roll, pitch, yaw = self.sensors.attitude(self)
        la, ln = self.sensors.latlng(self)
        alt = self.sensors.nav_altitude(self)
        wv = self.sensors.world_velocity(self)
        pos = self.sensors.position(self)
        data = {}
        if "rov" in types:
            data["rov"] = {"depth": round(self.sensors.depth(self), 2),
                           "temperature": round(water_temperature(self.depth), 1),
                           "altitude": round(alt, 2), "yaw": round(math.degrees(yaw) % 360, 2),
                           "pitch": round(math.degrees(pitch), 2), "roll": round(math.degrees(roll), 2),
                           **{k: float(v) for k, v in zip("wxyz", self.sensors.quaternion(self))},
                           "endurance": round(self.battery_percent / 100 * 5000, 0),
                           "power": self._sdk_power()}
        if "gps" in types:
            la, ln = self.latlng()
            online = self.surface_depth < 0.3
            data["gps"] = {"online": online, "lat": la if online else 0.0, "lng": ln if online else 0.0, "alt": 0.0,
                           "hdop": 0.9 if online else 99.0, "status": 1 if online else 0,
                           "time": int(time.time() * 1000), "satellite_num": 14 if online else 0}
        if "dvl" in types:
            la, ln = self.sensors.latlng(self)
            data["dvl"] = {"online": True, "lat": la, "lng": ln, "alt": round(alt, 2),
                           "x": round(float(pos[0]), 2), "y": round(float(pos[1]), 2),
                           "vx": round(float(wv[0]), 3), "vy": round(float(wv[1]), 3), "mileage": 0.0,
                           "accuracy": 0.5, "position_valid": self.nav.dr_initialized,
                           "beams": {f"d{i}": round(alt / math.cos(math.radians(22.5)), 2) for i in range(1, 5)}}
            if not self.sensors.ideal:
                data["dvl"].update(self.sensors.sdk_dvl_extras(self))
        for k in ("uqps", "micro_dvl", "usbl"):
            if k in types:
                data[k] = {"online": False}
        return {"status": "ok", "status_code": "200", "text": "", "data": data}

    def _sdk_QYRovNavigationManage__start_h_navi(self, nav_type, lat, lng, depth=0, idnum=None, u_lat=0, u_lng=0):
        base = {"idnum": 0, "lat": lat, "lng": lng, "depth": depth, "nav_status": 0}
        if str(nav_type).upper() != "DVL":
            return err("Please pass in the correct parameters", "400", **base)
        if self.rc.rc_lock:
            return err("ROV locked", "400", **base)
        if not self.nav.dr_initialized:
            return err("Position not initialized", "201", **base)
        if self.nav.mode == "V_NAVI":
            return err("V_NAVI running", "202", **base)
        self.nav.start_h(float(lat), float(lng), float(depth), self.world.seabed_depth, idnum)
        self._log("nav", f"H_NAVI → {lat:.6f},{lng:.6f} depth {depth}")
        return {"status": "ok", "status_code": "200", "text": "Success", "idnum": self.nav.idnum,
                "lat": lat, "lng": lng, "depth": depth, "nav_status": 1}

    def _sdk_QYRovNavigationManage__stop_h_navi(self):
        self.nav.stop()
        return ok()

    def _sdk_QYRovNavigationManage__set_h_navi_settings(self, accuracy=None, speed=None):
        if speed is not None:
            self.nav.speed = max(0.05, float(speed))
        if accuracy is not None:
            self.nav.accuracy = float(accuracy)
        return ok()

    def _sdk_QYRovNavigationManage__get_h_navi_status(self):
        dist = None
        if self.nav.target is not None:
            pos = self.sensors.position(self)
            dist = round(math.hypot(self.nav.target.n - pos[0], self.nav.target.e - pos[1]), 2)
        return ok(data={
            "float_up_calibrate": {"status": 0},
            "v_navi": {"running": self.nav.mode == "V_NAVI", "index": self.nav.route_i, "total": len(self.nav.route),
                       "paused": self.nav.paused,
                       "status_msg": ("paused" if self.nav.paused else "running") if self.nav.mode == "V_NAVI"
                       else ("finished" if self.nav.nav_status == 2 else "idle")},
            "navigation_status": {"nav_status": self.nav.nav_status, "idnum": self.nav.idnum, "distance": dist,
                                  "mode": self.nav.mode}})

    def _sdk_QYRovNavigationManage__start_v_navi(self, scene, route_type, direction, length, start_depth,
                                                 end_depth, interval, distance, diameter=0.0):
        if self.rc.rc_lock:
            return err("ROV locked")
        if self.nav.mode == "H_NAVI":
            return err("H_NAVI running", "202")
        if str(scene).upper() not in ("GENERAL", "BRIDGE", "TANK") or str(route_type).upper() not in ("LONGITUDINAL", "LATERAL") \
                or str(direction).upper() not in ("LEFT", "RIGHT") or float(interval) <= 0:
            return err("Please pass in the correct parameters")
        self.nav.start_v(self.sensors.position(self), self.sensors.heading(self), scene, route_type, direction,
                         float(length), float(start_depth), float(end_depth), float(interval),
                         float(distance), float(diameter))
        self._log("nav", f"V_NAVI {scene}/{route_type}/{direction} {start_depth}→{end_depth} m, {len(self.nav.route)} 航點")
        return ok()

    def _sdk_QYRovNavigationManage__stop_v_navi(self):
        self.nav.stop()
        return ok()

    def _sdk_QYRovNavigationManage__pause_v_navi(self):
        self.nav.paused = True
        return ok()

    def _sdk_QYRovNavigationManage__resume_v_navi(self):
        self.nav.paused = False
        return ok()

    # QYRovVCCMManage
    def _vccm_precheck(self):
        if self.rc.rc_lock:
            return err("ROV locked")
        if ctrl_mode(self.rc) != "A":
            return err("Mode not A")
        if self.battery_percent < 10:
            return err("Battery low")
        if np.any(self.health < 0.6):
            return err("Motor error")
        return None

    def _sdk_QYRovVCCMManage__connect_vccm(self):
        e = self._vccm_precheck()
        if e:
            return e
        self.nav.vccm_connected = True
        return ok()

    def _sdk_QYRovVCCMManage__disconnect_vccm(self):
        self.nav.vccm_connected = False
        if self.nav.mode == "VCCM":
            self.nav.mode = "IDLE"
        self.nav.vccm_status = "IDLE"
        return None

    def _vccm_cmd(self, status):
        if not self.nav.vccm_connected:
            return err("VCCM not connected", "404")
        e = self._vccm_precheck() if status == "running" else None
        if e:
            self.nav.vccm_error = e["text"]
            return e
        self.nav.vccm_status = status
        self.nav.vccm_error = ""
        if status in ("running", "pause"):
            self.nav.mode = "VCCM"
            self.nav.paused = status == "pause"
        else:
            self.nav.mode, self.nav.paused = "IDLE", False
            self.nav.cruise_speed_dm = 0
        return ok()

    def _sdk_QYRovVCCMManage__start_vccm(self):
        self.nav.cruise_distance_m = 0.0
        return self._vccm_cmd("running")

    def _sdk_QYRovVCCMManage__pause_vccm(self): return self._vccm_cmd("pause")
    def _sdk_QYRovVCCMManage__resume_vccm(self): return self._vccm_cmd("running")
    def _sdk_QYRovVCCMManage__stop_vccm(self): return self._vccm_cmd("IDLE")

    def _sdk_QYRovVCCMManage__get_vccm_status(self):
        if not self.nav.vccm_connected:
            return {"status": "error", "status_code": "404", "text": "VCCM not connected", "vccm_status": "IDLE",
                    "vccm_error": "", "cruise_speed": 0, "cruise_distance": 0}
        return {"status": "ok", "status_code": "200", "text": "Success", "vccm_status": self.nav.vccm_status,
                "vccm_error": self.nav.vccm_error, "cruise_speed": self.nav.cruise_speed_dm,
                "cruise_distance": int(round(self.nav.cruise_distance_m * 10))}

    # Camera
    def _sdk_QyCameraInitManage__camera_init(self, camera_flag): return ok()

    def _sdk_QYCameraWorkModeManage__set_work_mode(self, camera_flag, mode):
        self.camera.work_mode = str(mode)
        return ok()

    def _sdk_QYCameraWorkModeManage__get_work_mode(self, camera_flag): return ok(self.camera.work_mode)

    def _sdk_QYCameraActionManage__start_record(self, camera_flag="MAIN_CAMERA"):
        if not self.camera_powered:
            return err(STRINGS["camera_off"])
        if self.camera.recording_since is not None:
            return err("Recording already")
        self._start_record()
        return ok()

    def _sdk_QYCameraActionManage__stop_record(self, camera_flag="MAIN_CAMERA"):
        if not self.camera_powered:
            return err(STRINGS["camera_off"])
        self._stop_record()
        return ok()

    def _sdk_QYCameraActionManage__get_record_status(self, camera_flag="MAIN_CAMERA"):
        if self.camera.recording_since is None:
            return ok("Non recording status")
        return ok(f"Recorded duration: {int(self.t - self.camera.recording_since)}s")

    def _sdk_QYCameraActionManage__take_photo_normal(self, camera_flag="MAIN_CAMERA"):
        if not self.camera_powered:
            return err(STRINGS["camera_off"])
        self._take_photo()
        return ok()

    def _sdk_QYCameraActionManage__take_photo_during_recording(self, camera_flag="MAIN_CAMERA"):
        if not self.camera_powered:
            return err(STRINGS["camera_off"])
        if self.camera.recording_since is None:
            return err("Non recording status")
        self._take_photo()
        return ok()

    def _sdk_QYCameraStorageFileManage__get_sd_info(self, camera_flag):
        used = sum(f["size"] for f in self.camera.files) // 1_000_000
        return ok(f"sd_state=SDOK; total=121911 MB; used={used} MB")

    # file indices count from the newest file, as in the SDK docs (index 0 / 1 = newest)
    def _sdk_QYCameraStorageFileManage__get_file_list(self, camera_flag, start_num=0, end_num=5):
        files = self.camera.files[::-1][int(start_num):int(end_num) + 1]
        return ok("".join(f["path"] + ";" for f in files))

    def _sdk_QYCameraStorageFileManage__get_file_info_list(self, camera_flag, start_num=1, end_num=5):
        import json
        files = self.camera.files[::-1][max(0, int(start_num) - 1):int(end_num)]
        return ok(json.dumps([{"path": f["path"], "name": f["name"], "size": str(f["size"]), "time": str(f["time"]),
                               "create": f["create_time"], "create_time": f["create_time"]} for f in files]))

    # QYCameraSystemManage
    def _sdk_QYCameraSystemManage__get_camera_time(self, camera_flag): return ok(time.strftime("%Y%m%d%H%M%S"))
    def _sdk_QYCameraSystemManage__get_camera_version(self, camera_flag): return ok("20260520-SIM")

    def _sdk_QYCameraSystemManage__format_sd(self, camera_flag):
        self.camera.files = []
        return ok()

    def _sdk_QYCameraSystemManage__factory_reset(self, camera_flag):
        self.camera.params = {}
        self.camera.work_mode = "NORMAL_VIDEO_MODE"
        return ok()

    def _sdk_QYCameraStorageFileManage__get_file_count(self, camera_flag):
        return ok(str(len(self.camera.files)))

    def _sdk_QYCameraStorageFileManage__get_single_file_info(self, camera_flag, file_path):
        f = next((f for f in self.camera.files if f["path"] == file_path), None)
        if f is None:
            return err("File not found", "404")
        return ok(f"size={f['size']}; time={f['time']}; create_time={f['create_time']}")

    def _sdk_QYCameraStorageFileManage__delete_single_file(self, camera_flag, file_path):
        n = len(self.camera.files)
        self.camera.files = [f for f in self.camera.files if f["path"] != file_path]
        return ok() if len(self.camera.files) < n else err("File not found", "404")

    def file_pose(self, file_path: str) -> dict | None:
        f = next((f for f in self.camera.files if f["path"] == file_path), None)
        return f["pose"] if f else None

    # ── viewer ─────────────────────────────────────────────────────────────
    def viewer_state(self) -> dict:
        s = self.vehicle.s
        roll, pitch, yaw = self.vehicle.euler
        rc = self.rc
        cur = self.vehicle.current_ned
        impacts = [e for e in self.world.events if getattr(e, "vehicle_id", "default") == self.vehicle_id]
        state = {
            "vehicle_id": self.vehicle_id, "model_id": self.model_id,
            "appearance": dict(self.appearance),
            "paint_marks": list(self.world.paint_marks),
            "input_latched": self.input_latched, "control_generation": self.control_generation,
            "vehicle": self.vehicle.definition.public(),
            "environment": self.world.environment_state(),
            "operations": self.operations.state(),
            "mission": ensure_mission(self).state(self),
            "expedition": ensure_expedition(self).state(self) if ensure_mission(self).mode == "expedition" else None,
            "t": round(self.t, 2), "paused": self.paused,
            "pos": [round(float(x), 3) for x in s.pos], "q": [round(float(x), 5) for x in s.q],
            "euler": [round(math.degrees(roll), 1), round(math.degrees(pitch), 1), round(math.degrees(yaw) % 360, 1)],
            "vel": [round(float(x), 3) for x in s.vel],
            "speed_kn": round(float(np.linalg.norm(s.vel - q_rot(np.array([s.q[0], -s.q[1], -s.q[2], -s.q[3]]), cur))) / KNOT, 2),
            "thrust": [round(float(x), 3) for x in self.vehicle.command_fraction()],
            "thrust_delivered": [round(float(x) / self.vehicle.p.thruster_max, 3) for x in s.thrust],
            "health": [round(float(h), 2) for h in self.health],
            "rc": rc.as_dict(), "remote_control": self.remote_control, "operation_mode": self.operation_mode,
            "ctrl_mode": ctrl_mode(rc), "locked": bool(rc.rc_lock), "keep_depth": bool(rc.keep_depth),
            "assist": self.controller.assist_state(),
            "depth_hold": None if self.controller.depth_hold is None else round(self.controller.depth_hold, 2),
            "battery": round(self.battery_percent, 1), "power": self.power.state(self), "recording": self.camera.recording_since is not None,
            "photos": sum(1 for f in self.camera.files if f["name"].endswith("JPG")),
            "current_here": [round(float(x), 3) for x in cur],
            "current_kn": round(float(np.linalg.norm(cur)) / KNOT, 2),
            "tether": self.tether.state(),
            "tether_ops": self.tether_ops.state(),
            "events": [e.__dict__ for e in impacts[-12:]],
            "damage": self.damage_events[-6:],
            "silt": round(self.world.silt_at(s.pos), 2),
            "turbidity": self.camera_turbidity(),
            "sensors": self.sensors.state(self),
            "nav": {"mode": self.nav.mode, "nav_status": self.nav.nav_status, "vccm": self.nav.vccm_status,
                    "route": [[w.n, w.e, w.depth] for w in self.nav.route][:400], "route_i": self.nav.route_i,
                    "target": None if self.nav.target is None else [self.nav.target.n, self.nav.target.e, self.nav.target.depth]},
            "score": self.procedure.score(ensure_mission(self).score_state(self)),
            "log": self.log[-8:],
            "link": self.link.state(),
            "thermal": self.thermal.state(),
            "leak": {"detected": bool(self.leak)},
        }
        if self.vessel is not None:
            state["vessel"] = self.vessel.as_dict()
            state["vessel"]["line_force_n"] = self.tether.force_on_spool.tolist()
        # This mode requires actual DVL feedback. Ideal telemetry keeps its original schema.
        if not self.sensors.ideal:
            state["rc"]["station_lock"] = rc.station_lock
            state["assist"].update(station_lock_supported=True, station_lock=self.controller.station.status)
        # Optional: only a vehicle that opted into the deployment procedure reports it (PROTOCOL.md).
        if self.procedure.active:
            state["procedure"] = self.procedure.state()
        if impacts:
            state["score"]["collisions"] = len(impacts)
        if self.hull_contact.net_load:
            state["net_contact"] = self.hull_contact.net_load
        # Optional trim. Absent unless a density, a tool or a ballast plan was actually applied.
        if self.vehicle.trim_load is not None:
            state["trim"] = self.vehicle.trim_load.public()
        return state

    def _sample_grid(self, origin, step, size) -> list:
        """Water velocity in cm/s at the nodes of a grid, north index slowest, as integers."""
        axes = [origin[k] + step[k] * np.arange(size[k]) for k in range(3)]
        points = np.stack(np.meshgrid(*axes, indexing="ij"), axis=-1).reshape(-1, 3)
        return np.rint(self.world.current_at_many(points, self.t) * 100).astype(int).ravel().tolist()

    def flow_near_state(self) -> dict:
        """Fine flow grid around the vehicle's lens, in the format of ``flow_field_state``.

        ``drift`` is the velocity (north, east) at which the eddies travel. A client that shifts the pattern by it
        shows the water of the moment instead of a grid that is up to a second old.
        """
        grid = self._flow_near
        if grid is not None and 0.0 <= self.t - grid["t"] < FLOW_GRID_PERIOD_S - 1e-9:
            return grid
        s = self.vehicle.s
        size, step = np.array(FLOW_NEAR_SIZE), np.array(FLOW_NEAR_STEP)
        origin = s.pos + FLOW_NEAR_AHEAD_M * q_matrix(s.q)[:, 0] - step * (size - 1) / 2
        origin[2] = max(0.0, min(origin[2], self.world.seabed_depth - step[2] * (size[2] - 1)))
        origin = np.round(origin, 2)
        self._flow_near = {"seq": (grid["seq"] if grid else 0) + 1, "t": round(self.t, 2), "origin": origin.tolist(),
                           "step": step.tolist(), "size": size.tolist(),
                           "drift": np.round(self.world.current.depth_average()[:2], 3).tolist(),
                           "cm_s": self._sample_grid(origin, step, size)}
        return self._flow_near

    def flow_field_state(self) -> dict:
        """Compact flow sample around the vehicle for viewer particles and kelp (optional state field).

        The same ``World.current_at_many`` the physics uses, on a coarse grid, cached for
        ``FLOW_GRID_PERIOD_S``; viewers interpolate in space and blend between refreshes.
        """
        grid = self._flow_grid
        if grid is not None and 0.0 <= self.t - grid["t"] < FLOW_GRID_PERIOD_S - 1e-9:
            return grid
        size, step = np.array(FLOW_GRID_SIZE), np.array(FLOW_GRID_STEP)
        pos = self.vehicle.s.pos
        origin = pos - step * (size - 1) / 2
        top = max(0.0, self.world.seabed_depth - step[2] * (size[2] - 1) - 0.5)
        origin[2] = min(max(pos[2] - step[2] * (size[2] - 1) / 2, 0.0), top)
        origin = np.round(origin, 2)              # sample exactly where the viewer will place the values
        self._flow_grid_seq += 1
        grid = {"seq": self._flow_grid_seq, "t": round(self.t, 2), "origin": origin.tolist(),
                "step": step.tolist(), "size": size.tolist(), "cm_s": self._sample_grid(origin, step, size)}
        tide = self.world.current.tide_info()
        if tide is not None:
            grid["tide"] = tide
        self._flow_grid = grid
        return grid

    def world_description(self) -> dict:
        from .vehicles import VEHICLE_DEFINITIONS
        from .start_point import near_target_pose
        near = near_target_pose(self)
        optional = {} if near is None else {"near_start": near}
        if self.vessel is None and self.scenario.key == "aquaculture_pen_inside":
            optional["fixed_spool"] = True
        return {**self.world.as_dict(), **optional, "scenario": self.scenario.summary(),
                "spool": list(self.scenario.spool_pos), "start_pos": list(self.scenario.start_pos),
                "catalogue": sc_mod.catalogue(),
                "objectives": [o.as_dict() for o in self.scenario.objectives],
                "vehicle": self.vehicle.definition.public(),
                "vehicle_catalogue": [definition.public() for definition in VEHICLE_DEFINITIONS.values()],
                "thrusters": [{"name": n, "pos": list(p), "axis": list(a)} for n, p, a in self.vehicle.thrusters]}

    # ── viewer commands ───────────────────────────────────────────────────
    def apply_viewer_rc(self, msg: dict, *, partial: bool = False) -> None:
        # Each packet must opt in, so old clients retain manual semantics.
        if not partial or "station_lock" in msg:
            self.rc_physical.station_lock = msg.get("station_lock") is True and not self.sensors.ideal
        default_assist = self.rc_physical.assist if partial else 0
        default_profile = self.rc_physical.profile if partial else "normal"
        assist = msg.get("assist", default_assist)
        valid_assist = isinstance(assist, (int, float)) and assist in (0, 1, 2)
        self.rc_physical.assist = int(assist) if valid_assist else 0
        profile = msg.get("profile", default_profile)
        valid_profile = isinstance(profile, str) and profile in ("cine", "normal", "sport")
        self.rc_physical.profile = profile if valid_profile else "normal"
        for k, val in msg.items():
            if k in ("left_ud", "left_lr", "right_ud", "right_lr", "left_wave", "right_wave"):
                self.rc_physical.set_channel(k, val)
            elif k in ("rc_lock", "keep_depth", "record", "photo", "left_switch", "right_switch"):
                setattr(self.rc_physical, k, max(0, min(2, int(val))) if k.endswith("switch") else int(bool(val)))
