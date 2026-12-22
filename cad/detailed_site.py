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

from detailed_bake import MeshSet, Tracer, crease_normals, drop_hidden, load_mesh_set, simplify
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
# Thin parts that a coarse collapse would tear apart; the light level reduces them on their own, more gently.
SLENDER = r'rail.*|.*_rail|rest_guard|stringer|ladder|landing|gate|tread|post|tee|hold_bar'
SLENDER_ERROR = .012
NEAR_ONLY = r'hexbolt'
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
# A light pair is (bulky, slender).
PEN_PARTS = {
    'bay': (r'bracket|hexbolt|post|tee|hold_bar', -.75, 1.2, (17.5, 19.5), (-18.4, 0, 0), (560, (170, 130)), .009),
    'band': (r'sinker_band', -.75, 1.2, (17.5, 19.5), (-18.4, 16, 0), (90, 40), .006),
    'clamp': (r'clamp_top|clamp_low|m\d+.*', 45, 1.4, (18.4, 19.4), (-18.4, 0, 0), (420, 160), .006),
    'lamp': (r'lamp_.*|rail_clamp_low', .3, .8, (18.4, 19.2), (-18.4, 0, 0), (420, 150), .004),
    'control': (r'box_.*|solar_.*|lamp_mast|rail_clamp_low|gland', 13.9, 1.4, (17.8, 19.2), (-18.4, 0, 0), (900, 300),
                .005),
    'buoy': (r'buoy_.*|lamp_.*', 45, 1.4, (33, 35), (-33.941, 0, 0), (900, 330), .008),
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
               r'|lamp_battery|clip|lock|level_mark|anode.*|mudmat|pile|grout|crown|packer|restrictor|bell_plug')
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


def disc(low, high) -> np.ndarray:
    """Upright round slab that fills a box."""
    middle = (low + high) / 2
    radius = (high[0] - low[0]) / 2
    return lathe([(low[1], 0), (low[1], radius), (high[1], radius), (high[1], 0)], 24, (middle[0], -middle[2]), 'y')


def box(low, high) -> np.ndarray:
    corners = np.array([[(low, high)[(i >> axis) & 1][axis] for axis in range(3)] for i in range(8)])
    quads = ((0, 4, 6, 2), (1, 3, 7, 5), (0, 1, 5, 4), (2, 6, 7, 3), (0, 2, 3, 1), (4, 5, 7, 6))
    return corners[[corner for a, b, c, d in quads for corner in (a, b, c, a, c, d)]].reshape(-1, 3, 3)


def reduced(mesh: MeshSet, modules, work, target, error: float) -> tuple:
    """Simplified triangles and owners. A pair of targets is for the bulky and the slender parts of a light level."""
    if isinstance(target, int):
        return reduce_node(mesh, np.ones(len(mesh.owner), bool), modules, work, target, error)
    slender = mesh.bodies_where(lambda body: re.fullmatch(SLENDER, body['part']) is not None)
    bulky, thin = target
    solid = ~slender & ~mesh.bodies_where(lambda body: re.fullmatch(NEAR_ONLY, body['part']) is not None)
    pieces = [reduce_node(mesh, chosen, modules, work, share, limit)
              for chosen, share, limit in ((solid, bulky, error), (slender, thin, SLENDER_ERROR)) if chosen.any()]
    return np.concatenate([low for low, _ in pieces]), np.concatenate([owner for _, owner in pieces])


def painted(mesh: MeshSet, tracer: Tracer, modules, work, target, error: float) -> tuple:
    """Simplified part: points, normals, faces and linear vertex colours with baked daylight."""
    low, owner = reduced(mesh, modules, work, target, error)
    normals = crease_normals(low, 40).reshape(-1, 3)
    paint = np.array([linear(PALETTE.get(body['color'], body['color'])) for body in mesh.bodies])
    rows = np.concatenate([low.reshape(-1, 3), normals, np.repeat(paint[owner], 3, 0)], 1).round(4)
    slab = np.array([is_plain(body) for body in mesh.bodies])[owner]
    rows = np.column_stack([rows, np.repeat(slab, 3)])
    unique, faces = np.unique(rows, axis=0, return_inverse=True)
    points, normals, colour, slab = unique[:, :3], unique[:, 3:6], unique[:, 6:9], unique[:, 9] > 0
    open_share = tracer.open_fraction(points + normals * .004, normals, 64, reach=.25, seed=5)
    shade = .6 + .4 * np.clip(open_share * 1.15, 0, 1)
    shade[slab] = SLAB_SHADE                               # corner shade would streak across a large flat face
    return points, normals, faces.reshape(-1, 3), colour * shade[:, None]
