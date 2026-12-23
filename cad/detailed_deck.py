"""Winch, stern A-frame and pilot console from CAD, as light meshes that reuse the work boat's own materials.

The result is cad/deck_gear.glb. simulator/tools/build_support_assets.py joins it to the boat, whose script no
longer draws these three. Shapes carry baked shade as vertex colours, so the boat needs no extra textures.
Node names, pivots and axes are those that launch_rig.js and deploy_intro.js use.
"""
from __future__ import annotations

import re
from pathlib import Path

import numpy as np
from scipy.spatial import cKDTree

from detailed_bake import MeshSet, Tracer, drop_hidden, load_mesh_set, simplify, unit
from detailed_shapes import lathe, prism, rounded


def seat(x: float, z: float) -> np.ndarray:
    """CAD (X port, Y aft, Z up from the deck, mm) to boat axes (X port, Y up, Z to the bow, in metres)."""
    return np.array([[.001, 0, 0, x], [0, 0, .001, .45], [0, -.001, 0, z], [0, 0, 0, 1]])


SEATS = {'winch': seat(-.75, -3.55), 'aframe': seat(0, -5.48), 'console': seat(.8, -1.08)}
HIDDEN_KIT = (r'csk_screw|screw|washer|set_screw|keeper|nipple|cotter|hook_cotter|lock_clip|axle_clip'
              r'|wire_.*|w_.*|oring|loom_.*|loop_.*|chip|tact|stop_ring|lift_wire|wire_socket|tether_free|tether_lead'
              r'|cable_layer_.*|guard_panel|chain|diamond_screw|brg_.*|bearing_.*|table_socket'
              r'|insert|gimbal_.*|key_membrane')
DRUM = r'barrel|end_ring|flange|spoke|lock_bush|back_ring|stub_.*|clear_disc|hex_bolt'
BLOCK = (r'block_head|sheave.*|block_cheek|collar_ring|lock_nut|guard_tube|shackle.*|pad_spacer')
HOOK = r'hook.*'
FRAME = (r'leg_.*|hinge_boss|hinge_bush|lug_pad|beam_tube|box_.*|pad_saddle|padeye|pad_rib|load_plate')
RAM = (r'barrel|cyl_cap|sph_.*|valve_.*|port_boss|clamp_pad|rod|stop_tube|gland|gland_bush|rod_.*|piston.*|cartridge'
       r'|adapter|tube_.*|eye_spacer|cyl_pin|wear_ring')
# Boat material by part name; first match wins. The second value scales its colour.
FAMILIES = (
    (r'tether', 'TetherYellow', 1.),
    (r'sheave|sheave_thrust|contact_block|term_block', 'Aluminium', 1.),
    (r'block_head|block_cheek|hook|hook_clevis|estop|lock_bush|conn_cap', 'SafetyOrange', 1.),
    (r'leg_tube|hinge_boss|leg_.*|lug_.*|beam_tube|box_.*|pad_saddle|padeye|pad_rib|foot_(?!shim|back)\w*|deck_lug'
     r'|carriage|pendant_.*|warn_label', 'EquipmentYellow', 1.),
    (r'hose_\d|cable_.*|case_.*|lid_shell|mon_shell|mon_foot|foot_pad|kb_base|key_cap|hc_.*|stick_.*|shock_mount'
     r'|conn_seal|grommet|.*gasket|.*seal|knob|ring_nut|slip_cables|fan_.*|shoulder_btn|btn_cap', 'DarkPlastic', 1.),
    (r'barrel|end_ring|flange|panel|table_top|table_leg|leg_socket|rail.*|slip_cover|jbox.*|latch_.*|clear_disc'
     r'|chain_guard|level_plate.*|mon_post|mon_fork|mon_tongue|valve_block|bulkhead', 'Aluminium', .92),
    (r'rod|hinge_pin|cyl_pin|shackle.*|hex_.*|lock_nut|guide_rod|fair_.*|roller_.*|pawl.*|sheave_axle|collar_ring'
     r'|guard_tube|rod_tube|tube_nut|hose_end|adapter|cartridge|bulkhead_.*|motor_shaft|stub_.*|sprocket_.*|deck_bolt'
     r'|lock_pin|stick|set_screw|pad_spacer|eye_spacer|slip_sleeve|gland_.*|push_btn|lamp|toggle|key_switch|pot',
     'Stainless', 1.),
)
NODE_MATERIALS = {
    'AFrame': ('EquipmentYellow',),
    'LiftBlock': ('SafetyOrange',),
    'LiftHook': ('SafetyOrange',),
    'AFrameRam_P': ('EquipmentGrey',),
    'AFrameRam_S': ('EquipmentGrey',),
    'TetherDrum': ('Aluminium', 'TetherYellow'),
    'gear': ('Aluminium', 'DarkPlastic', 'EquipmentGrey', 'EquipmentYellow'),
}
PLAIN = ('DarkPlastic', 'TetherYellow')       # materials without textures need no UVs
DEFAULT_FAMILY = ('EquipmentGrey', 1.)
# CAD positions in millimetres.
BLOCK_SHIFT = -28        # the wire leaves the sheave under the beam centre, where the game hangs it
BEAM_LEVEL, BLOCK_LEVEL = 2.9, 2.35       # metres above the deck datum of the boat file
HOOK_BOWL = (647.5, 1761.)
RAM_EYE = (132.6, 1241.)
SCREENS = (((23, 507), (971, 1311), -263.5), ((-521, -59), (896, 1163), -24.5))


def family(part: str) -> tuple:
    for pattern, name, tone in FAMILIES:
        if re.fullmatch(pattern, part):
            return name, tone
    return DEFAULT_FAMILY


def node_material(body: dict) -> str:
    """Boat material of a body. Small parts take a neighbour's material, so each node costs few draw calls."""
    name = family(body['part'])[0]
    allowed = NODE_MATERIALS.get(body['node'], ())
    return name if name in allowed else 'Stainless'


def nudge(mesh: MeshSet, pattern: str, offset) -> None:
    mesh.triangles[mesh.bodies_where(lambda body: re.fullmatch(pattern, body['part']) is not None)] += offset


def gear_node(kind: str, body: dict) -> str:
    """Game node that carries a CAD body."""
    part = body['part']
    if kind == 'console':
        return 'gear'
    if kind == 'winch':
        spinning = re.fullmatch(DRUM, part) and not re.search(r'pillow|post|cap_|gear|motor', body['name'])
        return 'TetherDrum' if spinning else 'gear'
    for name, pattern in (('LiftBlock', BLOCK), ('LiftHook', HOOK), ('AFrame', FRAME)):
        if re.fullmatch(pattern, part) and not (part == 'lock_nut' and 'head' not in body['name']):
            return name
    side, height = body['centre'][:2]
    if re.fullmatch(RAM, part) or part == 'gland_oring':
        return 'AFrameRam_P' if side > 0 else 'AFrameRam_S'
    if height > BEAM_LEVEL:                                  # bolts and labels move with the part they sit on
        return 'AFrame'
    return 'LiftBlock' if height > BLOCK_LEVEL else 'gear'


def wound_tether(turns: int, sides: int) -> np.ndarray:
    """Tether pack on the drum: a cylinder with one soft crest per drawn turn."""
    if not turns:
        return lathe([(-352, 272), (352, 272)], sides, (-520, 0), 'x')
    profile = [(-352, 262)]
    pitch = 704 / turns
    for index in range(turns):
        start = -352 + index * pitch
        profile += [(start + pitch * .28, 277), (start + pitch * .72, 277), (start + pitch, 262)]
    return lathe(profile, sides, (-520, 0), 'x')


def rebuilt(level: int) -> list:
    """Parts drawn afresh: the wound tether, its guard panels and the wire on the sheave (node, part, CAD set, mm)."""
    turns, sides, bars = ((16, 40, range(-430, 431, 43)), (0, 24, range(-430, 431, 172)))[level]
    items = [('TetherDrum', 'tether', 'winch', wound_tether(turns, sides))]
    for y in (-450, 450):
        rows = (77, 296, 515) if level == 0 else (77, 515)
        shapes = [prism(rounded(870, 14, 0, centre=(0, -z)), y - 2, y + 2, axis='y') for z in rows]
        shapes += [prism(rounded(6, 445, 0, centre=(x, -296)), y - 1.5, y + 1.5, axis='y') for x in bars]
        items.append(('gear', 'guard_bar', 'winch', np.concatenate(shapes)))
    if level == 0:
        items.append(('LiftBlock', 'lift_wire', 'aframe', lathe([(1972, 5), (2108, 5)], 6, (0, 648 + BLOCK_SHIFT))))
    return items


def load_gear(sources: Path) -> MeshSet:
    """The three CAD sets in boat axes, each body with its game node."""
    triangles, owner, bodies = [], [], []
    for kind, matrix in SEATS.items():
        cad = load_mesh_set(sources / f'{kind}.npz', matrix)
        if kind == 'aframe':
            nudge(cad, BLOCK + '|padeye|pad_saddle|pad_rib', [0, 0, -BLOCK_SHIFT / 1000])
        for index, body in enumerate(cad.bodies):
            mine = cad.triangles[cad.owner == index]
            body['centre'] = mine.reshape(-1, 3).mean(0) if len(mine) else np.zeros(3)
            body['node'] = gear_node(kind, body)
            body['skip'] = re.fullmatch(HIDDEN_KIT, body['part']) is not None
        triangles.append(cad.triangles)
        owner.append(cad.owner + len(bodies))
        bodies += cad.bodies
    return MeshSet(np.concatenate(triangles), np.concatenate(owner), bodies)


def with_rebuilt(gear: MeshSet, level: int) -> MeshSet:
    """Add the redrawn parts at one level of detail."""
    triangles, owner, bodies = [gear.triangles], [gear.owner], list(gear.bodies)
    for node, part, kind, shape in rebuilt(level):
        matrix = SEATS[kind]
        triangles.append(shape @ matrix[:3, :3].T + matrix[:3, 3])
        owner.append(np.full(len(shape), len(bodies)))
        bodies.append({'name': part, 'part': part, 'node': node, 'skip': False, 'fresh': True})
    return MeshSet(np.concatenate(triangles), np.concatenate(owner), bodies)


def pivots() -> dict:
    """Node origins in boat axes. The first five are fixed by the game; the ram ends follow the CAD lugs."""
    frame = SEATS['aframe']
    result = {'AFrame': (0, .65, -5.48), 'LiftBlock': (0, 2.75, -6.1), 'SheaveBottom': (0, 2.43, -6.1),
              'LiftHook': (0, 2.35, -6.1), 'TetherDrum': (-.75, .97, -3.55)}
    for side, sign in (('P', 1), ('S', -1)):
        result[f'AFrameRam_{side}'] = frame[:3, :3] @ np.array([sign * 1500, -730, 120]) + frame[:3, 3]
        result[f'RamAttach_{side}'] = frame[:3, :3] @ np.array([sign * 1500, *RAM_EYE]) + frame[:3, 3]
    return {name: np.array(place, float) for name, place in result.items()}


def ram_turn(places: dict, side: str) -> np.ndarray:
    """Shortest turn from +Y to the ram, the way launch_rig.js aims it."""
    way = unit(places[f'RamAttach_{side}'] - places[f'AFrameRam_{side}'])
    axis = np.cross([0, 1, 0], way)
    cross = np.array([[0, -axis[2], axis[1]], [axis[2], 0, -axis[0]], [-axis[1], axis[0], 0]])
    return np.eye(3) + cross + cross @ cross / (1 + way[1])


def hook_offset() -> np.ndarray:
    """Moves the CAD hook so that its bowl sits on the LiftHook origin."""
    bowl = SEATS['aframe'] @ np.array([0, *HOOK_BOWL, 1])
    return pivots()['LiftHook'] - bowl[:3]


def shade(points, normals, tracer: Tracer) -> np.ndarray:
    """Daylight share at each vertex, softened so that direct light still reads."""
    open_share = tracer.open_fraction(points + normals * .003, normals, 64, reach=.35, seed=5)
    return .42 + .58 * np.clip(open_share * 1.15, 0, 1)


def box_uv(points, normals, tile: float) -> np.ndarray:
    """Same projection as support_assets_lib: the axis a face points along drops out."""
    axis = np.abs(normals).argmax(1)
    u = np.where(axis == 0, points[:, 2], points[:, 0])
    v = np.where(axis == 1, points[:, 2], points[:, 1])
    return np.stack([u, v], 1) / tile


def reduce_node(mesh: MeshSet, chosen, modules, work, target: int, error: float):
    """Simplified triangles of some bodies with the part each came from (nearest detailed triangle)."""
    part = mesh.pick(chosen)
    fresh = part.bodies_where(lambda body: body.get('fresh', False))
    pieces = [part.triangles[fresh]]
    old = part.triangles[~fresh]
    if len(old):
        pieces.append(simplify(modules, old, target, error, work / 'simplify', target >= 100))
    low = np.concatenate(pieces)
    normal = unit(np.cross(low[:, 1] - low[:, 0], low[:, 2] - low[:, 0]))
    tracer = Tracer(part.triangles)
    middle = low.mean(1)
    index, distance = tracer.hit(middle + normal * .006, -normal)
    near = cKDTree(part.triangles.mean(1)).query(middle)[1]
    index = np.where((distance > 0) & (distance < .02), index, near)
    return low, part.owner[index]


def long_enough(mesh: MeshSet, size: float) -> np.ndarray:
    """Triangles of the bodies whose longest side is at least ``size`` metres."""
    owner = np.repeat(mesh.owner, 3)
    points = mesh.triangles.reshape(-1, 3)
    low = np.full((len(mesh.bodies), 3), np.inf)
    high = -low
    np.minimum.at(low, owner, points)
    np.maximum.at(high, owner, points)
    return ((high - low).max(1) >= size)[mesh.owner]


def visible_gear(sources: Path) -> MeshSet:
    gear = load_gear(sources)
    seen = drop_hidden(gear, 24)
    return seen.pick(~seen.bodies_where(lambda body: body['skip']))


# Triangle targets, error (m) and smallest body (m) per level of detail: near and light. With a larger error the light
# level loses the legs of the console table and the cheeks of the block; what is left of small bodies floats in the air.
LEVELS = (
    ({'gear': 6500, 'AFrame': 1100, 'AFrameRam_P': 520, 'AFrameRam_S': 520, 'LiftBlock': 700, 'LiftHook': 420,
      'TetherDrum': 1500}, .003, 0),
    ({'gear': 2800, 'AFrame': 420, 'AFrameRam_P': 260, 'AFrameRam_S': 260, 'LiftBlock': 420, 'LiftHook': 160,
      'TetherDrum': 420}, .005, .07),
)
# What LOD0, LOD1 and LOD2 of the boat file draw. At medium quality and below the boat at its mooring shows LOD2 from
# 4 m on (simulator/viewer/spool_station.js), so LOD2 keeps the light level too. The file holds it once.
DRAWN = (0, 1, 1)


def screen_quads():
    """Both monitors show the boat's pilot screen texture: points, normals, uv and faces."""
    matrix = SEATS['console']
    points, faces = [], []
    for index, ((left, right), (low, high), y) in enumerate(SCREENS):
        corners = [(right, y, low), (left, y, low), (left, y, high), (right, y, high)]
        points += [matrix[:3, :3] @ np.array(corner) + matrix[:3, 3] for corner in corners]
        base = 4 * index
        faces += [(base, base + 1, base + 2), (base, base + 2, base + 3)]
    uv = np.tile([(0, 1), (1, 1), (1, 0), (0, 0)], (len(SCREENS), 1))
    return np.array(points), np.tile([0., 0, -1], (len(points), 1)), np.array(faces), uv
