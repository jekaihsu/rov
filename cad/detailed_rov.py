"""Observation ROV from its CAD assembly: hull, six shared thrusters, two lamps and the tilting camera.

The CAD origin is on the keel 198 mm under the centre of gravity; X is port and -Y is forward. Thruster positions
and axes in the CAD are the x1 physics values, so Rotor_i nodes stay on the thrust points.
"""
from __future__ import annotations

import re
from pathlib import Path

import numpy as np

from detailed_bake import MeshSet, Tracer, drop_hidden, load_mesh_set, repaint, simplify
from detailed_shapes import lathe, prism, rounded, tube

CENTRE_HEIGHT = 198
TO_GAME = np.array([[.001, 0, 0, 0], [0, 0, .001, -CENTRE_HEIGHT / 1000], [0, -.001, 0, 0], [0, 0, 0, 1]])
PLATE = ('#2e3439', .5, .15, True)
BLACK = ('#1b1f22', .5, 0, False)
ANODISED = ('#343b41', .38, .55, False)
STEEL = ('#c4cace', .26, .95, False)
BOLT = ('#dde1e4', .36, .55, False)
CAMERA_BLACK = ('#454e55', .42, .3, False)
ORANGE = ('#c9601a', .55, 0, False)
FINISHES = {
    'foam_low': ('#b9b4a6', .6, 0, False),
    'foam_top': ('#cdc8ba', .55, 0, False),
    'foam_tape': ('#d9701a', .4, 0, False),
    'side_plate|bulkhead_.*': PLATE,
    'skid|collar_.*|grommet|duct|tail_.*|lamp_clamp.*|dvl_head|hanger_.*|tether_half|tether_saddle': BLACK,
    'gland_boot|cable_(?!tether).*|cable_clip': ('#16191b', .6, 0, False),
    'cable_tether': ('#e6c233', .55, 0, False),
    'propeller': ('#3f474d', .42, 0, False),
    'carrier': ('#59636a', .4, .4, False),
    'motor_body|front_cap|rear_plate|dome_clamp|rear_cap|cell_cap_.*|lamp_body|lamp_bezel|dvl_can': ANODISED,
    'mount_.*|foam_rail': ('#4a5359', .42, .5, False),
    'tube_main|tube_cell': ('#59636b', .34, .7, False),
    'cross_tube|handle|guard_.*|foam_strip|lamp_yoke|dvl_bracket|tether_press|gland|seal_plug|relief_valve': STEEL,
    'screw|nut|washer|csk': BOLT,
    'grip_front|grip_rear|bend_restrictor': ORANGE,
    'anode': ('#8f9496', .7, .5, False),
    'cam_.*|barrel|cheek_.*|servo|lens_ring': CAMERA_BLACK,
    'lens': ('#0b1a24', .06, 0, False),
    'transducer': ('#3a2c26', .6, 0, False),
}
CLEAR = r'dome|lamp_window'
FASTENER = r'screw|nut|washer|csk|oring|cable_core|splice|clip.*'
CAMERA = r'canister\.camera\..*'
LAMP = r'lamp_p\.(body|bezel|reflector|led_board|leds.*|screws.*|oring.*|seal.*)'
THRUSTER = r'thr_front_p(_net)?\..*'
ROTOR = r'propeller|shaft|hub_screw'
# Mounting frames of the CAD assembly: origin in millimetres, thrust axis, local X.
FRAMES = {
    'port_front': ((193, -250, 166), (.5394, -.3196, .7791), (.7293, -.2853, -.6219)),
    'port_aft': ((171, 251, 233), (.4806, .2803, -.831), (.8532, -.3684, .3691)),
    'port_long': ((205, 61, 130), (0, 1, 0), (.883, 0, -.4694)),
}
ORDER = ('port_front', 'stbd_front', 'port_aft', 'stbd_aft', 'port_long', 'stbd_long')
LAMP_PIVOT = np.array([.12, -.02, .348])
CAMERA_PIVOT = np.array([0, .03, .305])
# Tip of the bend restrictor on the lift handle. The drawn cable leaves the hull here (viewer/tether/outlet.js), clear
# of the floats, while the pull acts on the clamp below it.
OUTLET = (0, .268, .02)
CABLE_RADIUS = .005
# Physics reference points in game axes (qysim/vehicles.py, x1), and the outlet.
ANCHORS = {'anchor_camera': (0, .03, .39), 'anchor_tether': (0, .2, .02), 'anchor_lamp_0': (.12, -.02, .36),
           'anchor_lamp_1': (-.12, -.02, .36), 'tether_outlet': OUTLET}
CABLE_REST = [[.281, -.056, -.2, .16], [.135, -.056, -.38, .21]]    # the floats, wide amidships and narrow at the ends
# Shared parts are baked away from the hull so that one place on the vehicle does not shade all copies.
STAGE = {'thruster': np.array([2., 0, 0]), 'propeller': np.array([3., 0, 0])}


def thruster_basis(name: str):
    """Rotation (columns X, thrust axis, Z) and position of a thruster in game axes."""
    side, place = name.split('_')
    origin, axis, across = FRAMES[f'port_{place}']
    mirror = np.array([1 if side == 'port' else -1, 1, 1])
    turn = TO_GAME[:3, :3] * 1000
    up = turn @ (np.array(axis) * mirror)
    x = turn @ (np.array(across) * mirror)
    up = up / np.linalg.norm(up)
    x = x - up * (x @ up)
    x = x / np.linalg.norm(x)
    position = TO_GAME[:3, :3] @ (np.array(origin) * mirror) + TO_GAME[:3, 3]
    return np.stack([x, up, np.cross(x, up)], 1), position


def quaternion(matrix: np.ndarray) -> list:
    """glTF rotation (x, y, z, w) of a proper rotation matrix."""
    w = np.sqrt(max(0, 1 + np.trace(matrix))) / 2
    if w > .1:
        axis = np.array([matrix[2, 1] - matrix[1, 2], matrix[0, 2] - matrix[2, 0], matrix[1, 0] - matrix[0, 1]])
        return [*(axis / (4 * w)).tolist(), float(w)]
    k = int(np.argmax(np.diag(matrix)))
    i, j = (k + 1) % 3, (k + 2) % 3
    size = 2 * np.sqrt(1 + matrix[k, k] - matrix[i, i] - matrix[j, j])
    result = np.zeros(4)
    result[k] = size / 4
    result[i] = (matrix[i, k] + matrix[k, i]) / size
    result[j] = (matrix[j, k] + matrix[k, j]) / size
    result[3] = (matrix[j, i] - matrix[i, j]) / size
    return result.tolist()


def shifted(mesh: MeshSet, turn, offset) -> MeshSet:
    return MeshSet(mesh.triangles @ np.asarray(turn).T + offset, mesh.owner, mesh.bodies)


def guard_wires(rings, first, height, sides, turns) -> np.ndarray:
    """Light finger guard: round-wire rings, six spokes and three tabs, in the CAD thruster frame (mm)."""
    parts = []
    angle = np.arange(sides) * 2 * np.pi / sides
    for radius in rings:
        section = [(height + 1.2 * np.sin(a), radius + 1.2 * np.cos(a)) for a in angle]
        parts.append(lathe(section + section[:1], turns))
    for index in range(6):
        turn = index * np.pi / 3
        way = np.array([np.cos(turn), np.sin(turn), 0])
        parts.append(tube([way * first + [0, 0, height], way * 48 + [0, 0, height]], 1.1, 4)[:16])
    sign = np.sign(height)
    for index in range(3):
        turn = index * 2 * np.pi / 3
        matrix = np.array([[np.cos(turn), -np.sin(turn), 0], [np.sin(turn), np.cos(turn), 0], [0, 0, 1]])
        for size, low, high, centre in (((15.6, 8), 37.5, 39.6, 50.8), ((1.6, 8), 19.5, 37.6, 57.8)):
            box = prism(rounded(*size, 0, centre=(centre, 0)), low, high)
            if sign < 0:
                box = (box * [1, 1, -1])[:, ::-1]
            parts.append(box @ matrix.T)
    return np.concatenate(parts)


def is_part(pattern):
    return lambda body: re.fullmatch(pattern, body['part']) is not None


def is_body(pattern):
    return lambda body: re.fullmatch(pattern, body['name']) is not None


def seen_through(mesh: MeshSet, rays: int) -> MeshSet:
    """Bodies visible from outside when domes and lamp windows are clear."""
    return drop_hidden(mesh.pick(~mesh.bodies_where(is_part(CLEAR))), rays)


def light(mesh: MeshSet, modules, target, error, work) -> np.ndarray:
    """Simplified shape without the fasteners, which only the baked maps keep."""
    solid = mesh.pick(~mesh.bodies_where(is_part(FASTENER)))
    return simplify(modules, solid.triangles, target, error, work / 'simplify')


def own_cable(cad: MeshSet) -> MeshSet:
    """The cable from the canister to the tip of its bend restrictor. The game draws the free part."""
    cable = cad.bodies_where(is_part('cable_tether'))
    free = cable & (cad.triangles[..., 1].max(1) > ANCHORS['anchor_tether'][1])
    kept = cad.pick(~free)
    end = lathe([(0, CABLE_RADIUS), (0, 0)], 12) @ np.array([[1, 0, 0], [0, 0, -1], [0, 1, 0]]) + OUTLET
    body = int(cad.owner[cable][0])
    return MeshSet(np.concatenate([kept.triangles, end]), np.append(kept.owner, np.full(len(end), body)), cad.bodies)


def split_vehicle(sources: Path) -> dict:
    """Detailed bodies by game node, in vehicle metres (thruster parts in their own frame)."""
    cad = own_cable(repaint(load_mesh_set(sources / 'obs.npz', TO_GAME), FINISHES))
    camera = cad.bodies_where(is_body(CAMERA))
    lamp = cad.bodies_where(is_body(LAMP))
    one = cad.bodies_where(is_body(THRUSTER))
    clear = cad.bodies_where(is_part(CLEAR))
    turn, position = thruster_basis('port_front')
    thruster = shifted(cad.pick(one), np.eye(3), -position)
    thruster = seen_through(shifted(thruster, turn.T, 0), 32)
    spinning = thruster.bodies_where(lambda body: re.search(ROTOR, body['name'].split('.')[1]) is not None)
    outside = seen_through(cad, 24)
    keep_hull = ~(outside.bodies_where(is_body(CAMERA)) | outside.bodies_where(is_body(r'thr_.*'))
                  | outside.bodies_where(is_body(LAMP)) | outside.bodies_where(is_body(LAMP.replace('_p', '_s'))))
    return {
        'hull': outside.pick(keep_hull),
        'camera': seen_through(cad.pick(camera), 24),
        'lamp': seen_through(cad.pick(lamp), 24),
        'thruster': thruster.pick(~spinning),
        'propeller': thruster.pick(spinning),
        'dome': cad.pick(clear & cad.bodies_where(is_part('dome'))),
        'window': cad.pick(clear & cad.bodies_where(is_body(r'lamp_p\.window'))),
    }


def thruster_shape(mesh: MeshSet, modules, work, target, error, turns, sides) -> np.ndarray:
    """Duct and motor simplified from CAD; the wire guards are rebuilt, because welded wire does not reduce well."""
    solid = mesh.pick(~mesh.bodies_where(is_part('guard_.*')))
    parts = [light(solid, modules, target, error, work)]
    to_node = np.array([[1, 0, 0], [0, 0, 1], [0, -1, 0]]) * .001
    front = guard_wires((14, 24, 34, 44), 14, 40.4, sides, turns)
    rear = guard_wires((23.4, 33.7, 44), 23.4, rear_height(mesh), sides, turns)
    parts += [front @ to_node.T, rear @ to_node.T]
    return np.concatenate(parts)


def rear_height(mesh: MeshSet) -> float:
    """Plane of the rear guard rings along the thrust axis, in millimetres."""
    heights = mesh.triangles[mesh.bodies_where(is_part('guard_rear'))][..., 1] * 1000
    return float(heights.min()) + 1.2


def outer_skin(mesh: MeshSet, modules, target, work) -> np.ndarray:
    """Outside of a clear part, so that it blends once instead of front and back."""
    triangles = mesh.triangles
    normal = np.cross(triangles[:, 1] - triangles[:, 0], triangles[:, 2] - triangles[:, 0])
    normal /= np.linalg.norm(normal, axis=1, keepdims=True)
    _, distance = Tracer(triangles).hit(triangles.mean(1) + normal * 2e-5, normal)
    outside = distance > 1
    return simplify(modules, triangles[outside & (normal[:, 2] > .02)], target, .0004, work / 'simplify')


def restrictor(sides: int, ribs: int) -> np.ndarray:
    """Bend restrictor on the tether clamp, turned from the dimensions of its CAD part. Without ribs the far level's
    plain post is as thick as they are, or the shade between them would colour it."""
    profile = [(0, 11), (5, 11), (5, 8.6)] if ribs else [(0, 13.2), (76, 11.8), (76, 7.6)]
    for index in range(ribs):
        share = index / max(ribs - 1, 1)
        middle = 13.5 + share * 60
        crest, neck = 13.2 - share * 1.4, 8.8 - share * 1.2
        profile += [(middle - 3.4, neck), (middle - 2.6, crest), (middle + 2.6, crest), (middle + 3.4, neck)]
    profile += [(78, 7.6), (78, 5), (77, 5)]
    upright = np.array([[.001, 0, 0], [0, 0, -.001], [0, .001, 0]])
    return lathe(profile, sides) @ upright + np.array([0, OUTLET[1] - .077, OUTLET[2]])


def grips(sides: int, bends: int) -> np.ndarray:
    """Smooth sleeves on the lift handle, one of them round its front bend. The baked normals show their grooves."""
    turn = np.linspace(0, np.pi / 3, bends + 1)
    bend = np.stack([-121.9 - 40 * np.sin(turn), 344 + 40 * np.cos(turn), np.zeros(bends + 1)], 1)
    front = tube([(-68, 384, 0), *bend], 14, sides)
    rear = tube([(12, 384, 0), (116, 384, 0)], 14, sides)
    sleeves = np.concatenate([front, rear])[..., [2, 0, 1]]
    return sleeves @ TO_GAME[:3, :3].T + TO_GAME[:3, 3]


def tape(mesh: MeshSet, height: float) -> np.ndarray:
    """Strips on the level tops of the floats. The .4 mm of the CAD flickers in the distance: they stand higher."""
    strips = mesh.bodies_where(is_part('foam_tape'))
    upright = np.array([[1, 0, 0], [0, 0, 1], [0, -1, 0]])
    parts = []
    for body in np.unique(mesh.owner[strips]):
        points = mesh.triangles[mesh.owner == body].reshape(-1, 3)
        low, high = points.min(0), points.max(0)
        size, middle = high - low, (high + low) / 2
        outline = rounded(size[0], size[2], .003, 2, centre=(middle[0], -middle[2]))
        parts.append(prism(outline, low[1], low[1] + height, bottom=False) @ upright.T)
    return np.concatenate(parts)


def hull_shape(mesh: MeshSet, modules, target, error, optic_error, work, sides=14, ribs=7, bends=5) -> np.ndarray:
    """The floats keep their rounded edges, bars their radius, where tools and hands clamp on, and the ring round the
    camera window its circle."""
    foam = mesh.bodies_where(is_part('foam_low|foam_top'))
    floats = light(mesh.pick(foam), modules, target // 6, error * .35, work)
    tubes = mesh.bodies_where(is_part('cross_tube|handle'))
    bars = light(mesh.pick(tubes), modules, 640, min(error, .0005), work)
    ring = mesh.bodies_where(is_part('carrier|dome_clamp'))
    window = light(mesh.pick(ring), modules, target // 12, optic_error, work)
    turned = np.concatenate([restrictor(sides, ribs), grips(sides, bends), tape(mesh, max(.0012, error))])
    other = ~foam & ~tubes & ~ring & ~mesh.bodies_where(is_part('bend_restrictor|grip_.*|foam_tape'))
    left = target - len(floats) - len(bars) - len(window) - len(turned)
    rest = light(mesh.pick(other), modules, left, error, work)
    return np.concatenate([floats, bars, window, turned, rest])
