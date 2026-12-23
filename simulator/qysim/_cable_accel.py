"""Compiled (Numba) twin of the tether substep in ``tether.py``.

The reference implementation is the NumPy code in ``tether_solver.py``; this module repeats the
same arithmetic as scalar loops so Numba can compile it. Numba is optional. No fast-math
transforms are used, and tests compare both paths to 1e-8 (``tests/test_ecology.py``).

One substep (h = dt / substeps) does:
    1. kinematic ends: fixed or vessel-mounted spool and gland, each with a prescribed velocity
    2. explicit forces: Morison drag (normal + tangential), wet weight, fluid acceleration (Froude-Krylov
       plus normal added mass, from the filtered water acceleration at the node), snag pins
    3. implicit axial solve: tension-only compliant segments (EA / l0) with MoorDyn-style
       internal damping, solved as one tridiagonal system with an active set (slack segments
       carry no tension). The reel's line inertia couples to segment 0.
    4. reel payout grows segment 0 only (node positions move after the contact pass)
Then, per substep, a contact velocity pass over "contact points" (nodes and samples inside long
segments), the position update, and a positional projection (see ``_batch_resume``).

What does not change within a tick (masses, drag factors, weights) is worked out once in ``_prepare``, and the
substep writes into one work array, so a tick allocates nothing per substep.

``_move_held`` is the position update of nodes resting on a corner: they keep their place along the cable
direction and the cable slides through them (see ``tether_mesh.py``). ``_own_hull`` keeps the cable outside the
vehicle that tows it. Both are scalar loops used by the compiled and the NumPy path alike.
"""
import math

import numpy as np

try:
    from numba import njit
except ImportError:
    njit = None

# reel state vector layout, shared with tether_solver.py
REEL_SPEED = 0          # payout speed, m/s (+ = out)
REEL_INV_MASS = 1       # 1 / equivalent line inertia of drum and wound tether, 1/kg
REEL_DRIVE = 2          # servo / tender force along payout, N
REEL_STATIC = 3         # static friction or brake holding force, N
REEL_KINETIC = 4        # kinetic friction or brake slip force, N
REEL_ROOM_OUT = 5       # tether still on the drum, m
REEL_ROOM_IN = 6        # deployed length above the minimum, m
REEL_TENSION = 7        # spool-segment tension of the previous substep, N
REEL_VISCOUS = 8        # viscous drum drag (slip clutch), N s/m
REEL_SIZE = 9
# Shortest lever, as a fraction of rest length, in the bending gradient. A slack segment can fold
# to near zero length; below this its direction is not a cable tangent and EI / length would
# exceed the explicit substep's stability limit.
BEND_MIN_STRETCH = 0.1
# A slack piece as a column (``_columns``): what its natural bend takes of its length is kept between these shares,
# and it stiffens by no more than this share of what the explicit substep would carry.
BOW_LEAST = 0.02
BOW_MOST = 0.05
COLUMN_SLOPE = 0.1
COLUMN_ROWS = 3
# Shortest rest length a held node may leave on either side of it.
HELD_MIN_REST_M = 0.02
# Largest correction of a cable point found inside a surface, m per substep.
PROJECT_STEP_M = 0.05
# Fastest correction of a cable point found inside the vehicle's own hull, m/s.
HULL_PUSH_OUT_SPEED = 0.3
# A piece runs through the vehicle when it crosses its middle plane further in than this share of the edge rounding.
HULL_CROSSING = 0.6

# Rows of the per-node constants of one tick (``_prepare``).
NODE_MOBILITY = 0       # acceleration across the cable per newton, 1 / (structural + added mass)
NODE_AXIAL = 1          # additional mobility along the cable, 1 / structural mass - NODE_MOBILITY
NODE_DRAG_NORMAL = 2    # N s2/m2
NODE_DRAG_TANGENT = 3   # N s2/m2
NODE_WEIGHT = 4         # N, positive down
NODE_FROUDE = 5         # displaced water mass, kg
NODE_ADDED = 6          # added mass normal to the cable, kg
NODE_STOP_NORMAL = 7    # drag per relative speed that stops a node within one substep, N s/m: across the cable
NODE_STOP_TANGENT = 8   # and along it
NODE_ROWS = 9

# Rows of the work array of one substep. Segment i uses column i, node j column j.
W_UX, W_UY, W_UZ, W_LENGTH = 0, 1, 2, 3                 # segment direction and length
W_TX, W_TY, W_TZ = 4, 5, 6                              # node tangent
W_FX, W_FY, W_FZ = 7, 8, 9                              # explicit node force
W_PX, W_PY, W_PZ = 10, 11, 12                           # predicted node velocity
W_COUPLE, W_DIAG, W_RHS, W_CP, W_DP, W_ACTIVE = 13, 14, 15, 16, 17, 18
WORK_ROWS = 19

# Own-hull description passed to ``_own_hull`` (NED, start of the tick): centre, forward and right axes, velocity,
# spin, then the shape and the first node to check.
HULL_CENTRE, HULL_FORWARD, HULL_RIGHT, HULL_VELOCITY, HULL_SPIN = 0, 3, 6, 9, 12
HULL_HALF_LENGTH, HULL_HALF_WIDTH, HULL_RADIUS, HULL_GLAND_RADIUS, HULL_REACH, HULL_FIRST_NODE = 15, 16, 17, 18, 19, 20
HULL_SIZE = 21


def _prepare(ms, ma, lw, loads, gain, diameter, cd_normal, cd_tangent, wet_n_per_m, rho, h, node):
    """Fill the per-node constants of one tick. ``loads`` and ``gain`` may be empty (fully wet, factor 1)."""
    area = 0.25 * math.pi * diameter * diameter
    for j in range(len(lw)):
        wet_length = lw[j]
        weight = wet_n_per_m * lw[j]
        if len(loads):
            wet_length = loads[j, 0]
            weight = loads[j, 1]
        scale = 0.5 * rho * diameter * wet_length
        factor = gain[j] if len(gain) else 1.0
        mobility = 1.0 / (ms[j] + ma[j])
        node[NODE_MOBILITY, j] = mobility
        node[NODE_AXIAL, j] = 1.0 / ms[j] - mobility
        node[NODE_DRAG_NORMAL, j] = scale * cd_normal * factor
        node[NODE_DRAG_TANGENT, j] = scale * cd_tangent
        node[NODE_WEIGHT, j] = weight
        node[NODE_FROUDE, j] = rho * area * wet_length
        node[NODE_ADDED, j] = ma[j]
        node[NODE_STOP_NORMAL, j] = (ms[j] + ma[j]) / h
        node[NODE_STOP_TANGENT, j] = ms[j] / h


def _shape(x, w):
    """Segment directions and lengths, and node tangents, into the work array.

    The tangent is the bisector of the two segments. On evenly cut cable that is the usual central difference;
    where a long piece meets a short one at a corner, the central difference would follow the long one."""
    n = len(x) - 1
    for i in range(n):
        dx = x[i + 1, 0] - x[i, 0]
        dy = x[i + 1, 1] - x[i, 1]
        dz = x[i + 1, 2] - x[i, 2]
        length = math.sqrt(dx * dx + dy * dy + dz * dz)
        scale = 1.0 / max(length, 1e-9)
        w[W_LENGTH, i] = length
        w[W_UX, i] = dx * scale
        w[W_UY, i] = dy * scale
        w[W_UZ, i] = dz * scale
    for j in range(n + 1):
        left = max(0, j - 1)
        right = min(n - 1, j)
        tx = w[W_UX, left] + w[W_UX, right]
        ty = w[W_UY, left] + w[W_UY, right]
        tz = w[W_UZ, left] + w[W_UZ, right]
        scale = 1.0 / max(math.sqrt(tx * tx + ty * ty + tz * tz), 1e-9)
        w[W_TX, j] = tx * scale
        w[W_TY, j] = ty * scale
        w[W_TZ, j] = tz * scale


def _fluid_forces(v, water, water_accel, node, w):
    """Morison drag, wet weight and the inertia force of accelerating water on every node.

    Drag is explicit. It may stop a node relative to the water within the substep but not send it back the other way,
    which only matters above about 20 m/s: the loose end of a cable that has just parted."""
    for j in range(len(v)):
        tx = w[W_TX, j]
        ty = w[W_TY, j]
        tz = w[W_TZ, j]
        rx = water[j, 0] - v[j, 0]
        ry = water[j, 1] - v[j, 1]
        rz = water[j, 2] - v[j, 2]
        along = rx * tx + ry * ty + rz * tz
        nx = rx - along * tx
        ny = ry - along * ty
        nz = rz - along * tz
        normal = min(node[NODE_DRAG_NORMAL, j] * math.sqrt(nx * nx + ny * ny + nz * nz), node[NODE_STOP_NORMAL, j])
        tangent = min(node[NODE_DRAG_TANGENT, j] * abs(along), node[NODE_STOP_TANGENT, j]) * along
        ax = water_accel[j, 0]
        ay = water_accel[j, 1]
        az = water_accel[j, 2]
        # Froude-Krylov rho*A*l*a on the whole acceleration, added mass on its normal part
        added = node[NODE_ADDED, j]
        inertia = node[NODE_FROUDE, j] + added
        added_along = added * (ax * tx + ay * ty + az * tz)
        w[W_FX, j] = normal * nx + (tangent - added_along) * tx + inertia * ax
        w[W_FY, j] = normal * ny + (tangent - added_along) * ty + inertia * ay
        w[W_FZ, j] = normal * nz + (tangent - added_along) * tz + inertia * az + node[NODE_WEIGHT, j]


def _bending(l0, lw, ei, w, root_bend, gland_bend):
    """Gradient of EI * (1 - dot(u_left, u_right)) / dual rest length on the nodes and both ends.

    The lever is floored at BEND_MIN_STRETCH of rest length for folded slack segments."""
    n = len(l0)
    for axis in range(3):
        root_bend[axis] = 0.0
        gland_bend[axis] = 0.0
    for j in range(1, n if ei > 0.0 else 1):
        ax = w[W_UX, j - 1]
        ay = w[W_UY, j - 1]
        az = w[W_UZ, j - 1]
        bx = w[W_UX, j]
        by = w[W_UY, j]
        bz = w[W_UZ, j]
        cosine = ax * bx + ay * by + az * bz
        stiffness = ei / lw[j]
        left = stiffness / max(w[W_LENGTH, j - 1], BEND_MIN_STRETCH * l0[j - 1], 1e-9)
        right = stiffness / max(w[W_LENGTH, j], BEND_MIN_STRETCH * l0[j], 1e-9)
        lx = left * (bx - cosine * ax)
        ly = left * (by - cosine * ay)
        lz = left * (bz - cosine * az)
        sx = right * (ax - cosine * bx)
        sy = right * (ay - cosine * by)
        sz = right * (az - cosine * bz)
        w[W_FX, j - 1] -= lx
        w[W_FY, j - 1] -= ly
        w[W_FZ, j - 1] -= lz
        w[W_FX, j] += lx - sx
        w[W_FY, j] += ly - sy
        w[W_FZ, j] += lz - sz
        w[W_FX, j + 1] += sx
        w[W_FY, j + 1] += sy
        w[W_FZ, j + 1] += sz
        if j == 1:
            root_bend[0] = lx
            root_bend[1] = ly
            root_bend[2] = lz
        if j == n - 1:
            gland_bend[0] = sx
            gland_bend[1] = sy
            gland_bend[2] = sz


def _columns(l0, ms, lw, ei, set_radius, loss, h, column):
    """What each piece carries as a column when it is slack: (greatest push in N, shortening it has at rest, damping).

    A piece of rest length l buckles at Euler's load pi^2 EI / l^2. It is never quite straight: the drum leaves the
    cable curved with ``set_radius``, which takes l^2 / (24 R^2) of its length. The finest pieces are far stiffer
    than anything the water does to them; their push is cut where the explicit substep would feel it. Bending the
    cable costs work that does not come back: ``loss`` is the damping ratio against the column's own stiffness."""
    for i in range(len(l0)):
        bow = min(max(l0[i] * l0[i] / (24.0 * set_radius * set_radius), BOW_LEAST), BOW_MOST)
        mass = ms[i] / lw[i] * l0[i]
        steepest = COLUMN_SLOPE * mass / (h * h)
        column[i, 0] = min(math.pi * math.pi * ei / (l0[i] * l0[i]), 2.0 * bow * l0[i] * steepest)
        column[i, 1] = bow
        column[i, 2] = 2.0 * loss * math.sqrt(column[i, 0] / (2.0 * bow * l0[i]) * mass)


def _push_columns(v, l0, column, w, root_bend, gland_bend):
    """Push of the slack pieces on their nodes. The two ends get theirs with the bending reactions.

    A column with an initial bow a0 bends to a = a0 / (1 - P / Pc), and it shortens with a^2. Solved for the push:
    P = Pc (1 - sqrt(e0 / e)) at the shortening e, nothing up to its shortening at rest e0. The push starts gently and
    never passes Euler's load, so cable pushed together in long pieces still folds, and short pieces keep their length
    and bend between them. All slack pieces resist changes of their length by the damping."""
    n = len(l0)
    for i in range(n):
        short = 1.0 - w[W_LENGTH, i] / l0[i]
        if short <= 0.0:
            continue
        push = column[i, 2] * ((v[i, 0] - v[i + 1, 0]) * w[W_UX, i] + (v[i, 1] - v[i + 1, 1]) * w[W_UY, i]
                               + (v[i, 2] - v[i + 1, 2]) * w[W_UZ, i])
        if short > column[i, 1]:
            push += column[i, 0] * (1.0 - math.sqrt(column[i, 1] / short))
        push *= min(w[W_LENGTH, i] / (BEND_MIN_STRETCH * l0[i]), 1.0)       # folded up, it has no direction
        fx = push * w[W_UX, i]
        fy = push * w[W_UY, i]
        fz = push * w[W_UZ, i]
        w[W_FX, i] -= fx
        w[W_FY, i] -= fy
        w[W_FZ, i] -= fz
        w[W_FX, i + 1] += fx
        w[W_FY, i + 1] += fy
        w[W_FZ, i + 1] += fz
        if i == 0:
            root_bend[0] += fx
            root_bend[1] += fy
            root_bend[2] += fz
        if i == n - 1:
            gland_bend[0] += fx
            gland_bend[1] += fy
            gland_bend[2] += fz


def _pin_forces(x, v, pin_seg, pin_s, pin_target, pin_k, pin_c, pin_cap, pin_force, w):
    """Snag pins: a point of the cable held by a feature, force capped at the holding force."""
    for k in range(len(pin_seg)):
        i = pin_seg[k]
        s = pin_s[k]
        fx = 0.0
        fy = 0.0
        fz = 0.0
        for axis in range(3):
            p = (1.0 - s) * x[i, axis] + s * x[i + 1, axis]
            pv = (1.0 - s) * v[i, axis] + s * v[i + 1, axis]
            f = -pin_k[k] * (p - pin_target[k, axis]) - pin_c[k] * pv
            if axis == 0:
                fx = f
            elif axis == 1:
                fy = f
            else:
                fz = f
        mag = math.sqrt(fx * fx + fy * fy + fz * fz)
        pin_force[k] = mag
        if mag > pin_cap[k]:
            ratio = pin_cap[k] / mag
            fx *= ratio
            fy *= ratio
            fz *= ratio
        w[W_FX, i] += (1.0 - s) * fx
        w[W_FY, i] += (1.0 - s) * fy
        w[W_FZ, i] += (1.0 - s) * fz
        w[W_FX, i + 1] += s * fx
        w[W_FY, i + 1] += s * fy
        w[W_FZ, i + 1] += s * fz


def _axial_solve(w, n, tension, cap):
    """Tension-only solution of the tridiagonal axial system (Thomas elimination with an active set)."""
    for i in range(n):
        w[W_ACTIVE, i] = 1.0 if w[W_RHS, i] > 0.0 else 0.0
    for _ in range(12):
        carry_c = 0.0
        carry_d = 0.0
        for i in range(n):
            if w[W_ACTIVE, i] != 0.0:
                low = w[W_COUPLE, i - 1] if i > 0 else 0.0
                den = 1.0 / (w[W_DIAG, i] - low * carry_c)
                carry_d = (w[W_RHS, i] - low * carry_d) * den
                carry_c = w[W_COUPLE, i] * den
            else:
                carry_c = 0.0
                carry_d = 0.0
            w[W_CP, i] = carry_c
            w[W_DP, i] = carry_d
        value = w[W_DP, n - 1]
        tension[n - 1] = value
        for i in range(n - 2, -1, -1):
            value = w[W_DP, i] - w[W_CP, i] * value
            tension[i] = value
        changed = False
        for i in range(n):
            if w[W_ACTIVE, i] != 0.0 and tension[i] < 0.0:
                w[W_ACTIVE, i] = 0.0
                changed = True
        if not changed:
            # complementarity: a slack segment whose neighbours' tensions would still leave it
            # stretched at the end of the substep must carry tension too
            for i in range(n):
                if w[W_ACTIVE, i] != 0.0:
                    continue
                pull = w[W_RHS, i]
                if i > 0:
                    pull -= w[W_COUPLE, i - 1] * tension[i - 1]
                if i + 1 < n:
                    pull -= w[W_COUPLE, i] * tension[i + 1]
                if pull > 0.0:
                    w[W_ACTIVE, i] = 1.0
                    changed = True
        if not changed:
            break
    for i in range(n):
        value = tension[i] if w[W_ACTIVE, i] != 0.0 else 0.0
        if not math.isfinite(value):
            value = 0.0
        tension[i] = min(max(value, 0.0), cap)


def _substep(x, v, water, water_accel, l0, lw, node, w, broken, h, ea, c_int, cap, reel,
             pin_seg, pin_s, pin_target, pin_k, pin_c, pin_cap, pin_force, tension, ei, root_bend, gland_bend,
             column):
    """Forces, axial solve and new velocities of one substep. The kinematic ends are already in place."""
    n = len(x) - 1
    last_free = n if broken else n - 1
    shape(x, w)
    fluid_forces(v, water, water_accel, node, w)
    bending(l0, lw, ei, w, root_bend, gland_bend)
    if len(column):
        push_columns(v, l0, column, w, root_bend, gland_bend)
    if len(pin_seg):
        pin_forces(x, v, pin_seg, pin_s, pin_target, pin_k, pin_c, pin_cap, pin_force, w)
    # predicted velocities
    for j in range(n + 1):
        if j == 0 or j > last_free:
            w[W_PX, j] = v[j, 0]
            w[W_PY, j] = v[j, 1]
            w[W_PZ, j] = v[j, 2]
            continue
        fx = w[W_FX, j]
        fy = w[W_FY, j]
        fz = w[W_FZ, j]
        mobility = node[NODE_MOBILITY, j]
        extra = node[NODE_AXIAL, j] * (fx * w[W_TX, j] + fy * w[W_TY, j] + fz * w[W_TZ, j])
        w[W_PX, j] = v[j, 0] + h * (mobility * fx + extra * w[W_TX, j])
        w[W_PY, j] = v[j, 1] + h * (mobility * fy + extra * w[W_TY, j])
        w[W_PZ, j] = v[j, 2] + h * (mobility * fz + extra * w[W_TZ, j])
    # reel: locked while at rest and the line pull plus drive stays inside the static friction
    inv_j = reel[REEL_INV_MASS]
    if abs(reel[REEL_SPEED]) < 1e-9 and abs(reel[REEL_TENSION] + reel[REEL_DRIVE]) <= reel[REEL_STATIC]:
        inv_j = 0.0
    if reel[REEL_ROOM_OUT] <= 0.0 and reel[REEL_TENSION] + reel[REEL_DRIVE] >= 0.0:
        inv_j = 0.0
    if reel[REEL_ROOM_IN] <= 0.0 and reel[REEL_TENSION] + reel[REEL_DRIVE] <= 0.0:
        inv_j = 0.0
    reel_star = reel[REEL_SPEED] + h * inv_j * reel[REEL_DRIVE]
    if inv_j == 0.0:
        reel_star = 0.0
    # symmetric tridiagonal system for the segment tensions; W_COUPLE[i] joins segments i and i + 1
    for i in range(n):
        ux = w[W_UX, i]
        uy = w[W_UY, i]
        uz = w[W_UZ, i]
        b = i + 1
        k = ea / max(l0[i], 1e-6)
        beta = k * h + c_int
        inverse = 1.0 / (beta * h)
        d = 0.0
        if i > 0:
            facing = ux * w[W_TX, i] + uy * w[W_TY, i] + uz * w[W_TZ, i]
            d += node[NODE_MOBILITY, i] + facing * facing * node[NODE_AXIAL, i]
        else:
            d += inv_j
        w[W_COUPLE, i] = 0.0
        if b <= last_free:
            facing = ux * w[W_TX, b] + uy * w[W_TY, b] + uz * w[W_TZ, b]
            d += node[NODE_MOBILITY, b] + facing * facing * node[NODE_AXIAL, b]
            if b < n:
                other = w[W_UX, b] * w[W_TX, b] + w[W_UY, b] * w[W_TY, b] + w[W_UZ, b] * w[W_TZ, b]
                bend = ux * w[W_UX, b] + uy * w[W_UY, b] + uz * w[W_UZ, b]
                w[W_COUPLE, i] = -(bend * node[NODE_MOBILITY, b] + facing * other * node[NODE_AXIAL, b])
        w[W_DIAG, i] = inverse + d
        rate = (ux * (w[W_PX, b] - w[W_PX, i]) + uy * (w[W_PY, b] - w[W_PY, i])
                + uz * (w[W_PZ, b] - w[W_PZ, i]))
        if i == 0:
            rate -= reel_star
        w[W_RHS, i] = (k * (w[W_LENGTH, i] - l0[i]) + beta * rate) * inverse
    axial_solve(w, n, tension, cap)
    # velocities (positions move after the contact velocity pass, see _integrate)
    for j in range(1, last_free + 1):
        pull = tension[j - 1]
        fx = -pull * w[W_UX, j - 1]
        fy = -pull * w[W_UY, j - 1]
        fz = -pull * w[W_UZ, j - 1]
        if j < n:
            pull = tension[j]
            fx += pull * w[W_UX, j]
            fy += pull * w[W_UY, j]
            fz += pull * w[W_UZ, j]
        mobility = node[NODE_MOBILITY, j]
        extra = node[NODE_AXIAL, j] * (fx * w[W_TX, j] + fy * w[W_TY, j] + fz * w[W_TZ, j])
        v[j, 0] = w[W_PX, j] + h * (mobility * fx + extra * w[W_TX, j])
        v[j, 1] = w[W_PY, j] + h * (mobility * fy + extra * w[W_TY, j])
        v[j, 2] = w[W_PZ, j] + h * (mobility * fz + extra * w[W_TZ, j])
    # reel speed and spool-end length
    speed = reel_star + h * inv_j * tension[0]
    if inv_j > 0.0:
        slip = h * inv_j * (reel[REEL_KINETIC] + reel[REEL_VISCOUS] * abs(speed))
        if abs(speed) <= slip:
            speed = 0.0
        elif speed > 0.0:
            speed -= slip
        else:
            speed += slip
    step = speed * h
    if step > reel[REEL_ROOM_OUT]:
        step = max(reel[REEL_ROOM_OUT], 0.0)
        speed = 0.0
    if step < -reel[REEL_ROOM_IN]:
        step = -max(reel[REEL_ROOM_IN], 0.0)
        speed = 0.0
    l0[0] = max(l0[0] + step, 1e-3)
    reel[REEL_ROOM_OUT] -= step
    reel[REEL_ROOM_IN] += step
    reel[REEL_SPEED] = speed
    reel[REEL_TENSION] = tension[0]


def _advance(x, v, water, water_accel, l0, ms, ma, lw, spool, gland, gland_vel, broken, h, ea, c_int,
             diameter, cd_normal, cd_tangent, wet_n_per_m, rho, cap, reel,
             pin_seg, pin_s, pin_target, pin_k, pin_c, pin_cap, pin_force, tension, ei=0.0,
             root_velocity=None, spool_sum=None, loads=None, gain=None, column=None):
    """One stand-alone substep: places both ends, then runs the shared substep and returns the pull on the ROV."""
    n = len(x) - 1
    node = np.empty((NODE_ROWS, n + 1))
    w = np.empty((WORK_ROWS, n + 1))
    root_bend = np.zeros(3)
    gland_bend = np.zeros(3)
    wet = np.empty((0, 2)) if loads is None else loads
    factor = np.empty(0) if gain is None else gain
    pushing = np.empty((0, COLUMN_ROWS)) if column is None else column
    prepare(ms, ma, lw, wet, factor, diameter, cd_normal, cd_tangent, wet_n_per_m, rho, h, node)
    x[0] = spool
    v[0] = 0.0
    if root_velocity is not None:
        v[0] = root_velocity
    if not broken:
        x[n] = gland
        v[n] = gland_vel
    substep(x, v, water, water_accel, l0, lw, node, w, broken, h, ea, c_int, cap, reel,
            pin_seg, pin_s, pin_target, pin_k, pin_c, pin_cap, pin_force, tension, ei, root_bend, gland_bend,
            pushing)
    if spool_sum is not None:
        for axis in range(3):
            spool_sum[axis] += tension[0] * w[W_UX + axis, 0] - root_bend[axis]
    out = np.zeros(3)
    if not broken:
        for axis in range(3):
            out[axis] = gland_bend[axis] - tension[n - 1] * w[W_UX + axis, n - 1]
    elif root_velocity is not None and spool_sum is None:
        # Only the reversed offcut transmits its root load to the ROV.
        for axis in range(3):
            out[axis] = tension[0] * w[W_UX + axis, 0] - root_bend[axis]
    return out


def _contact_valid(x, pt_seg, pt_s, anchor, travel):
    """False once any contact point has left the neighbourhood where its tangent plane holds.

    ``travel`` is how far each point may go (``tether_contact.build``)."""
    for k in range(len(pt_seg)):
        i = pt_seg[k]
        s = pt_s[k]
        moved = 0.0
        for axis in range(3):
            p = (1.0 - s) * x[i, axis] + s * x[i + 1, axis]
            moved += (p - anchor[k, axis]) ** 2
        if moved > travel[k] ** 2:
            return False
    return True


def _corner_friction(cosine, mu):
    """Share of ``mu`` that gives a node with this bend the tension ratio exp(mu theta) of a smooth wrap."""
    if cosine > 0.995 or mu <= 0.0:
        return 1.0
    half = 0.5 * math.acos(max(cosine, -0.99))
    return math.tanh(mu * half) / (mu * math.tan(half))


def _contact_velocity(x, v, ms, ma, broken, h, pt_seg, pt_s, anchor, dist0, normal, pt_hard, radius,
                      mu_static, mu_kinetic, stribeck_v, regular_v, chafe):
    """Velocity-level contact before positions move: stop approach, regularised Coulomb friction.

    A point may close its gap to the surface in this substep but not pass it; the normal impulse
    that stops it is the contact normal force, and friction removes up to mu times that impulse
    from the sliding velocity (Palm & Eskilsson 2020 eq. 16 tanh-regularised Coulomb, with a
    static-to-kinetic decay). Acting on the post-solve velocity, which already contains this
    substep's tension, gives Coulomb sliding (capstan T2/T1 = exp(mu theta) round a wrap) rather
    than a velocity-limited drag. Hard contacts add friction work to the segment's chafe.

    A node that takes a whole bend of theta would pass (1 + mu tan(theta/2)) / (1 - mu tan(theta/2)) instead:
    1.39 times too much at a right angle and mu 0.45. ``_corner_friction`` scales mu so that a corner of any
    sharpness keeps the capstan ratio."""
    n = len(x) - 1
    for k in range(len(pt_seg)):
        i = pt_seg[k]
        s = pt_s[k]
        dist = dist0[k]
        vn = 0.0
        for axis in range(3):
            dist += ((1.0 - s) * x[i, axis] + s * x[i + 1, axis] - anchor[k, axis]) * normal[k, axis]
            vn += ((1.0 - s) * v[i, axis] + s * v[i + 1, axis]) * normal[k, axis]
        gap = dist - radius
        allowed = -gap / h if gap > 0.0 else 0.0
        if vn >= allowed:
            continue
        wa = 1.0 - s
        wb = s
        if i == 0:
            wa = 0.0
        if i + 1 == n and not broken:
            wb = 0.0
        wsum = wa * wa + wb * wb
        if wsum < 1e-12:
            continue
        push = allowed - vn
        tx = 0.0
        ty = 0.0
        tz = 0.0
        for axis in range(3):
            comp = (1.0 - s) * v[i, axis] + s * v[i + 1, axis] - vn * normal[k, axis]
            if axis == 0:
                tx = comp
            elif axis == 1:
                ty = comp
            else:
                tz = comp
        speed = math.sqrt(tx * tx + ty * ty + tz * tz)
        mu = (mu_kinetic + (mu_static - mu_kinetic) * math.exp(-speed / stribeck_v)) \
            * math.tanh(math.pi * speed / regular_v)
        # added mass acts normal to the cable only, so the normal and friction impulses see
        # different effective masses
        ux = x[i + 1, 0] - x[i, 0]
        uy = x[i + 1, 1] - x[i, 1]
        uz = x[i + 1, 2] - x[i, 2]
        un = max(math.sqrt(ux * ux + uy * uy + uz * uz), 1e-9)
        if s == 0.0 and i > 0:
            # a node: its tangent is the bisector of both segments, as in the solver
            ax = x[i, 0] - x[i - 1, 0]
            ay = x[i, 1] - x[i - 1, 1]
            az = x[i, 2] - x[i - 1, 2]
            an = max(math.sqrt(ax * ax + ay * ay + az * az), 1e-9)
            mu *= corner_friction((ux * ax + uy * ay + uz * az) / (un * an), mu)
            ux = ux / un + ax / an
            uy = uy / un + ay / an
            uz = uz / un + az / an
            un = max(math.sqrt(ux * ux + uy * uy + uz * uz), 1e-9)
        m_s = (1.0 - s) * ms[i] + s * ms[i + 1]
        m_a = (1.0 - s) * ma[i] + s * ma[i + 1]
        along_n = (ux * normal[k, 0] + uy * normal[k, 1] + uz * normal[k, 2]) / un
        along_t = (ux * tx + uy * ty + uz * tz) / (un * max(speed, 1e-12))
        mass_n = m_s + m_a * (1.0 - along_n * along_n)
        mass_t = m_s + m_a * (1.0 - along_t * along_t)
        cut = min(speed, mu * push * mass_n / mass_t)
        ratio = cut / max(speed, 1e-12)
        dvx = push * normal[k, 0] - ratio * tx
        dvy = push * normal[k, 1] - ratio * ty
        dvz = push * normal[k, 2] - ratio * tz
        v[i, 0] += wa * dvx / wsum
        v[i, 1] += wa * dvy / wsum
        v[i, 2] += wa * dvz / wsum
        v[i + 1, 0] += wb * dvx / wsum
        v[i + 1, 1] += wb * dvy / wsum
        v[i + 1, 2] += wb * dvz / wsum
        if pt_hard[k]:
            chafe[i] += mu * mass_n * push * speed
    return True


def _move_held(x, v, h, held, l0, chafe, stay):
    """Move the held nodes: sideways only. Their speed along the cable becomes cable passing through them.

    A node at a bend stays at the bend. With unit vectors a, b of the two adjacent segments, its travel along the
    bisector t = (a + b) / |a + b| would shorten the segment behind and lengthen the one ahead by the same amount
    (a.t = b.t), so moving that much rest length from one to the other leaves both strains, and therefore the
    tension the axial solve just found, unchanged. ``stay`` receives 1 for nodes moved here."""
    count = len(held)
    slide = np.zeros((count, 4))
    for k in range(count):
        j = held[k]
        ax = x[j, 0] - x[j - 1, 0]
        ay = x[j, 1] - x[j - 1, 1]
        az = x[j, 2] - x[j - 1, 2]
        bx = x[j + 1, 0] - x[j, 0]
        by = x[j + 1, 1] - x[j, 1]
        bz = x[j + 1, 2] - x[j, 2]
        scale_a = 1.0 / max(math.sqrt(ax * ax + ay * ay + az * az), 1e-9)
        scale_b = 1.0 / max(math.sqrt(bx * bx + by * by + bz * bz), 1e-9)
        tx = ax * scale_a + bx * scale_b
        ty = ay * scale_a + by * scale_b
        tz = az * scale_a + bz * scale_b
        size = math.sqrt(tx * tx + ty * ty + tz * tz)
        if size < 0.3:
            continue                                    # folded back on itself: no direction to slide along
        tx /= size
        ty /= size
        tz /= size
        slide[k, 0] = tx
        slide[k, 1] = ty
        slide[k, 2] = tz
        # a.t = b.t = |a + b| / 2
        slide[k, 3] = h * (v[j, 0] * tx + v[j, 1] * ty + v[j, 2] * tz) * 0.5 * size
    for k in range(count):
        j = held[k]
        flow = slide[k, 3]
        if slide[k, 0] == 0.0 and slide[k, 1] == 0.0 and slide[k, 2] == 0.0:
            continue
        if l0[j - 1] - flow < HELD_MIN_REST_M or l0[j] + flow < HELD_MIN_REST_M:
            continue                                    # nothing left to feed: moves with the cable this once
        along = v[j, 0] * slide[k, 0] + v[j, 1] * slide[k, 1] + v[j, 2] * slide[k, 2]
        for axis in range(3):
            x[j, axis] += h * (v[j, axis] - along * slide[k, axis])
        # wear travels with the material
        if flow > 0.0:
            chafe[j] = (chafe[j] * l0[j] + chafe[j - 1] * flow) / (l0[j] + flow)
        else:
            chafe[j - 1] = (chafe[j - 1] * l0[j - 1] - chafe[j] * flow) / (l0[j - 1] - flow)
        l0[j - 1] -= flow
        l0[j] += flow
        stay[j] = 1


def _integrate(x, v, h, broken, held=None, l0=None, chafe=None):
    """Move the free nodes with their final substep velocity (symplectic Euler)."""
    n = len(x) - 1
    last = n + 1 if broken else n
    if held is not None and l0 is not None and chafe is not None and len(held):
        stay = np.zeros(n + 1, np.int64)
        move_held(x, v, h, held, l0, chafe, stay)
        for j in range(1, last):
            if stay[j]:
                continue
            for axis in range(3):
                x[j, axis] += v[j, axis] * h
        return
    for j in range(1, last):
        for axis in range(3):
            x[j, axis] += v[j, axis] * h


def _node_tangent(x, j, out):
    """Unit tangent of node ``j`` as the axial solve sees it: the bisector of its two segments (``_shape``)."""
    n = len(x) - 1
    for axis in range(3):
        out[axis] = 0.0
    for i in (max(0, j - 1), min(n - 1, j)):
        length = math.sqrt((x[i + 1, 0] - x[i, 0]) ** 2 + (x[i + 1, 1] - x[i, 1]) ** 2 + (x[i + 1, 2] - x[i, 2]) ** 2)
        for axis in range(3):
            out[axis] += (x[i + 1, axis] - x[i, axis]) / max(length, 1e-9)
    size = max(math.sqrt(out[0] ** 2 + out[1] ** 2 + out[2] ** 2), 1e-9)
    for axis in range(3):
        out[axis] /= size


def _yield_to(ms, ma, i, share, tangent, push, out):
    """Velocity ``out`` that a point of segment ``i`` gains for an impulse along ``push`` of 1 N s.

    ``share``: how the two nodes carry the point; 0 for a clamped one. They move with the same direction-dependent
    mass as in the axial solve, added mass across the node's tangent only. Any other mass here and the impulse of the
    contact would not be the one that balances the pull of the cable."""
    for axis in range(3):
        out[axis] = 0.0
    for end in range(2):
        if share[end] == 0.0:
            continue
        j = i + end
        across = 1.0 / (ms[j] + ma[j])
        facing = (1.0 / ms[j] - across) \
            * (push[0] * tangent[end, 0] + push[1] * tangent[end, 1] + push[2] * tangent[end, 2])
        for axis in range(3):
            out[axis] += share[end] ** 2 * (across * push[axis] + facing * tangent[end, axis])


def _press(x, v, ms, ma, i, share, tangent, impulse, centre, reaction):
    """Give a point of segment ``i`` an impulse (N s) and take the same from the vehicle, moment about ``centre``.

    The share of a clamped node goes straight back into the vehicle through the clamp and is left out of both."""
    for end in range(2):
        if share[end] == 0.0:
            continue
        j = i + end
        across = 1.0 / (ms[j] + ma[j])
        facing = (1.0 / ms[j] - across) * share[end] \
            * (impulse[0] * tangent[end, 0] + impulse[1] * tangent[end, 1] + impulse[2] * tangent[end, 2])
        for axis in range(3):
            v[j, axis] += across * share[end] * impulse[axis] + facing * tangent[end, axis]
            reaction[axis] -= share[end] * impulse[axis]
        for axis in range(3):
            after, last = (axis + 1) % 3, (axis + 2) % 3
            reaction[3 + axis] -= share[end] * ((x[j, after] - centre[after]) * impulse[last]
                                                - (x[j, last] - centre[last]) * impulse[after])


def _hull_crossing(x, first, centre, hull, toward):
    """Segment that runs through the vehicle, or -1. ``toward`` gets the way to the nearest edge of the hull.

    Contact alone cannot free such a piece: it would push the part above the hull up and the part below down."""
    for i in range(first, len(x) - 1):
        ends = np.zeros((2, 3))
        for end in range(2):
            for axis in range(3):
                arm = x[i + end, axis] - centre[axis]
                after, last = (axis + 1) % 3, (axis + 2) % 3
                up = hull[HULL_FORWARD + after] * hull[HULL_RIGHT + last] \
                    - hull[HULL_FORWARD + last] * hull[HULL_RIGHT + after]
                ends[end, 0] += arm * hull[HULL_FORWARD + axis]
                ends[end, 1] += arm * hull[HULL_RIGHT + axis]
                ends[end, 2] += arm * up
        if ends[0, 2] * ends[1, 2] >= 0.0:
            continue
        s = ends[0, 2] / (ends[0, 2] - ends[1, 2])
        along = (1.0 - s) * ends[0, 0] + s * ends[1, 0]
        beside = (1.0 - s) * ends[0, 1] + s * ends[1, 1]
        ahead = hull[HULL_HALF_LENGTH] + HULL_CROSSING * hull[HULL_RADIUS] - abs(along)
        aside = hull[HULL_HALF_WIDTH] + HULL_CROSSING * hull[HULL_RADIUS] - abs(beside)
        if ahead <= 0.0 or aside <= 0.0:
            continue
        row = HULL_RIGHT if aside < ahead else HULL_FORWARD
        sign = math.copysign(1.0, beside if aside < ahead else along)
        for axis in range(3):
            toward[axis] = sign * hull[row + axis]
        return i
    return -1


def _touching_at(x, i, centre, hull):
    """How far along segment ``i`` (0 to 1) it touches the hull's rounding: where it comes closest to the flat core.

    Starts from the middle and drops a perpendicular from the core three times. That is exact beside an edge, where
    the direction of the push depends on the place, and stays near the middle over the flat, where it does not. A push
    at any other place would lean and pull the cable lengthwise."""
    at = 0.5
    length = 0.0
    for axis in range(3):
        length += (x[i + 1, axis] - x[i, axis]) ** 2
    for _ in range(3):
        along = 0.0
        beside = 0.0
        for axis in range(3):
            arm = (1.0 - at) * x[i, axis] + at * x[i + 1, axis] - centre[axis]
            along += arm * hull[HULL_FORWARD + axis]
            beside += arm * hull[HULL_RIGHT + axis]
        along = min(max(along, -hull[HULL_HALF_LENGTH]), hull[HULL_HALF_LENGTH])
        beside = min(max(beside, -hull[HULL_HALF_WIDTH]), hull[HULL_HALF_WIDTH])
        at = 0.0
        for axis in range(3):
            core = centre[axis] + along * hull[HULL_FORWARD + axis] + beside * hull[HULL_RIGHT + axis]
            at += (core - x[i, axis]) * (x[i + 1, axis] - x[i, axis])
        at = min(max(at / max(length, 1e-12), 0.0), 1.0)
    return at


def _own_hull(x, v, ms, ma, h, step, hull, radius, mu_static, mu_kinetic, stribeck_v, regular_v, reaction):
    """Keep the cable outside the vehicle it is attached to; add the push on the vehicle to ``reaction`` (N s, N m s).

    The hull is a flat rectangle with rounded thickness, moving as a rigid body. Points are the nodes near the gland
    and the closest point of each segment between them. Close to the gland the hull thins down to the gland itself, so
    the clamp is never inside the shape. A piece that starts right through the vehicle is led out over its nearest
    edge first."""
    n = len(x) - 1
    centre = np.empty(3)
    for axis in range(3):
        centre[axis] = hull[HULL_CENTRE + axis] + step * h * hull[HULL_VELOCITY + axis]
    p = np.empty(3)
    arm = np.empty(3)
    normal = np.empty(3)
    slip = np.empty(3)
    impulse = np.empty(3)
    out_of = np.empty(3)                # velocity of the point for a unit impulse along the normal
    back = np.empty(3)                  # and along the slip
    share = np.empty(2)
    tangent = np.empty((2, 3))
    first = int(hull[HULL_FIRST_NODE])
    crossing = hull_crossing(x, first, centre, hull, normal)
    if crossing >= 0:
        for end in range(2):
            i = crossing + end
            if i == 0 or i == n:
                continue
            speed = 0.0
            for axis in range(3):
                speed += (v[i, axis] - hull[HULL_VELOCITY + axis]) * normal[axis]
            if speed >= HULL_PUSH_OUT_SPEED:
                continue
            share[end] = 1.0
            share[1 - end] = 0.0
            node_tangent(x, i, tangent[end])
            yield_to(ms, ma, crossing, share, tangent, normal, out_of)
            size = (HULL_PUSH_OUT_SPEED - speed) \
                / (out_of[0] * normal[0] + out_of[1] * normal[1] + out_of[2] * normal[2])
            for axis in range(3):
                impulse[axis] = size * normal[axis]
            press(x, v, ms, ma, crossing, share, tangent, impulse, centre, reaction)
        return
    for point in range(2 * (n - first)):
        i = first + point // 2
        node = point % 2 == 0
        if i == 0 and node:
            continue
        s = 0.0
        if not node:
            s = touching_at(x, i, centre, hull)
            # Not next to a clamped end: the one free node would have to jump to move such a point at all.
            if i + 1 == n:
                s = min(s, 0.5)
            if i == 0:
                s = max(s, 0.5)
        near_gland = 0.0
        along = 0.0
        beside = 0.0
        for axis in range(3):
            p[axis] = (1.0 - s) * x[i, axis] + s * x[i + 1, axis]
            near_gland += (p[axis] - x[n, axis]) ** 2
            arm[axis] = p[axis] - centre[axis]
            along += arm[axis] * hull[HULL_FORWARD + axis]
            beside += arm[axis] * hull[HULL_RIGHT + axis]
        along = min(max(along, -hull[HULL_HALF_LENGTH]), hull[HULL_HALF_LENGTH])
        beside = min(max(beside, -hull[HULL_HALF_WIDTH]), hull[HULL_HALF_WIDTH])
        dist = 0.0
        for axis in range(3):
            normal[axis] = arm[axis] - along * hull[HULL_FORWARD + axis] - beside * hull[HULL_RIGHT + axis]
            dist += normal[axis] ** 2
        dist = math.sqrt(dist)
        size = min(hull[HULL_RADIUS], hull[HULL_GLAND_RADIUS] + 0.5 * math.sqrt(near_gland))
        gap = dist - size - radius
        if gap > hull[HULL_REACH] or dist < 1e-6:
            continue
        for axis in range(3):
            normal[axis] /= dist
        # speed of the point against the hull surface under it
        slip[0] = hull[HULL_VELOCITY] + hull[HULL_SPIN + 1] * arm[2] - hull[HULL_SPIN + 2] * arm[1]
        slip[1] = hull[HULL_VELOCITY + 1] + hull[HULL_SPIN + 2] * arm[0] - hull[HULL_SPIN] * arm[2]
        slip[2] = hull[HULL_VELOCITY + 2] + hull[HULL_SPIN] * arm[1] - hull[HULL_SPIN + 1] * arm[0]
        vn = 0.0
        for axis in range(3):
            slip[axis] = (1.0 - s) * v[i, axis] + s * v[i + 1, axis] - slip[axis]
            vn += slip[axis] * normal[axis]
        allowed = -gap / h if gap > 0.0 else min(-0.1 * gap / h, HULL_PUSH_OUT_SPEED)
        if vn >= allowed:
            continue
        share[0] = 0.0 if i == 0 else 1.0 - s
        share[1] = 0.0 if i + 1 == n else s
        if share[0] + share[1] == 0.0:
            continue
        speed = 0.0
        for axis in range(3):
            slip[axis] -= vn * normal[axis]
            speed += slip[axis] ** 2
        speed = math.sqrt(speed)
        for axis in range(3):
            slip[axis] /= max(speed, 1e-12)
        for end in range(2):
            if share[end] > 0.0:
                node_tangent(x, i + end, tangent[end])
        mu = (mu_kinetic + (mu_static - mu_kinetic) * math.exp(-speed / stribeck_v)) \
            * math.tanh(math.pi * speed / regular_v)
        if node:
            left = 0.0
            right = 0.0
            for axis in range(3):
                left += (x[i, axis] - x[i - 1, axis]) ** 2
                right += (x[i + 1, axis] - x[i, axis]) ** 2
            cosine = 0.0
            for axis in range(3):
                cosine += (x[i, axis] - x[i - 1, axis]) * (x[i + 1, axis] - x[i, axis])
            mu *= corner_friction(cosine / max(math.sqrt(left * right), 1e-12), mu)
        yield_to(ms, ma, i, share, tangent, normal, out_of)
        yield_to(ms, ma, i, share, tangent, slip, back)
        give_n = 0.0
        give_s = 0.0
        mixed = 0.0
        for axis in range(3):
            give_n += out_of[axis] * normal[axis]
            give_s += back[axis] * slip[axis]
            mixed += back[axis] * normal[axis]
        # friction first, then exactly the push that leaves the wanted speed off the hull; a point that does not slide
        # (speed 0) has no direction to rub in, and its give_s is 0 as well
        drag = min(mu * (allowed - vn) / give_n, speed / max(give_s, 1e-12))
        push = max((allowed - vn + drag * mixed) / give_n, 0.0)
        for axis in range(3):
            impulse[axis] = push * normal[axis] - drag * slip[axis]
        press(x, v, ms, ma, i, share, tangent, impulse, centre, reaction)


def _project(x, broken, pt_seg, pt_s, anchor, dist0, normal, radius, most=PROJECT_STEP_M):
    """Positional correction for points still inside a surface, at most ``most`` metres per substep.

    The velocity pass already keeps a point from going deeper. A cable whose nodes follow the contact asks for a
    gradual correction (``tether_mesh.RECOVER_SPEED``): a contact that starts with a cut of a few millimetres would
    otherwise lengthen the path at once and jerk the line."""
    n = len(x) - 1
    for k in range(len(pt_seg)):
        i = pt_seg[k]
        s = pt_s[k]
        dist = dist0[k]
        for axis in range(3):
            dist += ((1.0 - s) * x[i, axis] + s * x[i + 1, axis] - anchor[k, axis]) * normal[k, axis]
        pen = min(radius - dist, most)
        if pen <= 0.0:
            continue
        wa = 1.0 - s
        wb = s
        if i == 0:
            wa = 0.0
        if i + 1 == n and not broken:
            wb = 0.0
        wsum = wa * wa + wb * wb
        if wsum < 1e-12:
            continue
        lam = pen / wsum
        for axis in range(3):
            x[i, axis] += wa * lam * normal[k, axis]
            x[i + 1, axis] += wb * lam * normal[k, axis]


def _solve_planes(x, v, x0, velocity, inverse, broken, seg, s, gap, normal, h, step,
                  mu_static, mu_kinetic, stribeck_v, regular_v, settling, chafe):
    """Cable against a moving hull (``vessel_contact``): sequential unilateral impulses in the hull frame."""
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


def _batch_resume(x, v, water, water_accel, l0, ms, ma, lw, spool, gland, gland_vel, broken, h, ea, c_int,
                  diameter, cd_normal, cd_tangent, wet_n_per_m, rho, cap, reel,
                  pin_seg, pin_s, pin_target, pin_k, pin_c, pin_cap, pin_force, tension,
                  substeps, pt_seg, pt_s, anchor, dist0, normal, pt_hard, travel, radius,
                  mu_static, mu_kinetic, stribeck_v, regular_v, chafe, rov_force, peaks, start_step, pin_peak,
                  ei, on_gland, spool_velocity, spool_sum, moving, loads, boat, settling, gain, held, own_hull_data,
                  reaction, most, column):
    """Run until a contact pass needs the caller; return the pending substep, or substeps when done.

    ``boat``: contact planes of a nearby moving hull (``vessel_contact``), applied at every substep.
    The caller refreshes expired planes and finishes the contact pass, then resumes without
    replaying forces or resetting the accumulated force, tension and pin peaks.
    """
    n = len(x) - 1
    boat_x, boat_velocity, boat_inverse, boat_seg, boat_s, boat_gap, boat_normal = boat
    node = np.empty((NODE_ROWS, n + 1))
    w = np.empty((WORK_ROWS, n + 1))
    root_bend = np.zeros(3)
    gland_bend = np.zeros(3)
    prepare(ms, ma, lw, loads, gain, diameter, cd_normal, cd_tangent, wet_n_per_m, rho, h, node)
    for step in range(start_step, substeps):
        # Mirrored in Tether._run_loop. Keep absolute substep indices across contact refreshes.
        # The implicit solve predicts h * relative velocity, so moving ends start the substep where they are.
        index = step if moving else step + 1
        for axis in range(3):
            end = gland[axis] + gland_vel[axis] * h * index
            if on_gland:
                # The second piece has a moving root and no reel: from the gland out to the loose end.
                x[0, axis] = end
                v[0, axis] = gland_vel[axis]
            else:
                x[0, axis] = spool[axis]
                v[0, axis] = 0.0
                if moving:
                    x[0, axis] = spool[axis] + spool_velocity[axis] * h * step
                    v[0, axis] = spool_velocity[axis]
            if not broken:
                x[n, axis] = end
                v[n, axis] = gland_vel[axis]
        substep(x, v, water, water_accel, l0, lw, node, w, broken, h, ea, c_int, cap, reel,
                pin_seg, pin_s, pin_target, pin_k, pin_c, pin_cap, pin_force, tension, ei, root_bend, gland_bend,
                column)
        if moving and not on_gland:
            for axis in range(3):
                x[0, axis] = spool[axis] + spool_velocity[axis] * h * (step + 1)
                if not broken:
                    x[n, axis] = gland[axis] + gland_vel[axis] * h * (step + 1)
        for axis in range(3):
            if on_gland:
                rov_force[axis] += (tension[0] * w[W_UX + axis, 0] - root_bend[axis]) / substeps
                continue
            spool_sum[axis] += tension[0] * w[W_UX + axis, 0] - root_bend[axis]
            if not broken:
                rov_force[axis] += (gland_bend[axis] - tension[n - 1] * w[W_UX + axis, n - 1]) / substeps
        for k in range(len(pin_seg)):
            pin_peak[k] = max(pin_peak[k], pin_force[k])
        for i in range(n):
            if tension[i] > peaks[0]:
                peaks[0] = tension[i]
                if len(peaks) > 2:
                    peaks[2] = i
        peaks[1] = max(peaks[1], tension[0 if on_gland else n - 1])
        if not contact_valid(x, pt_seg, pt_s, anchor, travel):
            return step
        contact_velocity(x, v, ms, ma, broken, h, pt_seg, pt_s, anchor, dist0, normal, pt_hard, radius,
                         mu_static, mu_kinetic, stribeck_v, regular_v, chafe)
        if len(boat_seg):
            solve_planes(x, v, boat_x, boat_velocity, boat_inverse, broken, boat_seg, boat_s, boat_gap, boat_normal,
                         h, step, mu_static, mu_kinetic, stribeck_v, regular_v, settling, chafe)
        if len(own_hull_data):
            own_hull(x, v, ms, ma, h, step, own_hull_data, 0.5 * diameter, mu_static, mu_kinetic, stribeck_v,
                     regular_v, reaction)
        integrate(x, v, h, broken, held, l0, chafe)
        project(x, broken, pt_seg, pt_s, anchor, dist0, normal, radius, most)
    for k in range(len(pin_seg)):
        pin_force[k] = pin_peak[k]
    return substeps


# The scalar loops below are the plain Python functions until Numba compiles them. ``move_held``, ``own_hull`` and
# ``solve_planes`` stay callable without Numba because the NumPy path runs the same source.
prepare = _prepare
shape = _shape
fluid_forces = _fluid_forces
bending = _bending
columns = _columns
push_columns = _push_columns
pin_forces = _pin_forces
axial_solve = _axial_solve
substep = _substep
move_held = _move_held
node_tangent = _node_tangent
yield_to = _yield_to
press = _press
touching_at = _touching_at
hull_crossing = _hull_crossing
own_hull = _own_hull
corner_friction = _corner_friction
solve_planes = _solve_planes
if njit is not None:
    corner_friction = njit(cache=True)(_corner_friction)
    prepare = njit(cache=True)(_prepare)
    shape = njit(cache=True)(_shape)
    fluid_forces = njit(cache=True)(_fluid_forces)
    bending = njit(cache=True)(_bending)
    columns = njit(cache=True)(_columns)
    push_columns = njit(cache=True)(_push_columns)
    pin_forces = njit(cache=True)(_pin_forces)
    axial_solve = njit(cache=True)(_axial_solve)
    substep = njit(cache=True)(_substep)
    move_held = njit(cache=True)(_move_held)
    node_tangent = njit(cache=True)(_node_tangent)
    yield_to = njit(cache=True)(_yield_to)
    press = njit(cache=True)(_press)
    touching_at = njit(cache=True)(_touching_at)
    hull_crossing = njit(cache=True)(_hull_crossing)
    own_hull = njit(cache=True)(_own_hull)
    solve_planes = njit(cache=True)(_solve_planes)
    advance = njit(cache=True)(_advance)
    contact_valid = njit(cache=True)(_contact_valid)
    contact_velocity = njit(cache=True)(_contact_velocity)
    integrate = njit(cache=True)(_integrate)
    project = njit(cache=True)(_project)
    advance_batch = advance_batch_resume = njit(cache=True)(_batch_resume)
else:
    advance = None
    contact_valid = None
    contact_velocity = None
    integrate = None
    project = None
    advance_batch = None
    advance_batch_resume = None


FAST_REQUIREMENTS = "requirements-fast.txt"


def compiled_available():
    """True when the numba-compiled tether path is importable in this interpreter."""
    return advance_batch is not None


def solver_status_line(compiled=None):
    """One startup line naming the active tether path and how to enable the fast one."""
    if compiled is None:
        compiled = compiled_available()
    if compiled:
        return "[qysim] tether solver: compiled (numba) - fast path active"
    return ("[qysim] tether solver: NumPy fallback - same physics but slower; rooms with several vehicles "
            f"may run below real time. Enable the compiled path with: pip install -r {FAST_REQUIREMENTS}")
