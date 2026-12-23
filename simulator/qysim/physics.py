"""6-DOF ROV rigid-body model.

Frames
    body  FRD: x forward, y starboard, z down (origin at the unladen centre of gravity)
    world NED: x north, y east, z down (origin at the local geodetic reference)

The thruster layout is the X1-class vectored layout measured from the Blender
reconstruction: four diagonal thrusters tilted in 3-D plus two larger longitudinal ones.
Drag is fitted to the maker's thrust and speed pairs (ahead 30 kgf at 4.5 kn, astern 24 at 3.5,
lateral 15 at 2.5, vertical 21 at 1.5). Those are claims, and coupled free-body speeds can differ;
these fits are not experimental validation of complete vehicle motion.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np
from . import _vehicle_accel
from .model_o import demand_limits, demand_thrust, published_thrust
from .vehicles import (
    HYDRO_FITS, MODEL_O_ASSIST_GAIN, VEHICLE_DEFINITIONS, X1_PARAMETERS, X1_THRUSTERS, get_vehicle_definition,
)

KNOT = 0.514444
RHO = 1025.0
G = 9.81
_UP_NED = np.array([0., 0., -1.])
# Stand-ins for the optional inputs of the compiled propeller loop.
_NO_FLOWS, _NO_IMMERSION, _LEVEL = np.empty((0, 3)), np.empty(0), np.eye(3)


# ── quaternion helpers (w, x, y, z), body → world ─────────────────────────
def _double_vector(v):
    """A plain vector whose elements convert losslessly to Python doubles."""
    return type(v) is np.ndarray and v.ndim == 1 and v.dtype.type is np.float64


def _components(a, b):
    # These short, scalar expressions run many times per tick. Unpack doubles in C instead
    # of dispatching every multiply and add to NumPy. Keep mixed-dtype promotion unchanged.
    if _double_vector(a) and _double_vector(b):
        return a.tolist(), b.tolist()
    return a, b


def q_mul(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    a, b = _components(a, b)
    aw, ax, ay, az = a
    bw, bx, by, bz = b
    return np.array([
        aw * bw - ax * bx - ay * by - az * bz,
        aw * bx + ax * bw + ay * bz - az * by,
        aw * by - ax * bz + ay * bw + az * bx,
        aw * bz + ax * by - ay * bx + az * bw,
    ])


def q_conj(q: np.ndarray) -> np.ndarray:
    w, x, y, z = q.tolist() if _double_vector(q) else q
    return np.array([w, -x, -y, -z])


def q_rot(q: np.ndarray, v: np.ndarray) -> np.ndarray:
    """Rotate one 3-vector: expanded q * (0,v) * conjugate(q).

    Avoids temporary four-vectors in this per-vehicle/per-collision hot path.
    Keeps the original behavior for non-unit quaternions as well.
    """
    q, v = _components(q, v)
    w, x, y, z = q
    vx, vy, vz = v
    dot = x*vx + y*vy + z*vz
    scale = w*w - x*x - y*y - z*z
    return np.array([scale*vx + 2*(x*dot + w*(y*vz-z*vy)),
                     scale*vy + 2*(y*dot + w*(z*vx-x*vz)),
                     scale*vz + 2*(z*dot + w*(x*vy-y*vx))])


def q_matrix(q: np.ndarray) -> np.ndarray:
    """Rotation matrix (body -> world) of a unit quaternion (w, x, y, z)."""
    w, x, y, z = q.tolist() if _double_vector(q) else q
    return np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - w * z), 2 * (x * z + w * y)],
                     [2 * (x * y + w * z), 1 - 2 * (x * x + z * z), 2 * (y * z - w * x)],
                     [2 * (x * z - w * y), 2 * (y * z + w * x), 1 - 2 * (x * x + y * y)]])


def cross3(a, b):
    """Cross product specialized to single 3-vectors, with no broadcast setup."""
    a, b = _components(a, b)
    ax, ay, az = a
    bx, by, bz = b
    return np.array([ay*bz-az*by, az*bx-ax*bz, ax*by-ay*bx])


def q_from_axis_angle(axis: np.ndarray, angle: float) -> np.ndarray:
    return _axis_angle(axis, angle, np.linalg.norm(axis))


def _axis_angle(axis, angle, n):
    """Use an already measured axis length when integrating angular velocity."""
    if n < 1e-12 or abs(angle) < 1e-12:
        return np.array([1.0, 0.0, 0.0, 0.0])
    s = math.sin(angle / 2) / n
    x, y, z = axis.tolist() if _double_vector(axis) else axis
    return np.array([math.cos(angle / 2), x * s, y * s, z * s])


def q_from_euler(roll: float, pitch: float, yaw: float) -> np.ndarray:
    """ZYX (yaw, pitch, roll) aerospace convention, radians."""
    cr, sr = math.cos(roll / 2), math.sin(roll / 2)
    cp, sp = math.cos(pitch / 2), math.sin(pitch / 2)
    cy, sy = math.cos(yaw / 2), math.sin(yaw / 2)
    return np.array([
        cr * cp * cy + sr * sp * sy,
        sr * cp * cy - cr * sp * sy,
        cr * sp * cy + sr * cp * sy,
        cr * cp * sy - sr * sp * cy,
    ])


def q_to_euler(q: np.ndarray) -> tuple[float, float, float]:
    """Return (roll, pitch, yaw) radians, ZYX convention."""
    w, x, y, z = q.tolist() if _double_vector(q) else q
    roll = math.atan2(2 * (w * x + y * z), 1 - 2 * (x * x + y * y))
    sp = max(-1.0, min(1.0, 2 * (w * y - z * x)))
    pitch = math.asin(sp)
    yaw = math.atan2(2 * (w * z + x * y), 1 - 2 * (y * y + z * z))
    return roll, pitch, yaw


# ── thruster layout (body FRD, metres, relative to CG) ────────────────────
# Measured from the X1 Blender reconstruction (Blender: -Y fwd, +X stbd, +Z up;
# CG assumed 170 mm above the skid plane). Axis = direction of positive thrust.
THRUSTERS = list(X1_THRUSTERS)  # Legacy imports remain compatible.


@dataclass
class VehicleParams:
    mass: float = X1_PARAMETERS["mass"]["value"]
    net_buoyancy: float = X1_PARAMETERS["net_buoyancy"]["value"]
    gm: float = X1_PARAMETERS["gm"]["value"]
    added_mass: tuple = X1_PARAMETERS["added_mass"]["value"]
    inertia: tuple = X1_PARAMETERS["inertia"]["value"]
    thruster_max: float = X1_PARAMETERS["thruster_max"]["value"]
    motor_tau: float = X1_PARAMETERS["motor_tau"]["value"]
    vmax: tuple = X1_PARAMETERS["vmax"]["value"]
    wmax: tuple = X1_PARAMETERS["wmax"]["value"]
    quadratic_drag: tuple | None = X1_PARAMETERS["quadratic_drag"]["value"]
    reverse_ratio: float = X1_PARAMETERS["reverse_ratio"]["value"]
    thrust_asymmetry: bool = X1_PARAMETERS["thrust_asymmetry"]["value"]
    linear_drag: tuple = X1_PARAMETERS["linear_drag"]["value"]


def allocation_matrix(thrusters=None) -> np.ndarray:
    """B (6 x n): columns are the body wrench [F; M] of one unit-thrust thruster."""
    cols = []
    for _, pos, axis in (THRUSTERS if thrusters is None else thrusters):
        d = np.asarray(axis, float)
        d /= np.linalg.norm(d)
        r = np.asarray(pos, float)
        cols.append(np.concatenate([d, cross3(r, d)]))
    return np.array(cols).T


def coriolis_wrench(mass, added_mass, inertia, velocity, omega, relative_velocity=None):
    """Return -C_RB(nu)nu - C_A(nu_r)nu_r for diagonal inertia at CG.

    ``inertia`` includes rotational added inertia; irrotational current has no
    angular component. With still water this wrench performs zero work. See
    Fossen's marine-craft model; translational added mass must be inside the
    cross product, and its paired angular coupling must not be omitted.
    """
    velocity, omega = np.asarray(velocity), np.asarray(omega)
    relative = velocity if relative_velocity is None else np.asarray(relative_velocity)
    added_momentum = np.asarray(added_mass) * relative
    force = -mass * cross3(omega, velocity) - cross3(omega, added_momentum)
    moment = -cross3(omega, np.asarray(inertia) * omega) - cross3(relative, added_momentum)
    return np.concatenate((force, moment))


def skew(vector):
    """Matrix S such that S(a)b = a × b."""
    x, y, z = vector
    return np.array(((0., -z, y), (z, 0., -x), (-y, x, 0.)))


def momentum_coriolis(momentum):
    """Fossen C in the body frame, using linear and angular momenta at CG."""
    if not _double_vector(momentum):
        # Preserve type promotion and signed zeros for external inputs.
        matrix = np.zeros((6, 6))
        matrix[:3, 3:] = -skew(momentum[:3])
        matrix[3:, :3] = matrix[:3, 3:]
        matrix[3:, 3:] = -skew(momentum[3:])
        return matrix
    # Write the three -skew blocks directly, including their negative zero diagonals.
    x, y, z, a, b, c = momentum.tolist()
    return np.array(((0., 0., 0., -0., z, -y),
                     (0., 0., 0., -z, -0., x),
                     (0., 0., 0., y, -x, -0.),
                     (-0., z, -y, -0., c, -b),
                     (-z, -0., x, -c, -0., a),
                     (y, -x, -0., b, -a, -0.)), dtype=float)


@dataclass
class VehicleState:
    pos: np.ndarray = field(default_factory=lambda: np.zeros(3))          # NED m
    q: np.ndarray = field(default_factory=lambda: np.array([1.0, 0, 0, 0]))
    vel: np.ndarray = field(default_factory=lambda: np.zeros(3))          # body m/s
    omega: np.ndarray = field(default_factory=lambda: np.zeros(3))        # body rad/s
    # N for a full-size thruster. Multiply by ``Vehicle.rating`` for the force of a smaller one.
    thrust: np.ndarray = field(default_factory=lambda: np.zeros(len(THRUSTERS)))
    accel: np.ndarray = field(default_factory=lambda: np.zeros(3))        # body m/s^2 (specific force w/o gravity)


class Vehicle:
    """Thruster-driven 6-DOF body. Call ``step(dt, thrust_cmd)`` with per-thruster
    commands in [-1, 1]."""

    def __init__(self, params: VehicleParams | None = None, *, model_id="x1", definition=None):
        self.definition = definition or get_vehicle_definition(model_id)
        self.model_id = self.definition.id
        self.thrusters = self.definition.thrusters
        self.capabilities = self.definition.capabilities
        self.p = params or VehicleParams(**self.definition.params)
        self.fit = HYDRO_FITS[self.model_id]
        mounts = allocation_matrix(self.thrusters)
        self._size_thrusters()
        self.B = mounts if self.fit.rating is None else mounts * self.rating
        # Optimize only independently controlled axes. Falcon cannot cancel
        # horizontal-thrust roll/pitch moments; asking the inverse to do so
        # would unnecessarily sacrifice attainable surge/sway authority.
        axes = ("surge", "sway", "heave", "roll", "pitch", "yaw")
        controlled = [i for i, axis in enumerate(axes) if axis in self.capabilities]
        self.B_pinv = np.zeros((len(self.thrusters), 6))
        self.B_pinv[:, controlled] = np.linalg.pinv(self.B[controlled, :])
        self.s = VehicleState(thrust=np.zeros(len(self.thrusters)))
        # The published PWM map belongs only to the catalogue object. The offline benchmark
        # is a different instance with the same id and must keep the linear motor model.
        catalogue = VEHICLE_DEFINITIONS.get(self.model_id)
        uses_published_map = self.model_id == "bluerov2_heavy" and catalogue is self.definition
        self.thrust_map = published_thrust if uses_published_map else None
        self.supply_voltage = 16.0
        self.assist_speed_gain = MODEL_O_ASSIST_GAIN if uses_published_map else 1.
        self.current_ned = np.zeros(3)      # water current, world m/s
        self.current_accel_ned = np.zeros(3)  # water acceleration along the path, world m/s^2
        self.disk_surface = None           # optionally (NED waterline depths, local unit down normals)
        self.disk_current_ned = None        # local ambient flow at each propeller hub
        self.current_points = None          # optional (body points (k,3), world currents (k,3))
        self.unsteady = None                # optional unsteady.Unsteadiness: wake shedding and uneven motors
        self.waterline = None               # optional waterline.Waterline: floats at the surface instead of stopping
        self.seabed_depth = 30.0            # m
        m = self.p.mass
        self.M = np.array([m + a for a in self.p.added_mass])
        self.I = np.array(self.p.inertia)
        # Transform added-fluid kinetic energy from its principal centre to CG.
        transform = np.eye(6)
        transform[:3, 3:] = -skew((0., 0., self.fit.added_centre_z))
        self._added_centre = np.array((0., 0., self.fit.added_centre_z))
        principal = np.diag((*self.p.added_mass, *self.fit.rotary_added))
        self._bare_added = transform.T @ principal @ transform
        self._bare_rigid = np.diag([m, m, m, *(self.I - self.fit.rotary_added)])
        self._payload_inertia = None
        self.trim_load = None
        self.shaft = np.zeros(len(self.thrusters))  # signed fraction of rated shaft speed
        self.efflux_ratio = np.ones(len(self.thrusters))  # propeller over delivered thrust, last step
        self.disks = np.array([position for _, position, _ in self.thrusters])
        self.axes = mounts[:3].T
        self._hub_arms = mounts[3:].T
        # (lowest, highest) force fraction of each motor, or None when both directions reach full scale.
        self.reach = None if self.fit.reach is None else np.array(self.fit.reach, float).T
        self._reaction = None           # N m on the hull per newton of bollard thrust, one row per thruster
        if self.fit.reaction is not None:
            self._reaction = (np.array(self.fit.reaction) * self.bore)[:, None] * self.axes
        # Beyond this depth all hubs clear the ventilation band at any attitude.
        reach = float(np.linalg.norm(self.disks, axis=1).max())
        self._full_immersion_depth = reach + float(self.bore.max()) * self.fit.wet_depth_d
        # i is the receiving disk, j the source. Positive thrust sheds a jet along -axis.
        delta = self.disks[:, None, :] - self.disks[None, :, :]
        axial = np.sum(delta * self.axes, axis=2)
        radial = np.linalg.norm(delta - axial[:, :, None] * self.axes, axis=2)
        overlap = np.exp(-(radial / self.bore) ** 2) / (1 + abs(axial) / self.bore)
        self.forward_wake = overlap * (axial < 0)
        self.reverse_wake = overlap * (axial > 0)
        # authority per wrench axis with every thruster at full scale
        self.authority = self._authority()
        self._fit_drag()
        self._compile_loops()

    def _size_thrusters(self):
        """Rated force, propeller, shaft speed and lag of each thruster; ``fit`` and ``p`` describe the largest.

        Commands, shaft speeds and ``s.thrust`` are fractions of a thruster's own rating times
        ``thruster_max``, so a smaller thruster is smaller in its column of B and in its wash. Propellers of
        one family share Kt (T ~ n^2 D^4), and the lag J w / 2Q then goes with 1 / n.
        """
        count = len(self.thrusters)
        self.rating = np.ones(count) if self.fit.rating is None else np.array(self.fit.rating, float)
        self.bore = np.full(count, self.fit.diameter)
        self.rated_rps = np.full(count, self.fit.rated_rps)
        self._lag_ratio = None
        if self.fit.bore is not None:
            size = np.array(self.fit.bore, float)
            pace = np.sqrt(self.rating) / size ** 2
            self.bore *= size
            self.rated_rps *= pace
            self._lag_ratio = 1.0 / pace
        self._blend = (None, None, None)        # step, lag and result of the last ``_shaft_blend``

    @property
    def motor_lag(self):
        """Shaft time constant of each thruster [s]."""
        ratio = np.ones(len(self.thrusters)) if self._lag_ratio is None else self._lag_ratio
        return self.p.motor_tau * ratio

    @property
    def trim_load(self):
        return self._trim_load

    @trim_load.setter
    def trim_load(self, load):
        """Install a trim package once, so impacts and free flight see the same wet inertia."""
        self._trim_load = load
        self.density_ratio = 1.0 if load is None else load.density / RHO
        self._trimmed_rigid = self._bare_rigid if load is None else load.rigid_matrix(self._bare_rigid)
        self.added_matrix = self._bare_added * self.density_ratio
        # Equal added mass in all directions has no Munk moment to correct.
        self._no_munk = 0.0 if np.ptp(self.p.added_mass) == 0.0 else 1.0 - self.fit.munk
        self._update_matrices()

    def _update_matrices(self):
        self.rigid_matrix = self._trimmed_rigid
        if self._payload_inertia is not None:
            self.rigid_matrix = self.rigid_matrix + self._payload_inertia
        self.mass_matrix = self.rigid_matrix + self.added_matrix

    def carry(self, mass, station, relative_rate, incoming_world=None):
        """Attach a point load at a prescribed moving station in the body frame.

        Only initial capture transfers an impulse. Enforce a common contact
        velocity by conserving the six components of total momentum at the grip.
        """
        jacobian = np.hstack((np.eye(3), -skew(station)))
        previous = self.mass_matrix
        self._payload_inertia = mass * (jacobian.T @ jacobian)
        self._update_matrices()
        if incoming_world is not None:
            incoming = q_rot(q_conj(self.s.q), incoming_world)
            before = previous @ np.concatenate((self.s.vel, self.s.omega))
            momentum = before + mass * (jacobian.T @ (incoming - relative_rate))
            motion = np.linalg.solve(self.mass_matrix, momentum)
            self.s.vel = motion[:3].copy()
            self.s.omega = motion[3:].copy()

    def drop_payload(self):
        if self._payload_inertia is not None:
            self._payload_inertia = None
            self._update_matrices()

    def _compile_loops(self):
        """Run the compiled loops once, so that a first start compiles them here and not during the first tick."""
        still = np.zeros(3)
        self._flow_factor(self.shaft, still, still)
        self.current_points = np.zeros((1, 3)), np.zeros((1, 3))
        self._uneven_flow_wrench(still, np.zeros(6), _LEVEL)
        self.current_points = None

    def _uneven_flow_wrench(self, v_rel, lin, rotation) -> tuple[np.ndarray, np.ndarray]:
        """Increment over the calibrated uniform-flow load, evaluated at six hull stations.

        Compare two signed drag laws at the same point velocity v + omega x r.
        Subtracting the uniform case preserves fitted roll, pitch and yaw damping.
        A derivative at the centre would miss quadratic drag entirely at zero speed.
        """
        if _vehicle_accel.uneven_flow is None:
            return self.uneven_flow_reference(v_rel, lin, rotation)
        points, flows = self.current_points
        out = np.empty(6)
        _vehicle_accel.uneven_flow(np.asarray(points, float), np.asarray(flows, float), self.current_ned, rotation,
                                   v_rel, self.s.omega, lin, self.quad_drag,
                                   self.quad_drag[0] if self.astern_drag is None else self.astern_drag,
                                   self.fit.oblique, out)
        return out[:3], out[3:]

    def uneven_flow_reference(self, v_rel, lin, rotation):
        points, flows = self.current_points
        delta = (np.asarray(flows) - self.current_ned) @ rotation
        reference = v_rel + points @ skew(self.s.omega).T
        local = reference - delta
        quadratic = self.quadratic_drag(reference) - self.quadratic_drag(local)
        force = (lin[:3] * delta + quadratic) / len(points)
        # Same row-wise r × F and reduction order, without np.cross's axis moves and broadcasting.
        x, y, z = np.asarray(points).T
        fx, fy, fz = force.T
        moments = np.empty_like(force, order="C")
        moments[:, 0] = y * fz - z * fy
        moments[:, 1] = z * fx - x * fz
        moments[:, 2] = x * fy - y * fx
        return force.sum(axis=0), moments.sum(axis=0)

    def quadratic_drag(self, velocity):
        """Quadratic resistance for velocities (..., 3), with the astern coefficient where surge is negative."""
        coefficient = self.quad_drag
        if self.astern_drag is not None:
            coefficient = np.broadcast_to(coefficient, velocity.shape).copy()
            coefficient[..., 0] = np.where(velocity[..., 0] < 0., self.astern_drag, coefficient[..., 0])
        return coefficient * velocity * self.drag_speed(velocity)

    def drag_speed(self, velocity):
        """Speed that sizes the quadratic drag on each axis, for velocities (..., 3).

        Behind a blunt hull the pressure goes with the whole speed, so moving ahead also makes the hull stiffer
        sideways. On a pure axis the two readings agree and a coefficient fitted there keeps its meaning.
        """
        share = self.fit.oblique
        own = np.abs(velocity)
        if share == 0.0:
            return own
        if velocity.ndim == 1:
            whole = math.sqrt(velocity @ velocity)
        else:
            whole = np.sqrt(np.einsum("...i,...i->...", velocity, velocity))[..., None]
        return share * whole + (1.0 - share) * own

    def drag_coefficients(self, v_rel):
        """Quadratic coefficients for one relative velocity: the bow and the stern do not resist alike."""
        if self.astern_drag is None or v_rel[0] >= 0.:
            return self.quad_drag
        return self._astern_quad_drag

    def _authority(self) -> np.ndarray:
        """Largest achievable force/torque along each wrench axis (thrusters saturated)."""
        out = np.zeros(6)
        for k in range(6):
            if ("surge", "sway", "heave", "roll", "pitch", "yaw")[k] not in self.capabilities:
                continue
            e = np.zeros(6)
            e[k] = 1.0
            t = self.B_pinv @ e
            peak = np.max(np.abs(t))
            if peak < 1e-9:
                continue
            t = t / peak
            out[k] = (self.B @ t)[k] * self.p.thruster_max
        return out

    def allocate(self, wrench_norm: np.ndarray) -> np.ndarray:
        """Map a normalised wrench (each axis in [-1, 1] of its authority) to thruster commands."""
        w = np.asarray(wrench_norm, float) * self.authority
        t = self.B_pinv @ w / self.p.thruster_max
        peak = np.max(np.abs(t))
        return t / peak if peak > 1.0 else t

    def motor_limits(self):
        """Lowest and highest force fraction the motors can give at the present supply voltage."""
        if self.thrust_map is not None:
            return demand_limits(self.supply_voltage, self.p.thruster_max)
        return (-1.0, 1.0) if self.reach is None else self.reach

    def deliverable(self, thrust_cmd: np.ndarray) -> np.ndarray:
        """The part of a force demand the motors can hold: a pair that is weaker astern runs out there.

        The motor drivers (``PowerSystem.apply``) use this between the flight controller and ``step``. The mixer
        of a vehicle that flies on its sensors stays within the limit; other callers lose the force beyond it.
        """
        return thrust_cmd if self.reach is None else np.clip(thrust_cmd, *self.reach)

    def step(self, dt: float, thrust_cmd: np.ndarray, extra_wrench: np.ndarray | None = None,
             *, hull_contact: bool = False) -> None:
        """Advance ``dt`` seconds. ``extra_wrench`` is an external body-frame [F; M]
        (contact forces, tether tension). A non-finite result rolls the state back."""
        p, s = self.p, self.s
        saved_q = s.q
        q_inv = q_conj(s.q)
        current_body = q_rot(q_inv, self.current_ned)
        v_rel = s.vel - current_body
        rotation = q_matrix(s.q)
        dry = None if self.waterline is None else self.waterline.exposed(s.pos, rotation)
        immersion, moments = self._surface_loading(rotation)
        shaft, thrust, efflux_ratio = self._installed_thrust(dt, thrust_cmd, v_rel, rotation, immersion)
        if self.unsteady is None:
            wrench = self.B @ thrust
        else:
            # ``s.thrust`` stays the nominal force; what differs from motor to motor only reaches the hull.
            swirl = self.unsteady.fit.length * .5 * s.omega
            speed = math.sqrt(v_rel @ v_rel + swirl @ swirl)
            buffet, strength = self.unsteady.step(dt, speed, RHO * self.density_ratio)
            wrench = self.B @ (thrust * strength)
            wrench += buffet if dry is None else buffet * (1.0 - self.waterline.bulk @ dry)
        if moments is not None:
            wrench[3:] += (thrust * self.rating) @ moments
        if self._reaction is not None:
            torque = p.thruster_max * shaft * np.abs(shaft)
            wrench[3:] += (torque if immersion is None else torque * immersion) @ self._reaction
        if extra_wrench is not None:
            wrench += extra_wrench
        F, Mt = wrench[:3], wrench[3:]

        lin = np.array(p.linear_drag)
        quad_drag = self.drag_coefficients(v_rel)
        height = self.fit.drag_height
        v_drag = v_rel
        if height is not None:
            # Taking the speed at the point where the drag acts keeps the pair of force and moment dissipative.
            v_drag = v_rel + (s.omega[1] * height[0], -s.omega[0] * height[1], 0.0)
        pace = self.drag_speed(v_drag)
        F_drag = -lin[:3] * v_drag - quad_drag * v_drag * pace
        M_drag = -lin[3:] * s.omega - self.quad_rdrag * s.omega * np.abs(s.omega)
        if height is not None:
            M_drag += (-height[1] * F_drag[1], height[0] * F_drag[0], 0.0)
        if self.current_points is not None:
            F_shear, M_shear = self._uneven_flow_wrench(v_rel, lin, rotation)
            F_drag = F_drag + F_shear
            M_drag = M_drag + M_shear

        if self.density_ratio != 1.0:
            # Treat fitted drag coefficients as constant at the reference Reynolds regime.
            F_drag *= self.density_ratio
            M_drag *= self.density_ratio

        # net buoyancy acts up (world -z), righting moment from CB above CG.
        # trim_load is optional. With none set, the residual and the centreline CB are unchanged.
        up_body = q_rot(q_inv, _UP_NED)
        load = self.trim_load
        if load is None:
            F_buoy = up_body * p.net_buoyancy
            weight = p.mass * G
            r_cb = np.array([0.0, 0.0, -p.gm])                   # CB above CG in body frame
            M_right = cross3(r_cb, up_body * (weight + p.net_buoyancy))
            displaced = p.mass + p.net_buoyancy / G
        else:
            F_buoy, M_right, displaced, _ = load.dynamics(up_body)

        added_matrix, mass_matrix = self.added_matrix, self.mass_matrix
        wet = 1.0
        if dry is not None:
            F_dry, M_dry, afloat, wet = self.waterline.lost(dry, up_body, displaced * G)
            F_buoy, M_right = F_buoy + F_dry, M_right + M_dry
            displaced *= afloat
            F_drag, M_drag = F_drag * wet, M_drag * wet
            added_matrix = added_matrix * wet
            mass_matrix = self.rigid_matrix + added_matrix

        nu = np.concatenate((s.vel, s.omega))
        relative = np.concatenate((v_rel, s.omega))
        rigid_matrix = self.rigid_matrix
        rigid_c = momentum_coriolis(rigid_matrix @ nu)
        added_momentum = added_matrix @ relative
        added_c = momentum_coriolis(added_momentum)
        loads = np.concatenate((F + F_drag + F_buoy, Mt + M_drag + M_right))
        loads -= rigid_c @ nu + added_c @ relative
        if self._no_munk:
            # Potential flow turns a hull broadside to its path. Behind a blunt open frame the flow separates
            # and that couple does not appear (docs/reference/real-flight.md, regression on recorded flights).
            centre = v_rel + cross3(s.omega, self._added_centre)
            loads[3:] += self._no_munk * cross3(centre, added_momentum[:3])
        fluid_accel = q_rot(q_inv, self.current_accel_ned)
        loads += added_matrix[:, :3] @ (fluid_accel - cross3(s.omega, current_body))
        loads[:3] += displaced * fluid_accel

        # Semi-implicit Euler. Freeze momenta and drag magnitudes, solve for the
        # new velocity. Skew C does no work and the drag diagonal is nonnegative.
        damping = lin + np.concatenate((quad_drag * pace, self.quad_rdrag * abs(s.omega)))
        if self.density_ratio != 1.0:
            damping *= self.density_ratio
        if dry is not None:
            damping *= wet
        # Both Coriolis matrices are skew-symmetric with a zero diagonal.
        implicit = rigid_c + added_c
        implicit.reshape(-1)[::7] = damping
        lhs = mass_matrix + dt * implicit
        acceleration = np.linalg.solve(lhs, loads)
        s.accel = acceleration[:3]
        s.vel = s.vel + dt * s.accel
        s.omega = s.omega + dt * acceleration[3:]

        # integrate attitude and position
        # For these real contiguous vectors norm is sqrt(dot(v, v)).
        wn = math.sqrt(s.omega.dot(s.omega))
        if wn > 1e-9:
            s.q = q_mul(s.q, _axis_angle(s.omega, wn * dt, wn))
            s.q /= math.sqrt(s.q.dot(s.q))
        if not all(map(math.isfinite, (*s.vel.tolist(), *s.omega.tolist(), *s.q.tolist()))):
            s.q = saved_q
            s.accel = np.zeros(3)
            s.vel = np.zeros(3)
            s.omega = np.zeros(3)
            return
        self.shaft = shaft
        s.thrust = thrust
        self.efflux_ratio = efflux_ratio
        # ``vel`` is the body-frame velocity over ground (drag acts on vel - current), so the
        # current must not be added again here
        v_world = q_rot(s.q, s.vel)
        s.pos = s.pos + v_world * dt

        # surface and seabed limits (``vel`` is velocity over ground: drop its vertical part)
        if s.pos[2] < 0.0 and self.waterline is None:
            s.pos[2] = 0.0
            if v_world[2] < 0:
                s.vel = q_rot(q_conj(s.q), v_world * np.array([1, 1, 0]))
        # Standalone vehicles retain their floor stop. The engine resolves the whole swept hull.
        if not hull_contact and s.pos[2] > self.seabed_depth - 0.05:
            s.pos[2] = self.seabed_depth - 0.05
            if v_world[2] > 0:
                s.vel = q_rot(q_conj(s.q), v_world * np.array([1, 1, 0]))

    def _fit_drag(self):
        """Size quadratic drag from the propeller model, unless a coefficient set is published.

        Translational drag meets the settled installed force at each nominal speed: reverse
        ratio, inflow, hull shadow and wake are included once, on a level fully immersed hull.
        Fitting to bollard authority and then applying those losses again undershoots the speed.
        Rotational drag stays on the bollard-moment fit. Re-fitting it to the slowed disks would
        cut pitch damping, and the open-loop pitch mode is already the stability limit.
        A published top speed astern gets its own surge coefficient from the thrust left astern.
        """
        self.astern_drag = None
        self._astern_quad_drag = None
        if self.p.quadratic_drag is not None:
            self.quad_drag = np.asarray(self.p.quadratic_drag[:3], float)
            self.quad_rdrag = np.asarray(self.p.quadratic_drag[3:], float)
            return
        moment = self.authority[3:]
        rate = np.asarray(self.p.wmax, float)
        linear_moment = np.asarray(self.p.linear_drag[3:], float)
        self.quad_rdrag = np.maximum((moment - linear_moment * rate) / rate ** 2, 0.05)
        if self.fit.rotary_drag is not None:
            self.quad_rdrag[:] = self.fit.rotary_drag
        saved_pos = self.s.pos.copy()
        saved_q = self.s.q.copy()
        self.s.pos = np.array([0.0, 0.0, 10.0])
        self.s.q = np.array([1.0, 0.0, 0.0, 0.0])
        linear = np.asarray(self.p.linear_drag[:3], float)
        speed = np.asarray(self.p.vmax, float)
        drag = np.ones(3)
        names = ("surge", "sway", "heave")
        for axis, name in enumerate(names):
            if name not in self.capabilities or speed[axis] <= 1e-9:
                continue
            force = self._settled_force(axis, speed[axis])
            drag[axis] = max((force - linear[axis] * speed[axis]) / speed[axis] ** 2, 1.0)
        self.quad_drag = drag
        astern = self.fit.astern_speed
        if astern is not None:
            force = -self._settled_force(0, -astern)
            self.astern_drag = max((force - linear[0] * astern) / astern ** 2, 1.0)
            self._astern_quad_drag = np.array([self.astern_drag, *drag[1:]])
        self.s.pos = saved_pos
        self.s.q = saved_q

    def _settled_force(self, axis, speed):
        """Installed force along one body axis with the stick held over and the hull moving at ``speed``."""
        command = self.deliverable(self.allocate(math.copysign(1., speed) * np.eye(6)[axis]))
        shaft = self._settled_shaft(command)
        velocity = np.zeros(3)
        velocity[axis] = speed
        gain = self._installation_gain(shaft, velocity, np.zeros(3))
        thrust = self.p.thruster_max * shaft * np.abs(shaft) * gain
        return float((self.B @ thrust)[axis])

    def _settled_shaft(self, command):
        """Shaft fraction at which bollard thrust would match the force demand."""
        target = self._thrust_target(command) / self.p.thruster_max
        return np.sign(target) * np.sqrt(np.abs(target))

    def _installation_gain(self, shaft, v_rel, omega):
        """Per-disk factor from advance ratio, hull shadow, wake and immersion."""
        immersion = self._immersion()
        return self._flow_factor(shaft, v_rel, omega, immersion=immersion) * immersion

    def _flow_factor(self, shaft, v_rel, omega, rotation=None, immersion=None):
        """Per-disk factor from advance ratio, hull shadow and wake, for a fully wetted disk."""
        if _vehicle_accel.flow_factor is None:
            return self.flow_factor_reference(shaft, v_rel, omega, rotation, immersion)
        local = rotation is not None and self.disk_current_ned is not None
        fit, out = self.fit, np.empty(len(shaft))
        _vehicle_accel.flow_factor(self.axes, self._hub_arms, v_rel, omega,
                                   self.disk_current_ned if local else _NO_FLOWS, self.current_ned,
                                   rotation if local else _LEVEL, shaft, self.rated_rps, self.bore, fit.kt_slope,
                                   fit.hull_loss, fit.wake_loss, self.forward_wake, self.reverse_wake,
                                   _NO_IMMERSION if immersion is None else immersion, out)
        return out

    def flow_factor_reference(self, shaft, v_rel, omega, rotation=None, immersion=None):
        inflow = self.axes @ v_rel + self._hub_arms @ omega
        if rotation is not None and self.disk_current_ned is not None:
            # Body-relative inflow at r_i is v + omega x r_i - R.T @ u_water(r_i).
            delta = (self.disk_current_ned - self.current_ned) @ rotation
            inflow -= np.einsum("ij,ij->i", self.axes, delta)
        denom = np.maximum(np.abs(shaft), 1e-12) * self.rated_rps * self.bore
        advance = np.sign(shaft) * inflow / denom
        # Wake speed scales with sqrt(thrust). A spinning but dry source cannot block a wet neighbour.
        source = shaft if immersion is None else shaft * np.sqrt(immersion)
        wake = self.forward_wake @ np.maximum(source, 0.0)
        wake = wake + self.reverse_wake @ np.maximum(-source, 0.0)
        gain = (1.0 - self.fit.kt_slope * np.maximum(advance, 0.0)).clip(0.0, 1.0)
        blocked = self.fit.hull_loss + self.fit.wake_loss * wake
        return gain * np.maximum(0.0, 1.0 - blocked)

    def _immersion(self, rotation=None):
        """Per-disk fraction of the fully submerged thrust."""
        if rotation is None:
            rotation = q_matrix(self.s.q)
        immersion, _ = self._surface_loading(rotation)
        return np.ones_like(self.shaft) if immersion is None else immersion

    def _surface_loading(self, rotation):
        """Clip each tilted disk at the waterline. Return thrust factors and extra moments per newton.

        The pressure centroid of the submerged circular segment replaces the hub for partial disks.
        Fully submerged operation needs neither correction. See docs/reference/ph2-vehicle.md.
        """
        if self.disk_surface is None and self.s.pos[2] >= self._full_immersion_depth:
            return None, None
        depth = self.s.pos[2] + self.disks @ rotation[2]
        if self.disk_surface is not None:
            surface, normals = self.disk_surface
            # Project the vertical separation onto the tangent plane normal at each hub.
            depth = (depth - surface) * normals[:, 2]
        if (depth >= self.bore * self.fit.wet_depth_d).all():
            return None, None
        immersion = np.ones_like(self.shaft)
        moments = np.zeros_like(self.disks)
        for i, z in enumerate(depth):
            diameter = self.bore[i]
            fully_wet = diameter * self.fit.wet_depth_d
            if z >= fully_wet:
                continue
            radius = diameter * .5
            axis = self.axes[i]
            down = rotation[2] if self.disk_surface is None else normals[i] @ rotation
            in_plane = down - (down @ axis) * axis
            projection = float(np.linalg.norm(in_plane))
            height = radius * projection
            if z <= -height:
                immersion[i] = 0.
                continue
            # Keep the existing ventilation ramp, moving its dry endpoint to the projected blade tip.
            dry = diameter * self.fit.dry_depth_d * projection
            immersion[i] = (z - dry) / (fully_wet - dry)
            if z >= height:
                continue
            x = z / height
            chord = math.sqrt((1. - x) * (1. + x))
            area = math.acos(-x) + x * chord  # submerged segment in units of radius squared
            immersion[i] = min(immersion[i], max(0., area / math.pi))
            if area > 0.:
                offset = radius * min(1., 2. * chord ** 3 / (3. * area))
                moments[i] = (offset / projection) * cross3(in_plane, axis)
        return immersion, moments

    def efflux_thrust(self):
        """Signed propeller thrust of each disk (N), the source of its wash.

        Wash models give the efflux speed from shaft speed and the bollard thrust coefficient,
        V0 = 1.59 n D sqrt(Ct) (Hamill 1987; PIANC 2015). The jet carries the propeller's own
        momentum, so the hull thrust deduction (a pressure reaction on the frame), the wake of a
        neighbouring disk and the advance-ratio loss of the force on the vehicle do not shrink it.
        A dry disk sheds no jet. ``s.thrust`` is the delivered force; the last step's flow factor
        converts it back, so a thrust written straight into ``s.thrust`` is its own wash.
        Like ``s.thrust`` it is referred to a full-size thruster; the jet carries ``rating`` times this.
        """
        return self.s.thrust * self.efflux_ratio

    def _installed_thrust(self, dt, thrust_cmd, v_rel, rotation, immersion):
        """First-order shaft speed, instantaneous installed propeller force and its wash ratio."""
        rpm_target = self._settled_shaft(thrust_cmd)
        shaft = self.shaft + (rpm_target - self.shaft) * self._shaft_blend(dt)
        if self.fit.coast is not None:
            # A driver without a speed loop never brakes: told to slow down, the propeller only loses speed to
            # water and friction, J dw/dt = -k w^2 - f. A demand in the other direction is still driven.
            seconds, friction = self.fit.coast
            speed = np.abs(self.shaft)
            slowing = (rpm_target * self.shaft >= 0.0) & (np.abs(rpm_target) < speed)
            free = np.maximum(speed - (speed * speed + friction) * dt / seconds, np.abs(rpm_target))
            shaft = np.where(slowing, np.copysign(free, self.shaft), shaft)
        flow = self._flow_factor(shaft, v_rel, self.s.omega, rotation, immersion)
        thrust = self.p.thruster_max * shaft * np.abs(shaft) * flow
        if immersion is not None:
            thrust *= immersion
        if self.density_ratio != 1.0:
            thrust *= self.density_ratio
        ratio = np.array([1.0 / share if share > 1e-6 else 1.0 for share in flow.tolist()])
        return shaft, thrust, ratio

    def _shaft_blend(self, dt):
        """Part of the way to its target speed that each shaft covers in one tick."""
        tau = self.p.motor_tau
        if self._lag_ratio is None:
            return -math.expm1(-dt / tau)
        if self._blend[:2] != (dt, tau):
            self._blend = (dt, tau, -np.expm1(-dt / self.motor_lag))
        return self._blend[2]

    def command_fraction(self):
        """Lagged force demand divided by nominal forward bollard thrust.

        ``state.thrust`` reports this demand. Hydrodynamic thrust after inflow, hull and wake
        loss is ``state.thrust_delivered``.
        """
        return self.shaft * np.abs(self.shaft)

    def _thrust_target(self, thrust_cmd: np.ndarray) -> np.ndarray:
        """Newtons commanded from each thruster.

        Other vehicles stay linear in the normalised demand. The heavy catalogue
        entry inverts its published PWM sheet, so the demand is a force fraction
        of ``thruster_max`` and the bus voltage clips that force.
        """
        command = np.minimum(np.maximum(np.asarray(thrust_cmd, dtype=float), -1.0), 1.0)
        if self.thrust_map is None:
            target = command * self.p.thruster_max
            if self.p.thrust_asymmetry:
                target = np.where(target < 0.0, target * self.p.reverse_ratio, target)
            return target
        return demand_thrust(command, self.supply_voltage, self.p.thruster_max)

    # convenience ------------------------------------------------------------
    @property
    def euler(self) -> tuple[float, float, float]:
        return q_to_euler(self.s.q)

    def world_velocity(self) -> np.ndarray:
        return q_rot(self.s.q, self.s.vel)
