"""Optional compiled loops for ``flow.py``: turbulence, cylinder wakes, box shelter and walls.

Numba is optional (requirements-fast.txt). The reference NumPy implementations stay in flow.py
and the tests compare both. Same equations, evaluated point by point without temporaries.
Fast-math is off. Boxes and walls run in obstacle order, each seeing the velocity the previous one wrote.
"""
import math

import numpy as np

try:
    from numba import njit
except ImportError:
    njit = None


def _cylinders(X, U, travel, a, ax, length, R, phase0, strouhal, shed_amplitude, wake_decay_d, wake_range_d):
    n, m = X.shape[0], a.shape[0]
    V = U.copy()
    inside = np.zeros(n, np.bool_)
    two_pi = 2.0 * math.pi
    for p in range(n):
        for c in range(m):
            rx, ry, rz = X[p, 0] - a[c, 0], X[p, 1] - a[c, 1], X[p, 2] - a[c, 2]
            axx, axy, axz = ax[c, 0], ax[c, 1], ax[c, 2]
            t = rx * axx + ry * axy + rz * axz
            t_in = min(max(t, 0.0), length[c])
            along = t - t_in
            px, py, pz = rx - t * axx, ry - t * axy, rz - t * axz
            r = math.sqrt(px * px + py * py + pz * pz)
            Rc = R[c]
            if r < Rc and along == 0.0:
                inside[p] = True
            fade_scale = max(Rc, 0.3)
            end_fade = math.exp(-(along / fade_scale) ** 2)
            if end_fade < 1e-12:
                continue
            ua = U[p, 0] * axx + U[p, 1] * axy + U[p, 2] * axz
            ux, uy, uz = U[p, 0] - ua * axx, U[p, 1] - ua * axy, U[p, 2] - ua * axz
            up = math.sqrt(ux * ux + uy * uy + uz * uz)
            if up <= 1e-4:
                continue
            e1x, e1y, e1z = ux / up, uy / up, uz / up
            e2x = axy * e1z - axz * e1y
            e2y = axz * e1x - axx * e1z
            e2z = axx * e1y - axy * e1x
            x = px * e1x + py * e1y + pz * e1z
            y = px * e2x + py * e2y + pz * e2z
            D = 2.0 * Rc
            r2 = max(r * r, Rc * Rc)
            du = -Rc * Rc * (x * x - y * y) / (r2 * r2)
            dv = -Rc * Rc * 2.0 * x * y / (r2 * r2)
            xp = max(x, 0.0)
            s = min(max(x / Rc, 0.0), 1.0)
            onset = s * s * (3.0 - 2.0 * s)
            width = Rc * math.sqrt(1.0 + xp / D)
            amp = 1.0 / (1.0 + xp / (wake_decay_d * D))
            reach = 1.0 if x < wake_range_d * D else 0.0
            deficit = amp * math.exp(-0.5 * (y / width) ** 2) * onset * reach
            phase = two_pi * (strouhal * travel[p] / D - xp / (4.0 * D)) + phase0[c]
            shed = shed_amplitude * amp * onset * reach * math.exp(-0.5 * (y / (1.5 * width)) ** 2) * math.sin(phase)
            u1 = (1.0 + du) * (1.0 - deficit) - 1.0
            u2 = dv * (1.0 - deficit) + shed
            k1, k2 = u1 * up * end_fade, u2 * up * end_fade
            V[p, 0] += k1 * e1x + k2 * e2x
            V[p, 1] += k1 * e1y + k2 * e2y
            V[p, 2] += k1 * e1z + k2 * e2z
    for p in range(n):
        if inside[p]:
            V[p, 0] = 0.0
            V[p, 1] = 0.0
            V[p, 2] = 0.0
    return V


cylinders = njit(cache=True)(_cylinders) if njit is not None else None


def _turbulence(X, mean, displacement, inv_ell, k, phase, amp, intensity, ratios, fallback_x, fallback_y):
    """Fused ``TurbulenceField.unit`` + ``turbulence_vectors`` (k: (3, modes, 3), phase: (3, modes))."""
    n, modes = X.shape[0], k.shape[1]
    out = np.zeros((n, 3))
    unit = np.zeros(3)
    for p in range(n):
        mx, my, mz = mean[p, 0], mean[p, 1], mean[p, 2]
        speed_h = math.sqrt(mx * mx + my * my)
        sigma = intensity * math.sqrt(speed_h * speed_h + mz * mz)
        if sigma == 0.0:
            continue
        x = (X[p, 0] - displacement[0]) * inv_ell
        y = (X[p, 1] - displacement[1]) * inv_ell
        z = (X[p, 2] - displacement[2]) * inv_ell
        for c in range(3):
            total = 0.0
            for j in range(modes):
                total += math.cos(x * k[c, j, 0] + y * k[c, j, 1] + z * k[c, j, 2] + phase[c, j])
            unit[c] = amp * total
        if speed_h < 1e-6:
            ex, ey = fallback_x, fallback_y
        else:
            ex, ey = mx / speed_h, my / speed_h
        u = unit[0] * ratios[0] * sigma
        v = unit[1] * ratios[1] * sigma
        taper = min(max(X[p, 2] * 0.5, 0.0), 1.0)
        out[p, 0] = ex * u - ey * v
        out[p, 1] = ey * u + ex * v
        out[p, 2] = unit[2] * ratios[2] * sigma * taper
    return out


def _boxes(points, velocity, centre, half, cosine, sine, solid, lee_shelter, front_blocking):
    """Box lee shelter and front blocking, in list order. ``velocity`` is not mutated."""
    count = points.shape[0]
    boxes = centre.shape[0]
    out = velocity.copy()
    for box in range(boxes):
        yaw_c = cosine[box]
        yaw_s = sine[box]
        hx = half[box, 0]
        hy = half[box, 1]
        hz = half[box, 2]
        cx = centre[box, 0]
        cy = centre[box, 1]
        cz = centre[box, 2]
        is_solid = solid[box]
        for point in range(count):
            rel_x = points[point, 0] - cx
            rel_y = points[point, 1] - cy
            local_x = yaw_c * rel_x + yaw_s * rel_y
            local_y = -yaw_s * rel_x + yaw_c * rel_y
            local_z = points[point, 2] - cz
            flow_x = out[point, 0]
            flow_y = out[point, 1]
            flow_z = out[point, 2]
            speed = math.sqrt(flow_x * flow_x + flow_y * flow_y)
            scale = speed if speed > 1e-9 else 1e-9
            dir_x = yaw_c * (flow_x / scale) + yaw_s * (flow_y / scale)
            dir_y = -yaw_s * (flow_x / scale) + yaw_c * (flow_y / scale)
            along = local_x * dir_x + local_y * dir_y
            across = -local_x * dir_y + local_y * dir_x
            depth_half = abs(hx * dir_x) + abs(hy * dir_y)
            width_half = abs(hx * dir_y) + abs(hy * dir_x)
            size = 2.0 * width_half
            height_span = 2.0 * hz
            if height_span < size:
                size = height_span
            if size < 0.5:
                size = 0.5
            margin = 0.3 * width_half + 0.5
            lateral = (width_half + margin - abs(across)) / margin
            if lateral < 0.0:
                lateral = 0.0
            elif lateral > 1.0:
                lateral = 1.0
            vertical_span = 0.5 * hz + 0.5
            vertical = (hz + vertical_span - abs(local_z)) / vertical_span
            if vertical < 0.0:
                vertical = 0.0
            elif vertical > 1.0:
                vertical = 1.0
            behind = along - depth_half
            if behind < 0.0:
                behind = 0.0
            ahead = -along - depth_half
            if ahead < 0.0:
                ahead = 0.0
            lee = lee_shelter * math.exp(-behind / (3.0 * size))
            if along <= 0.0:
                lee = 0.0
            block = front_blocking * math.exp(-ahead / size)
            if along > 0.0:
                block = 0.0
            gate = 1.0 if speed > 1e-6 else 0.0
            factor = 1.0 - (lee + block) * lateral * vertical * gate
            out[point, 0] = flow_x * factor
            out[point, 1] = flow_y * factor
            out[point, 2] = flow_z * factor
            inside = abs(local_x) <= hx and abs(local_y) <= hy and abs(local_z) <= hz
            if inside:
                if is_solid != 0:
                    out[point, 0] = 0.0
                    out[point, 1] = 0.0
                    out[point, 2] = 0.0
                else:
                    out[point, 0] = flow_x * 0.2
                    out[point, 1] = flow_y * 0.2
                    out[point, 2] = flow_z * 0.2
    return out


def _walls(points, velocity, origin, normal, tangent, width, top):
    """Quay-wall boundary layer. A wall with every sample at least 3 m away is skipped."""
    count = points.shape[0]
    walls = origin.shape[0]
    out = velocity.copy()
    for wall in range(walls):
        near = 0
        for point in range(count):
            rel_x = points[point, 0] - origin[wall, 0]
            rel_y = points[point, 1] - origin[wall, 1]
            rel_z = points[point, 2] - origin[wall, 2]
            signed = rel_x * normal[wall, 0] + rel_y * normal[wall, 1] + rel_z * normal[wall, 2]
            along = rel_x * tangent[wall, 0] + rel_y * tangent[wall, 1] + rel_z * tangent[wall, 2]
            if abs(along) > width[wall] * 0.5 or points[point, 2] < top[wall]:
                signed = 1e3
            if signed < 3.0:
                near = 1
                break
        if near == 0:
            continue
        for point in range(count):
            rel_x = points[point, 0] - origin[wall, 0]
            rel_y = points[point, 1] - origin[wall, 1]
            rel_z = points[point, 2] - origin[wall, 2]
            signed = rel_x * normal[wall, 0] + rel_y * normal[wall, 1] + rel_z * normal[wall, 2]
            along = rel_x * tangent[wall, 0] + rel_y * tangent[wall, 1] + rel_z * tangent[wall, 2]
            if abs(along) > width[wall] * 0.5 or points[point, 2] < top[wall]:
                signed = 1e3
            if signed >= 3.0:
                continue
            nx = normal[wall, 0]
            ny = normal[wall, 1]
            nz = normal[wall, 2]
            flow_x = out[point, 0]
            flow_y = out[point, 1]
            flow_z = out[point, 2]
            inward = flow_x * nx + flow_y * ny + flow_z * nz
            tangential_x = flow_x - inward * nx
            tangential_y = flow_y - inward * ny
            tangential_z = flow_z - inward * nz
            height = signed if signed > 0.0 else 0.0
            layer = height / 2.0
            if layer < 1e-3:
                layer = 1e-3
            elif layer > 1.0:
                layer = 1.0
            layer = layer ** (1.0 / 7.0)
            approach = signed / 3.0
            if approach < 0.0:
                approach = 0.0
            elif approach > 1.0:
                approach = 1.0
            into = inward if inward < 0.0 else 0.0
            into *= approach
            away = inward if inward > 0.0 else 0.0
            normal_part = into + away
            out[point, 0] = tangential_x * layer + normal_part * nx
            out[point, 1] = tangential_y * layer + normal_part * ny
            out[point, 2] = tangential_z * layer + normal_part * nz
            if signed <= 0.0:
                out[point, 0] = 0.0
                out[point, 1] = 0.0
                out[point, 2] = 0.0
    return out


turbulence = njit(cache=True)(_turbulence) if njit is not None else None
boxes = njit(cache=True)(_boxes) if njit is not None else None
walls = njit(cache=True)(_walls) if njit is not None else None
