"""X1 training hull from its CAD assembly: shape, baked shade and a few plain materials, without textures.

The files keep the origin of the CAD on the keel, 192.5 mm under the centre of gravity, like the hull they replace;
the viewer moves them. In the CAD X is port and -Y is forward. Smooth covers and machined parts are simplified and keep
the normals of the detailed surface. Thrusters, wire guards, cables and screw heads are turned afresh from the
dimensions of the CAD, because a simplifier spends far too much on round bars.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from scipy.spatial import cKDTree

from detailed_bake import (
    MeshSet, Tracer, crease_normals, drop_hidden, face_normals, linear, load_mesh_set, partly_open, simplify, unit,
)
from detailed_glb import GlbWriter
from detailed_rov import quaternion
from detailed_shapes import lathe, prism, rounded, tube

CENTRE_HEIGHT = .1925
TO_GAME = np.array([[.001, 0, 0, 0], [0, 0, .001, 0], [0, -.001, 0, 0], [0, 0, 0, 1]])
# Name, roughness and metalness. Every colour is a vertex colour, so each material costs one draw call.
# The names of the three optical ones are what tests/test_vehicle_details.mjs looks for behind the front windows.
MATERIALS = {'paint': ('x1 | Painted cover', .4, 0), 'shell': ('x1 | Moulded cover', .48, .1),
             'alloy': ('x1 | Anodised alloy', .4, .6), 'metal': ('x1 | Polished steel', .28, .92),
             'rubber': ('x1 | Rubber', .7, 0), 'lens': ('x1 | Multicoated lens', .08, 0),
             'phosphor': ('x1 | COB phosphor', .35, 0)}
YELLOW, CHARCOAL, GRAPHITE = '#e3ae17', '#2b3035', '#363d43'
LOOKS = (
    ('foam_shoulder|belly_tray|.*_mount', 'paint', YELLOW),
    ('lamp_led', 'phosphor', '#efe3b4'),
    ('nose_shell|tail_cowl|spine_cover|chin_pod|cable_guard', 'shell', CHARCOAL),
    ('transducer|sonar_face|dvl_face', 'shell', '#7b5138'),
    ('lens_element', 'lens', '#0b1722'),
    ('bar_.*|cam_body|cam_lid|lamp_body|pod_body|deck_plate|rear_plate|latch_plate|dvl_body|small_barrel|lens_barrel',
     'alloy', GRAPHITE),
    ('nozzle|motor_.*|impeller', 'alloy', '#3a4147'),
    ('main_tube|power_.*|cap_.*|frame_.*|rail|cover_hoop|anchor_ring|tether_anchor.*|service_plug', 'alloy', '#7d868e'),
    ('laser_module', 'metal', '#c9a75a'),
    ('lamp_reflector', 'metal', '#eef1f3'),
    ('wire_tether.*', 'rubber', '#e6c233'),
    ('wire_.*|bumper|.*_plug|.*_clip|grommet|strap_pad|connector_cap|tether_boot|plug_elbow|handle_grip|tube_collar'
     '|.*seal|oring', 'rubber', '#1d2124'),
)
DEFAULT_LOOK = ('metal', '#cfd4d8')
CLEAR = r'cam_window|lamp_lens|small_window'
INNER = (r'bearing.*|coil|magnet.*|neutral_ring|stator|rotor_sleeve|sensor_board|phase_lead|cable_core|crimp_splice'
         r'|circlip|garter_spring|shaft_seal|drive_pin|wire_in_.*|.*_board|wire_bar_.*|wire_chin_face|wire_log_.*'
         r'|oring|vent_plug')
INNER_GROUPS = r'electronics\.|power_core_|housings\.screw|thrusters\.(front|mid|aft)_(port|stbd)\.'
REBUILT = r'screw|washer|wire_.*'
SKINS = r'foam_shoulder|nose_shell|tail_cowl|spine_cover|chin_pod|belly_tray|bumper'
# Thruster frames of the CAD assembly on the port side: origin in millimetres, thrust axis, local X.
PODS = {
    'FRONT': ((191, -258, 157), (.5357, -.3198, .7815), (.1808, .9475, .2638)),
    'LONG': ((202, 85, 97), (0, 1, 0), (0, 0, 1)),
    'AFT': ((182, 258, 184), (.4822, .2821, -.8294), (-.1418, .9594, .2439)),
}
CABLE_TOP = 429.8
# Physics reference points in game axes about the centre of gravity (qysim/vehicles.py, x1). The drawn cable starts at
# the top of the boot.
ANCHORS = {'anchor_camera': (0, .03, .39), 'anchor_tether': (0, .2, .02), 'anchor_lamp_0': (.12, -.02, .36),
           'anchor_lamp_1': (-.12, -.02, .36), 'tether_outlet': (0, CABLE_TOP / 1000 - CENTRE_HEIGHT, .02)}
CABLE_REST = [[.045, -.04, -.33, -.17]]     # the lift handle between the connectors


@dataclass
class Level:
    """Accuracy of one file: simplification errors in metres and the sides of the turned parts.

    ``bend`` is the shading weight of the simplifier, see detailed_bake.simplify.
    """

    file: str
    skin: float
    parts: float
    rotor: float
    bend: float
    nozzle: int
    motor: int
    wire: int
    cable: int
    bends: int
    fasteners: str
    shade_step: float
    cuts: int


LEVELS = (
    Level('rov.glb', .00015, .00022, .0002, .01, 44, 32, 7, 8, 5, 'heads', .010, 4),
    Level('rov_lod1.glb', .0006, .0009, .0005, .01, 28, 20, 4, 5, 3, 'caps', .025, 2),
    Level('rov_lod2.glb', .0014, .0024, .0025, .05, 14, 10, 3, 3, 1, '', .08, 0),
)
# The reconstruction that these files replaced, packed by cad/pack_x1_rov.py.
REPLACED = [
    {'file': 'rov.glb', 'bytes': 3175156, 'triangles_drawn': 486000, 'draw_calls': 33},
    {'file': 'rov_lod1.glb', 'bytes': 647480, 'triangles_drawn': 80002, 'draw_calls': 33},
    {'file': 'rov_lod2.glb', 'bytes': 309668, 'triangles_drawn': 26096, 'draw_calls': 33},
]
FITS = .8                           # cosine between a borrowed normal and its light triangle that counts as a fit
SHADE_RAYS = 72
SHADE_BEND = .06                    # an edge is cut when the shade at its middle is this far from the average
WINDOW = {'name': 'x1 | Optical glass', 'alphaMode': 'BLEND',
          'pbrMetallicRoughness': {'baseColorFactor': [.5, .62, .7, .16], 'metallicFactor': 0, 'roughnessFactor': .05}}


@dataclass
class Piece:
    """Triangles in metres with one material, a linear colour and optional corner normals."""

    triangles: np.ndarray
    material: str
    colour: np.ndarray
    normals: np.ndarray | None = None
    crease: float = 38.

    def axes(self) -> np.ndarray:
        return crease_normals(self.triangles, self.crease) if self.normals is None else self.normals


def look(part: str) -> tuple:
    for pattern, material, colour in LOOKS:
        if re.fullmatch(pattern, part):
            return material, colour
    return DEFAULT_LOOK


def is_part(pattern: str):
    return lambda body: re.fullmatch(pattern, body['part']) is not None


def in_group(pattern: str):
    return lambda body: re.match(pattern, body['name']) is not None


# --- Detailed bodies ---------------------------------------------------------------------------------------------

def visible_bodies(sources: Path) -> tuple:
    """Hull without its thrusters and everything that only shows with a cover off, plus one propeller."""
    cad = load_mesh_set(sources / 'x1.npz', TO_GAME)
    propeller = cad.pick(cad.bodies_where(lambda body: body['name'] == 'thrusters.front_port.impeller'))
    hidden = cad.bodies_where(is_part(INNER)) | cad.bodies_where(in_group(INNER_GROUPS))
    clear = cad.bodies_where(is_part(CLEAR))
    solid = cad.pick(~hidden & ~clear)
    # Whole bodies give better normals than what is left of them, where a cover dips under another part.
    solid.normals = np.zeros_like(solid.triangles)
    kept = ~solid.bodies_where(is_part(REBUILT))
    solid.normals[kept] = body_normals(solid.pick(kept))
    seen = drop_hidden(solid, 24, step=.004)
    screws = np.unique(seen.owner[seen.bodies_where(is_part('screw|washer'))])
    whole = cad.pick(np.isin(cad.owner, screws))
    return seen.pick(~seen.bodies_where(is_part(REBUILT))), whole, cad.pick(clear), propeller


def body_normals(mesh: MeshSet) -> np.ndarray:
    """Corner normals inside each body: offset bodies never share a vertex."""
    return crease_normals(mesh.triangles + (mesh.owner * 7.)[:, None, None], 32.)


def borrowed_normals(low: np.ndarray, high: np.ndarray, smooth: np.ndarray, error: float) -> np.ndarray:
    """Normals of the detailed surface at the vertices the simplifier kept, so that removed fillets still shade round.

    Of the normals at one vertex the one closest to the light triangle wins, which keeps hard edges hard. A vertex
    taken from the wall of a groove has none for the surface around it: then the nearest one that fits is used. A face
    that fits nothing keeps its own, except slivers, whose own direction means nothing.
    """
    cross = np.cross(low[:, 1] - low[:, 0], low[:, 2] - low[:, 0])
    longest = np.linalg.norm(low - np.roll(low, -1, 1), axis=2).max(1)
    sliver = np.linalg.norm(cross, axis=1) < longest * np.maximum(error * 4, longest * .03)
    flat = np.repeat(unit(cross), 3, 0)
    rows = np.concatenate([np.round(high.reshape(-1, 3) / 2e-6), np.round(smooth.reshape(-1, 3) * 50)], 1)
    _, first = np.unique(rows.astype(np.int64), axis=0, return_index=True)
    points, normals = high.reshape(-1, 3)[first], smooth.reshape(-1, 3)[first]
    distance, index = cKDTree(points).query(low.reshape(-1, 3), k=32, distance_upper_bound=max(error * 1.5, 1e-5))
    fit = (np.concatenate([normals, np.zeros((1, 3))])[index] * flat[:, None]).sum(2)
    fit[~np.isfinite(distance)] = -9
    here = np.where(distance < 3e-6, fit, -9)
    corner = np.arange(len(flat))
    best = here.argmax(1)
    poor = here[corner, best] < FITS
    best[poor] = np.where((fit[poor] >= FITS).any(1), (fit[poor] >= FITS).argmax(1), fit[poor].argmax(1))
    result = normals[index[corner, best]]
    own = (fit[corner, best] < .35) & ~np.repeat(sliver, 3)
    result[own] = flat[own]
    return result.reshape(-1, 3, 3)


def simplified(mesh: MeshSet, modules, work, level: Level) -> list:
    """Covers and machined parts by look, each with the error that its size allows."""
    pieces = []
    looks = np.array([' '.join(look(body['part'])) for body in mesh.bodies])[mesh.owner]
    skin = mesh.bodies_where(is_part(SKINS))
    for name in np.unique(looks):
        for smooth_cover, error in ((True, level.skin), (False, level.parts)):
            chosen = (looks == name) & (skin == smooth_cover)
            if not chosen.any():
                continue
            material, colour = name.split(' ')
            high = mesh.triangles[chosen]
            low = simplify(modules, high, 12, error, work / 'simplify', normals=mesh.normals[chosen], bend=level.bend)
            if len(low):
                normals = borrowed_normals(low, high, mesh.normals[chosen], error)
                pieces.append(Piece(low, material, linear(colour), normals))
    return pieces


# --- Turned and drawn parts --------------------------------------------------------------------------------------

def game(triangles: np.ndarray) -> np.ndarray:
    """CAD millimetres to game metres."""
    return triangles @ TO_GAME[:3, :3].T + TO_GAME[:3, 3]


def pod_frame(place: str, side: int) -> np.ndarray:
    """4x4 matrix from the thruster's own frame (mm, thrust along Z) to the CAD. Starboard frames are mirrored."""
    origin, axis, across = PODS[place]
    mirror = np.array([side, 1, 1])
    z = unit(np.array(axis, float) * mirror)
    x = np.array(across, float) * mirror
    x = unit(x - z * (x @ z))
    matrix = np.eye(4)
    matrix[:3, :3] = np.stack([x, np.cross(z, x), z], 1)
    matrix[:3, 3] = np.array(origin, float) * mirror
    return matrix


def placed(triangles: np.ndarray, matrix: np.ndarray) -> np.ndarray:
    return triangles @ matrix[:3, :3].T + matrix[:3, 3]


def about_z(triangles: np.ndarray, turn: float) -> np.ndarray:
    c, s = np.cos(turn), np.sin(turn)
    return triangles @ np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]]).T


def grooves(profile: list, heights, radius: float, depth: float = .9, width: float = .7) -> list:
    """Add V grooves to the straight outer wall of a turned profile that runs upwards."""
    cuts = [(z + step, radius - cut) for z in heights for step, cut in ((-width, 0), (0, depth), (width, 0))]
    return sorted([*profile, *cuts])


def nozzle(sides: int, fine: bool) -> np.ndarray:
    outside = [(-33, 62.5), (-31.5, 64), (-10, 67), (21, 67), (24, 66.6), (31.5, 65.4), (33, 64.2)]
    if fine:
        outside = grooves(outside, (-4, 4, 12, 18), 67)
    inside = [(33, 63.6), (32, 62.6), (22, 58.6), (15, 57.5), (-23, 57.5), (-31.8, 58.3), (-33, 59.4)]
    return lathe([*outside, *inside, outside[0]], sides)


def motor(sides: int, fine: bool) -> np.ndarray:
    """Pressure housing on the thrust axis with its front boss, struts, seams and domed cable end."""
    dome = [(-131, 0), (-131, 11), (-129.6, 15.5), (-126, 20), (-119.6, 22.8), (-119, 23), (-119, 29.4), (-118.4, 30)]
    wall = [(-110.6, 30), (-110, 29.3), (-109.4, 30), (-38.6, 30), (-38, 29.3), (-37.4, 30)] if fine else []
    front = [(-32.6, 30), (-32, 29.4), (-32, 20), (-18.6, 20), (-18, 19.4), (-18, 6)]
    if not fine:
        dome = [(-131, 0), (-131, 11), (-126, 20), (-119, 23), (-119, 30)]
        front = [(-32, 30), (-32, 20), (-18, 20), (-18, 6)]
    parts = [lathe([*dome, *wall, *front], sides)]
    strut = prism(rounded(38, 9, centre=(38, 0)), -31, -19)
    parts += [about_z(strut, index * 2 * np.pi / 3) for index in range(3)]
    return np.concatenate(parts)


def bent(path, radius: float, steps: int) -> np.ndarray:
    """Polyline with its corners rounded by arcs of ``radius`` as far as the legs allow.

    ``steps``: points per arc. One is its middle, none leaves the corner as it is.
    """
    path = np.asarray(path, float)
    points = [path[0]]
    for before, corner, after in zip(path, path[1:], path[2:]):
        a, b = unit(before - corner), unit(after - corner)
        half = np.arccos(np.clip(a @ b, -1, 1)) / 2
        if steps < 1 or half > 1.5:
            points.append(corner)
            continue
        room = .5 * min(np.linalg.norm(before - corner), np.linalg.norm(after - corner))
        reach = min(radius / np.tan(half), room)
        middle = corner + unit(a + b) * reach / np.cos(half)
        start, end = corner + a * reach - middle, corner + b * reach - middle
        for share in np.linspace(0, 1, steps) if steps > 1 else (.5,):
            way = start * (1 - share) + end * share
            points.append(middle + unit(way) * np.linalg.norm(start))
    points.append(path[-1])
    return np.array(points)


def bar(path, radius: float, sides: int, ends: bool = False) -> np.ndarray:
    """Tube without end discs, which are buried in the parts they join."""
    triangles = tube(path, radius, sides)
    return triangles if ends else triangles[:2 * sides * (len(path) - 1)]


def cage(sides: int, turns: int) -> list:
    """Wire guard: two hoops, six rods and the collar on the motor."""
    angle = np.arange(sides + 1) * 2 * np.pi / sides
    hoops = []
    for height in (-42, 42):
        section = [(height + 2 * np.sin(a), 75 + 2 * np.cos(a)) for a in angle]
        hoops.append(lathe(section, turns))
    path = bent([[75, 0, 42], [75, 0, -42], [32.6, 0, -57]], 6, 3 if sides > 4 else 0)
    rods = [about_z(bar(path, 2, sides), index * np.pi / 3 + np.pi / 6) for index in range(6)]
    collar = lathe([(-62, 30), (-62, 33.5), (-53, 33.5), (-53, 30)], max(turns // 2, 8))
    return [np.concatenate(hoops + rods), collar]


def pod_pieces(level: Level) -> list:
    """The still parts of one thruster in its own frame, in millimetres."""
    fine = level.fasteners == 'heads'
    material, colour = look('nozzle')
    wires, collar = cage(level.wire, {44: 40, 28: 24, 14: 14}[level.nozzle])
    steel, bright = look('cage')
    pieces = [
        Piece(nozzle(level.nozzle, fine), material, linear(colour)),
        Piece(motor(level.motor, fine), material, linear(colour)),
        Piece(wires, steel, linear(bright), crease=130),
        Piece(collar, steel, linear(bright)),
    ]
    if fine:
        heads = [screw_head(4, 'heads') @ np.array([[0, 0, -1], [0, 1, 0], [1, 0, 0]]) + [66, 0, -25]]
        heads = [about_z(heads[0], index * 2 * np.pi / 3) for index in range(3)]
        tail = screw_head(3, 'heads') @ np.array([[1, 0, 0], [0, -1, 0], [0, 0, -1]])
        heads += [about_z(tail + [27.5, 0, -119], np.pi / 6 + index * np.pi / 3) for index in range(6)]
        gland = lathe([(-150, 3.4), (-150, 6), (-145, 8), (-137, 8), (-137, 9), (-131, 9)], 6)
        pieces.append(Piece(np.concatenate([*heads, gland]), steel, linear(bright)))
    return pieces


def screw_head(size: float, style: str, sides: int = 10) -> np.ndarray:
    """Socket head on the plane z = 0. ``caps`` is only the top face, for a level seen from a few metres."""
    radius = .75 * size + .5
    if style == 'caps':
        return lathe([(0, radius), (size, radius * .9), (size, 0)], 6)
    turn = np.arange(6) * np.pi / 3
    key = np.stack([np.cos(turn), np.sin(turn)], 1) * .8 * size / np.sqrt(3)
    outline = np.stack([np.cos(np.arange(sides) * 2 * np.pi / sides), np.sin(np.arange(sides) * 2 * np.pi / sides)], 1)
    top = prism(outline * (radius - .1 * size), size - .01, size, [key], bottom=False)
    top = top[2 * sides + 12:]
    socket = prism(key[::-1], .5 * size, size, bottom=False)
    floor = prism(key, 0, .5 * size, bottom=False)[12:]
    return np.concatenate([lathe([(0, radius), (.9 * size, radius), (size, radius - .1 * size)], sides, phase=0),
                           top, socket[:12], floor])


def fastener(triangles: np.ndarray, style: str) -> np.ndarray:
    """Light screw head or washer with the axis, place and size of a detailed one (CAD millimetres)."""
    cross = np.cross(triangles[:, 1] - triangles[:, 0], triangles[:, 2] - triangles[:, 0])
    area = np.linalg.norm(cross, axis=1, keepdims=True)
    normal = cross / np.maximum(area, 1e-12)
    values, vectors = np.linalg.eigh((normal * area).T @ normal)
    # Around the axis of a turned part two of the three spreads are equal.
    axis = vectors[:, 0 if values[1] - values[0] > values[2] - values[1] else 2]
    points = triangles.reshape(-1, 3)
    middle = (points.max(0) + points.min(0)) / 2
    along = (points - middle) @ axis
    out = np.linalg.norm(points - middle - along[:, None] * axis, axis=1)
    rim = along[out > out.max() * .985]
    centre = (rim.max() + rim.min()) / 2
    if centre < 0:
        axis, along, rim = -axis, -along, -rim
    side = unit(np.cross(axis, [0, 0, 1.] if abs(axis[2]) < .8 else [1., 0, 0]))
    basis = np.stack([side, np.cross(axis, side), axis])
    height = np.ptp(rim)
    if np.ptp(along) < height * 1.3:                       # a washer has no shank
        shape = lathe([(-height / 2, out.max()), (height / 2, out.max()), (height / 2, out.max() * .45)], 12)
        return shape @ basis + middle if style == 'heads' else np.zeros((0, 3, 3))
    size = height / .9
    return screw_head(size, style) @ basis + middle + axis * rim.min()


def fasteners(screws: MeshSet, style: str) -> list:
    if not style:
        return []
    shapes = []
    back = np.linalg.inv(TO_GAME)
    for index in np.unique(screws.owner):
        detailed = screws.triangles[screws.owner == index] @ back[:3, :3].T + back[:3, 3]
        shapes.append(fastener(detailed, style))
    material, colour = look('screw')
    return [Piece(game(np.concatenate(shapes)), material, linear(colour))]


def cables(bodies: list, level: Level) -> list:
    """Outside cables along the centre lines of the CAD. The tether stops at the top of its boot."""
    pieces = []
    for body in bodies:
        if body['part'].startswith('wire_in_'):
            continue
        for run in body.get('tubes', []):
            if run['d'] < 5:
                continue
            path = bent(run['path'], run['bend'], level.bends)
            if body['part'] == 'wire_tether':
                path = below(path, CABLE_TOP)
            if len(path) < 2:
                continue
            material, colour = look(body['part'])
            shape = game(bar(path, run['d'] / 2, level.cable, body['part'] == 'wire_tether'))
            pieces.append(Piece(shape, material, linear(colour), crease=130))
    return pieces


def below(path: np.ndarray, top: float) -> np.ndarray:
    """The part of a path under a height, cut on the crossing leg."""
    result = []
    for a, b in zip(path, path[1:]):
        low, high = a[2] <= top, b[2] <= top
        if low:
            result.append(a)
        if low != high:
            result.append(a + (b - a) * (top - a[2]) / (b[2] - a[2]))
    if path[-1][2] <= top:
        result.append(path[-1])
    return np.array(result)


# --- Assembly ----------------------------------------------------------------------------------------------------

def still_pieces(detailed: tuple, modules, work, level: Level) -> tuple:
    """Everything that does not spin, in game metres, without what the finished light hull covers, and its tracer."""
    solid, screws, _, _ = detailed
    pieces = simplified(solid, modules, work, level)
    pieces += fasteners(screws, level.fasteners) + cables(solid.bodies, level)
    for place in PODS:
        for side in (1, -1):
            matrix = pod_frame(place, side)
            for piece in pod_pieces(level):
                pieces.append(Piece(game(placed(piece.triangles, matrix)), piece.material, piece.colour,
                                    crease=piece.crease))
    return uncovered(pieces, 40)


def uncovered(pieces: list, rays: int) -> tuple:
    """Drop light triangles that no outside viewpoint can see. The tracer keeps them, because they still shade."""
    axes = [piece.axes() for piece in pieces]
    count = np.concatenate([np.full(len(piece.triangles), index) for index, piece in enumerate(pieces)])
    soup = MeshSet(np.concatenate([piece.triangles for piece in pieces]), np.arange(len(count)), [])
    tracer = Tracer(soup.triangles)
    flat = face_normals(soup.triangles)
    keep = np.zeros(len(count), bool)
    for index, (u, v) in enumerate(((1 / 3, 1 / 3), (.06, .06), (.88, .06), (.06, .88), (.47, .47), (.47, .06),
                                    (.06, .47))):
        rest = ~keep
        a, b, c = (soup.triangles[rest, corner] for corner in range(3))
        point = a * (1 - u - v) + b * u + c * v
        keep[rest] = tracer.open_fraction(point, flat[rest], rays, seed=index) > 0
    rest = np.nonzero(~keep)[0]
    keep[rest] = partly_open(soup.triangles[rest], flat[rest], tracer, rays, .004)
    result = []
    for index, piece in enumerate(pieces):
        mine = keep[count == index]
        if mine.any():
            result.append(Piece(piece.triangles[mine], piece.material, piece.colour, axes[index][mine]))
    return result, tracer


# --- Shade and files ---------------------------------------------------------------------------------------------

def daylight(points: np.ndarray, normals: np.ndarray, tracer: Tracer) -> np.ndarray:
    """Share of open sky close to the surface, softened because direct light casts its own shadows."""
    # The rays are random per point: corners that meet in one vertex need the same answer to stay one vertex.
    rows = np.concatenate([np.round(points / 2e-6), np.round(normals * 200)], 1).astype(np.int64)
    _, first, inverse = np.unique(rows, axis=0, return_index=True, return_inverse=True)
    points, normals = points[first], normals[first]
    share = tracer.open_fraction(points + normals * .0012, normals, SHADE_RAYS, reach=.13, seed=5)
    return (.3 + .7 * np.clip(share * 1.12, 0, 1))[inverse.reshape(-1)]


def refined(piece: Piece, tracer: Tracer, level: Level) -> np.ndarray:
    """Corners as position, normal and shade. Long edges are cut where the shade bends, so that large faces keep it."""
    axes = piece.axes()
    shade = daylight(piece.triangles.reshape(-1, 3), axes.reshape(-1, 3), tracer).reshape(-1, 3, 1)
    corner = np.concatenate([piece.triangles, axes, shade], 2)
    for _ in range(level.cuts):
        after = np.roll(corner, -1, 1)
        middle = (corner + after) / 2
        middle[..., 3:6] = unit(middle[..., 3:6])
        long = np.linalg.norm(corner[..., :3] - after[..., :3], axis=2) > level.shade_step
        if not long.any():
            break
        expected = middle[long][:, 6]
        middle[long, 6] = daylight(middle[long][:, :3], middle[long][:, 3:6], tracer)
        marked = np.zeros(long.shape, bool)
        marked[long] = np.abs(middle[long][:, 6] - expected) > SHADE_BEND
        # Both triangles on an edge are cut, or a gap would open between them.
        _, edge = np.unique(np.round(middle[..., :3].reshape(-1, 3) / 2e-6).astype(np.int64), axis=0,
                            return_inverse=True)
        edge = edge.reshape(-1)
        marked = (np.bincount(edge, marked.reshape(-1)) > 0)[edge].reshape(marked.shape)
        if not marked.any():
            break
        corner = cut(corner, middle, marked)
    return corner


def cut(corner: np.ndarray, middle: np.ndarray, marked: np.ndarray) -> np.ndarray:
    """Split triangles at the middle of their marked edges. Edge k runs from corner k to the next one."""
    count = marked.sum(1)
    a, b, c = (corner[count == 3, index] for index in range(3))
    ab, bc, ca = (middle[count == 3, index] for index in range(3))
    quarters = ((a, ab, ca), (ab, b, bc), (ca, bc, c), (ab, bc, ca))
    result = [corner[count == 0], *(np.stack(face, 1) for face in quarters)]
    for number in (1, 2):
        rows = np.nonzero(count == number)[0]
        # Turn the triangle: one mark lies on its first edge, two on the first and the second.
        first = marked[rows].argmax(1) if number == 1 else (marked[rows].argmin(1) + 1) % 3
        order = (first[:, None] + np.arange(3)) % 3
        a, b, c = np.moveaxis(corner[rows[:, None], order], 1, 0)
        ab, bc, _ = np.moveaxis(middle[rows[:, None], order], 1, 0)
        faces = ((a, ab, c), (ab, b, c)) if number == 1 else ((ab, b, bc), (a, ab, bc), (a, bc, c))
        result += [np.stack(face, 1) for face in faces]
    return np.concatenate(result)


def indexed(corner: np.ndarray, colour: np.ndarray):
    """Points, normals, faces and shaded colours of corners with position, normal and shade."""
    rows = corner.reshape(-1, 7)
    rows = np.concatenate([rows[:, :3].round(6), rows[:, 3:6].round(2), (rows[:, 6:] * colour).round(4)], 1)
    unique, faces = np.unique(rows, axis=0, return_inverse=True)
    faces = faces.reshape(-1, 3)
    faces = faces[(faces[:, 0] != faces[:, 1]) & (faces[:, 1] != faces[:, 2]) & (faces[:, 0] != faces[:, 2])]
    return unique[:, :3], unit(unique[:, 3:6]), faces, unique[:, 6:]


def write_hull(writer: GlbWriter, pieces: list, tracer: Tracer, level: Level) -> dict:
    """One mesh per material for everything that stands still. Returns the material numbers."""
    materials = {}
    for name, (title, rough, metal) in MATERIALS.items():
        surface = {'baseColorFactor': [1, 1, 1, 1], 'metallicFactor': metal, 'roughnessFactor': rough}
        shapes = [indexed(refined(piece, tracer, level), piece.colour) for piece in pieces if piece.material == name]
        if not shapes:
            continue
        materials[name] = writer.material({'name': title, 'pbrMetallicRoughness': surface})
        start = np.cumsum([0, *(len(shape[0]) for shape in shapes)])
        points, normals, _, colours = (np.concatenate([shape[part] for shape in shapes]) for part in range(4))
        faces = np.concatenate([shape[2] + first for shape, first in zip(shapes, start)])
        mesh = writer.mesh(f'x1_{name}', materials[name], points, normals, faces, None, colours)
        writer.node(f'x1_{name}', mesh=mesh)
        print(' ', name, len(faces), 'triangles', len(points), 'vertices')
    return materials


def write_rotors(writer: GlbWriter, propeller: MeshSet, material: int, modules, work, level: Level) -> None:
    """Six rotor nodes on the thrust axes. Both hands of the propeller are shared by their three thrusters."""
    frame = TO_GAME @ pod_frame('FRONT', 1)
    back = np.linalg.inv(frame)
    own = (propeller.triangles @ back[:3, :3].T + back[:3, 3]) * .001
    low = simplify(modules, own, 12, level.rotor, work / 'simplify')
    axes = borrowed_normals(low, own, crease_normals(own, 32.), level.rotor)
    piece = Piece(low, 'alloy', linear(look('impeller')[1]), axes)
    around = [part.triangles * .001 for part in pod_pieces(level)]
    corner = refined(piece, Tracer(np.concatenate([own, *around])), level)
    points, normals, faces, colours = indexed(corner, piece.colour)
    flip = np.array([1, -1, 1])
    meshes = {1: writer.mesh('x1_propeller_port', material, points, normals, faces, None, colours),
              -1: writer.mesh('x1_propeller_starboard', material, points * flip, normals * flip, faces[:, ::-1], None,
                              colours)}
    print('  propeller', len(faces), 'triangles')
    for place in PODS:
        for side, name in ((1, 'PORT'), (-1, 'STBD')):
            pose = TO_GAME @ pod_frame(place, side)
            turn = pose[:3, :3] * 1000
            writer.node(f'ROTOR_{name}_{place}', mesh=meshes[side], translation=pose[:3, 3].tolist(),
                        rotation=quaternion(turn),
                        extras={'role': 'rotor', 'axis': turn[:, 2].round(5).tolist()})


def write_windows(writer: GlbWriter, clear: MeshSet, tracer: Tracer, modules, work, level: Level) -> None:
    """Outer faces of the lamp and camera windows, so that they blend only once."""
    flat = unit(np.cross(clear.triangles[:, 1] - clear.triangles[:, 0], clear.triangles[:, 2] - clear.triangles[:, 0]))
    middle = clear.triangles.mean(1)
    inside, _ = Tracer(clear.triangles).hit(middle + flat * 2e-5, flat)
    outside = (inside < 0) & (tracer.open_fraction(middle, flat, 24) > .2)
    low = simplify(modules, clear.triangles[outside], 12, max(level.parts, .0003), work / 'simplify')
    corner = np.concatenate([low, crease_normals(low, 40.), np.ones((len(low), 3, 1))], 2)
    points, normals, faces, _ = indexed(corner, np.ones(3))
    writer.node('x1_window', mesh=writer.mesh('x1_window', writer.material(WINDOW), points, normals, faces))


def file_report(path: Path) -> dict:
    raw = path.read_bytes()
    doc = json.loads(raw[20:20 + int.from_bytes(raw[12:16], 'little')])
    meshes = [doc['meshes'][node['mesh']]['primitives'] for node in doc['nodes'] if 'mesh' in node]
    drawn = [doc['accessors'][part['indices']]['count'] // 3 for parts in meshes for part in parts]
    return {'file': path.name, 'bytes': len(raw), 'triangles_drawn': sum(drawn), 'draw_calls': len(drawn),
            'materials': len(doc['materials']), 'nodes': len(doc['nodes']), 'mesh_nodes': len(meshes),
            'rotors': [node['name'] for node in doc['nodes'] if node.get('extras', {}).get('role') == 'rotor'],
            'extensions': doc.get('extensionsUsed', [])}


def write_report(target: Path, models: Path) -> None:
    """Sizes of the three files, next to those of the hull they replaced (docs/design/vehicle/x1-baseline.md)."""
    notes = {'lod0_over_2mb_reason': 'Covers with modelled seams and 6 thrusters with turned guards, propellers and '
             'screw heads, drawn without textures: the shade is baked into the vertices.'}
    report = {'source': 'cad/pack_detailed_models.py x1', 'draw_call_budget': 40, 'replaced': REPLACED,
              'lods': [file_report(models / level.file) for level in LEVELS], 'notes': notes}
    target.write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')


def write_level(writer: GlbWriter, detailed: tuple, modules, work, level: Level) -> None:
    _, _, clear, propeller = detailed
    pieces, tracer = still_pieces(detailed, modules, work, level)
    materials = write_hull(writer, pieces, tracer, level)
    write_rotors(writer, propeller, materials['alloy'], modules, work, level)
    write_windows(writer, clear, tracer, modules, work, level)
    writer.anchors(ANCHORS, CABLE_REST, CENTRE_HEIGHT)
