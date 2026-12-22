"""ROV and cable contact against the moving support hull. See docs/reference/ph2-contact.md."""
import math

import numpy as np

from ._cable_accel import njit
from .hull_contact import OVERLAP_TOLERANCE, SKIN, TOUCH_DEBOUNCE_S, separation
from .physics import cross3, q_matrix
from .world import Box, ContactEvent, Cylinder

STRINGS = {"vessel": "工作船"}
VESSEL_ID = -2  # Terrain is -1 and the static obstacle indices start at zero.
CABLE_SAMPLE_M = .03  # Resolve a 46 mm rudder even when both end nodes miss it.

# cad/build_support_vessel.py section(t), FRD metres. Each row gives forward station,
# keel depth, chine half-beam/depth and sheer half-beam/depth. Include the deepest section.
SECTIONS = np.array([
    [-5.80, .560, 1.674, .060, 1.860, -1.020],
    [-3.48, .607, 1.712, .060, 1.913, -1.032],
    [-1.74, .620, 1.718, .060, 1.940, -1.064],
    [-.58, .614, 1.707, .045, 1.949, -1.101],
    [1.16, .586, 1.648, -.088, 1.923, -1.181],
    [2.32, .440, 1.527, -.249, 1.816, -1.254],
    [3.48, .047, 1.310, -.429, 1.591, -1.342],
    [4.06, -.260, 1.153, -.511, 1.417, -1.392],
    [5.22, -1.102, .663, -1.102, .838, -1.506],
    [5.80, -1.563, .191, -1.563, .244, -1.563],
])


def _support_planes():
    """Precompute a convex outer envelope of the design stations, including transom and keel guards."""
    rings = np.array([[(x, 0., k), (x, c, d), (x, b, s), (x, -b, s), (x, -c, d)]
                      for x, k, c, d, b, s in SECTIONS])
    edges = np.roll(rings, -1, axis=1) - rings
    along = np.diff(rings, axis=0)
    faces = np.cross(along + np.roll(along, -1, axis=1), edges[:-1] + edges[1:])
    faces /= np.linalg.norm(faces, axis=2, keepdims=True)
    # Extra support directions bound the rounded offset seen by the ROV's contact spheres.
    chine = faces + np.roll(faces, 1, axis=1)
    corners = faces[0] - np.array([1., 0., 0.])
    normals = np.vstack((np.eye(3), -np.eye(3), faces.reshape(-1, 3), chine.reshape(-1, 3), corners))
    normals /= np.linalg.norm(normals, axis=1, keepdims=True)
    return normals, (rings.reshape(-1, 3) @ normals.T).max(axis=0)


_NORMALS, _LIMITS = _support_planes()

# Simplified skeg, rudder blades, stopped propellers and shafts from build_underwater().
_GEAR = [Box("skeg", (-4.40, 0., .695), (.80, .035, .165), 0.),
         Cylinder("skeg", (-3.60, 0., .82), (-.20, 0., .58), .04)]
for _side in (-.62, .62):
    _GEAR.extend((Box("rudder", (-5.47, _side, .765), (.21, .023, .315), 0.),
                  Box("propeller", (-4.8, _side, .78), (.12, .31, .31), 0.),
                  Cylinder("shaft", (-4.8, _side, .78), (-2.4, _side, .36), .032)))
_BOUNDS = [(part, *part.aabb()) for part in _GEAR]


def _clearance(points, radii):
    """Signed clearance and outward normals for each ball in ship forward/right/down coordinates."""
    planes = points @ _NORMALS.T - _LIMITS
    face = planes.argmax(axis=1)
    distance = planes[np.arange(len(points)), face]
    normals = _NORMALS[face]
    lo = (points - radii[:, None]).min(axis=0) - SKIN
    hi = (points + radii[:, None]).max(axis=0) + SKIN
    for part, start, end in _BOUNDS:
        if (lo > end).any() or (hi < start).any():
            continue
        d, n = part.sdf_many(points)
        nearer = d < distance
        distance[nearer] = d[nearer]
        normals[nearer] = n[nearer]
    return distance - radii, normals


def _respond(sim, rotation, contacts, dt):
    """Subtract the ship's entire rigid velocity field, including rotation about the ROV origin."""
    ship = sim.vessel
    state = sim.vehicle.s
    hull = sim.hull_contact
    omega = ship.omega
    drift = rotation.T @ (ship.velocity + cross3(omega, state.pos - ship.pos))
    spin = rotation.T @ omega
    last = hull.last_touch.get(VESSEL_ID)
    entering = last is None or sim.t - last >= TOUCH_DEBOUNCE_S
    before = state.vel.copy()
    state.vel -= drift
    state.omega -= spin
    try:
        impulses, speeds = hull.respond_rigid(sim.vehicle, contacts, hull.inverse_mass(sim.vehicle),
                                               ["steel"] * len(contacts), [entering] * len(contacts))
    finally:
        state.vel += drift
        state.omega += spin
    state.accel += (state.vel - before) / dt
    total = sum(impulses)
    hull.impulse_ns += total
    hull.last_touch[VESSEL_ID] = sim.t
    if entering:
        speed = max(speeds)
        severe = bool(speed > .8 and total >= 3.)
        severity = "severe" if severe else "hard" if speed > .3 and total >= 1. else "touch"
        arm = contacts[int(np.argmax(impulses))][1]
        where = "front" if arm[0] > .15 else "rear" if arm[0] < -.15 else "mid"
        where += "-stbd" if arm[1] > .1 else "-port" if arm[1] < -.1 else ""
        sim.world.events.append(ContactEvent(round(sim.t, 2), STRINGS["vessel"], round(speed, 2), severity,
                                             where, sim.vehicle_id, "steel", round(total, 3), severe))


def resolve_vessel_contact(sim, dt):
    """Resolve a free-flying vehicle against the current, prescribed pose of a much heavier boat."""
    ship = sim.vessel
    if ship is None or dt <= 0. or sim.procedure.supported:
        return
    hull = sim.hull_contact
    state = sim.vehicle.s
    delta = state.pos - ship.pos
    margin = hull.extent + SKIN
    if delta @ delta > (6.4 + margin) ** 2:
        return
    ship_rotation = q_matrix(ship.q)
    centre = delta @ ship_rotation
    x, y, z = centre
    if abs(x) > 5.8 + margin or abs(y) > 1.95 + margin or z > 1.1 + margin or z < -1.57 - margin:
        return
    rotation = q_matrix(state.q)
    points = centre + hull.points @ (rotation.T @ ship_rotation)
    gap, normals = _clearance(points, hull.radii)
    if gap.min() > SKIN:
        return
    ids = np.full(len(gap), VESSEL_ID)
    contacts = hull.contacts(-gap, normals @ ship_rotation.T, ids, rotation)
    if contacts:
        _respond(sim, rotation, contacts, dt)
    # Always have a bounded escape beneath the fittings. Near-opposed faces can make
    # the linear separation system ill-conditioned in an invalid or pinched pose.
    clear_down = 1.10 + SKIN - (points[:, 2] - hull.radii).min()
    offset = np.zeros(3)
    for _ in range(6):
        overlaps = gap < -OVERLAP_TOLERANCE
        if not overlaps.any():
            state.pos += ship_rotation @ offset
            return
        shift = separation(-gap[overlaps], normals[overlaps])
        if shift is None:
            break
        offset += shift
        if np.linalg.norm(offset) > clear_down or state.pos[2] + ship_rotation[2] @ offset < 0.:
            break
        gap, normals = _clearance(points + offset, hull.radii)
    # Shorten the fallback along the keel normal while retaining a verified clear pose.
    low = 0.
    for _ in range(10):
        trial = .5 * (low + clear_down)
        if _clearance(points + (0., 0., trial), hull.radii)[0].min() >= 0.:
            clear_down = trial
        else:
            low = trial
    state.pos += ship_rotation[:, 2] * clear_down


def fairlead_drop(ship, cable, length, radius):
    """A vertical lead-in for an initial bight that would cross the transom, only if slack allows."""
    if ship is None or np.linalg.norm(cable[0] - ship.spool) > 1e-6:
        return None
    rotation = q_matrix(ship.q)
    first = (cable[1] - cable[0]) @ rotation
    if first[0] < .15 - radius:
        return None
    root = (cable[0] - ship.pos) @ rotation
    count = 1 + math.ceil(np.linalg.norm(first) / CABLE_SAMPLE_M)
    points = np.linspace(root, root + first, count)
    if _clearance(points, np.full(count, radius))[0].min() >= 0.:
        return None
    # Spend whole spans on the drop so no chord cuts through the stern on resampling.
    span = length / (len(cable) - 1)
    n = math.ceil(1.2 / span)
    end = cable[0] + n * span * rotation[:, 2]
    if n < len(cable) - 1 and np.linalg.norm(end - cable[-1]) <= length - n * span:
        return np.linspace(cable[0], end, n + 1)
    return None


def vessel_cable_contact(line, dt, ms, ma):
    """Return contact planes for one host tick, or None for the ordinary cable batch path."""
    ship = line.world.support_vessel
    if ship is None:
        return None
    rotation = q_matrix(ship.q)
    # The hull is already at t + dt. Extrapolate nodes with the rigid velocity field
    # to test their t positions in ship coordinates, to first order in angular travel.
    delta = line.x - ship.pos
    omega = np.zeros(3) if line._settling else ship.omega
    drift = np.zeros(3) if line._settling else ship.velocity
    speed = np.sqrt(np.einsum("ij,ij->i", line.v, line.v).max())
    pad = .05 + dt * (speed + np.linalg.norm(drift) + 6.5 * np.linalg.norm(omega))
    reach = line.p.node_radius + pad
    if (delta @ rotation[:, 0]).max() < -5.8 - reach:
        return None
    velocity = drift + np.cross(omega, delta)
    local = (delta + dt * velocity) @ rotation
    lower = np.minimum(local[:-1], local[1:]) - reach
    upper = np.maximum(local[:-1], local[1:]) + reach
    spans = np.flatnonzero(((lower <= (5.8, 1.95, 1.10)) & (upper >= (-5.8, -1.95, -1.57))).all(axis=1))
    if not len(spans):
        return None
    # Denser than static cable samples to catch the 46 mm rudder blade. Include
    # every free node exactly once, including the free cut end on both offcuts.
    length = np.linalg.norm(local[spans + 1] - local[spans], axis=1)
    counts = np.maximum(1, np.ceil(length / CABLE_SAMPLE_M).astype(int))
    seg = np.repeat(spans, counts)
    s = (np.arange(len(seg)) - np.repeat(counts.cumsum() - counts, counts)) / np.repeat(counts, counts)
    if line.broken and spans[-1] == len(local) - 2:
        seg = np.append(seg, spans[-1])
        s = np.append(s, 1.)
    points = local[seg] + s[:, None] * (local[seg + 1] - local[seg])
    gap, normals = _clearance(points, np.full(len(seg), reach))
    near = (gap <= 0.) & ((seg > 0) | (s > 0.))
    if not near.any():
        return None
    return _CablePlanes(line, ms, ma, velocity, seg[near], s[near], gap[near] + pad, normals[near] @ rotation.T)


class _CablePlanes:
    """One tick of unilateral velocity constraints. Never displace nodes or extend rest lengths."""

    def __init__(self, line, ms, ma, velocity, seg, s, gap, normal):
        self.x0 = line.x.copy()
        self.velocity = velocity
        self.seg, self.s = seg, s
        self.gap, self.normal = gap, normal
        # The same anisotropic inverse mass as tether_solver._inv_mass_apply.
        t = np.empty_like(line.x)
        t[1:-1] = line.x[2:] - line.x[:-2]
        t[0] = line.x[1] - line.x[0]
        t[-1] = line.x[-1] - line.x[-2]
        t /= np.maximum(1e-9, np.linalg.norm(t, axis=1))[:, None]
        radial = 1. / (ms + ma)
        axial = 1. / ms - radial
        self.inverse = radial[:, None, None] * np.eye(3) + axial[:, None, None] * t[:, :, None] * t[:, None, :]
        self.inverse[0] = 0.
        if not line.broken:
            self.inverse[-1] = 0.

    def resolve(self, line, h, step):
        """Apply after the axial solve and before integration, like tether_solver.contact_velocity."""
        p = line.p
        solve = _solve_compiled if p.accelerated and _solve_compiled is not None else _solve_planes
        solve(line.x, line.v, self.x0, self.velocity, self.inverse, line.broken, self.seg, self.s, self.gap,
              self.normal, h, step, p.mu_static, p.mu_kinetic, p.stribeck_v, p.friction_regular_v,
              line._settling, line.chafe)


def _solve_planes(x, v, x0, velocity, inverse, broken, seg, s, gap, normal, h, step,
                  mu_static, mu_kinetic, stribeck_v, regular_v, settling, chafe):
    """Sequential unilateral impulses in the hull frame. Scalar loops: Numba compiles this same source."""
    relative = v - velocity
    dx = x - x0 - step * h * velocity
    # Prescribed ends are already at the *end* of this substep. Their motion
    # enters the gap once and cannot drive a large impulse through a short lever.
    dx[0] -= h * velocity[0]
    relative[0] = 0.
    if not broken:
        dx[-1] -= h * velocity[-1]
        relative[-1] = 0.
    # Choose the approaching planes from the state before any impulse, as one Jacobi screen.
    limit = np.empty(len(seg))
    active = np.empty(len(seg), dtype=np.bool_)
    for k in range(len(seg)):
        j, b = seg[k], s[k]
        room, speed = gap[k], 0.
        for c in range(3):
            room += (dx[j, c] + b * (dx[j + 1, c] - dx[j, c])) * normal[k, c]
            speed += (relative[j, c] + b * (relative[j + 1, c] - relative[j, c])) * normal[k, c]
        limit[k] = -max(0., room) / h
        active[k] = speed < limit[k] - 1e-12
    vel, kn, tangent, drag, impulse = np.zeros(3), np.zeros(3), np.zeros(3), np.zeros(3), np.zeros(3)
    compliance = np.zeros((3, 3))
    for k in range(len(seg)):
        if not active[k]:
            continue
        j, b = seg[k], s[k]
        a = 1. - b
        push = limit[k]
        for c in range(3):
            vel[c] = a * relative[j, c] + b * relative[j + 1, c]
            push -= vel[c] * normal[k, c]
        if push <= 1e-12:
            continue
        knn = 0.
        for c in range(3):
            kn[c] = 0.
            for d in range(3):
                compliance[c, d] = a * a * inverse[j, c, d] + b * b * inverse[j + 1, c, d]
                kn[c] += compliance[c, d] * normal[k, d]
            knn += kn[c] * normal[k, c]
        if knn < 1e-12:
            continue
        pulse = push / knn
        # Project sliding friction so it cannot undo the normal correction.
        slip = 0.
        for c in range(3):
            impulse[c] = pulse * normal[k, c]
            tangent[c] = vel[c] + pulse * kn[c] - limit[k] * normal[k, c]
            slip += tangent[c] * tangent[c]
        slip = math.sqrt(slip)
        if slip > 1e-12:
            mu = mu_kinetic + (mu_static - mu_kinetic) * math.exp(-slip / stribeck_v)
            mu *= math.tanh(math.pi * slip / regular_v)
            coupling = (tangent[0] * kn[0] + tangent[1] * kn[1] + tangent[2] * kn[2]) / (slip * knn)
            for c in range(3):
                drag[c] = tangent[c] / slip - coupling * normal[k, c]
            kt = 0.
            for c in range(3):
                for d in range(3):
                    kt += drag[c] * compliance[c, d] * drag[d]
            kt = max(1e-12, kt)
            # An oblique correction can return some energy while closing a positive gap.
            work_speed = max(0., slip - coupling * limit[k])
            friction = min(slip / kt, work_speed / kt, mu * pulse / max(1e-12, 1. - mu * coupling))
            for c in range(3):
                impulse[c] -= friction * drag[c]
            if not settling:
                chafe[j] += friction * (work_speed - .5 * friction * kt)
        for end in range(2):
            node = j + end
            weight = b if end else a
            for c in range(3):
                dv = 0.
                for d in range(3):
                    dv += inverse[node, c, d] * impulse[d]
                relative[node, c] += weight * dv
                v[node, c] += weight * dv


_solve_compiled = njit(cache=True)(_solve_planes) if njit is not None else None
