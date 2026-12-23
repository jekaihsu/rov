"""Compiled signed-distance and sphere-trace kernels for obstacles and the seabed.

``world.py`` and ``sensors.py`` keep the NumPy formulas as the reference. These loops repeat
that arithmetic point by point so a ray march does not pay a Python call per obstacle. Numba is
optional. Fast-math is off. A lower-bound reject skips an obstacle only when its signed distance
cannot be strictly closer than the best surface already found, which is the same rule as the
NumPy broad phase.
"""
import math

import numpy as np

try:
    from numba import njit
except ImportError:
    njit = None


def _sign(value):
    if value > 0.0:
        return 1.0
    if value < 0.0:
        return -1.0
    return 0.0


def _clip(value, lo, hi):
    if value < lo:
        return lo
    if value > hi:
        return hi
    return value


def _hull_terms(z, length, draft, rake, bilge, bow, stern, aperture, counter, fair):
    half = 0.5 * length
    fwd_mid = half - bow
    aft_mid = -half + stern
    fwd_end = half - rake * _clip(z / draft, 0.0, 1.0)
    span = _clip((z - counter) / fair, 0.0, 1.0)
    aft_end = -half + aperture * span * span * (3.0 - 2.0 * span)
    rb = bilge
    s = _clip(z - (draft - rb), 0.0, rb)
    inset = rb - math.sqrt(max(rb * rb - s * s, 0.0))
    bow_span = fwd_end - fwd_mid
    if bow_span < 1e-6:
        bow_span = 1e-6
    aft_span = aft_mid - aft_end
    if aft_span < 1e-6:
        aft_span = 1e-6
    return fwd_end, bow_span, aft_span, aft_end, inset, fwd_mid, aft_mid


def _half_breadth(x, fwd_end, bow_span, aft_span, inset, beam, fwd_mid, aft_mid):
    if fwd_end < -1e300:
        return 0.0
    u_bow = _clip((x - fwd_mid) / bow_span, 0.0, 1.0)
    u_aft = _clip((aft_mid - x) / aft_span, 0.0, 1.0)
    width = (1.0 - u_bow * u_bow) * (1.0 - u_aft * u_aft)
    return width * beam * 0.5 - inset


def _hull_local(x, y, z, length, beam, draft, top, bilge, bow, stern, rake, aperture, counter, fair):
    fwd_end, bow_span, aft_span, aft_end, inset, fwd_mid, aft_mid = _hull_terms(
        z, length, draft, rake, bilge, bow, stern, aperture, counter, fair)
    hb = _half_breadth(x, fwd_end, bow_span, aft_span, inset, beam, fwd_mid, aft_mid)
    e = 0.05
    hb_hi = _half_breadth(x + e, fwd_end, bow_span, aft_span, inset, beam, fwd_mid, aft_mid)
    hb_lo = _half_breadth(x - e, fwd_end, bow_span, aft_span, inset, beam, fwd_mid, aft_mid)
    hx = (hb_hi - hb_lo) / (2.0 * e)
    plus = _hull_terms(z + e, length, draft, rake, bilge, bow, stern, aperture, counter, fair)
    minus = _hull_terms(z - e, length, draft, rake, bilge, bow, stern, aperture, counter, fair)
    hb_up = _half_breadth(x, plus[0], plus[1], plus[2], plus[4], beam, plus[5], plus[6])
    hb_down = _half_breadth(x, minus[0], minus[1], minus[2], minus[4], beam, minus[5], minus[6])
    hz = (hb_up - hb_down) / (2.0 * e)
    slope = math.sqrt(1.0 + hx * hx + hz * hz)
    if slope > 6.0:
        slope = 6.0
    side = (abs(y) - hb) / slope
    dist = side
    if z - draft > dist:
        dist = z - draft
    if top - z > dist:
        dist = top - z
    if x - fwd_end > dist:
        dist = x - fwd_end
    if aft_end - x > dist:
        dist = aft_end - x
    return dist


def _field_lookup(field, lo0, lo1, lo2, spacing, x, y, z):
    n0, n1, n2 = field.shape[0], field.shape[1], field.shape[2]
    g0 = _clip((x - lo0) / spacing, 0.0, n0 - 1.000001)
    g1 = _clip((y - lo1) / spacing, 0.0, n1 - 1.000001)
    g2 = _clip((z - lo2) / spacing, 0.0, n2 - 1.000001)
    i0 = math.floor(g0)
    i1 = math.floor(g1)
    i2 = math.floor(g2)
    f0 = g0 - i0
    f1 = g1 - i1
    f2 = g2 - i2
    ix = int(i0)
    iy = int(i1)
    iz = int(i2)
    c00 = float(field[ix, iy, iz]) * (1.0 - f0) + float(field[ix + 1, iy, iz]) * f0
    c10 = float(field[ix, iy + 1, iz]) * (1.0 - f0) + float(field[ix + 1, iy + 1, iz]) * f0
    c01 = float(field[ix, iy, iz + 1]) * (1.0 - f0) + float(field[ix + 1, iy, iz + 1]) * f0
    c11 = float(field[ix, iy + 1, iz + 1]) * (1.0 - f0) + float(field[ix + 1, iy + 1, iz + 1]) * f0
    value = (c00 * (1.0 - f1) + c10 * f1) * (1.0 - f2) + (c01 * (1.0 - f1) + c11 * f1) * f2
    hi0 = lo0 + spacing * (n0 - 1)
    hi1 = lo1 + spacing * (n1 - 1)
    hi2 = lo2 + spacing * (n2 - 1)
    gx = lo0 - x
    if gx < 0.0:
        gx = 0.0
    ox = x - hi0
    if ox > 0.0:
        gx += ox
    gy = lo1 - y
    if gy < 0.0:
        gy = 0.0
    oy = y - hi1
    if oy > 0.0:
        gy += oy
    gz = lo2 - z
    if gz < 0.0:
        gz = 0.0
    oz = z - hi2
    if oz > 0.0:
        gz += oz
    return value + math.sqrt(gx * gx + gy * gy + gz * gz)


def _box_local(px, py, pz, hx, hy, hz):
    qx = abs(px) - hx
    qy = abs(py) - hy
    qz = abs(pz) - hz
    ox = qx if qx > 0.0 else 0.0
    oy = qy if qy > 0.0 else 0.0
    oz = qz if qz > 0.0 else 0.0
    length = math.sqrt(ox * ox + oy * oy + oz * oz)
    qmax = qx
    if qy > qmax:
        qmax = qy
    if qz > qmax:
        qmax = qz
    inside = qmax if qmax < 0.0 else 0.0
    dist = length + inside
    if length <= 0.0:
        axis = 0
        peak = qx
        if qy > peak:
            axis = 1
            peak = qy
        if qz > peak:
            axis = 2
        component = px if axis == 0 else py if axis == 1 else pz
        sgn = _sign(component)
        nx = 0.0
        ny = 0.0
        nz = 0.0
        outward = 1.0 if sgn == 0.0 else sgn
        if axis == 0:
            nx = outward
        elif axis == 1:
            ny = outward
        else:
            nz = outward
        return dist, nx, ny, nz
    denom = length if length > 1e-12 else 1e-12
    return dist, _sign(px) * ox / denom, _sign(py) * oy / denom, _sign(pz) * oz / denom


def _gap(x, y, z, lo0, lo1, lo2, hi0, hi1, hi2):
    gx = lo0 - x
    if gx < 0.0:
        gx = 0.0
    ox = x - hi0
    if ox > 0.0:
        gx += ox
    gy = lo1 - y
    if gy < 0.0:
        gy = 0.0
    oy = y - hi1
    if oy > 0.0:
        gy += oy
    gz = lo2 - z
    if gz < 0.0:
        gz = 0.0
    oz = z - hi2
    if oz > 0.0:
        gz += oz
    return math.sqrt(gx * gx + gy * gy + gz * gz)


def _scene_sdf(points, include_seabed, mask, seabed, terrain_on, origin_x, origin_y, spacing, depths,
                cyl_a, cyl_ab, cyl_den, cyl_r, cyl_lo, cyl_hi, cyl_index,
                box_c, box_h, box_r, box_lo, box_hi, box_index,
                wall_p, wall_n, wall_t, wall_width, wall_top, wall_index,
                field, field_lo, field_h, field_origin, field_rot, field_thick, field_lo_w, field_hi_w, field_index,
                field_on, hull_c, hull_r, hull_hp, hull_lo, hull_hi, hull_index, hull_on,
                other_kind, other_slot):
    count = points.shape[0]
    dist = np.empty(count)
    normal = np.empty((count, 3))
    index = np.empty(count, np.int64)
    for p in range(count):
        x = points[p, 0]
        y = points[p, 1]
        z = points[p, 2]
        if include_seabed == 0:
            best = 1e9
            nx = 0.0
            ny = 0.0
            nz = -1.0
        elif terrain_on == 0:
            best = seabed - z
            nx = 0.0
            ny = 0.0
            nz = -1.0
        else:
            gx = _clip((x - origin_x) / spacing, 0.0, 39.999999)
            gy = _clip((y - origin_y) / spacing, 0.0, 39.999999)
            ix = int(math.floor(gx))
            iy = int(math.floor(gy))
            a = gx - ix
            b = gy - iy
            d00 = float(depths[ix, iy])
            d10 = float(depths[ix + 1, iy])
            d01 = float(depths[ix, iy + 1])
            d11 = float(depths[ix + 1, iy + 1])
            depth = (1.0 - a) * (1.0 - b) * d00 + a * (1.0 - b) * d10
            depth += (1.0 - a) * b * d01 + a * b * d11
            dn = ((1.0 - b) * (d10 - d00) + b * (d11 - d01)) / spacing
            de = ((1.0 - a) * (d01 - d00) + a * (d11 - d10)) / spacing
            nrm = math.sqrt(dn * dn + de * de + 1.0)
            nx = dn / nrm
            ny = de / nrm
            nz = -1.0 / nrm
            best = (depth - z) * -nz
        chosen = np.int64(-1)
        cyl_best = best
        cyl_nx = nx
        cyl_ny = ny
        cyl_nz = nz
        cyl_at = chosen
        for c in range(cyl_a.shape[0]):
            slot = cyl_index[c]
            if mask[slot] == 0:
                continue
            gap = _gap(x, y, z, cyl_lo[c, 0], cyl_lo[c, 1], cyl_lo[c, 2], cyl_hi[c, 0], cyl_hi[c, 1], cyl_hi[c, 2])
            if gap > cyl_best:
                continue
            rx = x - cyl_a[c, 0]
            ry = y - cyl_a[c, 1]
            rz = z - cyl_a[c, 2]
            proj = (rx * cyl_ab[c, 0] + ry * cyl_ab[c, 1] + rz * cyl_ab[c, 2]) / cyl_den[c]
            proj = _clip(proj, 0.0, 1.0)
            dx = rx - proj * cyl_ab[c, 0]
            dy = ry - proj * cyl_ab[c, 1]
            dz = rz - proj * cyl_ab[c, 2]
            length = math.sqrt(dx * dx + dy * dy + dz * dz)
            surface = length - cyl_r[c]
            if surface < cyl_best:
                cyl_best = surface
                if length < 1e-9:
                    cyl_nx = 1.0
                    cyl_ny = 0.0
                    cyl_nz = 0.0
                else:
                    cyl_nx = dx / length
                    cyl_ny = dy / length
                    cyl_nz = dz / length
                cyl_at = slot
        if cyl_best < best:
            best = cyl_best
            nx = cyl_nx
            ny = cyl_ny
            nz = cyl_nz
            chosen = cyl_at
        for item in range(other_kind.shape[0]):
            kind = other_kind[item]
            row = other_slot[item]
            if kind == 0:
                slot = box_index[row]
                if mask[slot] == 0:
                    continue
                gap = _gap(x, y, z, box_lo[row, 0], box_lo[row, 1], box_lo[row, 2],
                           box_hi[row, 0], box_hi[row, 1], box_hi[row, 2])
                if gap > best:
                    continue
                dx = x - box_c[row, 0]
                dy = y - box_c[row, 1]
                dz = z - box_c[row, 2]
                px = dx * box_r[row, 0, 0] + dy * box_r[row, 1, 0] + dz * box_r[row, 2, 0]
                py = dx * box_r[row, 0, 1] + dy * box_r[row, 1, 1] + dz * box_r[row, 2, 1]
                pz = dx * box_r[row, 0, 2] + dy * box_r[row, 1, 2] + dz * box_r[row, 2, 2]
                surface, lx, ly, lz = _box_local(px, py, pz, box_h[row, 0], box_h[row, 1], box_h[row, 2])
                if surface < best:
                    best = surface
                    nx = lx * box_r[row, 0, 0] + ly * box_r[row, 0, 1] + lz * box_r[row, 0, 2]
                    ny = lx * box_r[row, 1, 0] + ly * box_r[row, 1, 1] + lz * box_r[row, 1, 2]
                    nz = lx * box_r[row, 2, 0] + ly * box_r[row, 2, 1] + lz * box_r[row, 2, 2]
                    chosen = slot
            elif kind == 1:
                slot = wall_index[row]
                if mask[slot] == 0:
                    continue
                rx = x - wall_p[row, 0]
                ry = y - wall_p[row, 1]
                rz = z - wall_p[row, 2]
                signed = rx * wall_n[row, 0] + ry * wall_n[row, 1] + rz * wall_n[row, 2]
                along = rx * wall_t[row, 0] + ry * wall_t[row, 1] + rz * wall_t[row, 2]
                if abs(along) > wall_width[row] * 0.5 or z < wall_top[row]:
                    surface = 1e3
                else:
                    surface = signed
                if surface < best:
                    best = surface
                    nx = wall_n[row, 0]
                    ny = wall_n[row, 1]
                    nz = wall_n[row, 2]
                    chosen = slot
            elif kind == 2 and field_on != 0 and mask[field_index] != 0:
                gap = _gap(x, y, z, field_lo_w[0], field_lo_w[1], field_lo_w[2],
                           field_hi_w[0], field_hi_w[1], field_hi_w[2])
                if gap - field_thick <= best:
                    dx = x - field_origin[0]
                    dy = y - field_origin[1]
                    dz = z - field_origin[2]
                    lx = dx * field_rot[0, 0] + dy * field_rot[1, 0] + dz * field_rot[2, 0]
                    ly = dx * field_rot[0, 1] + dy * field_rot[1, 1] + dz * field_rot[2, 1]
                    lz = dx * field_rot[0, 2] + dy * field_rot[1, 2] + dz * field_rot[2, 2]
                    looked = _field_lookup(field, field_lo[0], field_lo[1], field_lo[2], field_h, lx, ly, lz)
                    surface = looked - field_thick
                    if surface < 0.5:
                        step = 0.5 * field_h
                        gx = _field_lookup(field, field_lo[0], field_lo[1], field_lo[2], field_h, lx + step, ly, lz)
                        gx -= _field_lookup(field, field_lo[0], field_lo[1], field_lo[2], field_h, lx - step, ly, lz)
                        gy = _field_lookup(field, field_lo[0], field_lo[1], field_lo[2], field_h, lx, ly + step, lz)
                        gy -= _field_lookup(field, field_lo[0], field_lo[1], field_lo[2], field_h, lx, ly - step, lz)
                        gz = _field_lookup(field, field_lo[0], field_lo[1], field_lo[2], field_h, lx, ly, lz + step)
                        gz -= _field_lookup(field, field_lo[0], field_lo[1], field_lo[2], field_h, lx, ly, lz - step)
                        nrm = math.sqrt(gx * gx + gy * gy + gz * gz)
                        if nrm < 1e-9:
                            nrm = 1e-9
                        lx_n = gx / nrm
                        ly_n = gy / nrm
                        lz_n = gz / nrm
                    else:
                        lx_n = 0.0
                        ly_n = 0.0
                        lz_n = 1.0
                    if surface < best:
                        best = surface
                        nx = lx_n * field_rot[0, 0] + ly_n * field_rot[0, 1] + lz_n * field_rot[0, 2]
                        ny = lx_n * field_rot[1, 0] + ly_n * field_rot[1, 1] + lz_n * field_rot[1, 2]
                        nz = lx_n * field_rot[2, 0] + ly_n * field_rot[2, 1] + lz_n * field_rot[2, 2]
                        chosen = field_index
            elif kind == 3 and hull_on != 0 and mask[hull_index] != 0:
                dx = x - hull_c[0]
                dy = y - hull_c[1]
                dz = z - hull_c[2]
                lx = dx * hull_r[0, 0] + dy * hull_r[1, 0] + dz * hull_r[2, 0]
                ly = dx * hull_r[0, 1] + dy * hull_r[1, 1] + dz * hull_r[2, 1]
                lz = dx * hull_r[0, 2] + dy * hull_r[1, 2] + dz * hull_r[2, 2]
                surface = _hull_local(
                    lx, ly, lz, hull_hp[0], hull_hp[1], hull_hp[2], hull_hp[3], hull_hp[4], hull_hp[5],
                    hull_hp[6], hull_hp[7], hull_hp[8], hull_hp[9], hull_hp[10])
                if surface < 0.6:
                    step = 0.02
                    gx = _hull_local(
                        lx + step, ly, lz, hull_hp[0], hull_hp[1], hull_hp[2], hull_hp[3], hull_hp[4],
                        hull_hp[5], hull_hp[6], hull_hp[7], hull_hp[8], hull_hp[9], hull_hp[10])
                    gx -= _hull_local(
                        lx - step, ly, lz, hull_hp[0], hull_hp[1], hull_hp[2], hull_hp[3], hull_hp[4],
                        hull_hp[5], hull_hp[6], hull_hp[7], hull_hp[8], hull_hp[9], hull_hp[10])
                    gy = _hull_local(
                        lx, ly + step, lz, hull_hp[0], hull_hp[1], hull_hp[2], hull_hp[3], hull_hp[4],
                        hull_hp[5], hull_hp[6], hull_hp[7], hull_hp[8], hull_hp[9], hull_hp[10])
                    gy -= _hull_local(
                        lx, ly - step, lz, hull_hp[0], hull_hp[1], hull_hp[2], hull_hp[3], hull_hp[4],
                        hull_hp[5], hull_hp[6], hull_hp[7], hull_hp[8], hull_hp[9], hull_hp[10])
                    gz = _hull_local(
                        lx, ly, lz + step, hull_hp[0], hull_hp[1], hull_hp[2], hull_hp[3], hull_hp[4],
                        hull_hp[5], hull_hp[6], hull_hp[7], hull_hp[8], hull_hp[9], hull_hp[10])
                    gz -= _hull_local(
                        lx, ly, lz - step, hull_hp[0], hull_hp[1], hull_hp[2], hull_hp[3], hull_hp[4],
                        hull_hp[5], hull_hp[6], hull_hp[7], hull_hp[8], hull_hp[9], hull_hp[10])
                    nrm = math.sqrt(gx * gx + gy * gy + gz * gz)
                    if nrm < 1e-9:
                        nrm = 1e-9
                    lx_n = gx / nrm
                    ly_n = gy / nrm
                    lz_n = gz / nrm
                else:
                    lx_n = 0.0
                    ly_n = 0.0
                    lz_n = -1.0
                if surface < best:
                    best = surface
                    nx = lx_n * hull_r[0, 0] + ly_n * hull_r[0, 1] + lz_n * hull_r[0, 2]
                    ny = lx_n * hull_r[1, 0] + ly_n * hull_r[1, 1] + lz_n * hull_r[1, 2]
                    nz = lx_n * hull_r[2, 0] + ly_n * hull_r[2, 1] + lz_n * hull_r[2, 2]
                    chosen = hull_index
        dist[p] = best
        normal[p, 0] = nx
        normal[p, 1] = ny
        normal[p, 2] = nz
        index[p] = chosen
    return dist, normal, index


def _raycast(origins, directions, max_range, mask, seabed, terrain_on, origin_x, origin_y, spacing, depths,
             cyl_a, cyl_ab, cyl_den, cyl_r, cyl_lo, cyl_hi, cyl_index,
             box_c, box_h, box_r, box_lo, box_hi, box_index,
             wall_p, wall_n, wall_t, wall_width, wall_top, wall_index,
             field, field_lo, field_h, field_origin, field_rot, field_thick, field_lo_w, field_hi_w, field_index,
             field_on, hull_c, hull_r, hull_hp, hull_lo, hull_hi, hull_index, hull_on,
             other_kind, other_slot):
    count = origins.shape[0]
    direction = np.empty((count, 3))
    for i in range(count):
        norm = math.sqrt(directions[i, 0] ** 2 + directions[i, 1] ** 2 + directions[i, 2] ** 2)
        direction[i, 0] = directions[i, 0] / norm
        direction[i, 1] = directions[i, 1] / norm
        direction[i, 2] = directions[i, 2] / norm
    travel = np.zeros(count)
    hit = np.zeros(count, np.bool_)
    done = np.zeros(count, np.bool_)
    points = np.empty((count, 3))
    with_seabed = np.int64(1)       # a plain 1 would compile the whole of _scene_sdf a second time
    for _step in range(128):
        active = 0
        for i in range(count):
            if done[i]:
                continue
            active = 1
            points[i, 0] = origins[i, 0] + direction[i, 0] * travel[i]
            points[i, 1] = origins[i, 1] + direction[i, 1] * travel[i]
            points[i, 2] = origins[i, 2] + direction[i, 2] * travel[i]
        if active == 0:
            break
        dist, _normal, _index = _scene_sdf(
            points, with_seabed, mask, seabed, terrain_on, origin_x, origin_y, spacing, depths,
            cyl_a, cyl_ab, cyl_den, cyl_r, cyl_lo, cyl_hi, cyl_index,
            box_c, box_h, box_r, box_lo, box_hi, box_index,
            wall_p, wall_n, wall_t, wall_width, wall_top, wall_index,
            field, field_lo, field_h, field_origin, field_rot, field_thick, field_lo_w, field_hi_w, field_index,
            field_on, hull_c, hull_r, hull_hp, hull_lo, hull_hi, hull_index, hull_on,
            other_kind, other_slot)
        for i in range(count):
            if done[i]:
                continue
            if dist[i] < 0.02:
                hit[i] = True
                done[i] = True
            else:
                step = 0.05
                scaled = 0.03 * travel[i]
                if scaled > step:
                    step = scaled
                if dist[i] > step:
                    step = dist[i]
                travel[i] += step
                if travel[i] >= max_range[i]:
                    done[i] = True
    for i in range(count):
        if travel[i] > max_range[i]:
            travel[i] = max_range[i]
        points[i, 0] = origins[i, 0] + direction[i, 0] * travel[i]
        points[i, 1] = origins[i, 1] + direction[i, 1] * travel[i]
        points[i, 2] = origins[i, 2] + direction[i, 2] * travel[i]
    _dist, normal, index = _scene_sdf(
        points, with_seabed, mask, seabed, terrain_on, origin_x, origin_y, spacing, depths,
        cyl_a, cyl_ab, cyl_den, cyl_r, cyl_lo, cyl_hi, cyl_index,
        box_c, box_h, box_r, box_lo, box_hi, box_index,
        wall_p, wall_n, wall_t, wall_width, wall_top, wall_index,
        field, field_lo, field_h, field_origin, field_rot, field_thick, field_lo_w, field_hi_w, field_index,
        field_on, hull_c, hull_r, hull_hp, hull_lo, hull_hi, hull_index, hull_on,
        other_kind, other_slot)
    return travel, hit, normal, index


if njit is not None:
    _sign = njit(cache=True)(_sign)
    _clip = njit(cache=True)(_clip)
    _hull_terms = njit(cache=True)(_hull_terms)
    _half_breadth = njit(cache=True)(_half_breadth)
    _hull_local = njit(cache=True)(_hull_local)
    _field_lookup = njit(cache=True)(_field_lookup)
    _box_local = njit(cache=True)(_box_local)
    _gap = njit(cache=True)(_gap)
    _scene_sdf = njit(cache=True)(_scene_sdf)
    _raycast = njit(cache=True)(_raycast)


def _terrain_sample(xy, origin_x, origin_y, spacing, depths):
    """Bilinear seabed depth and normal. Same arithmetic as ``SeabedTerrain.sample_many``."""
    count = xy.shape[0]
    depth_out = np.empty(count)
    normal = np.empty((count, 3))
    limit = depths.shape[0] - 1.000001
    for i in range(count):
        gx = (xy[i, 0] - origin_x) / spacing
        gy = (xy[i, 1] - origin_y) / spacing
        if gx < 0.0:
            gx = 0.0
        elif gx > limit:
            gx = limit
        if gy < 0.0:
            gy = 0.0
        elif gy > limit:
            gy = limit
        ix = int(math.floor(gx))
        iy = int(math.floor(gy))
        a = gx - ix
        b = gy - iy
        d00 = float(depths[ix, iy])
        d10 = float(depths[ix + 1, iy])
        d01 = float(depths[ix, iy + 1])
        d11 = float(depths[ix + 1, iy + 1])
        depth = (1.0 - a) * (1.0 - b) * d00 + a * (1.0 - b) * d10
        depth += (1.0 - a) * b * d01 + a * b * d11
        dn = ((1.0 - b) * (d10 - d00) + b * (d11 - d01)) / spacing
        de = ((1.0 - a) * (d01 - d00) + a * (d11 - d10)) / spacing
        nrm = math.sqrt(dn * dn + de * de + 1.0)
        depth_out[i] = depth
        normal[i, 0] = dn / nrm
        normal[i, 1] = de / nrm
        normal[i, 2] = -1.0 / nrm
    return depth_out, normal


if njit is not None:
    _terrain_sample = njit(cache=True)(_terrain_sample)


def terrain_sample(xy, origin_x, origin_y, spacing, depths):
    """Compiled terrain sample, or None when Numba is absent."""
    if njit is None:
        return None
    return _terrain_sample(xy, origin_x, origin_y, spacing, depths)


def available():
    """True when the compiled kernels were built."""
    return njit is not None


class SceneGeom:
    """Packed obstacle arrays for one world. Rebuilt when the obstacle list is replaced."""

    def __init__(self, obstacles, terrain, seabed):
        self.ok = False
        self.seabed = float(seabed)
        self.terrain_on = 0
        self.origin_x = 0.0
        self.origin_y = 0.0
        self.spacing = 1.0
        self.depths = np.zeros((41, 41))
        if terrain is not None and terrain.relief:
            self.terrain_on = 1
            self.origin_x = float(terrain.origin[0])
            self.origin_y = float(terrain.origin[1])
            self.spacing = float(terrain.spacing)
            self.depths = np.ascontiguousarray(terrain.depths, dtype=np.float64)
        cylinders = []
        boxes = []
        walls = []
        field = None
        hull = None
        other_kind = []
        other_slot = []
        from .world import Box, Cylinder, FieldMesh, ShipHull, Wall
        for index, obstacle in enumerate(obstacles):
            if isinstance(obstacle, Cylinder):
                cylinders.append((index, obstacle))
            elif type(obstacle) is Box:
                other_kind.append(0)
                other_slot.append(len(boxes))
                boxes.append((index, obstacle))
            elif isinstance(obstacle, Wall):
                other_kind.append(1)
                other_slot.append(len(walls))
                walls.append((index, obstacle))
            elif isinstance(obstacle, FieldMesh):
                if field is not None:
                    return
                other_kind.append(2)
                other_slot.append(0)
                field = (index, obstacle)
            elif isinstance(obstacle, ShipHull):
                if hull is not None:
                    return
                other_kind.append(3)
                other_slot.append(0)
                hull = (index, obstacle)
            else:
                return
        self.other_kind = np.asarray(other_kind, dtype=np.int64)
        self.other_slot = np.asarray(other_slot, dtype=np.int64)
        self._pack_cylinders(cylinders)
        self._pack_boxes(boxes)
        self._pack_walls(walls)
        self._pack_field(field)
        self._pack_hull(hull)
        self.mask_all = np.ones(len(obstacles), np.uint8)
        self.ok = True

    def _pack_cylinders(self, cylinders):
        count = len(cylinders)
        self.cyl_a = np.zeros((count, 3))
        self.cyl_ab = np.zeros((count, 3))
        self.cyl_den = np.ones(count)
        self.cyl_r = np.zeros(count)
        self.cyl_lo = np.zeros((count, 3))
        self.cyl_hi = np.zeros((count, 3))
        self.cyl_index = np.zeros(count, np.int64)
        for row, (index, obstacle) in enumerate(cylinders):
            start = np.asarray(obstacle.p0, dtype=np.float64)
            end = np.asarray(obstacle.p1, dtype=np.float64)
            span = end - start
            self.cyl_a[row] = start
            self.cyl_ab[row] = span
            self.cyl_den[row] = max(float(np.dot(span, span)), 1e-12)
            self.cyl_r[row] = float(obstacle.radius)
            radius = float(obstacle.radius)
            self.cyl_lo[row] = np.minimum(start, end) - radius
            self.cyl_hi[row] = np.maximum(start, end) + radius
            self.cyl_index[row] = index

    def _pack_boxes(self, boxes):
        count = len(boxes)
        self.box_c = np.zeros((count, 3))
        self.box_h = np.zeros((count, 3))
        self.box_r = np.zeros((count, 3, 3))
        self.box_lo = np.zeros((count, 3))
        self.box_hi = np.zeros((count, 3))
        self.box_index = np.zeros(count, np.int64)
        for row, (index, obstacle) in enumerate(boxes):
            centre = np.asarray(obstacle.center, dtype=np.float64)
            half = np.asarray(obstacle.half, dtype=np.float64)
            rotation = obstacle._rot()
            reach = float(np.linalg.norm(half))
            self.box_c[row] = centre
            self.box_h[row] = half
            self.box_r[row] = rotation
            self.box_lo[row] = centre - reach
            self.box_hi[row] = centre + reach
            self.box_index[row] = index

    def _pack_walls(self, walls):
        count = len(walls)
        self.wall_p = np.zeros((count, 3))
        self.wall_n = np.zeros((count, 3))
        self.wall_t = np.zeros((count, 3))
        self.wall_width = np.zeros(count)
        self.wall_top = np.zeros(count)
        self.wall_index = np.zeros(count, np.int64)
        for row, (index, obstacle) in enumerate(walls):
            angle = math.radians(obstacle.normal_deg)
            normal = np.array([math.cos(angle), math.sin(angle), 0.0])
            self.wall_p[row] = np.asarray(obstacle.point, dtype=np.float64)
            self.wall_n[row] = normal
            self.wall_t[row] = np.array([-normal[1], normal[0], 0.0])
            self.wall_width[row] = float(obstacle.width)
            self.wall_top[row] = float(obstacle.top)
            self.wall_index[row] = index

    def _pack_field(self, field):
        self.field_on = 0
        self.field = np.zeros((1, 1, 1), dtype=np.float32)
        self.field_lo = np.zeros(3)
        self.field_h = 1.0
        self.field_origin = np.zeros(3)
        self.field_rot = np.eye(3)
        self.field_thick = 0.0
        self.field_lo_w = np.zeros(3)
        self.field_hi_w = np.zeros(3)
        self.field_index = np.int64(0)
        if field is None:
            return
        index, obstacle = field
        self.field_on = 1
        self.field = np.ascontiguousarray(obstacle.F)
        self.field_lo = np.ascontiguousarray(obstacle.lo, dtype=np.float64)
        self.field_h = float(obstacle.h)
        self.field_origin = np.ascontiguousarray(obstacle.origin, dtype=np.float64)
        self.field_rot = np.ascontiguousarray(obstacle.R, dtype=np.float64)
        self.field_thick = float(obstacle.thickness)
        lo, hi = obstacle.aabb()
        self.field_lo_w = np.ascontiguousarray(lo, dtype=np.float64)
        self.field_hi_w = np.ascontiguousarray(hi, dtype=np.float64)
        self.field_index = np.int64(index)

    def _pack_hull(self, hull):
        self.hull_on = 0
        self.hull_c = np.zeros(3)
        self.hull_r = np.eye(3)
        self.hull_hp = np.zeros(11)
        self.hull_lo = np.zeros(3)
        self.hull_hi = np.zeros(3)
        self.hull_index = np.int64(0)
        if hull is None:
            return
        index, obstacle = hull
        params = obstacle.hp
        self.hull_on = 1
        self.hull_c = np.asarray(obstacle.center, dtype=np.float64)
        self.hull_r = np.ascontiguousarray(obstacle.R, dtype=np.float64)
        self.hull_hp = np.array([
            params["length"], params["beam"], params["draft"], params["top"], params["bilge"], params["bow"],
            params["stern"], params["rake"], params["aperture"], params["counter"], params["fair"],
        ], dtype=np.float64)
        lo, hi = obstacle.aabb()
        self.hull_lo = np.ascontiguousarray(lo, dtype=np.float64)
        self.hull_hi = np.ascontiguousarray(hi, dtype=np.float64)
        self.hull_index = np.int64(index)

    def _args(self, mask):
        return (
            mask, self.seabed, self.terrain_on, self.origin_x, self.origin_y, self.spacing, self.depths,
            self.cyl_a, self.cyl_ab, self.cyl_den, self.cyl_r, self.cyl_lo, self.cyl_hi, self.cyl_index,
            self.box_c, self.box_h, self.box_r, self.box_lo, self.box_hi, self.box_index,
            self.wall_p, self.wall_n, self.wall_t, self.wall_width, self.wall_top, self.wall_index,
            self.field, self.field_lo, self.field_h, self.field_origin, self.field_rot, self.field_thick,
            self.field_lo_w, self.field_hi_w, self.field_index, self.field_on,
            self.hull_c, self.hull_r, self.hull_hp, self.hull_lo, self.hull_hi, self.hull_index, self.hull_on,
            self.other_kind, self.other_slot,
        )

    def sdf(self, points, include_seabed, candidates):
        """Nearest surface for ``points``. ``candidates`` None means every obstacle."""
        if not self.ok or not available():
            return None
        query = np.ascontiguousarray(points, dtype=np.float64)
        if query.ndim != 2 or query.shape[1] != 3:
            return None
        if candidates is None:
            mask = self.mask_all
        else:
            mask = np.zeros(self.mask_all.shape[0], np.uint8)
            if len(candidates):
                mask[np.asarray(candidates, dtype=np.int64)] = 1
        flag = 1 if include_seabed else 0
        return _scene_sdf(query, flag, *self._args(mask))

    def raycast(self, origins, directions, max_range):
        """Sphere trace. Returns None when this scene cannot use the compiled kernel."""
        if not self.ok or not available():
            return None
        start = np.ascontiguousarray(origins, dtype=np.float64)
        direction = np.ascontiguousarray(directions, dtype=np.float64)
        if start.ndim != 2 or direction.shape != start.shape:
            return None
        reach = np.broadcast_to(np.asarray(max_range, dtype=np.float64), (len(start),)).copy()
        return _raycast(start, direction, reach, *self._args(self.mask_all))
