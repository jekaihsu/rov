"""Environment: obstacles, collision contact, range sensors and ocean current.

Obstacles are simple analytic shapes with signed-distance queries so both the
vehicle hull and every tether node can collide with them cheaply:
    Cylinder  finite capsule-like segment (jacket legs, braces, monopiles, bridge piers)
    Box       oriented box, yaw-only rotation (hull, wreck, caisson)
    Wall      vertical half-space with finite extent (quay wall, dam face)
    FieldMesh arbitrary structure (e.g. a wreck) from a precomputed distance field of its
              collision meshes (tools/build_wreck.py); thin plates get a small thickness
    SnagFeature small seabed item (rock, boulder, debris, rope) that can hook a tether lying on the
              bottom; scenes register them like any other obstacle (see tether_snag.py)
The seabed is a horizontal plane at ``World.seabed_depth`` (NED z, metres).
"""

from __future__ import annotations

import functools
import math
from dataclasses import dataclass

import numpy as np

from .flow import CurrentProfile, DEFAULT_Z0, SEABED_Z0, StructureFlow, bed_reference_height
from .physics import KNOT, q_rot

WORLD_UP = np.array([0.0, 0.0, -1.0])


@dataclass
class Cylinder:
    name: str
    p0: tuple                 # NED end point
    p1: tuple
    radius: float
    kind: str = "pile"

    def sdf(self, x: np.ndarray) -> tuple[float, np.ndarray]:
        a, b = np.asarray(self.p0, float), np.asarray(self.p1, float)
        ab = b - a
        t = np.clip(np.dot(x - a, ab) / max(float(np.dot(ab, ab)), 1e-12), 0.0, 1.0)
        c = a + t * ab
        d = x - c
        n = np.linalg.norm(d)
        normal = d / n if n > 1e-9 else np.array([1.0, 0.0, 0.0])
        return n - self.radius, normal

    def aabb(self) -> tuple[np.ndarray, np.ndarray]:
        a, b = np.asarray(self.p0, float), np.asarray(self.p1, float)
        return np.minimum(a, b) - self.radius, np.maximum(a, b) + self.radius

    def sdf_many(self, X: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        a, b = np.asarray(self.p0, float), np.asarray(self.p1, float)
        ab = b - a
        t = np.clip(((X - a) @ ab) / max(float(np.dot(ab, ab)), 1e-12), 0.0, 1.0)
        d = X - (a + t[:, None] * ab)
        n = np.linalg.norm(d, axis=1)
        normal = d / np.maximum(n, 1e-9)[:, None]
        normal[n < 1e-9] = [1.0, 0.0, 0.0]
        return n - self.radius, normal

    def as_dict(self):
        return {"type": "cylinder", "name": self.name, "p0": list(self.p0), "p1": list(self.p1),
                "radius": self.radius, "kind": self.kind}


@dataclass
class Box:
    name: str
    center: tuple             # NED
    half: tuple               # half extents along its local x (length), y (beam), z (height)
    yaw_deg: float = 0.0
    kind: str = "hull"

    def _rot(self):
        a = math.radians(self.yaw_deg)
        return np.array([[math.cos(a), -math.sin(a), 0], [math.sin(a), math.cos(a), 0], [0, 0, 1]])

    def sdf(self, x: np.ndarray) -> tuple[float, np.ndarray]:
        R = self._rot()
        p = R.T @ (x - np.asarray(self.center, float))
        h = np.asarray(self.half, float)
        q = np.abs(p) - h
        outside = np.maximum(q, 0.0)
        dist = np.linalg.norm(outside) + min(max(q[0], max(q[1], q[2])), 0.0)
        if dist > 0:
            nl = np.sign(p) * outside
            nl = nl / (np.linalg.norm(nl) + 1e-12)
        else:
            i = int(np.argmax(q))
            nl = np.zeros(3)
            nl[i] = np.sign(p[i]) or 1.0
        return dist, R @ nl

    def aabb(self) -> tuple[np.ndarray, np.ndarray]:
        c, r = np.asarray(self.center, float), np.abs(self._rot()) @ self.half
        return c - r, c + r

    def sdf_many(self, X: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        R = self._rot()
        P = (X - np.asarray(self.center, float)) @ R          # rows: R.T @ (x - c)
        h = np.asarray(self.half, float)
        q = np.abs(P) - h
        outside = np.maximum(q, 0.0)
        o_len = np.linalg.norm(outside, axis=1)
        inside = np.minimum(q.max(axis=1), 0.0)
        dist = o_len + inside
        nl = np.sign(P) * outside / np.maximum(o_len, 1e-12)[:, None]
        ins = o_len <= 0
        if np.any(ins):
            i = np.argmax(q[ins], axis=1)
            n_in = np.zeros((int(ins.sum()), 3))
            sgn = np.sign(P[ins][np.arange(len(i)), i])
            n_in[np.arange(len(i)), i] = np.where(sgn == 0, 1.0, sgn)
            nl[ins] = n_in
        return dist, nl @ R.T

    def as_dict(self):
        return {"type": "box", "name": self.name, "center": list(self.center), "half": list(self.half),
                "yaw_deg": self.yaw_deg, "kind": self.kind,
                **({"torn_edge": self.torn_edge} if getattr(self, "torn_edge", None) else {})}


@dataclass
class Wall:
    name: str
    point: tuple              # a point on the face (NED)
    normal_deg: float         # compass direction the face looks toward (deg, 0 = north)
    width: float = 60.0
    top: float = 0.0          # NED z of the top edge (0 = surface)
    kind: str = "wall"

    def sdf(self, x: np.ndarray) -> tuple[float, np.ndarray]:
        a = math.radians(self.normal_deg)
        n = np.array([math.cos(a), math.sin(a), 0.0])
        p = np.asarray(self.point, float)
        d = float(np.dot(x - p, n))
        t = np.array([-n[1], n[0], 0.0])
        along = float(np.dot(x - p, t))
        if abs(along) > self.width / 2 or x[2] < self.top:
            return 1e3, n
        return d, n

    def aabb(self) -> tuple[np.ndarray, np.ndarray]:
        a = math.radians(self.normal_deg)
        front = np.array([math.cos(a), math.sin(a)])
        span = self.width / 2 * np.abs(front[::-1])
        edge = np.asarray(self.point[:2])
        lo = np.where(front > 1e-12, -np.inf, edge - span)
        hi = np.where(front < -1e-12, np.inf, edge + span)
        return np.append(lo, self.top), np.append(hi, np.inf)

    def sdf_many(self, X: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        a = math.radians(self.normal_deg)
        n = np.array([math.cos(a), math.sin(a), 0.0])
        t = np.array([-n[1], n[0], 0.0])
        rel = X - np.asarray(self.point, float)
        d = rel @ n
        off = (np.abs(rel @ t) > self.width / 2) | (X[:, 2] < self.top)
        return np.where(off, 1e3, d), np.tile(n, (len(X), 1))

    def contact_sdf_many(self, points):
        """Distance to the face, end caps and top of the finite-width half-space."""
        a = math.radians(self.normal_deg)
        cos, sin = math.cos(a), math.sin(a)
        north = points[:, 0] - self.point[0]
        east = points[:, 1] - self.point[1]
        lateral = cos * east - sin * north
        gaps = np.empty((len(points), 3))
        gaps[:, 0] = cos * north + sin * east
        gaps[:, 1] = np.abs(lateral) - self.width / 2
        gaps[:, 2] = self.top - points[:, 2]
        outside = np.maximum(gaps, 0.)
        length = np.sqrt(np.einsum("ij,ij->i", outside, outside))
        inside = length == 0.
        local = outside / np.maximum(length, 1e-12)[:, None]
        if inside.any():
            local[inside, gaps[inside].argmax(axis=1)] = 1.
        side = local[:, 1] * np.sign(lateral)
        normal = np.empty((len(points), 3))
        normal[:, 0] = local[:, 0] * cos - side * sin
        normal[:, 1] = local[:, 0] * sin + side * cos
        normal[:, 2] = -local[:, 2]
        return length + np.minimum(gaps.max(axis=1), 0.), normal

    def as_dict(self):
        return {"type": "wall", "name": self.name, "point": list(self.point), "normal_deg": self.normal_deg,
                "width": self.width, "top": self.top, "kind": self.kind}


def ship_hull_params(length: float, beam: float, draft: float, top: float | None = None) -> dict:
    """Derived proportions of the parametric ship hull, shared by ``ShipHull`` and its appendages.

    The viewer (viewer/structure_sdf.js) builds its mesh from the same numbers, so changing a proportion here
    must be mirrored there; tests/test_scene_consistency.py compares both.
    """
    return {
        "length": float(length), "beam": float(beam), "draft": float(draft),
        "top": float(-max(2.0, 0.6 * draft) if top is None else top),
        "bilge": min(0.12 * beam, 0.3 * draft),       # bilge radius
        "bow": 0.32 * length,                          # length of the bow taper
        "stern": 0.30 * length,                        # length of the stern taper (counter)
        "rake": 0.04 * length,                         # stem rake: the stem foot sits this far aft
        "aperture": 0.075 * length,                    # propeller aperture under the counter
        "counter": 0.3 * draft,                        # depth of the counter's underside
        "fair": 0.6,                                   # m over which the stern closes in under the counter
    }


def ship_hull_local_sdf(L: np.ndarray, hp: dict) -> np.ndarray:
    """Approximate signed distance (m) of local hull points (x forward, y starboard, z down from the waterline).

    The hull is the intersection of a side surface |y| = hb(x, z) with the deck, the keel plane and its end
    planes; the side distance is scaled by the surface slope. Below the counter the stern ends at the
    propeller aperture instead of the transom (``_aft_end``), which opens the space for propeller and rudder.
    """
    x, y, z = L[:, 0], L[:, 1], L[:, 2]
    # The three samples at depth z share every depth-only term (the same arithmetic, evaluated once).
    at_z = _depth_terms(z, hp)
    hb = _half_breadth_at(x, at_z, hp)
    fwd_end = at_z[0]
    e = 0.05
    hx = (_half_breadth_at(x + e, at_z, hp) - _half_breadth_at(x - e, at_z, hp)) / (2 * e)
    hz = (_half_breadth(x, z + e, hp)[0] - _half_breadth(x, z - e, hp)[0]) / (2 * e)
    slope = np.minimum(np.sqrt(1 + hx * hx + hz * hz), 6.0)
    side = (np.abs(y) - hb) / slope
    return np.maximum.reduce([side, z - hp["draft"], hp["top"] - z, x - fwd_end, at_z[3] - x])


def _aft_end(z, hp):
    """Local x of the stern: the transom above the counter, the propeller aperture below it."""
    t = np.clip((z - hp["counter"]) / hp["fair"], 0.0, 1.0)
    return -hp["length"] / 2 + hp["aperture"] * t * t * (3 - 2 * t)


def _depth_terms(z, hp):
    """Depth-only parts of the half breadth: (bow end, bow span, stern span, stern end, bilge inset)."""
    half = hp["length"] / 2
    fwd_mid = half - hp["bow"]
    aft_mid = -half + hp["stern"]
    fwd_end = half - hp["rake"] * np.clip(z / hp["draft"], 0.0, 1.0)
    aft_end = _aft_end(z, hp)
    rb = hp["bilge"]
    s = np.clip(z - (hp["draft"] - rb), 0.0, rb)
    bilge = rb - np.sqrt(np.maximum(rb * rb - s * s, 0.0))
    return fwd_end, np.maximum(fwd_end - fwd_mid, 1e-6), np.maximum(aft_mid - aft_end, 1e-6), aft_end, bilge


def _half_breadth_at(x, terms, hp):
    fwd_end, bow_span, aft_span, _, bilge = terms
    half = hp["length"] / 2
    fwd_mid = half - hp["bow"]
    aft_mid = -half + hp["stern"]
    u_bow = np.clip((x - fwd_mid) / bow_span, 0.0, 1.0)
    u_aft = np.clip((aft_mid - x) / aft_span, 0.0, 1.0)
    width = (1 - u_bow ** 2) * (1 - u_aft ** 2)
    return width * hp["beam"] / 2 - bilge


def _half_breadth(x, z, hp):
    terms = _depth_terms(z, hp)
    return _half_breadth_at(x, terms, hp), terms[0]


class ShipHull:
    """Parametric displacement hull (flat bottom, round bilge, tapered bow and counter stern).

    ``center`` is the NED point on the waterline at midships, ``yaw_deg`` the heading of the bow. Appendages
    (bilge keels, propeller, rudder) are separate Cylinder/Box obstacles from ``site_dressing.ship_hull``.
    """

    def __init__(self, name: str, center: tuple, yaw_deg: float, length: float, beam: float, draft: float,
                 top: float | None = None, kind: str = "hull"):
        self.name, self.kind = name, kind
        self.center = tuple(float(v) for v in center)
        self.yaw_deg = float(yaw_deg)
        self.hp = ship_hull_params(length, beam, draft, top)
        a = math.radians(self.yaw_deg)
        self.R = np.array([[math.cos(a), -math.sin(a), 0.0], [math.sin(a), math.cos(a), 0.0], [0.0, 0.0, 1.0]])

    def to_local(self, X: np.ndarray) -> np.ndarray:
        return (np.atleast_2d(X) - np.asarray(self.center, float)) @ self.R

    def world_point(self, local) -> np.ndarray:
        return np.asarray(local, float) @ self.R.T + np.asarray(self.center, float)

    def contact_sdf_many(self, points):
        """Exact plane on the straight parallel midbody. Tapers, deck and bilge use the full field."""
        local = self.to_local(points)
        x, y, z = local.T
        hp = self.hp
        half = hp["length"] / 2
        side = np.abs(y) - hp["beam"] / 2
        if (x.min() > -half + hp["stern"] + .1 and x.max() < half - hp["bow"] - .1
                and z.max() < hp["draft"] - hp["bilge"] - .1
                and np.all(side > np.maximum(z - hp["draft"], hp["top"] - z) + .1)
                and np.all(side > np.maximum(x - half + hp["rake"], -half + hp["aperture"] - x) + .1)):
            return side, np.sign(y)[:, None] * self.R[:, 1]
        return self.sdf_many(points)

    def sdf_many(self, X: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        L = self.to_local(X)
        d = ship_hull_local_sdf(L, self.hp)
        n_local = np.zeros((len(L), 3))
        n_local[:, 2] = -1.0
        near = d < 0.6
        if np.any(near):
            Ln, e = L[near], 0.02
            offsets = e * np.eye(3)[:, None, :]
            pairs = np.concatenate((Ln + offsets, Ln - offsets))
            samples = ship_hull_local_sdf(pairs.reshape(-1, 3), self.hp).reshape(6, -1)
            grad = (samples[:3] - samples[3:]).T
            n_local[near] = grad / np.maximum(np.linalg.norm(grad, axis=1), 1e-9)[:, None]
        return d, n_local @ self.R.T

    def sdf(self, x: np.ndarray) -> tuple[float, np.ndarray]:
        d, n = self.sdf_many(np.asarray(x, float)[None, :])
        return float(d[0]), n[0]

    def aabb(self) -> tuple[np.ndarray, np.ndarray]:
        hp = self.hp
        r = math.hypot(hp["length"] / 2, hp["beam"] / 2)
        c = np.asarray(self.center, float)
        return np.array([c[0] - r, c[1] - r, c[2] + hp["top"]]), np.array([c[0] + r, c[1] + r, c[2] + hp["draft"]])

    def as_dict(self):
        hp = self.hp
        return {"type": "ship_hull", "name": self.name, "kind": self.kind, "center": list(self.center),
                "yaw_deg": self.yaw_deg, "length": hp["length"], "beam": hp["beam"], "draft": hp["draft"],
                "top": hp["top"]}
class SnagFeature(Cylinder):
    """Small snaggable seabed item: a vertical capsule standing on the seabed at ``point``.

    It is a ``Cylinder`` for contact (so it joins the vectorised capsule queries) but reports its own
    type. ``hold_n`` is the (min, max) holding force range in N; each feature draws its own value from
    it (tether_snag.py). Values are provisional training settings, not measurements: no published
    data on small-ROV tether snag strength exists (research_notes/臍帶纜物理與收放文獻/tether_properties.md §5)."""

    def __init__(self, name: str, point: tuple, radius: float = 0.25, height: float = 0.4,
                 hold_n: tuple = (150.0, 400.0), kind: str = "snag", item: str = "rock", embedded: bool = False):
        base = tuple(float(v) for v in point)
        top = (base[0], base[1], base[2] - max(float(height) - float(radius), 0.0))
        super().__init__(name, base, top, float(radius), kind)
        self.point = base
        self.height = float(height)
        self.hold_n = tuple(hold_n)
        self.item = item
        self.embedded = embedded

    @property
    def snag_hold(self) -> tuple:
        return self.hold_n

    def as_dict(self):
        return {"type": "snag", "name": self.name, "point": list(self.point), "radius": self.radius,
                "height": self.height, "kind": self.kind, "item": self.item,
                **({"embedded": True} if self.embedded else {})}


@functools.lru_cache(maxsize=4)
def _load_field(path: str):
    """Distance field arrays, shared read-only by every FieldMesh that uses the same file."""
    z = np.load(path)
    F = z["field"].astype(np.float32) * float(z["quant"])
    F.setflags(write=False)
    return F, np.asarray(z["origin"], float), float(z["spacing"])


class FieldMesh:
    """Arbitrary static structure from a precomputed unsigned distance field.

    The field is stored in the structure's own frame (X along the hull, Y across, Z up, origin at
    the seabed) and placed in the world by ``origin`` (NED of the local origin) and ``heading_deg``
    (world direction of local +X). Queries are trilinear lookups, so vehicle spheres and tether
    nodes cost the same as the analytic shapes. Plates are thin: ``thickness`` is added as a skin.
    """

    def __init__(self, name: str, field_path, origin: tuple, heading_deg: float = 180.0,
                 kind: str = "wreck", thickness: float = 0.12, model: str | None = None, seabed_depth: float | None = None,
                 snag_hold: tuple | None = None):
        self.name, self.kind, self.thickness, self.model = name, kind, float(thickness), model
        # Optional (min, max) N: lets the tether hook on the structure where it bends round it.
        self.snag_hold = snag_hold
        self.F, self.lo, self.h = _load_field(str(field_path))
        self.shape = np.array(self.F.shape)
        _, ny, nz = self.F.shape
        self._flat_field = self.F.ravel()
        self._strides = np.array([ny * nz, nz, 1])
        self._cell_offsets = np.array([x * ny * nz + y * nz + z
                                       for z in (0, 1) for y in (0, 1) for x in (0, 1)])
        self.hi = self.lo + self.h * (self.shape - 1)
        self.origin = np.asarray(origin, float)
        self.heading_deg = float(heading_deg)
        a = math.radians(heading_deg)
        # proper rotation (both frames right-handed): local X -> heading (cos a, sin a, 0),
        # local Z -> up (0, 0, -1), local Y = Z x X -> (sin a, -cos a, 0)
        c, s_ = math.cos(a), math.sin(a)
        self.R = np.array([[c, s_, 0.0], [s_, -c, 0.0], [0.0, 0.0, -1.0]])
        corners = np.array([[x, y, z] for x in (self.lo[0], self.hi[0]) for y in (self.lo[1], self.hi[1])
                            for z in (self.lo[2], self.hi[2])])
        W = corners @ self.R.T + self.origin
        self._aabb = (W.min(0), W.max(0))
        self.far = float(self.F.max())

    def to_local(self, X: np.ndarray) -> np.ndarray:
        return (X - self.origin) @ self.R          # R is orthonormal: inverse = transpose

    def _lookup(self, L: np.ndarray, gradient=False):
        g = (L - self.lo) / self.h
        g = np.clip(g, 0.0, self.shape - 1.000001)
        i = np.floor(g).astype(int)
        f = g - i
        # Gather each corner once. Distances and all three derivatives then
        # use the same samples, including when a thin plate crosses a cell.
        base = i @ self._strides
        corners = self._flat_field[base[:, None] + self._cell_offsets]
        v000, v100, v010, v110, v001, v101, v011, v111 = corners.T
        fx, fy, fz = f.T
        c00 = v000 * (1 - fx) + v100 * fx
        c10 = v010 * (1 - fx) + v110 * fx
        c01 = v001 * (1 - fx) + v101 * fx
        c11 = v011 * (1 - fx) + v111 * fx
        d = (c00 * (1 - fy) + c10 * fy) * (1 - fz) + (c01 * (1 - fy) + c11 * fy) * fz
        # outside the grid the field only bounds the distance from below: add the gap to the box
        outside = L - np.clip(L, self.lo, self.hi)
        gap = np.linalg.norm(outside, axis=1)
        if not gradient:
            return d + gap
        # Differentiate the same trilinear interpolant used for distance.
        dx0 = (v100 - v000) * (1 - fy) + (v110 - v010) * fy
        dx1 = (v101 - v001) * (1 - fy) + (v111 - v011) * fy
        grad = np.column_stack((dx0 * (1 - fz) + dx1 * fz, (c10 - c00) * (1 - fz) + (c11 - c01) * fz,
                                (c01 - c00) * (1 - fy) + (c11 - c10) * fy)) / self.h
        grad[outside != 0] = 0.
        grad += outside / np.maximum(gap[:, None], 1e-12)
        return d + gap, grad

    def contact_sdf_many(self, points):
        distance, grad = self._lookup(self.to_local(points), gradient=True)
        return distance - self.thickness, grad @ self.R.T

    def sdf_many(self, X: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        L = self.to_local(np.atleast_2d(X))
        d = self._lookup(L) - self.thickness
        n_local = np.zeros((len(L), 3))
        n_local[:, 2] = 1.0
        near = d < 0.5                        # normals only matter for points about to touch
        if np.any(near):
            Ln, e = L[near], 0.5 * self.h
            offsets = e * np.eye(3)[:, None, :]
            pairs = np.concatenate((Ln + offsets, Ln - offsets))
            samples = self._lookup(pairs.reshape(-1, 3)).reshape(6, -1)
            grad = (samples[:3] - samples[3:]).T
            n_local[near] = grad / np.maximum(np.linalg.norm(grad, axis=1), 1e-9)[:, None]
        return d, n_local @ self.R.T

    def sdf(self, x: np.ndarray) -> tuple[float, np.ndarray]:
        d, n = self.sdf_many(np.asarray(x, float)[None, :])
        return float(d[0]), n[0]

    def aabb(self) -> tuple[np.ndarray, np.ndarray]:
        return self._aabb

    def world_point(self, local) -> np.ndarray:
        return np.asarray(local, float) @ self.R.T + self.origin

    def as_dict(self):
        return {"type": "model", "name": self.name, "kind": self.kind, "model": self.model,
                "origin": self.origin.round(3).tolist(), "heading_deg": self.heading_deg,
                "bounds_local": [self.lo.round(2).tolist(), self.hi.round(2).tolist()]}


# vehicle collision proxy: spheres in body FRD approximating the 770 x 560 x 400 mm envelope
HULL_SPHERES = [((x, y, z), 0.14) for x in (0.26, -0.26) for y in (0.17, -0.17) for z in (0.07, -0.08)] + \
               [((0.36, 0.0, 0.0), 0.12), ((-0.36, 0.0, 0.0), 0.12)]


_HULL_C = np.array([c for c, _ in HULL_SPHERES], float)
_HULL_R = np.array([r for _, r in HULL_SPHERES], float)


@dataclass
class ContactEvent:
    t: float
    obstacle: str
    speed: float             # m/s normal impact speed
    severity: str            # touch / hard / severe
    where: str               # body location label
    vehicle_id: str = "default"
    material: str | None = None
    impulse_ns: float | None = None
    possible_damage: bool = False


class World:
    # Compiled sphere traces repeat the NumPy march. Contact queries stay on sdf_many.
    use_accelerated_geom = True

    def __init__(self, seabed_depth: float = 30.0):
        self.seabed_depth = seabed_depth
        self.paint_marks: list[dict] = []
        self.paint_serial = 0
        self.paint_last_at: dict[str, float] = {}
        self.obstacles: list = []
        self.current = CurrentProfile()
        self.support_vessel = None
        self.k_contact = 25000.0      # N/m
        self.c_contact = 500.0        # N s/m
        self.mu = 0.4
        self._in_contact: set = set()
        self.events: list[ContactEvent] = []
        self._contacts_by_vehicle: dict = {}
        self.world_seed = 0
        self.biome = "temperate"
        self.terrain = None
        self.habitat_entities = []
        self.fish_schools = []
        self.time = 0.0
        self._ecology_accumulator = 0.0
        from .silt import SiltField
        self.silt_field = SiltField(self)

    def configure_habitat(self, biome: str, seed: int, keep_clear=(), schools=None, patches=None) -> None:
        from .ecology import SeabedTerrain, create_habitat
        self.world_seed, self.biome = int(seed), biome
        self.obstacles = [o for o in self.obstacles if o.kind != "habitat"]
        relief = 1.4 if biome == "reef" else .5 if biome == "seagrass" else .18 if biome == "harbor" else 0.0
        self.terrain = SeabedTerrain(self.seabed_depth, self.world_seed, relief)
        self.habitat_entities, self.fish_schools = create_habitat(self, biome, self.world_seed, keep_clear,
                                                                      schools, patches)
        self._obstacle_bounds = None

    def seabed_at(self, position: np.ndarray) -> float:
        if self.terrain is None:
            return self.seabed_depth
        return float(self.terrain.sample_many(np.asarray(position)[None, :])[0][0])

    depth_at = seabed_at

    def seabed_at_many(self, positions: np.ndarray) -> np.ndarray:
        positions = np.atleast_2d(np.asarray(positions, float))
        if self.terrain is None:
            return np.full(len(positions), float(self.seabed_depth))
        return self.terrain.sample_many(positions)[0]

    # ── water flow ────────────────────────────────────────────────────────
    def structure_flow(self) -> StructureFlow:
        """Cached flow disturbance for the current obstacle list (habitat props excluded) and seabed."""
        bypass = getattr(self.current, "bypass_flow", False)
        key = (id(self.obstacles), len(self.obstacles), bypass, self.seabed_depth, id(self.terrain))
        cached = getattr(self, "_structure_flow", None)
        if cached is None or cached[0] != key:
            cached = (key, StructureFlow(self.obstacles, bypass, self.seabed_depth, self.terrain))
            self._structure_flow = cached
        return cached[1]

    def bundle_currents(self, arrays) -> None:
        """Sample many point blocks with one ``current_at_many``, keyed by ``id(array)``.

        Each block is independent (the kernels do not mix points), so a later call with the same
        array object receives the rows it would have been given on its own. The rows are copied,
        because callers store the velocity and may write into it.
        """
        self._flow_bundle = None
        ids = []
        blocks = []
        for array in arrays:
            block = np.asarray(array, dtype=np.float64)
            if block.ndim == 1:
                block = block[None, :]
            if block.ndim != 2 or block.shape[1] != 3 or block.shape[0] == 0:
                continue
            ids.append(id(array))
            blocks.append(block)
        if not blocks:
            return
        stacked = np.concatenate(blocks)
        flow = self.current_at_many(stacked)
        packed = {}
        cursor = 0
        for ident, block in zip(ids, blocks):
            count = int(block.shape[0])
            packed[ident] = flow[cursor:cursor + count].copy()
            cursor += count
        self._flow_bundle = packed

    def take_bundled_current(self, points):
        """Return a previously bundled block for this array object, or None."""
        packed = getattr(self, "_flow_bundle", None)
        if not packed:
            return None
        flow = packed.pop(id(points), None)
        if not packed:
            self._flow_bundle = None
        return flow

    def current_at_many(self, points, t: float | None = None) -> np.ndarray:
        """Full local water velocity (NED m/s) at points: ambient profile + turbulence + structures.

        This is the flow the vehicle, tether, silt, fish and work objects feel. ``t`` is accepted
        for API symmetry; the field is evaluated at the current simulation instant (the profile
        clock advanced once per tick by ``CurrentProfile.step_gust``). Zero inside solids.
        A block prepared by ``bundle_currents`` is returned as-is so a room tick pays for one sample.
        """
        bundled = self.take_bundled_current(points)
        if bundled is not None:
            return bundled
        P = np.atleast_2d(np.asarray(points, float))
        bed = None
        if self.terrain is not None and self.terrain.relief:
            # Terrain only rises above the nominal floor; points higher than the relief plus the
            # bed layer are unaffected, so only query the terrain near the bottom.
            low = P[:, 2] > self.seabed_depth - self.terrain.relief - bed_reference_height(self.seabed_depth)
            if np.any(low):
                bed = np.full(len(P), float(self.seabed_depth))
                bed[low] = self.terrain.sample_many(P[low])[0]
        flow = self.structure_flow()
        if flow.empty:
            return self.current.sample_many(P, self.seabed_depth, bed=bed, z0=self.bed_roughness())
        heights = None if bed is None else bed - P[:, 2]
        return flow.sample(P, self.current, self.seabed_depth, heights, self.bed_roughness())

    def bed_roughness(self) -> float:
        """Roughness length z0 (m): the profile's own value, else the site's seabed type (the silt model's)."""
        if self.current.z0 is not None:
            return float(self.current.z0)
        return SEABED_Z0.get(self.silt_field.seabed_type, DEFAULT_Z0)

    def current_at(self, point, t: float | None = None) -> np.ndarray:
        """Single-point ``current_at_many``. A bundled sample for this same array is reused."""
        bundled = self.take_bundled_current(point)
        if bundled is not None:
            return bundled[0]
        return self.current_at_many(np.asarray(point, float)[None, :], t)[0]

    # ── queries ───────────────────────────────────────────────────────────
    def _seabed_hit(self, x: np.ndarray) -> tuple[float, np.ndarray, str]:
        if self.terrain is None or not self.terrain.relief:
            return self.seabed_depth - x[2], WORLD_UP.copy(), "seabed"
        depth, normal = self.terrain.sample_many(np.asarray(x)[None, :])
        return float((depth[0] - x[2]) * -normal[0, 2]), normal[0], "seabed"

    def sdf_pairs(self, points: np.ndarray) -> list:
        """``(distance, normal)`` for each point, the same pair ``sdf`` returns.

        The compiled query only picks the winning surface. The value is read back from that
        shape's own ``sdf``, or from the seabed helper, so a batch does not change the bytes.
        """
        cloud = np.atleast_2d(np.asarray(points, dtype=np.float64))
        if self.use_accelerated_geom and len(cloud):
            geom = self._scene_geom()
            if geom is not None:
                _distance, _normal, index = geom.sdf(cloud, True, None)
                pairs = []
                for row in range(len(cloud)):
                    chosen = int(index[row])
                    if chosen < 0:
                        distance, normal, _name = self._seabed_hit(cloud[row])
                    else:
                        distance, normal = self.obstacles[chosen].sdf(cloud[row])
                    pairs.append((distance, normal))
                return pairs
        return [self.sdf(point)[:2] for point in cloud]

    def sdf(self, x: np.ndarray) -> tuple[float, np.ndarray, str]:
        """Nearest surface. A compiled broad phase picks the winner; that shape's own query fills the value."""
        if self.use_accelerated_geom:
            geom = self._scene_geom()
            if geom is not None:
                point = np.asarray(x, float).reshape(1, 3)
                _distance, _normal, index = geom.sdf(point, True, None)
                chosen = int(index[0])
                if chosen < 0:
                    return self._seabed_hit(x)
                obstacle = self.obstacles[chosen]
                distance, normal = obstacle.sdf(x)
                return distance, normal, obstacle.name
        return self._sdf_unaccelerated(x)

    def _sdf_unaccelerated(self, x: np.ndarray) -> tuple[float, np.ndarray, str]:
        if self.terrain is None or not self.terrain.relief:
            best, n_best = self.seabed_depth - x[2], WORLD_UP.copy()
        else:
            depth, normal = self.terrain.sample_many(np.asarray(x)[None, :])
            best, n_best = float((depth[0] - x[2]) * -normal[0, 2]), normal[0]
        name = "seabed"
        a, b = self._bounds()
        gaps = np.maximum(a - x, 0) + np.maximum(x - b, 0)
        box_gaps = np.linalg.norm(gaps, axis=1)
        candidates = np.flatnonzero(box_gaps <= max(0., best))
        box_mask, box_centre, box_reach = self._box_spheres()
        # Lower bounds of a box's or capsule's distance: the distance to its bounding box, and for a box also to its
        # bounding sphere (see sdf_many). One that cannot be strictly closer than the best found so far is skipped,
        # in the same order, so the result is unchanged bit for bit.
        sphere = np.linalg.norm(box_centre[candidates] - x, axis=1) - box_reach[candidates]
        lower = np.where(box_mask[candidates], np.maximum(sphere, box_gaps[candidates]), box_gaps[candidates]) - 1e-9
        bounded = box_mask[candidates] | self._cylinder_mask[candidates]
        for i, low, exact in zip(candidates, lower, bounded):
            if exact and low >= best:
                continue
            ob = self.obstacles[i]
            d, n = ob.sdf(x)
            if d < best:
                best, n_best, name = d, n, ob.name
        return best, n_best, name

    def _scene_geom(self):
        """Packed obstacle arrays for the compiled queries, rebuilt when the scene identity changes.

        The key is the list object, its length, and the ids of the first, middle and last obstacle.
        Scenes replace or append to the list; they do not swap an interior obstacle in place.
        """
        obstacles = self.obstacles
        count = len(obstacles)
        if count:
            head = id(obstacles[0])
            mid = id(obstacles[count // 2])
            tail = id(obstacles[-1])
        else:
            head = 0
            mid = 0
            tail = 0
        terrain = self.terrain
        key = (id(obstacles), count, head, mid, tail, id(terrain), float(self.seabed_depth))
        cached = getattr(self, "_scene_geom_cache", None)
        if cached is not None and cached[0] == key:
            return cached[1]
        from ._geom_accel import SceneGeom, available
        geom = None
        if available():
            built = SceneGeom(obstacles, terrain, self.seabed_depth)
            if built.ok:
                geom = built
        self._scene_geom_cache = (key, geom)
        return geom

    def accelerated_raycast(self, origins, directions, max_range):
        """Compiled sphere trace, or None so the caller uses the NumPy march."""
        if not self.use_accelerated_geom:
            return None
        geom = self._scene_geom()
        if geom is None:
            return None
        return geom.raycast(origins, directions, max_range)

    def raycast(self, origin: np.ndarray, direction: np.ndarray, max_range: float = 50.0,
                step: float = 0.05) -> float:
        """Sphere-traced range along ``direction`` (NED). Returns max_range if nothing is hit."""
        d = direction / np.linalg.norm(direction)
        t = 0.0
        while t < max_range:
            s, _, _ = self.sdf(origin + d * t)
            if s < 0.02:
                return t
            t += max(step, s)
        return max_range

    # ── vehicle contact ───────────────────────────────────────────────────
    def vehicle_contact(self, t: float, pos: np.ndarray, q: np.ndarray, vel_body: np.ndarray,
                        omega: np.ndarray, vehicle_id: str = "default", hull_spheres=None) -> np.ndarray:
        """Penalty contact wrench (body frame [F; M]) for the hull sphere proxy; logs impacts."""
        from .physics import q_conj
        q_inv = q_conj(q)
        centres_b = _HULL_C if hull_spheres is None else np.array([c for c, _ in hull_spheres], float)
        radii = _HULL_R if hull_spheres is None else np.array([r for _, r in hull_spheres], float)
        previous = self._contacts_by_vehicle.get(vehicle_id, set())
        centres_w = pos + np.array([q_rot(q, c) for c in centres_b])
        extent = float(np.max(np.linalg.norm(centres_b, axis=1) + radii))
        cand = self.near(pos - extent, pos + extent, 0.3)
        dist, normal_w, idx = self.sdf_many(centres_w, cand)
        pen = np.minimum(radii - dist, 0.3)            # cap: never fling the vehicle
        wrench = np.zeros(6)
        touching = set()
        for k in np.nonzero(pen > 0)[0]:
            c_body = centres_b[k]
            name = "seabed" if idx[k] < 0 else self.obstacles[idx[k]].name
            key = (int(k), name)
            touching.add(key)
            v_pt_body = vel_body + np.cross(omega, c_body)
            n_body = q_rot(q_inv, normal_w[k])
            vn = float(np.dot(v_pt_body, n_body))           # <0 approaching
            f_n = max(0.0, self.k_contact * pen[k] - self.c_contact * min(vn, 0.0))
            v_t = v_pt_body - vn * n_body
            vt = np.linalg.norm(v_t)
            f_t = -self.mu * f_n * v_t / vt if vt > 1e-4 else np.zeros(3)
            F = f_n * n_body + f_t
            wrench[:3] += F
            wrench[3:] += np.cross(c_body, F)
            if key not in previous and name not in {kk[1] for kk in previous}:
                speed = max(0.0, -vn)
                last = next((e for e in reversed(self.events) if e.obstacle == name and e.vehicle_id == vehicle_id), None)
                if speed < 0.3 and last is not None and t - last.t < 0.3:
                    continue
                sev = "severe" if speed > 0.8 else "hard" if speed > 0.3 else "touch"
                where = ("front" if c_body[0] > 0.2 else "rear" if c_body[0] < -0.2 else "mid") + \
                        ("-stbd" if c_body[1] > 0.1 else "-port" if c_body[1] < -0.1 else "")
                self.events.append(ContactEvent(round(t, 2), name, round(speed, 2), sev, where, vehicle_id))
                if name == "seabed":
                    self.silt_field.contact(pos, speed, vehicle_id, impact=True)
        if any(name == "seabed" for _, name in touching):
            slide = float(np.linalg.norm(q_rot(q, vel_body)[:2]))
            self.silt_field.contact(pos, slide, vehicle_id, impact=False)
        self._in_contact = touching
        self._contacts_by_vehicle[vehicle_id] = touching
        return wrench

    def _bounds(self):
        cached = getattr(self, "_obstacle_bounds", None)
        if cached is None or self._bounds_list is not self.obstacles or len(cached[0]) != len(self.obstacles):
            self._bounds_list = self.obstacles
            bounds = [ob.aabb() for ob in self.obstacles]
            cached = (np.array([b[0] for b in bounds]).reshape(-1, 3),
                      np.array([b[1] for b in bounds]).reshape(-1, 3))
            self._obstacle_bounds = cached
            self._cylinder_mask = np.array([isinstance(ob, Cylinder) for ob in self.obstacles], bool)
            self._cylinder_a = np.array([ob.p0 if isinstance(ob, Cylinder) else (0,0,0) for ob in self.obstacles], float).reshape(-1,3)
            b = np.array([ob.p1 if isinstance(ob, Cylinder) else (0,0,0) for ob in self.obstacles], float).reshape(-1,3)
            self._cylinder_ab = b - self._cylinder_a
            self._cylinder_den = np.maximum(np.sum(self._cylinder_ab**2,axis=1),1e-12)
            self._cylinder_r = np.array([ob.radius if isinstance(ob, Cylinder) else 0 for ob in self.obstacles])
        return cached

    def _box_spheres(self):
        """Bounding spheres of the Box obstacles (mask, centres, radii), cached per obstacle list.

        Boxes never move (no code assigns ``center`` / ``half`` after construction); a list that is replaced, grown or
        shrunk (scenario load, habitat, sonar snapshot) gets new spheres."""
        obstacles = self.obstacles
        key = (id(obstacles), len(obstacles), id(obstacles[0]) if obstacles else 0,
               id(obstacles[-1]) if obstacles else 0)
        cached = getattr(self, "_box_sphere_cache", None)
        if cached is None or cached[0] != key:
            boxes = [type(ob) is Box for ob in self.obstacles]
            centre = np.array([ob.center if box else (0, 0, 0) for ob, box in zip(self.obstacles, boxes)],
                              float).reshape(-1, 3)
            reach = np.array([float(np.linalg.norm(ob.half)) if box else 0.0 for ob, box in zip(self.obstacles, boxes)])
            cached = (key, (np.array(boxes, bool), centre, reach))
            self._box_sphere_cache = cached
        return cached[1]

    def near(self, lo: np.ndarray, hi: np.ndarray, margin: float = 1.0) -> list[int]:
        """Vectorised cached broad phase for obstacles overlapping the grown box."""
        cached = self._bounds()
        a, b = cached
        return np.flatnonzero(np.all(a <= hi + margin, axis=1) & np.all(b >= lo - margin, axis=1)).tolist()

    def sdf_many(self, X: np.ndarray, candidates: list[int] | None = None, include_seabed: bool = True,
                 *, hull_contact=False
                 ) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """Vectorised nearest-surface query for many points. Returns (dist, normal, obstacle index; -1 = seabed).

        ``include_seabed=False`` measures obstacles only (seabed distance reported as 1e9).
        The compiled query only chooses the winning obstacle. Distances are then read back from
        the same NumPy formulas as the unaccelerated path, so the values stay bit for bit.
        """
        if hull_contact:
            # Contact variants (finite wall caps, exact field gradients) differ from the compiled
            # winner selection, so the hull proxy always reads the NumPy formulas.
            return self._sdf_many_unaccelerated(X, candidates, include_seabed, hull_contact=True)
        accelerated = self._sdf_many_accelerated(X, candidates, include_seabed)
        if accelerated is not None:
            return accelerated
        return self._sdf_many_unaccelerated(X, candidates, include_seabed)

    def _sdf_many_accelerated(self, X, candidates, include_seabed):
        if not self.use_accelerated_geom or len(X) == 0:
            return None
        geom = self._scene_geom()
        if geom is None:
            return None
        _distance, _normal, index = geom.sdf(X, include_seabed, candidates)
        dist = np.empty(len(X))
        normal = np.empty((len(X), 3))
        seabed = index < 0
        if np.any(seabed):
            base_dist, base_normal, _base_index = self._sdf_many_unaccelerated(
                X, candidates=[], include_seabed=include_seabed)
            dist[seabed] = base_dist[seabed]
            normal[seabed] = base_normal[seabed]
        winners = np.unique(index[index >= 0])
        for winner in winners:
            slot = int(winner)
            obstacle = self.obstacles[slot]
            if isinstance(obstacle, Cylinder):
                surface, direction, _chosen = self._sdf_many_unaccelerated(
                    X, candidates=[slot], include_seabed=False)
            else:
                surface, direction = obstacle.sdf_many(X)
            mask = index == winner
            dist[mask] = surface[mask]
            normal[mask] = direction[mask]
        return dist, normal, index

    def _sdf_many_unaccelerated(self, X: np.ndarray, candidates: list[int] | None = None,
                                include_seabed: bool = True, *, hull_contact=False
                                ) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        if not include_seabed:
            dist = np.full(len(X), 1e9)
            normal = np.tile(WORLD_UP, (len(X), 1))
        elif self.terrain is None or not self.terrain.relief:
            dist = self.seabed_depth - X[:, 2]
            normal = np.tile(WORLD_UP, (len(X), 1))
        else:
            depth, normal = self.terrain.sample_many(X)
            dist = (depth - X[:, 2]) * -normal[:, 2]
        idx = np.full(len(X), -1)
        self._bounds()
        ids = np.arange(len(self.obstacles)) if candidates is None else np.asarray(candidates,dtype=int)
        cylinders = ids[self._cylinder_mask[ids]]
        if len(cylinders):
            # Evaluate all capsule contacts in one NumPy batch, including zero-length spheres.
            a, ab = self._cylinder_a[cylinders], self._cylinder_ab[cylinders]
            relative = X[:,None,:] - a[None,:,:]
            projection = np.einsum('nki,ki->nk',relative,ab) / self._cylinder_den[cylinders]
            projection = np.maximum(0.,np.minimum(1.,projection))
            delta = relative - projection[:,:,None]*ab[None,:,:]
            lengths = np.sqrt(np.einsum('nki,nki->nk',delta,delta))
            distances = lengths-self._cylinder_r[cylinders]
            choice = np.argmin(distances,axis=1)
            rows = np.arange(len(X))
            closest = distances[rows,choice]
            hit = closest < dist
            n = delta[rows,choice] / np.maximum(lengths[rows,choice,None],1e-9)
            n[lengths[rows,choice] < 1e-9] = [1.,0.,0.]
            dist[hit], normal[hit], idx[hit] = closest[hit], n[hit], cylinders[choice[hit]]
        others = ids[~self._cylinder_mask[ids]]
        box_mask, box_centre, box_reach = self._box_spheres()
        boxes = others[box_mask[others]]
        # A box lies inside its bounding sphere, so its distance from a point is at least the distance to that sphere.
        # A box whose sphere is farther than the current best from every point cannot be the nearest surface: skip
        # it (the same result, bit for bit; the margin covers rounding at the sphere).
        far = set()
        if len(boxes):
            gap = np.linalg.norm(X[:, None, :] - box_centre[boxes][None, :, :], axis=2) - box_reach[boxes]
            far = set(boxes[np.all(gap - 1e-9 >= dist[:, None], axis=0)].tolist())
        for i in others:
            if i in far:
                continue
            ob = self.obstacles[i]
            query = getattr(ob, "contact_sdf_many", ob.sdf_many) if hull_contact else ob.sdf_many
            d, n = query(X)
            closer = d < dist
            dist = np.where(closer, d, dist)
            normal[closer] = n[closer]
            idx[closer] = i
        return dist, normal, idx

    # ── sediment and turbidity (model in silt.py) ─────────────────────────
    def configure_silt(self, seabed_type: str, bnl_height_m: float = 0.0, bnl_mg_l: float = 0.0) -> None:
        self.silt_field.configure(seabed_type, bnl_height_m, bnl_mg_l)

    @property
    def visibility_m(self) -> float:
        return self.silt_field.visibility_m

    @visibility_m.setter
    def visibility_m(self, value: float) -> None:
        self.silt_field.visibility_m = float(value)

    @property
    def silt_clouds(self) -> list:
        """Legacy view of the strongest puffs (``environment.silt_clouds``)."""
        return self.silt_field.legacy_clouds()

    def emit_silt(self, position, strength: float, source: str = "default") -> None:
        """Legacy source: ``strength`` 1 is about 0.1 kg of the local bed mix around ``position``."""
        bed = self.silt_field.bed
        mix = bed["mix"] if sum(bed["mix"]) > 0 else (0.0, 0.5, 0.5)
        self.silt_field.emit_mix(position, 0.1 * max(0.0, float(strength)), mix, 0.6, 0.4, f"{source}:legacy")

    def silt_concentration_at(self, point) -> float:
        """Suspended sediment at ``point`` in mg/L (puffs plus the near-bed turbid layer)."""
        return float(self.silt_field.concentration_mg_l(np.asarray(point, float))[0])

    def visibility_at(self, point, visibility_m: float | None = None) -> float:
        """Black-target visibility 4.8 / c at ``point`` (m)."""
        c = float(self.silt_field.attenuation(np.asarray(point, float), visibility_m)[0])
        return 4.8 / c

    def optical_depth(self, a, b, samples: int = 24) -> float:
        return self.silt_field.optical_depth(a, b, samples)

    def silt_at(self, position, visibility_m: float | None = None) -> float:
        """Legacy 0..1 silt index = 1 - effective / base visibility at ``position``."""
        return float(self.silt_field.silt_index(np.asarray(position, float), visibility_m)[0])

    def environment_state(self) -> dict:
        return {"fish_schools": [{"id": s["id"], "pos": s["pos"].round(4).tolist(),
                                  "vel": s["vel"].round(4).tolist()} for s in self.fish_schools],
                "silt_clouds": [{**c, "pos": c["pos"].round(3).tolist()} for c in self.silt_clouds],
                "silt_puffs": self.silt_field.puffs_state(),
                "turbidity": self.silt_field.turbidity_state()}

    def step(self, dt: float, vehicles=None) -> None:
        from .ecology import step_schools
        self.time += dt
        vehicles = vehicles or []
        self.silt_field.step_sources(dt, vehicles)
        self._ecology_accumulator += dt
        if self._ecology_accumulator + 1e-9 >= .1:
            elapsed, self._ecology_accumulator = self._ecology_accumulator, 0.0
            step_schools(self, elapsed, vehicles)
            positions = [np.asarray(v["pos"], float) for v in vehicles]
            self.silt_field.step_transport(elapsed, positions)

    def as_dict(self) -> dict:
        return {"seabed_depth": self.seabed_depth, "obstacles": [o.as_dict() for o in self.obstacles],
                "current": self.current.as_dict(self.seabed_depth), "world_seed": self.world_seed, "generation_version": 1,
                "biome": self.biome, "terrain": self.terrain.as_dict() if self.terrain is not None else None,
                "habitat": {"entities": self.habitat_entities,
                            "fish_schools": [{"id": s["id"], "pos": s["pos"].round(4).tolist(),
                                              "count": s["count"], "phase": s["phase"], "variant": s["variant"],
                                              **({"wild": True} if s.get("wild") else {}),
                                              **({"species": s["species"]} if s.get("species") else {})}
                                             for s in self.fish_schools]}}
