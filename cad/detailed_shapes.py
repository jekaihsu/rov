"""Low-polygon shapes that carry baked CAD detail (cad/pack_detailed_models.py). Millimetres, triangle soups.

Automatic simplification wastes a very small budget on screw holes. For parts seen from a metre or more these
shapes keep a clean outline and the detailed bodies are projected on them as textures.
"""
from __future__ import annotations

import math

import mapbox_earcut
import numpy as np


def frame(axis: str):
    """Rows are the shape's width, height and extrusion directions in game axes (port, up, forward)."""
    return {
        'z': np.eye(3),
        '-z': np.array([[-1., 0, 0], [0, 1, 0], [0, 0, -1]]),
        'x': np.array([[0., 0, -1], [0, 1, 0], [1, 0, 0]]),
        'y': np.array([[1., 0, 0], [0, 0, -1], [0, 1, 0]]),
    }[axis]


def rounded(width: float, height: float, radius: float = 0, steps: int = 2, centre=(0, 0)) -> np.ndarray:
    """Counter-clockwise rectangle outline with rounded corners."""
    if radius <= 0:
        corners = [(1, 1), (-1, 1), (-1, -1), (1, -1)]
        return np.array([(centre[0] + x * width / 2, centre[1] + y * height / 2) for x, y in corners])
    points = []
    for quarter in range(4):
        angle = quarter * math.pi / 2
        sx = 1 if quarter in (0, 3) else -1
        sy = 1 if quarter < 2 else -1
        for step in range(steps + 1):
            turn = angle + step / steps * math.pi / 2
            points.append((centre[0] + sx * (width / 2 - radius) + radius * math.cos(turn),
                           centre[1] + sy * (height / 2 - radius) + radius * math.sin(turn)))
    return np.array(points)


def fill(outline: np.ndarray, holes) -> np.ndarray:
    """Triangulated face of a polygon with holes, counter-clockwise."""
    loops = [np.asarray(outline, float), *[np.asarray(hole, float) for hole in holes]]
    points = np.concatenate(loops)
    ends = np.cumsum([len(loop) for loop in loops]).astype(np.uint32)
    faces = np.asarray(mapbox_earcut.triangulate_float64(points, ends)).reshape(-1, 3)
    triangles = points[faces]
    e1 = triangles[:, 1] - triangles[:, 0]
    e2 = triangles[:, 2] - triangles[:, 0]
    flipped = e1[:, 0] * e2[:, 1] - e1[:, 1] * e2[:, 0] < 0
    triangles[flipped] = triangles[flipped][:, ::-1]
    return triangles


def prism(outline, low: float, high: float, holes=(), axis: str = 'z', bevel: float = 0, bottom: bool = True):
    """Extruded outline between two heights. ``bevel`` chamfers the top edge of a convex outline."""
    outline = np.asarray(outline, float)
    parts = []

    def lift(flat, height):
        return np.concatenate([flat, np.full((*flat.shape[:-1], 1), float(height))], -1)

    def wall(loop_a, height_a, loop_b, height_b):
        a = lift(loop_a, height_a)
        b = lift(loop_b, height_b)
        a2, b2 = np.roll(a, -1, 0), np.roll(b, -1, 0)
        parts.append(np.stack([a, a2, b2], 1))
        parts.append(np.stack([a, b2, b], 1))

    top = outline
    if bevel:
        top = inset(outline, bevel)
        wall(outline, low, outline, high - bevel)
        wall(outline, high - bevel, top, high)
    else:
        wall(outline, low, outline, high)
    for hole in holes:
        loop = np.asarray(hole, float)[::-1]
        wall(loop, low, loop, high)
    parts.append(lift(fill(top, holes), high))
    if bottom:
        parts.append(lift(fill(outline, holes), low)[:, ::-1])
    return np.concatenate(parts) @ frame(axis)


def inset(outline: np.ndarray, amount: float) -> np.ndarray:
    """Move a convex counter-clockwise outline inwards by ``amount``."""
    before, after = np.roll(outline, 1, 0), np.roll(outline, -1, 0)

    def inward(a, b):
        step = b - a
        return np.stack([-step[:, 1], step[:, 0]], 1) / np.linalg.norm(step, axis=1, keepdims=True)

    n1, n2 = inward(before, outline), inward(outline, after)
    middle = n1 + n2
    return outline + amount * middle * (2 / (middle * middle).sum(1, keepdims=True))


def lathe(profile, sides: int, centre=(0, 0), axis: str = 'z', phase: float = .5) -> np.ndarray:
    """Turned part from (height, radius) pairs. Zero radius closes an end with a fan."""
    parts = []
    angles = (np.arange(sides) + phase) * 2 * math.pi / sides
    circle = np.stack([np.cos(angles), np.sin(angles)], 1)
    for (z0, r0), (z1, r1) in zip(profile, profile[1:]):
        a = np.column_stack([circle * r0 + centre, np.full(sides, float(z0))])
        b = np.column_stack([circle * r1 + centre, np.full(sides, float(z1))])
        a2, b2 = np.roll(a, -1, 0), np.roll(b, -1, 0)
        if r0 > 0:
            parts.append(np.stack([a, a2, b2 if r1 > 0 else b], 1))
        if r1 > 0:
            parts.append(np.stack([a, b2, b], 1))
    return np.concatenate(parts) @ frame(axis)


def move(triangles: np.ndarray, x: float = 0, y: float = 0, z: float = 0) -> np.ndarray:
    return triangles + np.array([x, y, z], float)


def tube(path, radius: float, sides: int = 8) -> np.ndarray:
    """Round hose or cable along a polyline."""
    path = np.asarray(path, float)
    rings = []
    for index, point in enumerate(path):
        ahead = path[min(index + 1, len(path) - 1)] - path[max(index - 1, 0)]
        ahead /= np.linalg.norm(ahead)
        side = np.cross(ahead, [0, 0, 1.] if abs(ahead[2]) < .8 else [0, 1., 0])
        side /= np.linalg.norm(side)
        up = np.cross(ahead, side)
        angles = np.arange(sides) * 2 * math.pi / sides
        rings.append(point + radius * (np.cos(angles)[:, None] * side + np.sin(angles)[:, None] * up))
    parts = []
    for a, b in zip(rings, rings[1:]):
        a2, b2 = np.roll(a, -1, 0), np.roll(b, -1, 0)
        parts += [np.stack([a, a2, b2], 1), np.stack([a, b2, b], 1)]
    for ring, middle in ((rings[0][::-1], path[0]), (rings[-1], path[-1])):
        parts.append(np.stack([ring, np.roll(ring, -1, 0), np.broadcast_to(middle, ring.shape)], 1))
    return np.concatenate(parts)


def capsule(length: float, start: float, end: float, steps: int = 6) -> np.ndarray:
    """Outline of a tapered link between two bosses. Width runs along the link."""
    points = []
    for step in range(steps + 1):
        turn = -math.pi / 2 + step / steps * math.pi
        points.append((length + end * math.cos(turn), end * math.sin(turn)))
    for step in range(steps + 1):
        turn = math.pi / 2 + step / steps * math.pi
        points.append((start * math.cos(turn), start * math.sin(turn)))
    return np.array(points)
