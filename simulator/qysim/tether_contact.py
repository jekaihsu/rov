"""Tether contact geometry: contact points, wrap counting and contact metrics.

Gap 2 in research_notes/臍帶纜物理與收放文獻/simulators_and_current_model.md: node-only contact let
long segments (8.75 m at 350 m deployed) tunnel through 1.6 m piles, and wraps were only counted
round near-vertical cylinders. Here contact acts on "contact points": every free node plus samples
inside any segment that could reach an obstacle. A segment is sampled only when the obstacle
distances of its end nodes allow it to touch (distance fields are 1-Lipschitz, so a segment of
length L whose ends are d_a and d_b away cannot reach a surface when d_a + d_b > L + 2r), so the
cost stays close to node-only contact far from structures. Terrain relief is sampled too. A flat seabed needs no samples: a
segment between two nodes above a plane is above it.

Even samples alone miss whatever is thinner than their spacing: a mooring chain, a ladder stile or a J-tube slipped
between two samples 0.35 m apart. Where the distance falls at one sample and rises at the next, the closest point lies
between them, and it is added as a sample of its own (``_closest_approach``).

A straight piece passes a corner or a round member where the surface normal is square to the piece. A sample a few
centimetres before that place sees a normal that leans against the cable, and a cable sliding along its own length ran
head-on into it: 4 N of drag became a jerk of 54 N on a net panel. ``_square_to_pieces`` turns such planes.

Each point carries a tangent plane (anchor, distance, normal), refreshed when it has moved further than its
``travel``: ``contact_cache_m`` near a surface, and more the further it is from anything the cable could touch
(``_travel``). The solver projects penetrating points out by moving both end nodes with barycentric weights.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from ._cable_accel import njit
from .site_dressing import APPURTENANCE_KINDS
from .world import Cylinder, SnagFeature, Wall

# An interval between two samples gets a contact of its own only where an obstacle can slip between them: the cut is
# deeper than this share of the radius the cable rides on, and than this many metres (_closest_approach).
SLIP_THROUGH = 0.5
CHORD_DEPTH_M = 0.01
TOUCH_M = 0.02              # a point this close to its surface counts as touching
# How far a point beside or inside a sampled piece may move before the set is rebuilt. Samples further than this from
# contact are not kept, and it is the margin with which an unsampled piece stays clear.
CLEAR_TRAVEL_M = 0.05
STRAIGHT_COSINE = 0.98      # a node bent by less than some 11 degrees counts as part of a straight cable
HALVED_GUARD = 1.3          # shortest piece that may still be halved at a contact, in contact pieces (tether_mesh)


@dataclass
class ContactSet:
    seg: np.ndarray          # int segment index of each point
    s: np.ndarray            # position along the segment, 0 = spool-side node
    anchor: np.ndarray       # (k, 3) point position when the plane was taken
    dist0: np.ndarray        # signed distance at the anchor
    normal: np.ndarray       # surface normal at the anchor
    obstacle: np.ndarray     # obstacle index, -1 = seabed
    hard: np.ndarray         # bool: structure (chafes), not seabed
    node_count: int          # the first node_count points are nodes 1..n-1 (+ node n when broken)
    travel: np.ndarray | None = None        # how far each point may move before the set is rebuilt, m
    surface: np.ndarray | None = None       # normals as measured, where tether_mesh has turned ``normal`` at a corner


def node_points(n: int, broken: bool) -> tuple[np.ndarray, np.ndarray]:
    seg = np.arange(1, n, dtype=np.int64)
    s = np.zeros(n - 1)
    if broken:
        seg = np.append(seg, n - 1)
        s = np.append(s, 1.0)
    return seg, s


def _surfaces(world, points, cand, include_seabed=True):
    """Nearest surface of each point: (distance, normal, obstacle index).

    ``World.sdf_many`` evaluates the winning shape once more in NumPy so that its values stay the same to the last bit
    with and without the compiled query. The cable takes the compiled values, which agree to rounding."""
    geom = world._scene_geom() if getattr(world, "use_accelerated_geom", False) else None
    found = None if geom is None else geom.sdf(points, include_seabed, cand)
    return world.sdf_many(points, cand, include_seabed=include_seabed) if found is None else found


def _travel(dist, node_count, radius, cache_m, room):
    """How far each contact point may move before the set is rebuilt.

    Distance fields are 1-Lipschitz: a point that started d away is still clear after moving less than d. ``room`` is
    the same allowance for the inside of every piece. A point inside a piece never moves further than its end nodes,
    so a node takes the smaller allowance of the pieces beside it."""
    travel = dist - radius - cache_m
    travel[node_count:] = np.minimum(travel[node_count:], CLEAR_TRAVEL_M)
    beside = np.append(np.minimum(room[:-1], room[1:]), room[-1])       # the last one: a broken end's free tip
    travel[:node_count] = np.minimum(travel[:node_count], beside[:node_count])
    return np.maximum(travel, cache_m)


def _merge(seabed, obstacles):
    """Nearest surface of (seabed query, obstacles-only query), each a (dist, normal, idx) triple."""
    closer = obstacles[0] < seabed[0]
    dist = np.where(closer, obstacles[0], seabed[0])
    normal = np.where(closer[:, None], obstacles[1], seabed[1])
    idx = np.where(closer, obstacles[2], seabed[2])
    return dist, normal, idx


def _guess_closest(gap, dist_a, dist_b, slope_a, slope_b):
    """Where, from a (0) to b (``gap``), a straight cable passes a round obstacle closest, and that obstacle's radius.

    Both ends see the same circle: closest = -slope_a * (dist_a + r) and gap - closest = slope_b * (dist_b + r).
    Two equations give the closest point and the radius r. Other shapes only need a point well inside."""
    fall = -slope_a
    r = (gap - fall * dist_a - slope_b * dist_b) / np.maximum(fall + slope_b, 1e-9)
    r = np.maximum(r, 0.0)
    return np.clip(fall * (dist_a + r), 0.05 * gap, 0.95 * gap), r


def _closest_approach(world, cand, a, b, dist, normal, limit, radius):
    """Closest point to a surface inside each interval a-b that may come nearer than ``limit``.

    ``dist`` and ``normal`` are (k, 2) and (k, 2, 3), at both ends. Distance fields are 1-Lipschitz, so an interval
    whose ends are d_a and d_b away cannot come nearer than (d_a + d_b - its length) / 2. On an obstacle wider than
    the interval the ends touch first and carry the contact; an extra point between them would only lift them off and
    let the piece rock. Returns the interval index, the fraction along it and the surface query there."""
    span = b - a
    length = np.maximum(np.linalg.norm(span, axis=1), 1e-9)
    u = span / length[:, None]
    slope = np.einsum("kij,kj->ki", normal, u)
    which = np.flatnonzero((dist.sum(axis=1) - length < 2.0 * limit) & (slope[:, 0] < -0.02) & (slope[:, 1] > 0.02))
    if len(which) == 0:
        return which, np.empty(0), None
    guess, r = _guess_closest(length[which], *dist[which].T, *slope[which].T)
    r += radius                                 # the cable's centre line rides this far outside the obstacle's axis
    narrow = length[which] > 1.7 * r            # a chord this long cuts half a radius deep
    which = which[narrow]
    if len(which) == 0:
        return which, np.empty(0), None
    guess = guess[narrow]
    needed = dist[which].min(axis=1) - np.maximum(CHORD_DEPTH_M, SLIP_THROUGH * r[narrow])
    low = np.zeros(len(which))
    high = length[which].copy()
    ends = dist[which].copy()
    slopes = slope[which].copy()
    best = None
    for attempt in range(2):
        at = low + (guess if attempt == 0 else _guess_closest(high - low, *ends.T, *slopes.T)[0])
        d, n, idx = _surfaces(world, a[which] + at[:, None] * u[which], cand)
        if best is None:
            best = [at, d, n, idx]
        else:
            closer = d < best[1]
            best = [np.where(closer, at, best[0]), np.where(closer, d, best[1]),
                    np.where(closer[:, None], n, best[2]), np.where(closer, idx, best[3])]
        slope_at = np.einsum("ij,ij->i", n, u[which])
        rising = slope_at > 0.0
        high = np.where(rising, at, high)
        low = np.where(rising, low, at)
        ends = np.stack([np.where(rising, ends[:, 0], d), np.where(rising, d, ends[:, 1])], axis=1)
        slopes = np.stack([np.where(rising, slopes[:, 0], np.minimum(slope_at, -1e-6)),
                           np.where(rising, np.maximum(slope_at, 1e-6), slopes[:, 1])], axis=1)
        if np.abs(slope_at).max() < 0.05:
            break
    at, d, n, idx = best
    slips = d < needed
    which = which[slips]
    return which, at[slips] / length[which], (d[slips], n[slips], idx[slips])


def _inside_pieces(world, x, cand, reached, length, spacing, limit, at_nodes, radius):
    """Samples inside the ``reached`` pieces that lie within ``limit`` of a surface, or None.

    Every reached piece is cut into equal intervals no longer than ``spacing``. The inner ends of the intervals are
    the even samples; the closest point inside an interval is added where there is one. ``at_nodes`` is the surface
    query already made at the nodes."""
    if len(reached) == 0:
        return None
    count = np.ceil(length[reached] / spacing).astype(np.int64)
    pieces = np.repeat(count, count + 1)
    first = np.repeat(np.cumsum(count + 1) - count - 1, count + 1)
    seg = np.repeat(reached, count + 1)
    step = np.arange(len(seg)) - first
    s = step / pieces
    points = (1.0 - s)[:, None] * x[seg] + s[:, None] * x[seg + 1]
    dist, normal, idx = (values[seg + (step == pieces)] for values in at_nodes)
    inner = (step > 0) & (step < pieces)
    if inner.any():
        dist[inner], normal[inner], idx[inner] = _surfaces(world, points[inner], cand)
    keep = inner & (dist < limit)
    out = [seg[keep], s[keep], points[keep], dist[keep], normal[keep], idx[keep]]
    start = np.flatnonzero(step < pieces)
    pairs = np.stack([start, start + 1], axis=1)
    which, share, hit = _closest_approach(world, cand, points[start], points[start + 1], dist[pairs], normal[pairs],
                                          limit, radius)
    if hit is not None:
        d, n, i = hit
        near = d < limit
        which = start[which[near]]
        share = share[near]
        s_new = (1.0 - share) * s[which] + share * s[which + 1]
        p_new = (1.0 - share)[:, None] * points[which] + share[:, None] * points[which + 1]
        found = [seg[which], s_new, p_new, d[near], n[near], i[near]]
        out = [np.concatenate(pair) for pair in zip(out, found)]
    return out


def _guard_samples(world, x, cand, reached, length, guard, limit, at_nodes, radius):
    """Samples ``guard`` metres either side of a touching node, or None.

    A cable winding further onto a round member meets it right next to the last node in contact. A sample there lets
    the mesh add the next node while the cut is still small, long before an even sample would notice. A piece too
    short for that takes one in its middle, unless both its ends touch and carry it: 27 cm of cable from the last
    node on an anode of 13 cm radius would otherwise pass 4 cm under its surface."""
    touches = at_nodes[0] < radius + TOUCH_M
    long_enough = reached[length[reached] > 2.0 * guard]
    left = long_enough[touches[long_enough]]
    right = long_enough[touches[long_enough + 1]]
    short = reached[(length[reached] <= 2.0 * guard) & (length[reached] > HALVED_GUARD * guard)]
    short = short[touches[short] != touches[short + 1]]
    if len(left) + len(right) + len(short) == 0:
        return None
    seg = np.concatenate([left, right, short])
    s = np.concatenate([guard / length[left], 1.0 - guard / length[right], np.full(len(short), 0.5)])
    points = (1.0 - s)[:, None] * x[seg] + s[:, None] * x[seg + 1]
    dist, normal, idx = _surfaces(world, points, cand)
    keep = dist < limit
    return [seg[keep], s[keep], points[keep], dist[keep], normal[keep], idx[keep]]


def _square_to_pieces(x, seg, s, dist, normal, node_count, near):
    """Turn planes square to the piece that passes the surface closer than the sample itself does.

    The point of the surface next to a sample at p is p - dist n. With d the direction of a piece, that point stands
    beside the piece at -dist (n.d) metres from the sample. If this is inside the piece, the piece and not the sample
    is the nearest part of the cable, so the plane becomes the one through the piece: normal n - (n.d) d and distance
    dist sqrt(1 - (n.d)^2). A node counts as part of a straight piece only where the cable runs straight through it;
    where it bends, the node itself lies on the surface and keeps its plane."""
    last = len(x) - 1
    d = np.empty(3)
    best = np.empty(3)
    for k in range(len(seg)):
        if dist[k] >= near:
            continue
        inside = k >= node_count
        i = seg[k]
        node = i if s[k] == 0.0 else i + 1
        if not inside and node < last:
            before = 0.0
            after = 0.0
            both = 0.0
            for axis in range(3):
                back = x[node, axis] - x[node - 1, axis]
                ahead = x[node + 1, axis] - x[node, axis]
                before += back * back
                after += ahead * ahead
                both += back * ahead
            if both < STRAIGHT_COSINE * math.sqrt(before * after):
                continue
        passed = 0
        facing = 0.0
        # a sample inside a piece looks both ways along it, a node along the pieces on either side of it
        for side in range(-1, 2, 2):
            if inside:
                start, end = (i, i + 1) if side > 0 else (i + 1, i)
                share = 1.0 - s[k] if side > 0 else s[k]
            else:
                start, end = node, node + side
                share = 1.0
                if end < 0 or end > last:
                    continue
            length = 0.0
            along = 0.0
            for axis in range(3):
                d[axis] = x[end, axis] - x[start, axis]
                length += d[axis] * d[axis]
                along += normal[k, axis] * d[axis]
            length = math.sqrt(length)
            if length < 1e-9:
                continue
            along /= length
            if along < 0.0 and -dist[k] * along < share * length:
                passed += 1
                facing = along
                for axis in range(3):
                    best[axis] = d[axis] / length
        if passed != 1 or facing < -0.95:
            continue
        across = math.sqrt(1.0 - facing * facing)
        for axis in range(3):
            normal[k, axis] = (normal[k, axis] - facing * best[axis]) / across
        dist[k] *= across


square_to_pieces = _square_to_pieces if njit is None else njit(cache=True)(_square_to_pieces)


def build(world, x: np.ndarray, cand: list[int], broken: bool, radius: float, spacing: float,
          cache_m: float, guard: float = 0.0) -> ContactSet:
    """Contact points with fresh tangent planes for the cable shape ``x``.

    ``guard`` is for a cable whose nodes follow the contact (``tether_mesh``): see ``_guard_samples``."""
    n = len(x) - 1
    seg, s = node_points(n, broken)
    node = seg + np.round(s).astype(np.int64)
    floor = _surfaces(world, x, [])
    if cand:
        far = _surfaces(world, x, cand, include_seabed=False)
        dist, normal, idx = _merge(floor, far)
    else:
        far = None
        dist, normal, idx = floor
    at_nodes = dist, normal, idx
    pts = x[node]
    dist, normal, idx = dist[node], normal[node], idx[node]
    node_count = len(seg)
    relief = world.terrain.relief if world.terrain is not None else 0.0
    room = np.full(n, np.inf)               # how far a piece may move before anything inside it could touch
    if far is not None or relief:
        length = np.linalg.norm(x[1:] - x[:-1], axis=1)
        if far is not None:
            room = 0.5 * (far[0][:-1] + far[0][1:] - length) - radius - CLEAR_TRAVEL_M
        if relief:
            crest = world.seabed_depth - relief
            room = np.minimum(room, crest - radius - np.maximum(x[:-1, 2], x[1:, 2]) - CLEAR_TRAVEL_M)
        limit = radius + cache_m + CLEAR_TRAVEL_M
        reached = np.flatnonzero(room < CLEAR_TRAVEL_M)
        room[reached] = CLEAR_TRAVEL_M
        found = [_inside_pieces(world, x, cand, reached, length, spacing, limit, at_nodes, radius)]
        if guard > 0.0:
            found.append(_guard_samples(world, x, cand, reached, length, guard, limit, at_nodes, radius))
        parts = [[seg, s, pts, dist, normal, idx]] + [part for part in found if part is not None]
        seg, s, pts, dist, normal, idx = (np.concatenate(column) for column in zip(*parts))
    seg = seg.astype(np.int64)
    s = s.astype(float)
    travel = _travel(dist, node_count, radius, cache_m, room)
    if far is not None:
        square_to_pieces(x, seg, s, dist, normal, node_count, radius + TOUCH_M + cache_m + CLEAR_TRAVEL_M)
    return ContactSet(seg, s, pts, dist, normal, idx.astype(np.int64), idx >= 0, node_count, travel)


def _clearances(x, seg, s, anchor, dist0, normal, near, radius, out):
    for k in range(len(seg)):
        if dist0[k] >= near:
            out[k] = np.inf
            continue
        gap = dist0[k] - radius
        i = seg[k]
        for axis in range(3):
            point = (1.0 - s[k]) * x[i, axis]
            if s[k] != 0.0:
                point += s[k] * x[i + 1, axis]
            gap += (point - anchor[k, axis]) * normal[k, axis]
        out[k] = gap


clearances = _clearances if njit is None else njit(cache=True)(_clearances)


def gaps(contacts: ContactSet, x: np.ndarray, radius: float, cache_m: float) -> np.ndarray:
    """Clearance of every contact point on its tangent plane, infinite for points that cannot be near one.

    Only points that started near a surface can be: a point stays within its ``travel``, or the set is rebuilt."""
    out = np.empty(len(contacts.seg))
    clearances(x, contacts.seg, contacts.s, contacts.anchor, contacts.dist0, contacts.normal,
               radius + TOUCH_M + cache_m, radius, out)
    return out


def touching(contacts: ContactSet, x: np.ndarray, radius: float, cache_m: float) -> np.ndarray:
    """Points within 2 cm of contact."""
    return gaps(contacts, x, radius, cache_m) < TOUCH_M


def _axis_basis(axis: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Canonical (axis, e1, e2): axis flipped so its largest component is positive; vertical gives x, y."""
    a = axis / np.linalg.norm(axis)
    if a[int(np.argmax(np.abs(a)))] < 0:
        a = -a
    ref = np.zeros(3)
    ref[int(np.argmin(np.abs(a)))] = 1.0
    e1 = ref - np.dot(ref, a) * a
    e1 /= np.linalg.norm(e1)
    return a, e1, np.cross(a, e1)


_FRAMES: dict = {}


def _cylinder_frame(ob: Cylinder):
    """(p0, axis, e1, e2, lo, hi) of a cylinder, cached while its end points stay the same."""
    key = (id(ob), ob.p0, ob.p1)
    frame = _FRAMES.get(key)
    if frame is None:
        p0 = np.asarray(ob.p0, float)
        axis = np.asarray(ob.p1, float) - p0
        if float(np.linalg.norm(axis)) < 1e-9:
            frame = ()
        else:
            a, e1, e2 = _axis_basis(axis)
            along = float(np.dot(axis, a))
            frame = (p0, a, e1, e2, min(0.0, along), max(0.0, along))
        if len(_FRAMES) > 4096:
            _FRAMES.clear()
        _FRAMES[key] = frame
    return frame


def _winding(x: np.ndarray, ob: Cylinder) -> float:
    """Signed turns of the cable round a cylinder axis of any orientation (piles, braces, masts)."""
    frame = _cylinder_frame(ob)
    if not frame:
        return 0.0
    p0, a, e1, e2, lo, hi = frame
    rel = x - p0
    along = rel @ a
    radial = rel - along[:, None] * a
    near = (along >= lo - 0.5) & (along <= hi + 0.5)
    near &= np.linalg.norm(radial, axis=1) < ob.radius + 2.5
    ang = np.arctan2(radial @ e2, radial @ e1)
    step = (np.diff(ang) + math.pi) % (2 * math.pi) - math.pi
    both = near[1:] & near[:-1]
    return float(np.sum(step[both])) / (2 * math.pi)


def _contact_turning(x: np.ndarray, node_touch: np.ndarray, node_obstacle: np.ndarray, index: int) -> float:
    """Unsigned turns of cable direction over the nodes resting on one obstacle (boxes, wrecks, rocks)."""
    d = np.diff(x, axis=0)
    d /= np.maximum(np.linalg.norm(d, axis=1), 1e-9)[:, None]
    cosang = np.clip(np.einsum("ij,ij->i", d[1:], d[:-1]), -1.0, 1.0)
    inner = node_touch[1:-1] & (node_obstacle[1:-1] == index)
    return float(np.sum(np.arccos(cosang)[inner])) / (2 * math.pi)


def touching_nodes(contacts: ContactSet, touch: np.ndarray, count: int) -> tuple[np.ndarray, np.ndarray]:
    """(touches, obstacle) per node for ``count`` nodes. A piece bent over an edge between its nodes counts for both."""
    k = contacts.node_count
    node_touch = np.zeros(count, bool)
    node_obstacle = np.full(count, -1)
    inside = np.flatnonzero(touch[k:]) + k
    for end in (0, 1):
        node_touch[contacts.seg[inside] + end] = True
        node_obstacle[contacts.seg[inside] + end] = contacts.obstacle[inside]
    own = np.flatnonzero(touch[:k])
    node_touch[own + 1] = True
    node_obstacle[own + 1] = contacts.obstacle[own]
    return node_touch, node_obstacle


def wrap_counts(world, x: np.ndarray, cand: list[int], node_touch: np.ndarray,
                node_obstacle: np.ndarray) -> dict[str, float]:
    """Turns of cable round each nearby obstacle; reported when at least a quarter turn.

    Cylinders keep the signed winding count the untangle scenario relies on (now for any axis
    orientation, so horizontal and inclined braces count too). Other shapes, including the wreck
    distance field, report the unsigned turning of the cable over the nodes touching them."""
    out = {}
    for i in cand:
        ob = world.obstacles[i]
        # fittings (anodes, J-tubes, scour rock...) are touched and snagged but do not report turns
        if ob.kind == "habitat" or ob.kind in APPURTENANCE_KINDS or isinstance(ob, Wall):
            continue
        if isinstance(ob, SnagFeature):
            turns = _contact_turning(x, node_touch, node_obstacle, i)
        elif isinstance(ob, Cylinder):
            turns = _winding(x, ob)
        elif hasattr(ob, "sdf_many"):
            turns = _contact_turning(x, node_touch, node_obstacle, i)
        else:
            continue
        if abs(turns) >= 0.25:
            out[ob.name] = float(round(turns, 2))
    return out
