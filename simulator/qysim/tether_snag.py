"""Tether snags: hooking on seabed items and snaggable structures, tightening and release.

Grounded in the snag accounts in research_notes/真实 ROV 操作体验研究/operations_tether_sonar.md:
    * a tether lying on the bottom catches on rocks, debris, lines and wreck parts (§1, §7)
    * "Do NOT pull the tether": pulling tightened the Lake Michigan snag on the Senator wreck (§7 B)
    * the recovery procedure is to turn round, follow the tether back to the snag and back out the
      way the vehicle came (VideoRay emergency snag response, §1)

Model (all thresholds provisional training settings; no published snag-strength data exists):
    hook     a cable point touches a snaggable obstacle (``SnagFeature`` or an obstacle with
             ``snag_hold``) while that segment carries tension and is dragged sideways across it,
             or bends round it by more than ``hook_angle_deg``
    hold     the hooked cable point is pinned to the feature by a stiff spring whose force is
             capped at the holding force; beyond the cap the cable drags through the snag
    tighten  while the vehicle-side pull exceeds a fraction of the holding force, the holding force
             grows (the knot tightens), up to ``tighten_max`` times its drawn value
    release  once the vehicle has come back and moved to the other side, the cable no longer wraps
             the feature in the hooked sense (``wrap_angle``: the bend counts only where its inside
             faces the obstacle, so a self-fold on a flat net panel is not a wrap); with low
             vehicle-side tension for ``release_s`` the snag lets go
A neutral tether held off the bottom never touches low seabed items, so it cannot hook on them;
a negative tether lying on the seabed can.
"""
from __future__ import annotations

import math
import zlib
from dataclasses import dataclass

import numpy as np


@dataclass
class SnagParams:
    hook_tension_n: float
    hook_speed: float
    hook_angle_deg: float
    release_angle_deg: float
    release_s: float
    tighten_fraction: float
    tighten_rate: float
    tighten_max: float
    pin_stiffness: float
    pin_damping: float
    cooldown_s: float


@dataclass
class Hook:
    obstacle: int
    name: str
    target: np.ndarray
    s_rov: float             # rest length from the gland to the hooked cable point
    hold_n: float
    base_hold_n: float
    since: float
    sense: float             # sign of the horizontal bend when it hooked
    gland_at_hook: np.ndarray
    approach: np.ndarray | None
    force_n: float = 0.0
    tension_n: float = 0.0
    slack_clock: float = 0.0
    wound: bool = False      # the wrap round the obstacle has passed the release angle since the hook formed
    wrap: float = 0.0        # current wrap round the obstacle in the hooked sense (rad); see wrap_angle


def snag_hold(ob):
    """(min, max) holding force for a snaggable obstacle, or None."""
    return getattr(ob, "snag_hold", None)


def drawn_hold(name: str, seed: int, hold: tuple) -> float:
    rng = np.random.default_rng((zlib.crc32(name.encode("utf-8")) ^ int(seed)) & 0xFFFFFFFF)
    lo, hi = float(hold[0]), float(hold[1])
    return lo + (hi - lo) * float(rng.random())


def locate(l0: np.ndarray, s_rov: float) -> tuple[int, float]:
    """(segment, fraction from its spool-side node) of the cable point s_rov metres from the gland."""
    from_end = np.cumsum(l0[::-1])
    k = int(np.searchsorted(from_end, s_rov))
    k = min(k, len(l0) - 1)
    seg = len(l0) - 1 - k
    start_from_end = from_end[k]                # rest distance from the gland to the spool-side node
    frac = 1.0 - (s_rov - (start_from_end - l0[seg])) / max(l0[seg], 1e-9)
    return seg, float(np.clip(frac, 0.0, 1.0))


def chord_ends(l0: np.ndarray, node: int, reach: float = 1.5) -> tuple[int, int]:
    """Nodes about ``reach`` metres of cable before and after ``node`` (clamped to the ends)."""
    n = len(l0)
    back = node - 1
    walked = l0[back]
    while back > 0 and walked < reach:
        back -= 1
        walked += l0[back]
    ahead = node + 1
    walked = l0[node]
    while ahead < n and walked < reach:
        walked += l0[ahead]
        ahead += 1
    return back, ahead


def chord_bend(x: np.ndarray, l0: np.ndarray, node: int, reach: float = 1.5) -> float:
    """Signed horizontal bend at ``node`` between chords ``reach`` metres of cable to either side.

    Chords instead of the two adjacent segments, so a slack loop next to the snag does not hide
    which side of the feature the cable leaves on."""
    n = len(x) - 1
    if node <= 0 or node >= n:
        return 0.0
    back, ahead = chord_ends(l0, node, reach)
    return horizontal_bend(x[node] - x[back], x[ahead] - x[node])


COMPACT_RADIUS_M = 0.5   # a rod, rope, stanchion or seabed item no wider than about one cable node spacing


def is_compact(obstacle) -> bool:
    """True for a capsule thin enough that any bend at it goes round it.

    Such an item has no face for the cable to fold along, and with nodes about half a metre apart the
    sampled bend often sits just past it (a cable dragged across a rock turns beyond the rock), so the
    inside-facing test below would miss a real wrap."""
    radius = getattr(obstacle, "radius", None)
    return hasattr(obstacle, "p0") and radius is not None and float(radius) <= COMPACT_RADIUS_M


def wrap_angle(obstacle, x: np.ndarray, l0: np.ndarray, node: int, reach: float = 1.5) -> float:
    """Signed horizontal angle the cable turns round ``obstacle`` at ``node`` (rad).

    The chord bend counts only as far as the inside of the bend faces the obstacle: the outward
    surface normal at the node must point against the bend. Round a pile or a panel edge the cable
    curves towards the obstacle and the whole bend counts; at a compact item (``is_compact``: a rope,
    stanchion or seabed rock) every bend counts. A hairpin or
    self-fold lying on a flat face curves along the face (normal across the bend) and counts
    nothing, and a cable pressed into a face and pulled away from it curves away and counts nothing.
    """
    n = len(x) - 1
    if node <= 0 or node >= n:
        return 0.0
    back, ahead = chord_ends(l0, node, reach)
    before = (x[node] - x[back])[:2]
    after = (x[ahead] - x[node])[:2]
    lengths = np.linalg.norm(before), np.linalg.norm(after)
    if min(lengths) < 1e-6:
        return 0.0
    bend = horizontal_bend(x[node] - x[back], x[ahead] - x[node])
    inside = after / lengths[1] - before / lengths[0]
    size = float(np.linalg.norm(inside))
    if size < 1e-9:
        return 0.0
    if is_compact(obstacle):
        return bend
    # Horizontal part of the outward normal only: a cable lying over the top of a low seabed item is
    # still turned round it, while a fold on a level face (normal straight up) has no direction to wrap.
    _, normal = obstacle.sdf(x[node])
    across = np.asarray(normal[:2], float)
    reach_xy = float(np.linalg.norm(across))
    if reach_xy < 1e-6:
        return 0.0
    support = -float(np.dot(across / reach_xy, inside / size))
    return bend * min(max(support, 0.0), 1.0)


LAY_GAP_M = 0.10   # a cable node this close to a structure still lies against it (slack, current, lift)
# The contact solver only reads the pin descriptors. A clear line has no pin values to populate.
_NO_PINS = (np.empty(0, np.int64), np.empty(0), np.empty((0, 3)), np.empty(0), np.empty(0), np.empty(0))


def node_contacts(contacts, x: np.ndarray, radius: float) -> tuple[np.ndarray, np.ndarray]:
    """Per cable node: lying against a structure (not the seabed), and that structure's outward normal.

    Looser than the 2 cm contact test: a slack cable laid round a structure floats a few centimetres
    off it between pushes, and that does not unwrap it."""
    n = len(x) - 1
    node_touch = np.zeros(n + 1, bool)
    node_normal = np.zeros((n + 1, 3))
    k = contacts.node_count
    # ContactSet starts with nodes 1..k in order, including the free tip on a broken line.
    nodes = slice(1, k + 1)
    offset = x[nodes] - contacts.anchor[:k]
    gap = contacts.dist0[:k] + np.einsum("ij,ij->i", offset, contacts.normal[:k])
    keep = (gap < radius + LAY_GAP_M) & (contacts.obstacle[:k] >= 0)
    node_touch[nodes] = keep
    node_normal[nodes][keep] = contacts.normal[:k][keep]
    return node_touch, node_normal


def run_turn(node_touch: np.ndarray, node_normal: np.ndarray, node: int, gap: int = 1,
             x: np.ndarray | None = None) -> float:
    """Signed horizontal turn of the surface normal along the touching run from ``node`` to the vehicle (rad).

    A cable laid round a large convex structure (the whole pen, a wreck side) touches it over many
    nodes and panels, so the local chord bend stays small while the cable still goes round it. The
    normal turns with the cable, so the wrap the pilot can undo is the normal's net turn from the
    hook to where the vehicle-side cable leaves the structure. Cable on the spool side of the hook
    is not counted: backing out cannot change it. Gaps of up to ``gap`` lifted nodes do not end the run.
    Past a thin bar the normal turns even along a straight cable, because the nodes on either side see
    different faces of it: with the cable's nodes ``x`` the turn counts only as far as the cable makes it."""
    if not node_touch[node]:
        return 0.0
    total = 0.0
    previous, i, missed = node, node + 1, 0
    while i < len(node_touch) and missed <= gap:
        if node_touch[i]:
            total += horizontal_bend(node_normal[previous], node_normal[i])
            previous, missed = i, 0
        else:
            missed += 1
        i += 1
    if x is None:
        return total
    made = 0.0
    for i in range(max(node, 1), min(previous, len(x) - 2) + 1):
        made += horizontal_bend(x[i] - x[i - 1], x[i + 1] - x[i])
    if total * made <= 0.0:
        return 0.0
    return math.copysign(min(abs(total), abs(made)), total)


def horizontal_bend(before: np.ndarray, after: np.ndarray) -> float:
    """Signed angle (rad) between two directions projected on the horizontal plane."""
    a = before[:2]
    b = after[:2]
    if np.linalg.norm(a) < 1e-6 or np.linalg.norm(b) < 1e-6:
        return 0.0
    return math.atan2(a[0] * b[1] - a[1] * b[0], a[0] * b[0] + a[1] * b[1])


class SnagTracker:
    def __init__(self, params: SnagParams):
        self.p = params
        self.hooks: list[Hook] = []
        self.cooldown: dict[str, float] = {}
        self.events: list[dict] = []

    def clear(self) -> None:
        self.hooks.clear()
        self.cooldown.clear()

    def pins(self, l0: np.ndarray):
        """Solver arrays for the hooks: segment, fraction, target, stiffness, damping, cap."""
        k = len(self.hooks)
        if not k:
            return _NO_PINS
        seg = np.zeros(k, np.int64)
        frac = np.zeros(k)
        target = np.zeros((k, 3))
        for j, hook in enumerate(self.hooks):
            seg[j], frac[j] = locate(l0, hook.s_rov)
            target[j] = hook.target
        stiff = np.full(k, self.p.pin_stiffness)
        damp = np.full(k, self.p.pin_damping)
        cap = np.array([h.hold_n for h in self.hooks], float)
        return seg, frac, target, stiff, damp, cap

    def update(self, tether, contacts, touch: np.ndarray, pin_force: np.ndarray, dt: float, t_now: float):
        """Advance existing hooks and look for new ones; may insert a node at a new hook point."""
        if not self.hooks:
            if not tether.broken:
                self._hook_new(tether, contacts, touch, t_now)
            return
        x, l0, tension = tether.x, tether.l0, tether._seg_tension
        p = self.p
        node_touch, node_normal = node_contacts(contacts, x, tether.p.node_radius)
        kept = []
        for hook, force in zip(self.hooks, pin_force):
            seg, frac = locate(l0, hook.s_rov)
            hook.force_n = float(force)
            hook.tension_n = float(tension[min(seg + (1 if frac > 0.5 else 0), len(l0) - 1)])
            if force > hook.hold_n:
                hook.s_rov = self._closest_s_rov(x, l0, hook.target)
            if hook.tension_n > p.tighten_fraction * hook.hold_n:
                grow = p.tighten_rate * (hook.tension_n - p.tighten_fraction * hook.hold_n) * dt
                before = hook.hold_n
                hook.hold_n = min(hook.hold_n + grow, p.tighten_max * hook.base_hold_n)
                # First clear grow past the drawn hold: a tighten event for the pilot log / stream.
                if before <= hook.base_hold_n * 1.01 < hook.hold_n:
                    self.events.append({"t": round(t_now, 2), "type": "tether_snag_tightened",
                                        "obstacle": hook.name, "hold_n": round(hook.hold_n, 1)})
            node = seg + (1 if frac > 0.5 else 0)
            # Wound means wrapped round the hooked obstacle, not any bend near it (a hairpin on a flat
            # face): the bend whose inside faces the obstacle, or the turn of the contact surface along
            # a cable laid round a large structure, whichever wraps further in the hooked sense.
            local = wrap_angle(tether.world.obstacles[hook.obstacle], x, l0, node)
            laid = run_turn(node_touch, node_normal, node, x=x)
            bend = local if hook.sense * local >= hook.sense * laid else laid
            hook.wrap = hook.sense * bend
            unwound = hook.wrap < math.radians(p.release_angle_deg)
            hook.wound = hook.wound or not unwound
            # Entry memory guards a wrap that slack has straightened: the vehicle has backed out once
            # it is back past the snag point against its entry direction (a recoil or drift of a few
            # centimetres while it is still on the trapped side is not backing out). A touch that never
            # wound past the release angle frees as soon as it is straight and unloaded.
            backed_out = (hook.approach is None or not hook.wound
                          or np.dot(x[-1] - hook.target, hook.approach) < -tether.p.diameter)
            # A loose tip is free to unthread from either side, without the vehicle retracing
            # its entry. A break elsewhere cannot instantly release a loaded or wound hook.
            if (backed_out or tether.broken) and unwound and hook.tension_n < 0.5 * hook.hold_n:
                hook.slack_clock += dt
            else:
                hook.slack_clock = 0.0
            if hook.slack_clock >= p.release_s:
                self.cooldown[hook.name] = t_now + p.cooldown_s
                self.events.append({"t": round(t_now, 2), "type": "tether_snag_released", "obstacle": hook.name})
                continue
            kept.append(hook)
        self.hooks = kept
        if not tether.broken:
            self._hook_new(tether, contacts, touch, t_now)

    def _closest_s_rov(self, x, l0, target):
        a, b = x[:-1], x[1:]
        ab = b - a
        t = np.clip(np.einsum("ij,ij->i", target - a, ab) / np.maximum(np.einsum("ij,ij->i", ab, ab), 1e-12),
                    0.0, 1.0)
        d = np.linalg.norm(a + t[:, None] * ab - target, axis=1)
        seg = int(np.argmin(d))
        return float(np.sum(l0[seg + 1:]) + (1.0 - t[seg]) * l0[seg])

    def _hook_new(self, tether, contacts, touch, t_now):
        p = self.p
        world, x, v, l0 = tether.world, tether.x, tether.v, tether.l0
        n = len(x) - 1
        # Only a piece with some pull in it can hook: this leaves nothing to look at on a cable lying slack.
        pulled = touch & (contacts.obstacle >= 0) & (tether._seg_tension[contacts.seg] >= p.hook_tension_n)
        if not np.count_nonzero(pulled):
            return
        held = {h.name for h in self.hooks}
        smooth = set()                              # obstacles seen in this pass that cannot hold the cable
        for k in np.flatnonzero(pulled):
            index = int(contacts.obstacle[k])
            if index in smooth:
                continue
            ob = world.obstacles[index]
            hold = snag_hold(ob)
            if hold is None or ob.name in held or self.cooldown.get(ob.name, -1.0) > t_now:
                smooth.add(index)
                continue
            seg, frac = int(contacts.seg[k]), float(contacts.s[k])
            if seg >= n or tether._seg_tension[seg] < p.hook_tension_n:
                continue
            u = x[seg + 1] - x[seg]
            u /= max(np.linalg.norm(u), 1e-9)
            vel = (1.0 - frac) * v[seg] + frac * v[seg + 1]
            sideways = vel - np.dot(vel, u) * u
            node = seg + (1 if frac > 0.5 else 0)
            bend = chord_bend(x, l0, node)
            dragged = np.linalg.norm(sideways) > p.hook_speed
            wrapped = abs(bend) > math.radians(p.hook_angle_deg)
            if not (dragged or wrapped):
                continue
            point = (1.0 - frac) * x[seg] + frac * x[seg + 1]
            if 0.0 < frac < 1.0 and 0.15 < frac * l0[seg] and 0.15 < (1.0 - frac) * l0[seg]:
                tether.split_segment(seg, frac)
                # The split replaced the arrays. Stale ones let the next contact point on this
                # segment split it again with the old rest length, down to sub-millimetre segments.
                x, v, l0 = tether.x, tether.v, tether.l0
                n = len(x) - 1
                node = seg + 1
            else:
                node = seg if frac <= 0.5 else seg + 1
            if node <= 0 or node >= n + (1 if tether.broken else 0):
                continue
            s_rov = float(np.sum(tether.l0[node:]))
            if wrapped:
                sense = math.copysign(1.0, bend)
            else:
                side = np.cross(u, sideways)
                sense = math.copysign(1.0, side[2]) if abs(side[2]) > 1e-9 else 1.0
            base = drawn_hold(ob.name, getattr(world, "world_seed", 0), hold)
            # Remember the direction of entry. Slack can straighten the local bend
            # while the pilot is stationary on the trapped side.
            approach = v[-1].copy()
            speed = np.linalg.norm(approach)
            # A stationary vehicle can have its line swept onto a feature by
            # current or settling. Only the cable bend records entry in that case.
            approach = approach / speed if speed > max(p.hook_speed, 1e-9) else None
            self.hooks.append(Hook(index, ob.name, point.copy(), s_rov, base, base, round(t_now, 2),
                                   sense, x[-1].copy(), approach))
            held.add(ob.name)
            self.events.append({"t": round(t_now, 2), "type": "tether_snag", "obstacle": ob.name,
                                "hold_n": round(base, 1)})
            return

    def state(self) -> list[dict]:
        return [{"name": h.name, "point": np.round(h.target, 2).tolist(), "held": True, "since": h.since,
                 "hold_n": round(h.hold_n, 1), "tension_n": round(h.tension_n, 1)} for h in self.hooks]
