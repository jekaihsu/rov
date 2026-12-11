"""Swept vehicle contact against the world's shared obstacle and terrain distance fields."""
from __future__ import annotations

import math

import numpy as np

from .physics import cross3, q_from_axis_angle, q_matrix, q_mul
from .world import ContactEvent

# Wet contact against the vehicle frame. Provisional simulation values (e, Coulomb mu).
MATERIALS = {
    "steel": (.22, .30),
    "concrete": (.12, .55),
    "net": (.0, .65),
    "sand": (.04, .55),
    "mud": (.0, .70),
    "biofouling": (.08, .45),
}
NET_TRAVEL = .065  # m; backing limit smaller than the smallest capsule radius
NET_K = 4500.0     # N/m assumed local panel stiffness
NET_C = 90.0       # N s/m
SKIN = 2e-5
OVERLAP_TOLERANCE = 1e-9  # m; the separation solve stops at this residual overlap
# A slow touch on an obstacle that was touching within this window is the same scrape.
TOUCH_DEBOUNCE_S = .3
TOUCH_DEBOUNCE_SPEED = .3
MAX_POINTS_PER_OBSTACLE = 4

# Escape directions for a legacy save or a teleport that starts inside overlapping solids.
_ESCAPE = np.array([(x, y, z) for z in (-1., 0., 1.) for x in (-1., 0., 1.)
                    for y in (-1., 0., 1.) if x or y or z])
_ESCAPE /= np.linalg.norm(_ESCAPE, axis=1)[:, None]


def material(world, index):
    if index < 0:
        bed = world.silt_field.seabed_type
        if bed == "rock":
            return "concrete"
        return "mud" if bed in ("mud", "silt", "fluff") else "sand"
    kind = world.obstacles[index].kind
    if kind in ("pen_net", "net"):
        return "net"
    if kind in ("wall", "pier", "caisson", "quay", "debris_block", "concrete", "pen_anchor", "scour"):
        return "concrete"
    if kind == "habitat" and world.obstacles[index].name.startswith("rock-"):
        return "concrete"
    if kind in ("habitat", "biofouling", "marine_growth"):
        return "biofouling"
    return "steel"


def inverse_mass_matrix(vehicle):
    """Inverse of the 6x6 body-frame rigid plus added mass matrix that Vehicle.step integrates.

    Added mass is coupled (its centre is offset from the CG), so a push along one axis also
    turns the hull. A trim load replaces the dry mass exactly as in Vehicle.step.
    """
    matrix = vehicle.mass_matrix
    load = vehicle.trim_load
    if load is not None:
        matrix = matrix.copy()
        matrix[:3, :3] += np.eye(3) * (load.mass - vehicle.p.mass)
    return np.linalg.inv(matrix)


def small_solve(matrix, rhs):
    """Solve a 1x1..6x6 system directly; fall back to least squares when it is singular.

    One and two rows (a single contact, or the usual two pontoons) use the closed form: the
    LAPACK call costs more than the arithmetic at this size.
    """
    count = len(rhs)
    if count == 1:
        pivot = float(matrix[0, 0])
        if abs(pivot) > 1e-12:
            return np.array([rhs[0] / pivot])
    elif count == 2:
        a, b = float(matrix[0, 0]), float(matrix[0, 1])
        c, d = float(matrix[1, 0]), float(matrix[1, 1])
        det = a * d - b * c
        if det != 0. and abs(det) > 1e-9 * (abs(a * d) + abs(b * c)):
            solution = np.array([(d * rhs[0] - b * rhs[1]) / det, (a * rhs[1] - c * rhs[0]) / det])
            if np.abs(solution).max() < 1e9:
                return solution
    try:
        solution = np.linalg.solve(matrix, rhs)
    except np.linalg.LinAlgError:
        return np.linalg.lstsq(matrix, rhs, rcond=None)[0]
    if np.all(np.isfinite(solution)) and np.abs(solution).max() < 1e9:
        return solution
    return np.linalg.lstsq(matrix, rhs, rcond=None)[0]


def normal_impulses(coupling, need):
    """Nonnegative impulses with coupling @ lam = need on the pushing set (small active-set LCP).

    ``need`` is the normal velocity change each point asks for; points that would pull are
    released and points that a neighbour's push leaves approaching are added back.
    """
    count = len(need)
    lam = np.zeros(count)
    if count == 1:
        lam[0] = max(0., need[0] / coupling[0, 0])
        return lam
    active = need > 0.
    for _ in range(2 * count + 2):
        lam[:] = 0.
        rows = np.flatnonzero(active)
        if not len(rows):
            return lam
        lam[rows] = small_solve(coupling[np.ix_(rows, rows)], need[rows])
        pulling = lam < -1e-12
        short = ~active & (coupling @ lam < need - 1e-9)
        if not pulling.any() and not short.any():
            return lam
        if pulling.any():
            active[int(np.argmin(lam))] = False
        else:
            active[int(np.argmax(np.where(active, -np.inf, need - coupling @ lam)))] = True
    return np.maximum(lam, 0.)


def separation(overlap, gradients):
    """Smallest translation that clears every overlapping ball to first order.

    Each row asks gradients[i] @ shift >= overlap[i]. Active constraints are added one at a
    time (at most three independent ones) and solved together, so a wedge or a corner is cleared
    in one move instead of by alternating projections. Returns None for an opposed pinch.
    """
    target = overlap + SKIN / 2
    first = int(np.argmax(overlap))
    gradient = gradients[first]
    shift = gradient * (target[first] / float(gradient @ gradient))
    if np.all(gradients @ shift - target >= -SKIN / 4):
        return shift          # one face (the usual case): no system to solve
    active = [first]
    for _ in range(6):
        rows = gradients[active]
        shift = rows.T @ small_solve(rows @ rows.T, target[active])
        residual = target - gradients @ shift
        worst = int(np.argmax(residual))
        if residual[worst] <= SKIN / 4:
            return shift
        direction = gradients[worst] / max(float(np.linalg.norm(gradients[worst])), 1e-12)
        unit = rows / np.maximum(np.linalg.norm(rows, axis=1), 1e-12)[:, None]
        cosine = unit @ direction
        if np.any(cosine < -.999):
            return None
        same = np.flatnonzero(cosine > .999)
        if len(same):
            active[int(same[0])] = worst
        elif len(active) < 3:
            active.append(worst)
        else:
            active[int(np.argmin(target[active] - gradients[active] @ shift))] = worst
    return shift


class HullContact:
    def __init__(self, vehicle):
        definition = vehicle.definition
        # Two longitudinal rounded pontoons. Cover each capsule by overlapping
        # balls enlarged for the half-spacing at the seam (conservative cover).
        radius = definition.hull_radius * .78
        lateral = definition.hull_radius * .52
        half = max(abs(c[0]) for c in definition.hull_centres)
        xs = np.linspace(-half, half, math.ceil(2 * half / (.6 * radius)) + 1)
        cover = math.hypot(radius, (xs[1] - xs[0]) / 2)
        balls = [((x, y, 0.), cover) for x in xs for y in (-lateral, lateral)]
        balls.extend(definition.hull_extra)
        self.points = np.array([p for p, _ in balls])
        self.radii = np.array([r for _, r in balls])
        self.extent = float(np.max(np.linalg.norm(self.points, axis=1) + self.radii))
        self.spacing = .35 * float(min(self.radii))
        self.active = set()
        self.last_touch = {}
        self.materials = {}
        self.inverse_key = None
        self.inverse = None
        self.net_load = None
        self.impulse_ns = 0.

    def resolve(self, world, vehicle, start, q0, dt, t, vehicle_id):
        self.net_load = None
        self.impulse_ns = 0.
        s = vehicle.s
        end, q1 = s.pos, s.q
        lo = np.minimum(start, end) - self.extent
        hi = np.maximum(start, end) + self.extent
        candidates = world.near(lo, hi, self.spacing)
        relief = world.terrain.relief if world.terrain else 0.
        if not candidates and hi[2] < world.seabed_depth - relief - SKIN:
            self.active.clear()
            return
        hit = self.first_contact(world, candidates, start, end, q0, q1, s.omega, dt)
        if hit is None:
            self.active.clear()
            return
        pos, q, previous_pos, previous_q, penetration, normals, ids = hit
        rotation = q_matrix(q)
        s.pos, s.q = pos.copy(), q
        velocity_before = s.vel.copy()
        touched = set()
        contacts = self.contacts(penetration, normals, ids, rotation)
        if contacts is None:
            # A distance-field medial axis has no defined normal. Stop the
            # sweep on its last clear pose instead of inventing a direction.
            self.recover(world, s, previous_pos, previous_q)
            return
        inverse = self.inverse_mass(vehicle)
        rigid = [c for c in contacts if self.material(world, c[0]) != "net"]
        impulses, speeds = self.respond_rigid(vehicle, rigid, inverse,
                                              [self.material(world, c[0]) for c in rigid],
                                              [c[0] not in self.active for c in rigid])
        results = {}
        for (index, arm, normal, depth), impulse, speed in zip(rigid, impulses, speeds):
            total, fastest, strongest = results.get(index, (0., 0., None))
            if strongest is None or impulse > strongest[0]:
                strongest = (impulse, arm, normal, depth)
            results[index] = (total + impulse, max(fastest, speed), strongest)
        for index, arm, normal, depth in contacts:
            if index in results or self.material(world, index) != "net":
                continue
            impulse, speed = self.respond(vehicle, arm, normal @ rotation, "net", depth, dt,
                                          index not in self.active, inverse)
            results[index] = (impulse, speed, (impulse, arm, normal, depth))
        for index, (impulse, speed, (_, arm, normal, depth)) in results.items():
            mat = self.material(world, index)
            self.impulse_ns += impulse
            name = "seabed" if index < 0 else world.obstacles[index].name
            point = pos + rotation @ arm
            if mat == "net" and depth > 0:
                deflection = min(NET_TRAVEL, depth)
                self.net_load = {"point": (point + normal * depth).tolist(),
                                 "offset": (-normal * deflection).tolist()}
            if index not in self.active and self.onset(index, speed, t):
                severe = bool(speed > .8 and impulse >= 3.)
                severity = "severe" if severe else "hard" if speed > .3 and impulse >= 1. else "touch"
                where = "front" if arm[0] > .15 else "rear" if arm[0] < -.15 else "mid"
                where += "-stbd" if arm[1] > .1 else "-port" if arm[1] < -.1 else ""
                world.events.append(ContactEvent(round(t, 2), name, round(speed, 2), severity, where,
                                                 vehicle_id, mat, round(impulse, 3), severe))
                if index < 0:
                    world.silt_field.contact(point, speed, vehicle_id, impact=True)
            if index < 0:
                slide = np.linalg.norm(vehicle.world_velocity()[:2])
                world.silt_field.contact(point, slide, vehicle_id, impact=False)
            touched.add(index)
            self.last_touch[index] = t
        s.accel += (s.vel - velocity_before) / dt
        self.active = touched
        if penetration.max() > 2 * self.spacing:
            # A normal swept step travels at most one sample spacing. Large
            # overlap is an invalid starting configuration (e.g. a saved pose).
            self.recover(world, s, previous_pos, previous_q)
            return
        # Clear all overlapping balls together, then re-query: a curved surface or a newly
        # reached face can still constrain the hull. Revert if a jam cannot be separated.
        nets = [i for i in candidates if self.material(world, i) == "net"]
        for _ in range(4):
            effective = penetration
            if nets and np.isin(ids[penetration > 0], nets).any():
                effective = penetration - NET_TRAVEL * np.isin(ids, nets)
                solid = [i for i in candidates if i not in nets]
                dist, rigid_normals, _ = self.query(world, s.pos + self.points @ rotation.T, solid)
                rigid = self.radii - dist
                closer = rigid > effective
                effective[closer] = rigid[closer]
                normals[closer] = rigid_normals[closer]
            overlapping = effective > OVERLAP_TOLERANCE
            if not overlapping.any():
                return
            gradients = normals[overlapping]
            if np.min(np.einsum("ij,ij->i", gradients, gradients)) < 1e-8:
                break
            shift = separation(effective[overlapping], gradients)
            if shift is None:
                break
            s.pos += shift
            if np.any(s.pos - self.extent < lo - self.spacing) or np.any(s.pos + self.extent > hi + self.spacing):
                candidates = world.near(s.pos - self.extent, s.pos + self.extent, self.spacing)
                nets = [i for i in candidates if self.material(world, i) == "net"]
            dist, normals, ids = self.query(world, s.pos + self.points @ rotation.T, candidates)
            penetration = self.radii - dist
        self.recover(world, s, previous_pos, previous_q)

    def contacts(self, penetration, normals, ids, rotation):
        """Contact points (obstacle index, body arm, world unit normal, depth) of the touching balls.

        Balls on one face (parallel normals) share a point at the centroid of the deepest ones.
        A curved or cornered obstacle gives one point per distinct face, so a symmetric hit on a
        pile loads both pontoons. Returns None if a touching ball has no defined normal.
        """
        lengths = np.sqrt(np.einsum("ij,ij->i", normals, normals))
        touching = penetration >= -SKIN
        found = []
        for index in np.unique(ids[touching]):
            remaining = touching & (ids == index)
            for _ in range(MAX_POINTS_PER_OBSTACLE):
                if not remaining.any():
                    break
                k = int(np.argmax(np.where(remaining, penetration, -np.inf)))
                if lengths[k] < 1e-6:
                    return None
                normal = normals[k] / lengths[k]
                same = remaining & ((normals @ normal) > .999 * lengths)
                face = same & (penetration >= penetration[k] - SKIN)
                arm = (self.points[face] - self.radii[face, None] * (normal @ rotation)).mean(axis=0)
                found.append((int(index), arm, normal, float(penetration[k])))
                remaining &= ~same
        return found

    @staticmethod
    def respond_rigid(vehicle, contacts, inverse, materials, entering):
        """Simultaneous normal impulses for rigid contact points, then capped Coulomb friction.

        Solves the small complementarity problem K lambda = target - vn, lambda >= 0, with
        K = J M^-1 J^T over the 6x6 mass, so two simultaneous points share the load instead of
        one of them spinning the hull. Returns (impulses N s, incoming normal speeds m/s).
        """
        count = len(contacts)
        if not count:
            return [], []
        s = vehicle.s
        rotation_t = q_matrix(s.q).T
        jacobian = np.empty((count, 6))
        arms = []
        for row, (_, arm, normal, _) in enumerate(contacts):
            body = rotation_t @ normal
            jacobian[row, :3] = body
            jacobian[row, 3:] = cross3(arm, body)
            arms.append(arm)
        nu = np.concatenate((s.vel, s.omega))
        vn = jacobian @ nu
        speeds = np.maximum(0., -vn)
        restitution = np.array([MATERIALS[mat][0] for mat in materials])
        bounce = np.array(entering, bool) & (speeds > .08)
        target = np.where(bounce, restitution * speeds, 0.)
        response = inverse @ jacobian.T
        lam = normal_impulses(jacobian @ response, target - vn)
        delta = response @ lam
        s.vel += delta[:3]
        s.omega += delta[3:]
        # Friction from the same post-impact velocity at every point, solved together and scaled
        # uniformly into the Coulomb caps: symmetric points stay symmetric and nothing overshoots.
        rows, caps = [], []
        for row, arm in enumerate(arms):
            if lam[row] <= 0.:
                continue
            body = jacobian[row, :3]
            point_v = s.vel + cross3(s.omega, arm)
            tangent = point_v - body * (point_v @ body)
            vt = float(np.linalg.norm(tangent))
            if vt <= 1e-9:
                continue
            tangent /= vt
            rows.append(np.concatenate((tangent, cross3(arm, tangent))))
            caps.append(MATERIALS[materials[row]][1] * lam[row])
        if rows:
            slip = np.array(rows)
            push = inverse @ slip.T
            stop = small_solve(slip @ push, slip @ np.concatenate((s.vel, s.omega)))
            stop = np.maximum(stop, 0.)
            caps = np.array(caps)
            scale = min(1., float(np.min(np.where(stop > 1e-15, caps / np.maximum(stop, 1e-15), np.inf))))
            delta = push @ (scale * stop)
            s.vel -= delta[:3]
            s.omega -= delta[3:]
        return lam.tolist(), speeds.tolist()

    def material(self, world, index):
        """Material of an obstacle index (-1 = seabed), cached while the obstacle object is unchanged."""
        if index < 0:
            return material(world, index)
        ob = world.obstacles[index]
        cached = self.materials.get(index)
        if cached is None or cached[0] is not ob:
            cached = self.materials[index] = (ob, material(world, index))
        return cached[1]

    def inverse_mass(self, vehicle):
        """inverse_mass_matrix(vehicle), recomputed only when the mass model or trim load changes."""
        key = (id(vehicle.mass_matrix), id(vehicle.trim_load), vehicle.p.mass)
        if key != self.inverse_key:
            self.inverse_key = key
            self.inverse = inverse_mass_matrix(vehicle)
        return self.inverse

    def onset(self, index, speed, t):
        """Log a new contact unless it is a slow re-touch of an obstacle touched moments ago."""
        last = self.last_touch.get(index)
        return speed >= TOUCH_DEBOUNCE_SPEED or last is None or t - last >= TOUCH_DEBOUNCE_S

    def recover(self, world, state, pos, q):
        """Use the preceding clear pose, or locate free water around an embedded starting pose."""
        state.q = q
        cand = world.near(pos - self.extent, pos + self.extent, SKIN)
        dist, _, ids = self.query(world, pos + self.points @ q_matrix(q).T, cand)
        for i in np.unique(ids):
            if material(world, i) == "net":
                dist[ids == i] += NET_TRAVEL
        if np.all(dist >= self.radii - OVERLAP_TOLERANCE):
            state.pos = pos.copy()
            return
        radius = self.extent + max(0., float(np.max(self.radii - dist)))
        for _ in range(24):
            trials = pos + radius * _ESCAPE
            trials[:, 2] = np.clip(trials[:, 2], 0., world.seabed_depth - self.extent - SKIN)
            cand = world.near(trials.min(axis=0), trials.max(axis=0), self.extent)
            # A clear bounding sphere guarantees the entire oriented proxy fits.
            clear = world.sdf_many(trials, cand, hull_contact=True)[0] > self.extent
            if clear.any():
                choices = trials[clear]
                state.pos = choices[np.argmin(np.linalg.norm(choices - pos, axis=1))]
                return
            radius *= 2
        raise ValueError("No free water for the vehicle collision envelope")

    @staticmethod
    def query(world, points, candidates):
        # An isolated surface above the bed is particularly common at a wreck
        # or alongside a ship. Avoid computing terrain and unrelated normals.
        relief = world.terrain.relief if world.terrain else 0.
        if len(candidates) == 1:
            index = candidates[0]
            ob = world.obstacles[index]
            dist, normal = getattr(ob, "contact_sdf_many", ob.sdf_many)(points)
            ids = np.full(len(points), index)
            if points[:, 2].max() >= world.seabed_depth - relief - 1.:
                if relief:
                    depth, up = world.terrain.sample_many(points)
                    bed = (depth - points[:, 2]) * -up[:, 2]
                else:
                    bed = world.seabed_depth - points[:, 2]
                floor = bed <= dist
                dist[floor] = bed[floor]
                normal[floor] = up[floor] if relief else (0., 0., -1.)
                ids[floor] = -1
            return dist, normal, ids
        return world.sdf_many(points, candidates, hull_contact=True)

    def first_contact(self, world, candidates, start, end, q0, q1, omega, dt):
        """Test translations and rotations in bounded batches and keep the first hit in time order."""
        delta = end - start
        angle = float(np.linalg.norm(omega)) * dt
        steps = max(1, math.ceil((np.linalg.norm(delta) + self.extent * angle) / self.spacing))
        if steps == 1:
            dist, normals, ids = self.query(world, end + self.points @ q_matrix(q1).T, candidates)
            pen = self.radii - dist
            if pen.max() >= -SKIN:
                return end, q1, start, q0, pen, normals, ids
            return None
        rotation = q_matrix(q0)
        offsets = self.points @ rotation.T
        if angle > 1e-12:
            axis = omega / np.linalg.norm(omega)
            parallel = (self.points @ axis)[:, None] * (rotation @ axis)
            radial = offsets - parallel
            tangent = np.cross(axis, self.points) @ rotation.T
        for first in range(1, steps + 1, 32):
            fractions = np.arange(first, min(first + 32, steps + 1)) / steps
            positions = start + fractions[:, None] * delta
            if angle > 1e-12:
                theta = angle * fractions[:, None, None]
                offsets = parallel + np.cos(theta) * radial + np.sin(theta) * tangent
            points = positions[:, None] + offsets
            dist, normals, ids = self.query(world, points.reshape(-1, 3), candidates)
            shape = points.shape[:2]
            pen = self.radii - dist.reshape(shape)
            hit = np.flatnonzero(pen.max(axis=1) >= -SKIN)
            if len(hit):
                i = hit[0]
                prior = (first + i - 1) / steps
                q = q1 if first + i == steps else q_mul(q0, q_from_axis_angle(omega, angle * fractions[i]))
                prior_q = q_mul(q0, q_from_axis_angle(omega, angle * prior))
                return (positions[i], q, start + prior * delta, prior_q, pen[i],
                        normals.reshape(points.shape)[i], ids.reshape(shape)[i])
        return None

    @staticmethod
    def respond(vehicle, arm, normal, mat, depth, dt, entering, inverse=None):
        """Apply the normal and capped friction impulses at body point ``arm`` (body frame).

        Uses the full 6x6 rigid plus added mass, so an eccentric hit turns the hull and the
        coupled added mass is honoured. Returns (normal impulse N s, incoming normal speed m/s).
        """
        s = vehicle.s
        restitution, friction = MATERIALS[mat]
        if inverse is None:
            inverse = inverse_mass_matrix(vehicle)
        jacobian = np.concatenate((normal, cross3(arm, normal)))
        response = inverse @ jacobian
        inv_mass = float(jacobian @ response)
        if inv_mass < 1e-12:
            return 0., 0.
        vn = float(s.vel @ normal + s.omega @ jacobian[3:])
        speed = max(0., -vn)
        impulse = speed / inv_mass
        if entering and speed > .08:
            impulse *= 1. + restitution
        if mat == "net":
            # Implicit damped spring, with an inelastic stop at full extension.
            gain = NET_C + dt * NET_K
            spring = dt * (NET_K * max(0., depth) - gain * vn) / (1. + dt * gain * inv_mass)
            impulse = max(0., spring, impulse if depth >= NET_TRAVEL else 0.)
        s.vel += impulse * response[:3]
        s.omega += impulse * response[3:]
        point_v = s.vel + cross3(s.omega, arm)
        tangent = point_v - normal * (point_v @ normal)
        vt = float(np.linalg.norm(tangent))
        if vt > 1e-9:
            tangent /= vt
            jacobian = np.concatenate((tangent, cross3(arm, tangent)))
            response = inverse @ jacobian
            inv_t = float(jacobian @ response)
            drag = min(friction * impulse, vt / inv_t)
            s.vel -= drag * response[:3]
            s.omega -= drag * response[3:]
        return impulse, speed
