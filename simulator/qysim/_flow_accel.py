"""Optional compiled loops for ``flow.py``: ambient profile, eddies, boxes, walls, pen, waves.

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


# sin(tau q) = q * (C0 + C1 q^2 + ...), a Taylor series good to 3e-15 for |q| <= 1/4 turn.
C0, C1, C2, C3, C4, C5, C6, C7, C8, C9 = (
    (-1.0) ** i / math.factorial(2 * i + 1) * math.tau ** (2 * i + 1) for i in range(10))


def _cos_turns(turns):
    """cos(tau * turns) without a library call, so that the loops over the eddy modes run as vector code."""
    q = 0.25 - abs(turns - np.floor(turns + 0.5))
    s = q * q
    high = (((C9 * s + C8) * s + C7) * s + C6) * s + C5
    return q * (((((high * s + C4) * s + C3) * s + C2) * s + C1) * s + C0)


if njit is not None:
    _cos_turns = njit(inline="always")(_cos_turns)


def _eddies(points, mean, strength, heights, wake, small_share, displacement, large_k, large_phase, amplitude, ratios,
            band_k, band_phase, band_gain, fallback_x, fallback_y):
    """Fused ``CurrentProfile.eddies_reference``. ``wake`` has one row per point, or none without wakes.

    ``large_k`` is (3 axes, 3 components, modes) and ``band_k`` (2 bands, 3 axes, modes), both in turns per metre.
    """
    n = points.shape[0]
    modes = large_k.shape[2]
    small = band_k.shape[2]
    out = np.zeros((n, 3))
    wave = np.empty(max(modes, small))
    waked = wake.shape[0] > 0
    for p in range(n):
        sigma = strength[p]
        coarse = wake[p, 0] if waked else 0.0
        fine = wake[p, 1] if waked else 0.0
        if sigma <= 0.0 and coarse <= 0.0 and fine <= 0.0:
            continue
        x = points[p, 0] - displacement[0]
        y = points[p, 1] - displacement[1]
        z = points[p, 2] - displacement[2]
        u = v = w = 0.0
        if sigma > 0.0:
            speed = math.sqrt(mean[p, 0] * mean[p, 0] + mean[p, 1] * mean[p, 1])
            if speed < 1e-6:
                ex, ey = fallback_x, fallback_y
            else:
                ex, ey = mean[p, 0] / speed, mean[p, 1] / speed
            for c in range(3):
                kx, ky, kz, phase = large_k[0, c], large_k[1, c], large_k[2, c], large_phase[c]
                for j in range(modes):
                    wave[j] = _cos_turns(x * kx[j] + y * ky[j] + z * kz[j] + phase[j])
                total = 0.0
                for j in range(modes):
                    total += wave[j]
                total *= amplitude * ratios[c] * sigma
                if c == 0:
                    u += ex * total
                    v += ey * total
                elif c == 1:
                    u -= ey * total
                    v += ex * total
                else:
                    w += total
        for band in range(2):
            energy = coarse + small_share * sigma * sigma if band == 0 else fine
            if energy <= 1e-10:
                continue
            kx, ky, kz, phase = band_k[band, 0], band_k[band, 1], band_k[band, 2], band_phase[band]
            for j in range(small):
                wave[j] = _cos_turns(x * kx[j] + y * ky[j] + z * kz[j] + phase[j])
            size = math.sqrt(energy)
            for j in range(small):
                part = size * wave[j]
                u += part * band_gain[band, 0, j]
                v += part * band_gain[band, 1, j]
                w += part * band_gain[band, 2, j]
        out[p, 0] = u
        out[p, 1] = v
        out[p, 2] = w * min(max(0.5 * min(points[p, 2], heights[p]), 0.0), 1.0)
    return out


def _boxes(points, velocity, centre, half, cosine, sine, solid, shoulder_gain, lee_shelter, front_blocking):
    """Box lee shelter, front blocking and flank acceleration, in list order. ``velocity`` is not mutated."""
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
            gain = shoulder_gain[box]
            if gain != 0.0:
                offset = (abs(across) - width_half - margin) / margin
                shoulder = math.exp(-offset * offset)
                ratio = abs(along) / (depth_half if depth_half > 0.1 else 0.1)
                if ratio > 1.0:
                    ratio = 1.0
                taper = 1.0 - ratio * ratio * (3.0 - 2.0 * ratio)
                factor += gain * shoulder * vertical * taper * gate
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


def _ambient(depths, heights, layers, seabed, roughness, ref_height, interface, thickness, intensity, eddy_mid,
             eddy_bed):
    """Mean velocity and streamwise eddy rms (m/s) per point (``CurrentProfile.ambient_reference``)."""
    n = len(depths)
    out = np.empty((n, 3))
    strength = np.empty(n)
    z0 = max(roughness, 1e-6)
    denominator = math.log(max(ref_height, 2 * z0) / z0)
    for i in range(n):
        z = depths[i]
        if interface > 0.0:
            deep = 0.5 + 0.5 * math.tanh(2.0 * (z - interface) / thickness)
            low = deep * min(1.0, max(0.0, (z - interface) / max(seabed - interface, 1e-3)))
            top = 1.0 - deep
        else:
            level = min(2.0, max(0.0, z * 2.0 / seabed))
            low = max(0.0, level - 1.0)
            top = max(0.0, 1.0 - level)
        height = heights[i]
        factor = 1.0
        if height < ref_height:
            factor = max(0.0, math.log(max(z0, height) / z0) / denominator)
        square = 0.0
        for axis in range(3):
            middle = layers[1, axis]
            value = middle + top * (layers[0, axis] - middle) + low * (layers[2, axis] - middle)
            square += value * value
            out[i, axis] = value * factor
        if height > 0.0 and intensity > 0.0:
            strength[i] = intensity * math.sqrt(square) * math.exp(eddy_mid - height / seabed) \
                * -math.expm1(-height / eddy_bed)
        else:
            strength[i] = 0.0
    return out, strength


def _ramp(u):
    u = min(1., max(0., u))
    return u * u * (3 - 2 * u)


if njit is not None:
    _ramp = njit(inline="always")(_ramp)


def _pen_flow(X, U, centre, radius, depth, shelter_max, shoulder_max):
    """Porous net envelope: attenuate the through-flow and lee, accelerate the flanks (``flow.StructureFlow._pen``)."""
    V = U.copy()
    for i in range(len(X)):
        x = (X[i, 0] - centre[0]) / radius
        y = (X[i, 1] - centre[1]) / radius
        radial = math.hypot(x, y)
        if radial >= 3 or X[i, 2] >= depth + 2:
            continue
        speed = math.hypot(U[i, 0], U[i, 1])
        if speed == 0:
            continue
        along = (x * U[i, 0] + y * U[i, 1]) / speed
        across = abs(x * U[i, 1] - y * U[i, 0]) / speed
        shelter = (1 - _ramp((across - 0.8) / 0.25)) * _ramp((along + 1.2) / 0.4)
        shoulder = math.exp(-((across - 1.05) / 0.2) ** 2 - along ** 2)
        fade = (1 - _ramp(radial - 2)) * _ramp((depth + 2 - X[i, 2]) / 2)
        factor = 1 + fade * (shoulder_max * shoulder - shelter_max * shelter)
        V[i, 0] *= factor
        V[i, 1] *= factor
    return V


def _wave_velocity(points, omega, k, north, east, amplitude, time_s, depth):
    """Linear (Airy) orbital velocity in NED over water ``depth`` (``inf`` = deep water)."""
    out = np.empty((len(points), 3))
    carry = math.exp(-2.0 * k * depth)
    for i in range(len(points)):
        phase = k * (north * points[i, 0] + east * points[i, 1]) - omega * time_s
        z = min(max(points[i, 2], 0.0), depth)
        image = math.exp(-2.0 * k * (depth - z))
        decay = amplitude * math.exp(-k * z) / (1.0 - carry)
        horizontal = decay * (1.0 + image) * math.cos(phase)
        out[i, 0] = north * horizontal
        out[i, 1] = east * horizontal
        out[i, 2] = -decay * (1.0 - image) * math.sin(phase)
    return out


boxes = njit(cache=True)(_boxes) if njit is not None else None
walls = njit(cache=True)(_walls) if njit is not None else None
ambient = njit(cache=True)(_ambient) if njit is not None else None
eddies = njit(cache=True)(_eddies) if njit is not None else None
pen_flow = njit(cache=True)(_pen_flow) if njit is not None else None
wave_velocity = njit(cache=True)(_wave_velocity) if njit is not None else None
