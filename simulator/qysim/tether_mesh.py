"""Where the cable's nodes are, and how they move along it without disturbing it.

A cable cut into equal pieces is wrong in the two places a pilot feels (docs/reference/tether-improvement.md):

* at the vehicle. When the vehicle turns back into its own slack, only the last few metres move. Pieces of
  4-8 m cannot follow that, and the pull at the gland was 34-45 % off on 150-300 m of cable.
* at a corner. A straight piece that slides over a pile has to jump from one side to the other. The path length
  jumps with it (about 0.3 of the piece for a right angle), which a stiff cable turns into tens of newtons of
  jerking, and at times into a false break.

So the mesh here is graded and moves:

    grading   pieces are ``end_m`` long at the vehicle and grow by ``growth`` per metre of cable up to one
              plateau length, chosen so that the whole cable takes ``count`` pieces. Where the cable can lie on the
              vehicle's own hull its pieces are shorter and all alike (``tether_hull.OwnHull.grading``): a node
              between a short and a long piece on a rounded edge leans, and a leaning node makes the tension jump
    contact   where the cable bends over an obstacle, a node is put at the contact and held there. The cable
              slides through it: ``_cable_accel._move_held`` turns the node's speed along the cable into rest
              length passing from one side to the other (the Eulerian-on-Lagrangian node of Sueda et al. 2011,
              "Large-scale dynamic simulation of highly constrained strands", ACM TOG 30(4))
    bends     long pieces next to a sharp bend are halved
    merging   pieces far below the wanted length are joined again, one node per tick, where the cable is straight

Splitting leaves the shape alone. Splitting and merging both keep rest length and momentum, and neither can add
kinetic energy. The same scalar source runs with and without Numba.
"""
from __future__ import annotations

import math

import numpy as np

from ._cable_accel import HELD_MIN_REST_M, njit
from .tether_contact import HALVED_GUARD

FREE, HELD, FIXED, RESTING = 0, 1, 2, 3        # node roles for _plan: on a corner, hooked, touching but straight
KEEP, SPLIT, MERGE = 0, 1, 2                   # answers of _plan

HULL_GROWTH = 0.5          # growth of the pieces beyond the reach of the vehicle's own hull, per metre of cable
NO_HULL = (math.inf, 0.0)  # (length of the pieces on the hull, metres of cable that can lie on it) without a hull
SPLIT_RATIO = 1.7          # a piece this many times its wanted length is halved
MERGE_RATIO = 1.15         # two pieces together below this many times the wanted length become one
HELD_BEND_RAD = 0.05       # a touching node with less bend than this just moves with the cable
STRAIGHT_RAD = 0.25        # a node with more bend than this is not taken out
SHARP_RAD = 0.6            # a bend sharper than this asks for shorter pieces beside it
SOFT_RAD = 0.35            # and gives them up again below this
MERGE_LOSS_M = 5e-4        # most path length one merge may swallow, m
CHORD_M = 0.01             # deepest cut of a piece between two held nodes into the surface they lie on, m
PRESSED_M = 1e-3           # a sample this close to its surface carries load
SUNK_M = 2e-3              # a node this deep inside a surface is held until it has been led out
LIFTED_M = 6e-3            # a node this far off beside it does not
TOUCH_M = 0.02             # a point this close counts as touching (tether_contact.touching)
SPARE = 6                  # nodes a contact may take above the limit; open water gives them back, held ones last
# How fast a point found inside a surface is brought back out, m/s. A new corner node starts a few cm deep on the
# chord it splits, and leading it out lengthens the way round the obstacle. At 0.05 m/s that rings the drum on the
# stiff cable: +-5.2 N round a pole of 0.2 m radius, against +-0.7 N at this speed, with the cable no deeper.
RECOVER_SPEED = 0.01
SETTLE_SPEED = 1.0         # the same while a starting shape settles: a guess can lie well inside something, m/s
# Nodes closer together along the cable than half their distance to the nearest surface share a sample of the water,
# within these limits: the water changes over metres in the open and over the size of the structure beside one.
FLOW_NEAR_M = 0.5
FLOW_OPEN_M = 1.5
NONE_HELD = np.empty(0, np.int64)
QUIET_TICKS = 4            # ticks to the next look at a cable that touches nothing and needed no change
REST_TICKS = 1             # the same for one that touches something, while its contact set stays the same


def _wanted(from_gland, end_m, growth, plateau, hull_m, hull_reach):
    """Length (m) a piece should have at this distance from the gland along the cable."""
    return min(plateau, end_m + growth * from_gland, hull_m + HULL_GROWTH * max(from_gland - hull_reach, 0.0))


def _grades(length: float, end_m: float, growth: float, plateau: float, hull: tuple[float, float]):
    """(distances from the gland, wanted lengths there, pieces up to there) wherever the rule of ``_wanted`` changes.

    Between two of them the wanted length runs in a straight line."""
    hull_m, hull_reach = hull
    at = [0.0, (plateau - end_m) / growth, length]
    if hull_m < end_m:
        at += [hull_reach, hull_reach + (plateau - hull_m) / HULL_GROWTH,
               (end_m - hull_m + HULL_GROWTH * hull_reach) / (HULL_GROWTH - growth)]
    at = sorted(min(max(place, 0.0), length) for place in at)
    size = [_wanted(place, end_m, growth, plateau, hull_m, hull_reach) for place in at]
    count = [0.0]
    for a, b, first, last in zip(at, at[1:], size, size[1:]):
        change = last / first - 1.0
        count.append(count[-1] + (b - a) / first * (math.log1p(change) / change if abs(change) > 1e-9 else 1.0))
    return at, size, count


def plateau_length(length: float, end_m: float, growth: float, count: int, shortest: float, hull=NO_HULL) -> float:
    """Longest piece (m) of a graded cable of ``length`` metres that spends about ``count`` pieces."""
    low = max(end_m, shortest)
    if _grades(length, end_m, growth, low, hull)[2][-1] <= count:
        return low
    high = max(length, low)
    for _ in range(40):
        middle = 0.5 * (low + high)
        if _grades(length, end_m, growth, middle, hull)[2][-1] > count:
            low = middle
        else:
            high = middle
    return high


def graded_lengths(length: float, end_m: float, growth: float, plateau: float, hull=NO_HULL) -> np.ndarray:
    """Rest lengths from the spool to the gland. They add up to ``length`` exactly."""
    at, size, count = _grades(length, end_m, growth, plateau, hull)
    n = max(1, int(round(count[-1])))
    from_gland = np.empty(n + 1)
    k = 0
    for j, pieces in enumerate(np.linspace(0.0, count[-1], n + 1)):      # equal steps of the piece density
        while k < len(at) - 2 and pieces > count[k + 1]:
            k += 1
        slope = (size[k + 1] - size[k]) / max(at[k + 1] - at[k], 1e-12)
        ahead = pieces - count[k]
        from_gland[j] = at[k] + size[k] * (math.expm1(slope * ahead) / slope if abs(slope) > 1e-9 else ahead)
    rest = np.diff(from_gland)[::-1]
    return rest * (length / rest.sum())


def _deepest_cut(path, a, b) -> float:
    """Largest distance of the points of ``path`` from the straight piece a-b."""
    if len(path) == 0:
        return 0.0
    along = b - a
    t = np.clip((path - a) @ along / max(float(along @ along), 1e-12), 0.0, 1.0)
    return float(np.linalg.norm(path - a - t[:, None] * along, axis=1).max())


def refine_bends(points: np.ndarray, s: np.ndarray, rest: np.ndarray, cap: int) -> np.ndarray:
    """Rest lengths for laying a cable along the path ``points`` (arc length ``s``), cut where the path bends.

    No piece ends up more than CHORD_M off the path, or further if that would take more than ``cap`` pieces. A cable
    laid round a mast would otherwise start with its long pieces straight through the mast."""
    allowed = CHORD_M
    while True:
        lengths = rest
        for _ in range(8):
            ends = np.concatenate([[0.0], np.cumsum(lengths)])
            ends *= s[-1] / ends[-1]
            nodes = np.stack([np.interp(ends, s, points[:, axis]) for axis in range(3)], axis=1)
            parts = np.ones(len(lengths), np.int64)
            for i in range(len(lengths)):
                inside = points[(s > ends[i]) & (s < ends[i + 1])]
                depth = _deepest_cut(inside, nodes[i], nodes[i + 1])
                if depth > allowed:
                    parts[i] = min(math.ceil(math.sqrt(depth / allowed)), 6)
            if parts.max() == 1 or parts.sum() > cap:
                break
            lengths = np.repeat(lengths / parts, parts)
        if parts.max() == 1:
            return lengths
        allowed *= 1.5


def _plan(x, l0, role, end_m, growth, plateau, hull_m, hull_reach, contact_m, cap):
    """The next change the mesh needs: (KEEP | SPLIT | MERGE, piece or node index).

    One change per call. Node 1 is left to the reel, which feeds and takes up piece 0."""
    n = len(l0)
    if n < 3:
        return KEEP, 0
    turn = np.zeros(n + 1)
    loss = np.zeros(n + 1)
    chord = np.empty(n)
    for i in range(n):
        chord[i] = math.sqrt((x[i + 1, 0] - x[i, 0]) ** 2 + (x[i + 1, 1] - x[i, 1]) ** 2
                             + (x[i + 1, 2] - x[i, 2]) ** 2)
    for j in range(1, n):
        dot = 0.0
        across = 0.0
        for axis in range(3):
            dot += (x[j, axis] - x[j - 1, axis]) * (x[j + 1, axis] - x[j, axis])
            across += (x[j + 1, axis] - x[j - 1, axis]) ** 2
        turn[j] = math.acos(min(max(dot / max(chord[j - 1] * chord[j], 1e-12), -1.0), 1.0))
        loss[j] = chord[j - 1] + chord[j] - math.sqrt(across)
    crowded = n > cap
    # 0. a piece between two nodes held on a surface spans an arc: halve it before its cut into the obstacle shows
    if n < cap:
        for i in range(1, n):
            if (role[i] == HELD or role[i] == FIXED) and (role[i + 1] == HELD or role[i + 1] == FIXED) \
                    and l0[i] > HALVED_GUARD * contact_m and l0[i] * (turn[i] + turn[i + 1]) > 16.0 * CHORD_M:
                return SPLIT, i
    # 1. pieces too short to carry an explicit substep, and free nodes that have reached a held one
    shortest = 0.4 * min(contact_m, end_m)
    for i in range(1, n):
        if l0[i] >= 0.6 * contact_m:
            continue
        a = i
        b = i + 1
        meets_held = role[a] == HELD or (b < n and role[b] == HELD)
        if l0[i] >= shortest and not meets_held:
            continue
        a_free = a > 1 and role[a] != FIXED and (role[a] != HELD or l0[i] < shortest)
        b_free = b < n and role[b] != FIXED and (role[b] != HELD or l0[i] < shortest)
        if a_free and b_free:
            return MERGE, (a if turn[a] <= turn[b] else b)
        if a_free:
            return MERGE, a
        if b_free:
            return MERGE, b
    # 2. joining: the pair that is shortest against its wanted length. A crowded mesh gives up whatever costs least.
    best = 1e9
    best_node = 0
    from_gland = np.zeros(n + 1)
    for i in range(n - 1, -1, -1):
        from_gland[i] = from_gland[i + 1] + l0[i]
    for j in range(2, n):
        if role[j] == FIXED or (role[j] == HELD and n <= cap + SPARE):
            continue
        size = wanted(from_gland[j], end_m, growth, plateau, hull_m, hull_reach)
        near = max(turn[j - 1], turn[j], turn[j + 1])
        if near > SOFT_RAD:
            size = min(size, 2.0 * end_m)
        ratio = (l0[j - 1] + l0[j]) / size
        needed = turn[j] > STRAIGHT_RAD or loss[j] > MERGE_LOSS_M
        if role[j] == RESTING:
            # flat on something: both neighbours lie there as well, and none of the three is bent
            needed = near > HELD_BEND_RAD or role[j - 1] != RESTING or role[j + 1] != RESTING
        if needed:
            if not crowded or (role[j] == RESTING and n <= cap + SPARE):
                continue
            ratio += 1.0 + loss[j] / MERGE_LOSS_M
        if ratio < best:
            best = ratio
            best_node = j
    if best_node and (crowded or best < MERGE_RATIO):
        return MERGE, best_node
    if n >= cap:
        return KEEP, 0
    # 3. halving: the piece that is longest against its wanted length, then pieces beside a sharp bend
    best = SPLIT_RATIO
    best_piece = -1
    for i in range(1, n):
        size = wanted(from_gland[i + 1] + 0.5 * l0[i], end_m, growth, plateau, hull_m, hull_reach)
        if l0[i] / size > best:
            best = l0[i] / size
            best_piece = i
    if best_piece >= 0:
        return SPLIT, best_piece
    for j in range(2, n):
        if turn[j] < SHARP_RAD or role[j] == HELD:
            continue
        i = j if l0[j] > l0[j - 1] else j - 1
        if l0[i] > 4.0 * end_m:
            return SPLIT, i
    return KEEP, 0


def _corner(x, j, normal, out):
    """Outward direction of the corner the cable makes at node j, into ``out``. False unless it bends over a surface.

    The pull of the two pieces on the node acts along their bisector. On a smooth surface that is the surface normal;
    a node some way off its balanced place would feel a push along the surface and creep forward with the sliding
    cable. Seen as a peg, it takes the whole pull and stays (``CableMesh.lean``)."""
    left = 0.0
    right = 0.0
    for axis in range(3):
        left += (x[j, axis] - x[j - 1, axis]) ** 2
        right += (x[j + 1, axis] - x[j, axis]) ** 2
    left = 1.0 / max(math.sqrt(left), 1e-9)
    right = 1.0 / max(math.sqrt(right), 1e-9)
    size = 0.0
    facing = 0.0
    for axis in range(3):
        out[axis] = (x[j, axis] - x[j - 1, axis]) * left - (x[j + 1, axis] - x[j, axis]) * right
        size += out[axis] ** 2
        facing += out[axis] * normal[axis]
    size = math.sqrt(size)
    if facing <= 0.5 * size or size < 1e-9:
        return False
    for axis in range(3):
        out[axis] /= size
    return True


def _lean(x, held, normal, surface):
    """Turn the contact planes of held nodes square to their corners. Contact point k belongs to node k + 1."""
    out = np.empty(3)
    for j in held:
        if corner_out(x, j, surface[j - 1], out):
            for axis in range(3):
                normal[j - 1, axis] = out[axis]


def _roles(x, l0, touching, sunk, normal, hooked, role):
    """Fill ``role``: which nodes stay at a corner, which carry a snag, which merely rest on something.

    A node put into a piece that cuts through a round face starts inside it and without a bend. It is held as well:
    left to move, the sliding cable would carry it off before it has come out."""
    out = np.empty(3)
    n = len(l0)
    count = 0
    for j in range(n + 1):
        role[j] = FREE
        if j == 0 or j == n:
            continue
        if hooked[j]:
            role[j] = FIXED
            continue
        if not touching[j]:
            continue
        role[j] = RESTING
        if min(l0[j - 1], l0[j]) <= 2.0 * HELD_MIN_REST_M:
            continue
        if sunk[j]:
            role[j] = HELD
            count += 1
            continue
        if not corner_out(x, j, normal[j], out):
            continue
        dot = 0.0
        left = 0.0
        right = 0.0
        for axis in range(3):
            a = x[j, axis] - x[j - 1, axis]
            b = x[j + 1, axis] - x[j, axis]
            dot += a * b
            left += a * a
            right += b * b
        bend = math.acos(min(max(dot / max(math.sqrt(left * right), 1e-12), -1.0), 1.0))
        if bend > HELD_BEND_RAD:
            role[j] = HELD
            count += 1
    return count


def _touching(l0, seg, s, gaps, node_count, normal, surface, contact_m, touching, sunk, facing):
    """Which nodes are in contact, which lie inside a surface, and its normal. Returns how many points touch.

    A node counts itself, or a contact on the piece beside it within ``contact_m``: the node nearest to a thin pole
    stands a little off it while the pieces on both sides touch."""
    count = 0
    for k in range(len(seg) - 1, -1, -1):           # nodes come first in the list, so their own normals win
        if gaps[k] >= TOUCH_M:
            continue
        count += 1
        i = seg[k]
        if k < node_count:
            touching[i] = True
            sunk[i] = gaps[k] < -SUNK_M
            for axis in range(3):
                facing[i, axis] = surface[k, axis]
            continue
        for end in range(2):
            if (s[k] if end == 0 else 1.0 - s[k]) * l0[i] < contact_m:
                touching[i + end] = True
                for axis in range(3):
                    facing[i + end, axis] = normal[k, axis]
    return count


def _new_corner(l0, seg, s, gaps, node_count, contact_m):
    """Contact point inside a piece that needs a node of its own, or -1.

    A piece lying along a flat face presses at both ends as well and needs none. A piece that presses inside with an
    end lifted off is being bent there. Beside a node in contact it takes a real cut: the cable winds further on.
    The new node leaves ``contact_m`` of cable on both sides, or halves a piece that has no room for that."""
    chosen = -1
    deepest = PRESSED_M
    for k in range(node_count, len(seg)):
        i = seg[k]                                  # contact point j - 1 is node j
        room = min(0.95 * contact_m, 0.49 * l0[i])
        if gaps[k] >= deepest or l0[i] < HALVED_GUARD * contact_m or min(s[k], 1.0 - s[k]) * l0[i] < room:
            continue
        left = i > 0 and gaps[i - 1] < LIFTED_M
        right = i < node_count and gaps[i] < LIFTED_M
        if left and right or (left or right) and gaps[k] >= -SUNK_M:
            continue
        deepest = gaps[k]
        chosen = k
    return chosen


def _decide(x, l0, seg, s, gaps, node_count, normal, surface, hooked, end_m, growth, plateau, hull_m, hull_reach,
            contact_m, cap, role):
    """One look at the cable after a tick: node roles and the next mesh change.

    Returns (KEEP | SPLIT | MERGE, piece or node index, fraction of the piece, number of held nodes)."""
    n = len(l0)
    touching = np.zeros(n + 1, np.bool_)
    sunk = np.zeros(n + 1, np.bool_)
    facing = np.zeros((n + 1, 3))
    held = 0
    if touching_nodes(l0, seg, s, gaps, node_count, normal, surface, contact_m, touching, sunk, facing):
        corner = new_corner(l0, seg, s, gaps, node_count, contact_m) if n < cap + SPARE else -1
        held = roles(x, l0, touching, sunk, facing, hooked, role)
        if corner >= 0:
            return SPLIT, seg[corner], s[corner], held
    else:
        for j in range(n + 1):
            role[j] = FIXED if hooked[j] else FREE
    action, index = plan(x, l0, role, end_m, growth, plateau, hull_m, hull_reach, contact_m, cap)
    return action, index, 0.5, held


def _pick_samples(l0, clear, pick):
    """Nodes to sample the water at: both ends, and others no further apart along the cable than half the distance to
    the nearest surface (``clear``, of nodes 1, 2, ...; empty = not known, taken as near) unless the pieces
    themselves are longer. Fills ``pick`` and returns how many."""
    n = len(l0)
    pick[0] = 0
    count = 1
    walked = 0.0
    room = 2.0 * FLOW_OPEN_M
    for i in range(n - 1):
        walked += l0[i]
        for j in range(i, min(i + 2, n - 1)):
            room = min(room, clear[j] if j < len(clear) else 0.0)
        if walked + l0[i + 1] > max(0.5 * room, FLOW_NEAR_M):
            pick[count] = i + 1
            count += 1
            walked = 0.0
            room = 2.0 * FLOW_OPEN_M
    pick[count] = n
    return count + 1


def _spread_samples(l0, pick, values, out):
    """Values sampled at the ``pick`` nodes, linear along the cable between them."""
    for k in range(len(pick) - 1):
        total = 0.0
        for j in range(pick[k], pick[k + 1]):
            total += l0[j]
        walked = 0.0
        for j in range(pick[k], pick[k + 1]):
            share = walked / total
            for axis in range(3):
                out[j, axis] = (1.0 - share) * values[k, axis] + share * values[k + 1, axis]
            walked += l0[j]
    for axis in range(3):
        out[len(l0), axis] = values[len(pick) - 1, axis]


# The same scalar source runs compiled and, without Numba, as plain Python.
corner_out = _corner
wanted = _wanted
plan = _plan
roles = _roles
touching_nodes = _touching
new_corner = _new_corner
decide = _decide
lean = _lean
pick_samples = _pick_samples
spread_samples = _spread_samples
if njit is not None:
    corner_out = njit(cache=True)(_corner)
    wanted = njit(cache=True)(_wanted)
    plan = njit(cache=True)(_plan)
    roles = njit(cache=True)(_roles)
    touching_nodes = njit(cache=True)(_touching)
    new_corner = njit(cache=True)(_new_corner)
    decide = njit(cache=True)(_decide)
    lean = njit(cache=True)(_lean)
    pick_samples = njit(cache=True)(_pick_samples)
    spread_samples = njit(cache=True)(_spread_samples)


class CableMesh:
    """Grading and node roles of one cable. The arrays themselves stay in ``Tether``."""

    def __init__(self, params, length: float, hull=NO_HULL):
        """``hull``: (length of the pieces on the vehicle's own hull, metres of cable that can lie on it)."""
        self.p = params
        self.hull = hull
        self.length = -1.0
        self.plateau = 0.0
        self.held = NONE_HELD
        self.quiet = 0                  # ticks to wait before the next look
        self.seen = None                # contact set of the last look
        self.fit(length)

    def fit(self, length: float) -> float:
        """Plateau length for a cable of ``length`` metres, worked out again after a 2 % change."""
        if abs(length - self.length) > 0.02 * max(self.length, 1.0):
            p = self.p
            self.plateau = plateau_length(length, p.end_segment_m, p.mesh_growth, p.mesh_segments, p.min_segment_m,
                                          self.hull)
            self.length = length
        return self.plateau

    def lengths(self, length: float) -> np.ndarray:
        p = self.p
        return graded_lengths(length, p.end_segment_m, p.mesh_growth, self.fit(length), self.hull)

    def spool_piece(self, length: float) -> float:
        """Length at which the reel hands over a finished piece."""
        p = self.p
        return _wanted(length, p.end_segment_m, p.mesh_growth, self.fit(length), *self.hull)

    def lean(self, x, contacts) -> None:
        if len(self.held):
            lean(x, self.held, contacts.normal, contacts.surface)

    def forget(self) -> None:
        self.held = NONE_HELD

    def node_added(self, node: int) -> None:
        if len(self.held):
            self.held = self.held + (self.held >= node)

    def node_removed(self, node: int) -> None:
        if len(self.held):
            self.held = self.held[self.held != node]
            self.held = self.held - (self.held > node)

    def update(self, line, contacts, gaps, touches: bool) -> None:
        """After a tick: choose the held nodes and make at most one change to the mesh.

        ``gaps`` are the clearances of the points of ``contacts`` for the node arrays of this tick."""
        if self.quiet and (contacts is self.seen or not touches):
            self.quiet -= 1
            if not touches:
                self.held = NONE_HELD
            return
        self.seen = contacts
        p = self.p
        n = len(line.l0)
        hooked = np.zeros(n + 1, np.bool_)
        if line.snags.hooks:
            from_gland = np.zeros(n + 1)
            from_gland[:-1] = np.cumsum(line.l0[::-1])[::-1]
            for hook in line.snags.hooks:
                hooked |= np.abs(from_gland - hook.s_rov) < 1e-6
        role = np.empty(n + 1, np.int64)
        action, index, fraction, held = decide(
            line.x, line.l0, contacts.seg, contacts.s, gaps, contacts.node_count, contacts.normal, contacts.surface,
            hooked, p.end_segment_m, p.mesh_growth, self.plateau, *self.hull, p.contact_segment_m,
            p.mesh_max_segments, role)
        self.held = np.flatnonzero(role == HELD) if held else NONE_HELD
        if action == SPLIT:
            line.split_segment(int(index), float(fraction))
        elif action == MERGE:
            line.merge_at(int(index))
        elif touches:
            self.lean(line.x, contacts)
            self.quiet = REST_TICKS
        else:
            self.quiet = QUIET_TICKS
