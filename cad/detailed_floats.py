"""The two foam floats of the observation ROV: moulded blocks with rounded edges, a nose and a tail that fall away.

Game axes (port, up, forward) in metres. Plan and height equal the CAD floats, so brackets, tape and the lift handle
fit. The CAD leaves the edges at the mould maker's 5 mm; here they have the 16 to 22 mm of the finished blocks, and the
fine grain of the skin and the parting line of the mould are drawn into the baked maps.
"""
from __future__ import annotations

import math

import numpy as np

from detailed_bake import MeshSet, noise
from detailed_shapes import lathe

BOTTOM, TOP = .117, .212
EDGE_LOW, EDGE_TOP = .016, .022
SEAM = (BOTTOM + TOP) / 2
# Port float seen from above: port, forward and corner radius. Wide amidships, narrow past the thrusters.
PLAN = ((.04, -.36, .03), (.12, -.36, .03), (.12, -.18, .022), (.281, -.18, .03), (.281, .178, .03),
        (.128, .178, .022), (.128, .31, .03), (.04, .31, .03))
FALL_FORE, FALL_AFT = .17, -.28                 # the top is level between these stations
INSERTS = ((.085, .2), (.085, -.3))             # threaded trim inserts
SKIN = ('#c0bcb0', .6, 0, False)
STEEL = ('#c4cace', .26, .95, False)
RECESS = ('#1b1f22', .6, 0, False)
SEAM_HALF = .0016                               # metres, half width of the parting line
# Steps in the corners of the plan and round the edges, and spacing of the stations along nose and tail.
FULL = (16, 10, .004)
LEVELS = {2048: (7, 5, .012), 1024: (5, 3, .02), 512: (3, 3, .035)}


def fall(forward: np.ndarray) -> np.ndarray:
    """How far the top lies under its level part."""
    nose = np.clip((forward - FALL_FORE) / .14, 0, None)
    tail = np.clip((FALL_AFT - forward) / .08, 0, None)
    return .05 * nose ** 1.6 + .022 * tail ** 1.5


def corner_arc(before, corner, after, radius: float, steps: int):
    """Centre, start angle and turn of the fillet in one corner of the plan."""
    way_in = (corner - before) / np.linalg.norm(corner - before)
    way_out = (after - corner) / np.linalg.norm(after - corner)
    turn = math.atan2(way_in[0] * way_out[1] - way_in[1] * way_out[0], way_in @ way_out)
    side = math.copysign(1, turn)
    centre = corner - way_in * radius * abs(math.tan(turn / 2)) + side * radius * np.array([-way_in[1], way_in[0]])
    start = math.atan2(-side * way_in[0], side * way_in[1])
    return centre, start + turn * np.arange(steps + 1) / steps, side


def outline(inset: float, steps: int, stations: np.ndarray) -> tuple:
    """Counter-clockwise plan moved inwards, and the index where each corner starts. Straight sides that run fore and
    aft get a point at every station. Fillets keep their centre, so all outlines have matching points."""
    corners = np.array(PLAN)
    points, starts = [], []
    for index, (*corner, radius) in enumerate(corners):
        before, after = corners[index - 1][:2], corners[(index + 1) % len(corners)][:2]
        centre, angles, side = corner_arc(before, np.array(corner), after, radius, steps)
        reach = radius - side * inset
        arc = centre + reach * np.stack([np.cos(angles), np.sin(angles)], 1)
        if points:
            points += between(points[-1], arc[0], stations)
        starts.append(len(points))
        points += list(arc)
    points += between(points[-1], points[0], stations)
    return np.array(points), starts


def between(start: np.ndarray, end: np.ndarray, stations: np.ndarray) -> list:
    """Points of a side that runs fore and aft at the stations inside it, in the order of travel."""
    if abs(start[0] - end[0]) > 1e-9:
        return []
    low, high = sorted((start[1], end[1]))
    inside = stations[(stations > low + .002) & (stations < high - .002)]
    ordered = inside if end[1] > start[1] else inside[::-1]
    return [np.array([start[0], station]) for station in ordered]


def face(ring: np.ndarray, starts: list, corner_steps: int) -> np.ndarray:
    """Top of the block as rungs between its inner and outer side, so that nose and tail bend evenly."""
    count = len(ring)
    outer = list(range(starts[1], starts[6] + corner_steps + 1))
    inner = [index % count for index in range(starts[0] + corner_steps + count, starts[7] - 1, -1)]
    faces = []
    i = j = 0
    while i < len(inner) - 1 or j < len(outer) - 1:
        ahead = ring[inner[i + 1], 1] if i < len(inner) - 1 else np.inf
        beside = ring[outer[j + 1], 1] if j < len(outer) - 1 else np.inf
        if ahead <= beside + .009:           # first past a shoulder, which would lie flat on its rung
            faces.append((inner[i], outer[j], inner[i + 1]))
            i += 1
        else:
            faces.append((inner[i], outer[j], outer[j + 1]))
            j += 1
    return ring[np.array(faces)]


def port_float(corner_steps: int, edge_steps: int, spacing: float) -> np.ndarray:
    # Beside the shoulders the inner side needs points too, or the rungs would cut the hollow corners.
    shoulders = [-.2, -.188, -.177, -.1565, .153]
    stations = np.sort([*np.arange(FALL_FORE, .31, spacing), *np.arange(FALL_AFT, -.36, -spacing), *shoulders])
    turn = np.arange(edge_steps + 1) / edge_steps * math.pi / 2
    lower = [(EDGE_LOW * (1 - math.sin(a)), BOTTOM + EDGE_LOW * (1 - math.cos(a))) for a in turn]
    upper = [(EDGE_TOP * (1 - math.cos(a)), TOP - EDGE_TOP * (1 - math.sin(a))) for a in turn]
    # Across, along and up as x, y, z; turned to game axes at the end.
    rings = []
    for inset, height in lower + upper:
        flat, starts = outline(inset, corner_steps, stations)
        rings.append(np.column_stack([flat, np.full(len(flat), height)]))
    parts = []
    for a, b in zip(rings, rings[1:]):
        a2, b2 = np.roll(a, -1, 0), np.roll(b, -1, 0)
        parts += [np.stack([a, a2, b2], 1), np.stack([a, b2, b], 1)]
    parts += [face(rings[0], starts, corner_steps)[:, ::-1], face(rings[-1], starts, corner_steps)]
    block = np.concatenate(parts)[..., [0, 2, 1]][:, ::-1]
    share = (block[..., 1] - BOTTOM) / (TOP - BOTTOM)
    block[..., 1] -= fall(block[..., 2]) * share
    return block


def mirrored(triangles: np.ndarray) -> np.ndarray:
    return (triangles * [-1, 1, 1])[:, ::-1]


def floats(corner_steps: int, edge_steps: int, spacing: float) -> np.ndarray:
    port = port_float(corner_steps, edge_steps, spacing)
    return np.concatenate([port, mirrored(port)])


def insert(across: float, forward: float, profile) -> np.ndarray:
    """A turned part of (height, radius) in millimetres on the top face, tilted with its slope."""
    step = .001
    slope = (fall(np.array(forward + step)) - fall(np.array(forward - step))) / (2 * step)
    up = np.array([0, 1, slope]) / math.hypot(1, slope)
    axes = np.stack([[1, 0, 0], np.cross(up, [1, 0, 0]), up])
    place = np.array([across, TOP - fall(np.array(forward)), forward])
    return lathe(profile, 32) * .001 @ axes + place


def with_moulded_floats(cad: MeshSet) -> MeshSet:
    """The assembly with finished floats in place of the CAD blocks and their sunk trim screws."""
    old = cad.bodies_where(lambda body: body['part'] in ('foam_low', 'foam_top'))
    kept = cad.pick(~old)
    rings, holes = [], []
    for across, forward in INSERTS:
        rings.append(insert(across, forward, [(-1, 9), (.6, 9), (.6, 5.5)]))
        holes.append(insert(across, forward, [(.5, 5.6), (.5, 0)]))
    shapes = {'float_skin': (floats(*FULL), SKIN)}
    for name, parts, finish in (('float_insert', rings, STEEL), ('float_recess', holes, RECESS)):
        port = np.concatenate(parts)
        shapes[name] = (np.concatenate([port, mirrored(port)]), finish)
    triangles, owner, bodies = [kept.triangles], [kept.owner], list(cad.bodies)
    for name, (shape, finish) in shapes.items():
        triangles.append(shape)
        owner.append(np.full(len(shape), len(bodies)))
        bodies.append({'name': f'foam.{name}', 'part': name, 'surface': finish})
    return MeshSet(np.concatenate(triangles), np.concatenate(owner), bodies)


def skin_relief(widen: float):
    """Height in metres and shade of the moulded skin at given points. Small sheets need a wider parting line."""
    half = SEAM_HALF * widen

    def relief(points: np.ndarray) -> tuple:
        grain = noise(points, .0014, 21) * .6 + noise(points, .0027, 23) * .4
        cloud = noise(points, .035, 25)
        groove = np.clip((half - np.abs(points[:, 1] - SEAM)) / (half * .7), 0, 1)
        shade = (1 + (grain - .5) * .42 + (cloud - .5) * .12) * (1 - groove * .32 / widen)
        return grain * .0004 - groove * .0004, shade

    return relief


def set_relief(mesh: MeshSet, size: int) -> None:
    for body in mesh.bodies:
        if body['part'] == 'float_skin':
            body['relief'] = skin_relief(max(1., 1024 / size))
