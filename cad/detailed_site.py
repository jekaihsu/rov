"""Fixed site structures from CAD: fittings of the net pen and the jacket above the water.

These parts carry no textures. Each vertex holds the paint colour times baked daylight, and the viewer binds the
result to its own materials (viewer/pen_fittings.js, viewer/site_topside.js). CAD parts without a collision shape
stay above the water: the pen's feed line, hanging camera and corner plates and the jacket's cable tube are left
out, because the vehicle would pass through them.
"""
from __future__ import annotations

import re
from pathlib import Path

import numpy as np

from detailed_bake import MeshSet, Tracer, crease_normals, drop_hidden, load_mesh_set
from detailed_deck import reduce_node
from detailed_shapes import lathe

# CAD is Z up in millimetres, the game Y up in metres: X stays, Z becomes Y and -Y becomes Z.
SITE_AXES = np.array([[1, 0, 0, 0], [0, 0, 1, 0], [0, -1, 0, 0], [0, 0, 0, 1000]]) / 1000
# The viewer may draw at most 0.1 m outside a collision shape (tests/test_scene_consistency.py). Lugs that reach
# further from their pipe are drawn in to this distance: pipe axes (from the middle of the collar) and reach in
# metres.
WET_REACH = {'bay': (((-.4, 0), (.4, 0)), .3), 'clamp': (((.4, 0),), .3), 'band': (((-.4, 0),), .205)}
ANCHOR_EYE_SCALE = .4
FASTENERS = r'.*(bolt|nut|washer|grub|gasket|screw|pin|nipple).*'
# Parts reduced on their own with a smaller error in metres, near and in the light level (None: like the rest): a door
# thinner than the common error, and flat or slender parts that a coarse collapse would tear apart.
OWN_ERROR = ((r'door_leaf', (.008, .008)),
             (r'rail.*|.*_rail|rest_guard|stringer|ladder|landing|gate|tread|tee|hold_bar|land_frame|land_stub'
              r'|light_pole|deck_plate', (None, .012)))
OWN_TARGET = 100
DROPPED = (r'', r'hexbolt')                                       # parts left out near and in the light level
# Round parts turned anew, so that they stay round: sides near and in the light level (0 keeps the CAD shape there).
ROUND = {'leg_tube_y': (24, 16), 'leg_can_y': (24, 16), 'hor_4': (16, 12), 'hor_5': (16, 12), 'xb_low': (16, 12),
         'xb_up': (16, 12), 'xb_thru': (16, 12), 'centre_can': (48, 32), 'post': (0, 10), 'buoy_shell': (0, 20)}
# Their ends are open, so some must be longer (metres) to reach into the part they meet: the sleeve round a leg joint
# or the crossing of two braces.
LONGER = {'leg_tube_y': .4, 'xb_low': .9, 'xb_up': .9}
UPRIGHT = {'centre_can', 'buoy_shell'}
SHADE_RING = .35            # near level: extra ring this far from a tube's ends, which keeps the joint's shade there
SLEEVE, TAPER = 1.11, .1    # near level: thicker sleeve of a brace round a crossing, and its welded slope in metres
CREASE = 62.                # degrees; tubes with six sides or more are shaded round
PALETTE = {'#7b8b92': '#5d6b71', '#d9b233': '#e2ab1f', '#f0c94a': '#f2c230'}


def linear(colour: str) -> np.ndarray:
    value = np.array([int(colour[i:i + 2], 16) for i in (1, 3, 5)]) / 255
    return np.where(value <= .04045, value / 12.92, ((value + .055) / 1.055) ** 2.4)


def middles(mesh: MeshSet) -> np.ndarray:
    """Box centre of each body, NaN when nothing of it is left."""
    out = np.full((len(mesh.bodies), 3), np.nan)
    owner, starts = np.unique(mesh.owner, return_index=True)        # bodies lie one after the other
    low = np.minimum.reduceat(mesh.triangles.min(1), starts)
    high = np.maximum.reduceat(mesh.triangles.max(1), starts)
    out[owner] = (low + high) / 2
    return out


def turned(mesh: MeshSet, degrees: float, shift=(0, 0, 0)) -> MeshSet:
    """The mesh turned about the vertical axis so that a place at ``degrees`` lands on +X, then moved."""
    angle = np.radians(degrees)
    c, s = np.cos(angle), np.sin(angle)
    matrix = np.array([[c, 0, -s], [0, 1, 0], [s, 0, c]])
    return MeshSet(mesh.triangles @ matrix.T + np.array(shift), mesh.owner, mesh.bodies)


def near_azimuth(centres, degrees: float, width: float, radii=(0, 99)) -> np.ndarray:
    azimuth = np.degrees(np.arctan2(-centres[:, 2], centres[:, 0]))
    radius = np.hypot(centres[:, 0], centres[:, 2])
    turn = np.abs((azimuth - degrees + 180) % 360 - 180)
    return (turn < width) & (radius > radii[0]) & (radius < radii[1])


# Part name: bodies, azimuth in degrees, half width, radii, shift after turning, triangles (near, light) and error.
# Collar parts have their origin 18.4 m from the pen's centre, between the two pipes (RING in pen_fittings.js).
PEN_PARTS = {
    'bay': (r'bracket|hexbolt|post|tee|hold_bar', -.75, 1.2, (17.5, 19.5), (-18.4, 0, 0), (560, 170), .009),
    'band': (r'sinker_band', -.75, 1.2, (17.5, 19.5), (-18.4, 16, 0), (90, 40), .006),
    'clamp': (r'clamp_top|clamp_low|m\d+.*', 45, 1.4, (18.4, 19.4), (-18.4, 0, 0), (420, 160), .006),
    'lamp': (r'lamp_.*|rail_clamp_low', .3, .8, (18.4, 19.2), (-18.4, 0, 0), (420, 150), .004),
    'control': (r'box_.*|solar_.*|lamp_mast|rail_clamp_low|gland', 13.9, 1.4, (17.8, 19.2), (-18.4, 0, 0), (900, 300),
                .005),
    'buoy': (r'buoy_.*|lamp_.*', 45, 1.4, (33, 35), (-33.941, 0, 0), (900, 90), .008),
    'anchor': (r'anchor.*', 45, 2, (42, 45.5), (-43.941, 24.7, 0), (260, 110), .008),
}


def draw_in(triangles: np.ndarray, axes, reach: float) -> None:
    """Pull vertices below the rail towards the nearest pipe until they lie within ``reach`` of its axis."""
    points = triangles.reshape(-1, 3)
    wet = points[:, 1] < .05 if axes[-1][0] > 0 else np.ones(len(points), bool)
    offsets = np.stack([points[:, :2] - np.array(axis) for axis in axes])
    distance = np.linalg.norm(offsets, axis=2)
    nearest = distance.argmin(0)
    rows = np.arange(len(points))
    far = wet & (distance[nearest, rows] > reach)
    scale = reach / distance[nearest, rows][far]
    middle = np.array(axes)[nearest][far]
    points[far, :2] = middle + offsets[nearest, rows][far] * scale[:, None]


PEN_GROUPS = {'bay': ('collar', 'walk'), 'band': ('sink',), 'clamp': ('moor',), 'lamp': ('lamp',),
              'control': ('box',), 'buoy': ('buoy', 'lamp'), 'anchor': ('moor',)}


def pen_parts(sources: Path) -> dict:
    """One of each repeated fitting, turned so that its place on the ring lies on +X."""
    pen = load_mesh_set(sources / 'pen.npz', SITE_AXES)
    centres = middles(pen)
    parts = {}
    for name, (pattern, azimuth, width, radii, shift, targets, error) in PEN_PARTS.items():
        place = near_azimuth(centres, azimuth, width, radii)
        named = np.array([re.fullmatch(pattern, body['part']) is not None for body in pen.bodies])
        kind = np.array([body['group'] in PEN_GROUPS[name] for body in pen.bodies])
        mesh = pen.pick((place & named & kind)[pen.owner])
        mesh = drop_hidden(turned(mesh, azimuth, shift))
        if name in WET_REACH:
            draw_in(mesh.triangles, *WET_REACH[name])
        if name == 'anchor':
            height = mesh.triangles[..., 1]
            mesh.triangles[..., 1] = np.where(height > .3, .3 + (height - .3) * ANCHOR_EYE_SCALE, height)
        parts[name] = (mesh, targets, error)
    return parts


JACKET_SKIP = (r'tower_stub|grat_.*|rest_grat|sea_cable|cab_core|cab_term|jt_.*|hang_clamp|flood_lead|lamp_board'
               r'|lamp_battery|leg_ring|clip|lock|level_mark|anode.*|mudmat|pile|grout|crown|packer|restrictor'
               r'|bell_plug')
JACKET_FLOOR = .55          # metres above the sea; the game's own painted skin covers the legs lower down
PLAIN_PARTS = ('tread', 'tp_floor', 'container', 'cont_door_l', 'cont_door_r')
LEG_FLOOR = 3.              # the game's sleeve and ragged splash zone lie below
SLAB_SHADE = .92
FRAME_DROP = .03            # the game's grating lies on the beams


def jacket_topside(sources: Path) -> MeshSet:
    """Everything of the jacket above the water that the viewer does not draw itself."""
    jacket = load_mesh_set(sources / 'jacket.npz', SITE_AXES)

    def wanted(body):
        return not re.fullmatch(JACKET_SKIP, body['part']) and not re.fullmatch(FASTENERS, body['part'])

    keep = jacket.bodies_where(wanted) & (jacket.triangles[..., 1].max(1) > JACKET_FLOOR)
    legs = jacket.bodies_where(lambda body: body['group'] == 'leg')
    jacket = jacket.pick(keep & (~legs | (jacket.triangles[..., 1].max(1) > LEG_FLOOR)))
    jacket.triangles[..., 1] = np.maximum(jacket.triangles[..., 1], JACKET_FLOOR)
    legs = jacket.bodies_where(lambda body: body['part'] in ('leg_tube', 'leg_can_y', 'leg_ring', 'leg_tube_y'))
    jacket.triangles[legs, :, 1] = np.maximum(jacket.triangles[legs, :, 1], LEG_FLOOR)
    beams = jacket.bodies_where(lambda body: body['part'].startswith('quad_frame') or body['part'] == 'girder')
    jacket.triangles[beams, :, 1] -= FRAME_DROP
    centres = middles(jacket)
    low, high = centres.copy(), centres.copy()
    for index in np.unique(jacket.owner[jacket.bodies_where(is_plain)]):
        points = jacket.triangles[jacket.owner == index].reshape(-1, 3)
        low[index], high[index] = points.min(0), points.max(0)
    seen = drop_hidden(jacket)
    plain = np.unique(seen.owner[seen.bodies_where(is_plain)])
    slabs = [disc(low[index], high[index]) if seen.bodies[index]['part'] == 'tp_floor'
             else box(low[index], high[index]) for index in plain]
    rest = seen.pick(~seen.bodies_where(is_plain))
    return MeshSet(np.concatenate([rest.triangles, *slabs]),
                   np.concatenate([rest.owner, np.repeat(plain, [len(slab) for slab in slabs])]), seen.bodies)


def is_plain(body: dict) -> bool:
    """Perforated treads, the inner floor plate and the store container are drawn as plain slabs."""
    return body['part'] in PLAIN_PARTS


def is_round(body: dict, level: int) -> bool:
    """Turned anew at this level."""
    return ROUND.get(body['part'], (0, 0))[level] > 0


def disc(low, high) -> np.ndarray:
    """Upright round slab that fills a box."""
    middle = (low + high) / 2
    radius = (high[0] - low[0]) / 2
    return lathe([(low[1], 0), (low[1], radius), (high[1], radius), (high[1], 0)], 24, (middle[0], -middle[2]), 'y')


def box(low, high) -> np.ndarray:
    corners = np.array([[(low, high)[(i >> axis) & 1][axis] for axis in range(3)] for i in range(8)])
    quads = ((0, 4, 6, 2), (1, 3, 7, 5), (0, 1, 5, 4), (2, 6, 7, 3), (0, 2, 3, 1), (4, 5, 7, 6))
    return corners[[corner for a, b, c, d in quads for corner in (a, b, c, a, c, d)]].reshape(-1, 3, 3)


def outline(points: np.ndarray, tolerance: float) -> np.ndarray:
    """The fewest of the (height, radius) points that keep the line within ``tolerance``."""
    along = points[-1] - points[0]
    offset = points - points[0]
    away = np.abs(offset[:, 0] * along[1] - offset[:, 1] * along[0]) / np.linalg.norm(along)
    far = int(away.argmax())
    if away[far] <= tolerance:
        return points[[0, -1]]
    return np.concatenate([outline(points[:far + 1], tolerance), outline(points[far:], tolerance)[1:]])


def tube(triangles: np.ndarray, sides: int, longer: float, ringed: bool) -> np.ndarray:
    """Plain round tube through a cylindrical body. Only its end zones count: a brace carries stubs half way."""
    points = triangles.reshape(-1, 3)
    cross = np.cross(triangles[:, 1] - triangles[:, 0], triangles[:, 2] - triangles[:, 0])
    weighted = cross / np.sqrt(np.maximum(np.linalg.norm(cross, axis=1), 1e-12))[:, None]
    chosen = np.ones(len(triangles), bool)
    for _ in range(2):
        axis, across, side = np.linalg.eigh(weighted[chosen].T @ weighted[chosen])[1].T
        height = points @ axis
        outer = np.abs(height - (height.min() + height.max()) / 2) > .3 * np.ptp(height)
        chosen = outer.reshape(-1, 3).any(1)
    side = np.cross(axis, across)
    flat = np.column_stack([points @ across, points @ side])
    centre = (flat[outer].min(0) + flat[outer].max(0)) / 2
    distance = np.linalg.norm(flat - centre, axis=1)
    radius = distance[outer].max()
    low, high = height.min(), height.max()
    rings = [(low - longer, radius), (high + longer, radius)]
    if ringed:
        thick = sleeve(height, distance / radius, radius)
        rings[1:1] = [(low + SHADE_RING, radius), *thick, (high - SHADE_RING, radius)]
    return lathe(rings, sides, centre) @ np.stack([across, side, axis])


def sleeve(height: np.ndarray, reach: np.ndarray, radius: float) -> list:
    """Rings of the thicker piece half way along a tube, if it has one. ``reach`` is in radii from the axis."""
    thick = height[(reach > 1.05) & (reach < 1.2)]
    if not len(thick):
        return []
    low, high = thick.min(), thick.max()
    return [(low, radius), (low + TAPER, radius * SLEEVE), (high - TAPER, radius * SLEEVE), (high, radius)]


def spun(triangles: np.ndarray, sides: int) -> np.ndarray:
    """Upright turned body from the greatest radius at each height."""
    points = triangles.reshape(-1, 3)
    centre = (points.min(0) + points.max(0)) / 2
    radius = np.hypot(points[:, 0] - centre[0], points[:, 2] - centre[2])
    level = np.round(points[:, 1], 2)
    heights = np.unique(level)
    widest = np.array([radius[level == height].max() for height in heights])
    profile = outline(np.column_stack([heights, widest]), .012)
    closed = [(profile[0][0], 0), *profile, (profile[-1][0], 0)]
    return lathe(closed, sides, (centre[0], -centre[2]), 'y')


def turned_anew(mesh: MeshSet, chosen, level: int) -> tuple:
    """Fresh round shapes in place of the chosen bodies, with their owners."""
    pieces = []
    for index in np.unique(mesh.owner[chosen]):
        body = mesh.triangles[mesh.owner == index]
        part = mesh.bodies[index]['part']
        sides = ROUND[part][level]
        fresh = spun(body, sides) if part in UPRIGHT else tube(body, sides, LONGER.get(part, 0), level == 0)
        pieces.append((fresh, np.full(len(fresh), index)))
    return np.concatenate([low for low, _ in pieces]), np.concatenate([owner for _, owner in pieces])


def part_mask(mesh: MeshSet, pattern: str) -> np.ndarray:
    return mesh.bodies_where(lambda body: re.fullmatch(pattern, body['part']) is not None)


def reduced(mesh: MeshSet, modules, work, level: int, target: int, error: float) -> tuple:
    """Simplified triangles and owners at the near (0) or the light (1) level."""
    anew = mesh.bodies_where(lambda body: is_round(body, level))
    left = ~(anew | part_mask(mesh, DROPPED[level]))
    groups = []
    for pattern, errors in OWN_ERROR:
        chosen = left & part_mask(mesh, pattern)
        if errors[level] and chosen.any():
            groups.append((chosen, OWN_TARGET, errors[level]))
            left = left & ~chosen
    groups.append((left, target, error))
    pieces = [reduce_node(mesh, chosen, modules, work, share, bound) for chosen, share, bound in groups]
    if anew.any():
        pieces.append(turned_anew(mesh, anew, level))
    return np.concatenate([low for low, _ in pieces]), np.concatenate([owner for _, owner in pieces])


def painted(mesh: MeshSet, tracer: Tracer, modules, work, level: int, target: int, error: float) -> tuple:
    """Simplified part: points, normals, faces and linear vertex colours with baked daylight."""
    low, owner = reduced(mesh, modules, work, level, target, error)
    normals = crease_normals(low, CREASE).reshape(-1, 3)
    paint = np.array([linear(PALETTE.get(body['color'], body['color'])) for body in mesh.bodies])
    rows = np.concatenate([low.reshape(-1, 3), normals, np.repeat(paint[owner], 3, 0)], 1).round(4)
    slab = np.array([is_plain(body) or (level == 1 and is_round(body, 1)) for body in mesh.bodies])[owner]
    rows = np.column_stack([rows, np.repeat(slab, 3)])
    unique, faces = np.unique(rows, axis=0, return_inverse=True)
    points, normals, colour, slab = unique[:, :3], unique[:, 3:6], unique[:, 6:9], unique[:, 9] > 0
    open_share = tracer.open_fraction(points + normals * .004, normals, 64, reach=.25, seed=5)
    shade = .6 + .4 * np.clip(open_share * 1.15, 0, 1)
    shade[slab] = SLAB_SHADE                               # shade at far corners would streak along the part
    return points, normals, faces.reshape(-1, 3), colour * shade[:, None]
