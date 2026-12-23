"""ROV and cable contact against the moving support hull. See docs/reference/ph2-contact.md."""
import math

import numpy as np

from ._cable_accel import _solve_planes, njit, solve_planes
from ._geom_accel import _box_local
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
GEAR_BOX, GEAR_ROD = 0., 1.
# Column 0: kind. Box: 1-3 centre, 4-6 half extents. Rod: 1-3 and 4-6 ends, 7 radius. 8-10 and 11-13: bounds.
_GEAR_TABLE = np.array([[GEAR_BOX, *part.center, *part.half, 0., *low, *high] if isinstance(part, Box) else
                        [GEAR_ROD, *part.p0, *part.p1, part.radius, *low, *high] for part, low, high in _BOUNDS])
# Ship coordinates that hold the whole hull with its gear.
HULL_BOX = ((-5.8, -1.95, -1.57), (5.8, 1.95, 1.10))
AT_REST = np.zeros(3)
# No cable near the hull: (positions at the start of the tick, *what _cable_planes returns).
NO_PLANES = (np.empty((0, 3)), np.empty((0, 3)), np.empty((0, 3, 3)), np.empty(0, np.int64), np.empty(0),
             np.empty(0), np.empty((0, 3)))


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


def fairlead_drop(ship, cable, length, radius, rest=None):
    """A vertical lead-in for an initial bight that would cross the transom, only if slack allows.

    ``rest`` gives the rest length of each span; without it they are taken as equal."""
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
    spans = np.full(len(cable) - 1, length / (len(cable) - 1)) if rest is None else rest
    depth = np.concatenate([[0.], np.cumsum(spans)])
    n = int(np.searchsorted(depth, 1.2))
    if n >= len(spans):
        return None
    end = cable[0] + depth[n] * rotation[:, 2]
    if np.linalg.norm(end - cable[-1]) > length - depth[n]:
        return None
    return cable[0] + depth[:n + 1, None] * rotation[:, 2]


def _rod_distance(point, start, end, radius):
    """Signed distance and outward normal of one point from a rod with round ends (``world.Cylinder``)."""
    dot = 0.
    square = 0.
    for c in range(3):
        dot += (point[c] - start[c]) * (end[c] - start[c])
        square += (end[c] - start[c]) ** 2
    t = min(max(dot / max(square, 1e-12), 0.), 1.)
    dx = point[0] - start[0] - t * (end[0] - start[0])
    dy = point[1] - start[1] - t * (end[1] - start[1])
    dz = point[2] - start[2] - t * (end[2] - start[2])
    length = math.sqrt(dx * dx + dy * dy + dz * dz)
    if length < 1e-9:
        return length - radius, 1., 0., 0.
    return length - radius, dx / length, dy / length, dz / length


def _cable_planes(x, v, ms, ma, centre, rotation, drift, omega, dt, radius, broken, normals, limits, gear):
    """Planes that keep the cable off the boat for one tick, in NED: velocity of the boat's rigid field at each node,
    inverse mass per node, then segment, position along it, gap and normal of every point near the hull.

    The hull is already at t + dt. Nodes are extrapolated with its rigid velocity field to test their positions at t
    in ship coordinates, to first order in angular travel."""
    n = len(x) - 1
    fastest = 0.
    for j in range(n + 1):
        fastest = max(fastest, v[j, 0] ** 2 + v[j, 1] ** 2 + v[j, 2] ** 2)
    travel = math.sqrt(drift[0] ** 2 + drift[1] ** 2 + drift[2] ** 2)
    turning = math.sqrt(omega[0] ** 2 + omega[1] ** 2 + omega[2] ** 2)
    pad = .05 + dt * (math.sqrt(fastest) + travel + 6.5 * turning)
    reach = radius + pad
    velocity = np.empty((n + 1, 3))
    local = np.empty((n + 1, 3))
    for j in range(n + 1):
        dx, dy, dz = x[j, 0] - centre[0], x[j, 1] - centre[1], x[j, 2] - centre[2]
        velocity[j, 0] = drift[0] + omega[1] * dz - omega[2] * dy
        velocity[j, 1] = drift[1] + omega[2] * dx - omega[0] * dz
        velocity[j, 2] = drift[2] + omega[0] * dy - omega[1] * dx
        for c in range(3):
            local[j, c] = ((dx + dt * velocity[j, 0]) * rotation[0, c] + (dy + dt * velocity[j, 1]) * rotation[1, c]
                           + (dz + dt * velocity[j, 2]) * rotation[2, c])
    # Denser than static cable samples to catch the 46 mm rudder blade. Include
    # every free node exactly once, including the free cut end on both offcuts.
    counts = np.zeros(n, np.int64)
    total = 0
    for i in range(n):
        length = 0.
        clear = False
        for c in range(3):
            if (min(local[i, c], local[i + 1, c]) - reach > HULL_BOX[1][c]
                    or max(local[i, c], local[i + 1, c]) + reach < HULL_BOX[0][c]):
                clear = True
                break
            length += (local[i + 1, c] - local[i, c]) ** 2
        if clear:
            continue
        counts[i] = max(1, math.ceil(math.sqrt(length) / CABLE_SAMPLE_M))
        total += counts[i] + 1
    seg = np.empty(total, np.int64)
    s = np.empty(total)
    gap = np.empty(total)
    normal = np.empty((total, 3))
    found = 0
    last_face = 0
    point = np.empty(3)
    out = np.empty(3)
    for i in range(n):
        for k in range(counts[i] + (1 if counts[i] and broken and i == n - 1 else 0)):
            if i == 0 and k == 0:
                continue
            at = k / counts[i]
            for c in range(3):
                point[c] = local[i, c] + at * (local[i + 1, c] - local[i, c])
            # Any support plane further away than the reach clears the hull. Try the one that cleared the last point.
            distance = -np.inf
            face = 0
            if (point[0] * normals[last_face, 0] + point[1] * normals[last_face, 1] + point[2] * normals[last_face, 2]
                    - limits[last_face] > reach):
                distance = np.inf
            else:
                for f in range(len(limits)):
                    d = point[0] * normals[f, 0] + point[1] * normals[f, 1] + point[2] * normals[f, 2] - limits[f]
                    if d > reach:
                        distance = np.inf
                        last_face = f
                        break
                    if d > distance:
                        distance = d
                        face = f
            for c in range(3):
                out[c] = normals[face, c]
            for g in range(len(gear)):
                away = False
                for c in range(3):
                    if point[c] < gear[g, 8 + c] - reach or point[c] > gear[g, 11 + c] + reach:
                        away = True
                        break
                if away:
                    continue
                if gear[g, 0] == GEAR_BOX:
                    d, nx, ny, nz = _box_local(point[0] - gear[g, 1], point[1] - gear[g, 2], point[2] - gear[g, 3],
                                               gear[g, 4], gear[g, 5], gear[g, 6])
                else:
                    d, nx, ny, nz = _rod_distance(point, gear[g, 1:4], gear[g, 4:7], gear[g, 7])
                if d < distance:
                    distance = d
                    out[0], out[1], out[2] = nx, ny, nz
            if distance > reach:
                continue
            seg[found] = i
            s[found] = at
            gap[found] = distance - radius
            for c in range(3):
                normal[found, c] = rotation[c, 0] * out[0] + rotation[c, 1] * out[1] + rotation[c, 2] * out[2]
            found += 1
    inverse = np.zeros((n + 1 if found else 0, 3, 3))
    for j in range(1, len(inverse)):
        if j == n and not broken:
            break
        # The same anisotropic inverse mass as tether_solver._inv_mass_apply.
        after = min(j + 1, n)
        t = x[after] - x[j - 1]
        t /= max(1e-9, math.sqrt(t[0] ** 2 + t[1] ** 2 + t[2] ** 2))
        radial = 1. / (ms[j] + ma[j])
        axial = 1. / ms[j] - radial
        for c in range(3):
            for d in range(3):
                inverse[j, c, d] = axial * t[c] * t[d]
            inverse[j, c, c] += radial
    return velocity, inverse, seg[:found], s[:found], gap[:found], normal[:found]


if njit is not None:
    _rod_distance = njit(cache=True)(_rod_distance)
cable_planes = _cable_planes if njit is None else njit(cache=True)(_cable_planes)


def vessel_cable_contact(line, dt, ms, ma):
    """Return contact planes for one host tick, or None when no cable is near the hull."""
    ship = line.world.support_vessel
    if ship is None:
        return None
    drift, omega = (AT_REST, AT_REST) if line._settling else (ship.velocity, ship.omega)
    found = cable_planes(line.x, line.v, ms, ma, ship.pos, q_matrix(ship.q), drift, omega, dt, line.p.node_radius,
                         line.broken, _NORMALS, _LIMITS, _GEAR_TABLE)
    return _CablePlanes(line.x.copy(), found) if len(found[2]) else None


class _CablePlanes:
    """One tick of unilateral velocity constraints. Never displace nodes or extend rest lengths."""

    def __init__(self, x0, found):
        self.x0 = x0
        self.velocity, self.inverse, self.seg, self.s, self.gap, self.normal = found

    @property
    def arrays(self):
        """The planes as the compiled batch takes them."""
        return self.x0, self.velocity, self.inverse, self.seg, self.s, self.gap, self.normal

    def resolve(self, line, h, step):
        """Apply after the axial solve and before integration, like tether_solver.contact_velocity."""
        p = line.p
        solve = _solve_compiled if p.accelerated and _solve_compiled is not None else _solve_planes
        solve(line.x, line.v, self.x0, self.velocity, self.inverse, line.broken, self.seg, self.s, self.gap,
              self.normal, h, step, p.mu_static, p.mu_kinetic, p.stribeck_v, p.friction_regular_v,
              line._settling, line.chafe)


_solve_compiled = solve_planes if njit is not None else None
