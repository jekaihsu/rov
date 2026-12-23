"""Turn detailed CAD mesh sets into the simulator's game models.

Usage (repository root):
  python cad/pack_detailed_models.py tools arm rov deck --sources DIR
  python cad/pack_detailed_models.py --list

DIR holds one <name>.npz per CAD assembly in the mesh-set format described in cad/detailed_bake.py. The sets are
hundreds of thousands to millions of triangles, so they are not committed. Every recipe does the same steps:
drop what can never be seen, build or simplify a light mesh, unwrap it, bake colour, normal, occlusion, roughness
and metalness from the full CAD, then write the runtime files. Vehicle visuals use Three axes (port, up, forward).

Build-time packages (never shipped): see cad/detailed_bake.py for Python. Node packages are installed into
simulator/output/detailed-models/node_modules on the first run.
"""
from __future__ import annotations

import argparse
import base64
import subprocess
import sys
from pathlib import Path

import numpy as np
from PIL import Image

from detailed_bake import (
    SIMPLIFIER, MeshSet, Tracer, bake, crease_normals, drop_hidden, load_mesh_set, node_environment, repaint, simplify,
    unwrap,
)
import detailed_deck as deck
import detailed_site as site
import detailed_x1 as x1
from detailed_arm import Part, work_arm_parts
from detailed_floats import set_relief
from detailed_glb import GlbWriter, plain_webp_sources
from detailed_rov import (
    ANCHORS, CABLE_REST, CAMERA_PIVOT, LAMP_PIVOT, ORDER, STAGE, hull_shape, is_part, light, outer_skin, quaternion,
    shifted, split_vehicle, thruster_basis, thruster_shape,
)
from detailed_shapes import lathe, move, prism, rounded

ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT / 'simulator' / 'output' / 'detailed-models'
MODULES = WORK / 'node_modules'
VIEWER = ROOT / 'simulator' / 'viewer'
MODELS = VIEWER / 'models'
PACKAGES = ('@gltf-transform/core@4.5.1', '@gltf-transform/extensions@4.5.1', '@gltf-transform/functions@4.5.1',
            'meshoptimizer@0.22.0', 'sharp@0.34.5')
# CAD tool axes: X port, -Y forward, Z up, millimetres.
TOOL_AXES = np.array([[1, 0, 0, 0], [0, 0, 1, 0], [0, -1, 0, 0], [0, 0, 0, 1000]]) / 1000
TOOL_SHEET = 512
EDGE_WEAR = {2048: 1, 1024: .15, 512: 0}      # small sheets turn worn edges into white specks
TOOL_MODULE = VIEWER / 'career' / 'detailed_tool_meshes.js'


def ensure_modules() -> None:
    if (MODULES / 'sharp').exists():
        return
    WORK.mkdir(parents=True, exist_ok=True)
    command = ['npm', 'install', '--prefix', str(WORK), '--no-save', '--no-package-lock', *PACKAGES]
    subprocess.run(command, check=True)


def run_node(*arguments) -> None:
    command = ['node', str(SIMPLIFIER), *[str(value) for value in arguments]]
    subprocess.run(command, check=True, env=node_environment(MODULES))


def write_sheets(sheets: dict, stem: Path, qualities: dict) -> dict:
    """Encode baked maps as WebP. Normals keep a higher quality than colour."""
    stem.parent.mkdir(parents=True, exist_ok=True)
    WORK.mkdir(parents=True, exist_ok=True)
    files = {}
    for kind, pixels in sheets.items():
        temporary = WORK / f'{stem.name}_{kind}.png'
        Image.fromarray(pixels).save(temporary)
        files[kind] = stem.with_name(f'{stem.name}_{kind}.webp')
        run_node('webp', temporary, files[kind], qualities[kind])
    return files


# --- Vehicle inspection tools -------------------------------------------------------------------------------------

TOOL_FINISH = {
    'sonar_body': ('#d98412', .42, 0, True),
    'sonar_lid': ('#9aa7ae', .34, .6, False),
    'front_cap|rear_cap|shoe|keeper|adapter|bracket': ('#6b7880', .38, .5, False),
    'window_frame': ('#2a3237', .45, .3, False),
    'rail_beam': ('#5b6870', .4, .5, False),
    'frame_clamp|frame_cap': ('#6b7880', .4, .5, False),
    'window': ('#33616e', .28, 0, False),
    'barrel|ins_body': ('#23292d', .5, 0, False),
    'cable_stub|tail_cable': ('#c9962a', .6, 0, False),
    'plug_sleeve': ('#2b3236', .5, 0, False),
}

TUBE_FINISH = {
    'ut_gauge': {'tube': ('#1d6187', .38, 0, True)},
    'cp_probe': {'tube': ('#d98412', .4, 0, True)},
}


def rail_shapes() -> list:
    """Observation rail. The viewer shifts these vertices for the other frames (career/tool_models.js)."""
    beam = [prism(rounded(48, 33), -11.5, 11.5, [rounded(40, 14, 6.9, 2)])]
    for side in (-1, 1):
        # Only this 2 mm strip of plain metal stretches on a wide frame, so no screw or slot smears.
        beam.append(prism(rounded(2, 33, centre=(side * 25, 0)), -11.5, 11.5))
        slots = [rounded(30, 6.6, centre=(side * 64, row)) for row in (-8, 8)]
        beam.append(prism(rounded(57, 33, centre=(side * 54.5, 0)), -11.5, 11.5, slots))
    clamps = [prism(rounded(22, 24, 2, 1, (side * 32, 0)), -76, -11.5) for side in (-1, 1)]
    return [np.concatenate(beam), *clamps]


def sonar_shapes() -> list:
    shapes = [
        prism(rounded(153, 83, 8, 3), 19, 72, bevel=1.6),
        prism(rounded(135, 64, 9, 2), 72, 77, bevel=1.2, bottom=False),
        prism(rounded(107, 46, 4, 2), 77, 82.5, bevel=1.5, bottom=False),
        prism(rounded(152, 30, 3, 1), 11.5, 19),
    ]
    for x in (-52, 52):
        profile = [(-70, 0), (-70, 3), (-25, 3), (-25, 5), (-7, 6.6), (-7, 10.6), (12.5, 10.6), (12.5, 8), (19, 8)]
        shapes.append(lathe(profile, 14, (x, 27.4)))
    return shapes


def probe_shapes(nose: list) -> list:
    shapes = [
        prism(rounded(60, 62, 3, 2, (-62, 0)), 11.5, 49, bevel=1.4),
        lathe([(49, 29), (110.5, 29), (112, 27.5), (112, 20.5), *nose], 28, (-62, 0)),
        lathe([(-36.9, 0), (-36.9, 2.5), (4, 2.5), (4, 6), (11.5, 6)], 8, (-62, 0)),
    ]
    return shapes


UT_NOSE = [(144.8, 20.5), (146, 19.3), (146, 13), (152, 13), (152, 15.2), (153, 16), (165.6, 16), (167, 14.6),
           (167, 9.8), (169, 8.4), (169, 0)]
CP_NOSE = [(140.8, 20.5), (142, 19.3), (142, 5), (164, 5), (166.5, 2.5), (166.5, 0)]


def bake_tool(sources: Path, name: str, shapes: list, finish: dict) -> dict:
    """Low mesh with a rail part first, plus its baked sheets."""
    high = drop_hidden(repaint(load_mesh_set(sources / f'{name}.npz', TOOL_AXES), finish), rays=32)
    rail = np.concatenate(rail_shapes())
    low = np.concatenate([rail, *shapes]) * .001
    vertices, axes, uv, faces = unwrap(low, crease_normals(low, 42), TOOL_SHEET, 2)
    sheets = bake(high, vertices, axes, uv, faces, TOOL_SHEET, cage=.0042, ao_reach=.05)
    return dict(vertices=vertices, axes=axes, uv=uv, faces=faces, sheets=sheets)


TOOLS = {
    'imaging_sonar': ('sonar', sonar_shapes),
    'ut_gauge': ('utg', lambda: probe_shapes(UT_NOSE)),
    'cp_probe': ('cpp', lambda: probe_shapes(CP_NOSE)),
}


def encode(tool: dict) -> tuple:
    """16 bytes per vertex: 0.01 mm position i16, normal i8, linear RGB u8, atlas UV u16; then u16 indices."""
    count = len(tool['vertices'])
    records = np.zeros(count, np.dtype([('p', '<i2', 3), ('n', 'i1', 3), ('c', 'u1', 3), ('uv', '<u2', 2)]))
    records['p'] = np.round(tool['vertices'] * 1e5)
    records['n'] = np.round(tool['axes'] * 127)
    records['c'] = np.round(np.clip(tool['colours'], 0, 1) * 255)
    records['uv'] = np.round(np.clip(tool.get('uv', np.zeros((count, 2))), 0, 1) * 65535)
    unique, first, inverse = np.unique(records, return_index=True, return_inverse=True)
    order = np.argsort(first)
    rank = np.empty(len(order), np.int64)
    rank[order] = np.arange(len(order))
    faces = rank[inverse][tool['faces']]
    data = unique[order].tobytes() + faces.astype('<u2').tobytes()
    return len(unique), base64.b64encode(data).decode('ascii')


def average_colours(tool: dict) -> np.ndarray:
    """Per-vertex stand-in colours, shown until the baked textures have arrived."""
    image = tool['sheets']['base'] / 255
    image = np.where(image <= .04045, image / 12.92, ((image + .055) / 1.055) ** 2.4)
    corner = tool['uv'][tool['faces']]
    centre = corner.mean(1, keepdims=True)
    cells = np.clip(((corner * .4 + centre * .6) * TOOL_SHEET).astype(int), 0, TOOL_SHEET - 1)
    total = np.zeros((len(tool['vertices']), 4))
    np.add.at(total, tool['faces'].reshape(-1),
              np.concatenate([image[cells[..., 1], cells[..., 0]].reshape(-1, 3), np.ones((cells.shape[0] * 3, 1))], 1))
    return total[:, :3] / np.maximum(total[:, 3:], 1)


def rail_vertices(tool: dict) -> list:
    """Vertex counts of the beam and of beam plus clamps; both come first in the vertex list."""
    beam, port, starboard = (len(part) for part in rail_shapes())
    sections = [tool['faces'][:beam], tool['faces'][beam:beam + port + starboard]]
    order = np.concatenate([np.unique(section) for section in sections])
    rest = np.setdiff1d(np.arange(len(tool['vertices'])), order)
    if len(np.unique(order)) != len(order) or np.intersect1d(np.unique(tool['faces'][beam + port + starboard:]),
                                                              order).size:
        raise ValueError('the rail shares vertices with the instrument')
    order = np.concatenate([order, rest])
    rank = np.empty(len(order), np.int64)
    rank[order] = np.arange(len(order))
    for field in ('vertices', 'axes', 'uv', 'colours'):
        tool[field] = tool[field][order]
    tool['faces'] = rank[tool['faces']]
    beam_count = len(np.unique(sections[0]))
    return [beam_count, beam_count + len(np.unique(sections[1]))]


def write_tool_module(entries: dict) -> None:
    lines = ['// Light meshes of the detailed CAD tools, written by cad/pack_detailed_models.py. Do not edit.',
             '// Fields: vertices, rail split (beam, beam + clamps) and base64 data. tool_models.js decodes them.',
             'export const DETAILED_TOOL_MESHES = {']
    for key, (count, rail, data) in entries.items():
        lines.append(f'  {key}: [{count}, {rail},')
        for at in range(0, len(data), 104):
            lines.append(f"    '{data[at:at + 104]}'" + (' +' if at + 104 < len(data) else '],'))
    TOOL_MODULE.write_text('\n'.join([*lines, '};', '']), encoding='utf8')


def tools(sources: Path) -> None:
    entries = {}
    for key, (source, shapes) in TOOLS.items():
        tool = bake_tool(sources, source, shapes(), {**TOOL_FINISH, **TUBE_FINISH.get(key, {})})
        tool['colours'] = average_colours(tool)
        rail = rail_vertices(tool)
        count, data = encode(tool)
        entries[key] = (count, rail, data)
        if count != len(tool['vertices']):
            raise ValueError(f'{key}: quantized vertices merged, the rail split no longer holds')
        files = write_sheets(tool['sheets'], MODELS / 'tools' / key, dict(base=84, normal=88, orm=80))
        print(key, len(tool['faces']), 'triangles', len(tool['vertices']), 'vertices',
              sum(path.stat().st_size for path in files.values()), 'texture bytes')
    write_tool_module(entries)


# --- Work-class stand-in arm with the detailed gripper ------------------------------------------------------------

def work_arm(sources: Path) -> None:
    """models/tools/work_arm.glb: drawn when a work vehicle's own file has no arm (viewer/work_arm.js)."""
    parts = work_arm_parts(sources, MODULES, WORK)
    pack_nodes(parts, MODELS / 'tools' / 'work_arm.glb', 512, 'work_arm', cage=.0032, ao_reach=.05)


def bake_parts(parts, size: int, name: str, *, cage: float, ao_reach: float, padding=3, quality=None, **options):
    """Unwrap and bake every part on one atlas. Returns its image files and (vertices, axes, faces, uv) by name."""
    low = np.concatenate([part.low for part in parts if part.low is not None])
    group = np.concatenate([np.full(len(part.low), i) for i, part in enumerate(parts) if part.low is not None])
    vertices, axes, uv, faces = unwrap(low, node_normals(parts), size, padding)
    high, high_group = merge_high(parts)
    sheets = bake(high, vertices, axes, uv, faces, size, cage=cage, ao_reach=ao_reach, low_group=group,
                  high_group=high_group, **options)
    files = write_sheets(sheets, WORK / name, quality or dict(base=86, normal=88, orm=82))
    shapes = {}
    for index, part in enumerate(parts):
        if part.low is None:
            continue
        used, inner = np.unique(faces[group == index], return_inverse=True)
        points = vertices[used] - np.asarray(part.pivot, float)
        shapes[part.name] = (points, axes[used], inner.reshape(-1, 3), uv[used])
    print(name, size, len(faces), 'triangles in the atlas')
    return files, shapes


def finish_glb(writer: GlbWriter, name: str, target: Path, colour_bits: int = 8) -> None:
    raw = WORK / f'{name}_raw.glb'
    writer.write(raw)
    run_node('compress', raw, target, colour_bits)
    plain_webp_sources(target)
    print(target.name, target.stat().st_size, 'bytes')


def pack_nodes(parts, target: Path, size: int, name: str, **options) -> None:
    """One atlas and one material for a tree of rigid nodes, compressed with meshopt."""
    files, shapes = bake_parts(parts, size, name, **options)
    writer = GlbWriter('cad/pack_detailed_models.py')
    material = writer.atlas_material(name, files)
    nodes = {}
    pivots = {part.name: np.asarray(part.pivot, float) for part in parts}
    for part in parts:
        fields = {}
        if part.name in shapes:
            fields['mesh'] = writer.mesh(part.name, material, *shapes[part.name])
        offset = pivots[part.name] - (pivots[part.parent] if part.parent else 0)
        nodes[part.name] = writer.node(part.name, nodes.get(part.parent), translation=offset.tolist(), **fields)
    finish_glb(writer, name, target)


def node_normals(parts) -> np.ndarray:
    return np.concatenate([crease_normals(part.low, part.crease) for part in parts if part.low is not None])


def merge_high(parts):
    """Stack the detailed bodies of every node and remember which node owns each triangle."""
    triangles, owner, group, bodies = [], [], [], []
    for index, part in enumerate(parts):
        if part.high is None:
            continue
        triangles.append(part.high.triangles)
        owner.append(part.high.owner + len(bodies))
        group.append(np.full(len(part.high.owner), index))
        bodies += part.high.bodies
    return MeshSet(np.concatenate(triangles), np.concatenate(owner), bodies), np.concatenate(group)


# --- Observation ROV --------------------------------------------------------------------------------------------

GLASS = {'name': 'Clear dome', 'alphaMode': 'BLEND',
         'pbrMetallicRoughness': {'baseColorFactor': [.8, .86, .9, .2], 'metallicFactor': 0, 'roughnessFactor': .04}}
EMITTER = {'name': 'LED phosphor', 'emissiveFactor': [1, .93, .76],
           'pbrMetallicRoughness': {'baseColorFactor': [.95, .85, .5, 1], 'metallicFactor': 0, 'roughnessFactor': .5}}
# File, atlas size, triangles for hull, lamp, camera, motor and propeller, wire sides and turns, then errors in metres:
# of the shape in general, and of the lamps and the ring round the camera window, whose circles catch the eye.
ROV_LEVELS = (
    ('observation_rov.glb', 2048, (38000, 2400, 1200, 1700, 1000), 5, 28, .0007, .0003),
    ('observation_rov_lod1.glb', 1024, (16500, 1300, 500, 700, 420), 3, 16, .002, .0004),
    ('observation_rov_lod2.glb', 512, (8200, 260, 200, 300, 160), 3, 9, .006, .003),
)


def observation_rov(sources: Path) -> None:
    """models/observation_rov*.glb with the node names, thrust points and anchors of the game contract."""
    detailed = split_vehicle(sources)
    for level in ROV_LEVELS:
        pack_rov_level(detailed, *level)


def pack_rov_level(detailed, file, size, budgets, sides, turns, error, optic_error) -> None:
    hull, lamp, camera, motor, propeller = budgets
    stage = {key: STAGE[key] for key in ('thruster', 'propeller')}
    round_parts = {2048: (16, 7, 5), 1024: (10, 7, 3), 512: (6, 0, 2)}[size]
    opaque_lamp = detailed['lamp'].pick(~detailed['lamp'].bodies_where(is_part('led')))
    set_relief(detailed['hull'], size)
    motor_low = thruster_shape(detailed['thruster'], MODULES, WORK, motor, error, turns, sides)
    parts = [
        Part('hull', None, (0, 0, 0),
             hull_shape(detailed['hull'], MODULES, size, hull, error, optic_error, WORK, *round_parts),
             detailed['hull']),
        Part('lamp', None, LAMP_PIVOT, light(opaque_lamp, MODULES, lamp, optic_error, WORK), opaque_lamp),
        Part('camera', None, CAMERA_PIVOT, light(detailed['camera'], MODULES, camera, error, WORK), detailed['camera']),
        Part('thruster', None, stage['thruster'], motor_low + stage['thruster'],
             shifted(detailed['thruster'], np.eye(3), stage['thruster'])),
        Part('propeller', None, stage['propeller'],
             light(detailed['propeller'], MODULES, propeller, error, WORK) + stage['propeller'],
             shifted(detailed['propeller'], np.eye(3), stage['propeller'])),
    ]
    name = file.removesuffix('.glb')
    files, shapes = bake_parts(parts, size, name, cage=.0045, ao_reach=.12, padding=2, ao_rays=32, wear=EDGE_WEAR[size],
                               quality=dict(base=80, normal=80, orm=74))
    writer = GlbWriter('cad/pack_detailed_models.py')
    atlas = writer.atlas_material('body_atlas', files)
    meshes = {key: writer.mesh(key, atlas, *shape) for key, shape in shapes.items()}
    glass = writer.material(GLASS)
    dome = outer_skin(detailed['dome'], MODULES, 700 * size // 2048 + 60, WORK)
    window = outer_skin(detailed['window'], MODULES, 60, WORK) - LAMP_PIVOT
    leds = detailed['lamp'].pick(detailed['lamp'].bodies_where(is_part('led'))).triangles - LAMP_PIVOT
    meshes['dome'] = plain_mesh(writer, 'dome', glass, dome)
    meshes['window'] = plain_mesh(writer, 'lamp_window', glass, window)
    meshes['leds'] = plain_mesh(writer, 'lamp_leds', writer.material(EMITTER),
                                simplify(MODULES, leds, 100, .001, WORK / 'simplify'))
    rov_nodes(writer, meshes)
    finish_glb(writer, name, MODELS / file)


def plain_mesh(writer: GlbWriter, name: str, material: int, triangles) -> int:
    """Mesh without a texture, for clear and glowing parts."""
    axes = crease_normals(triangles, 50)
    corners = np.concatenate([triangles, axes], 2).reshape(-1, 6).round(6)
    unique, faces = np.unique(corners, axis=0, return_inverse=True)
    return writer.mesh(name, material, unique[:, :3], unique[:, 3:], faces.reshape(-1, 3))


def rov_nodes(writer: GlbWriter, meshes: dict) -> None:
    """Scene tree: rotors on the thrust points, lamps and camera on their tilt axes, empty anchors."""
    writer.node('observation_rov_hull', mesh=meshes['hull'])
    writer.node('camera_dome', mesh=meshes['dome'])
    for index, side in enumerate((1, -1)):
        pivot = writer.node(f'lamp_pivot_{index}', translation=(LAMP_PIVOT * [side, 1, 1]).tolist(),
                            extras={'role': 'lamp_pivot', 'lamp_index': index})
        for key in ('lamp', 'leds', 'window'):
            writer.node(f'lamp_{index}_{key}', pivot, mesh=meshes[key])
    gimbal = writer.node('camera_gimbal', translation=CAMERA_PIVOT.tolist(), extras={'role': 'camera_gimbal'})
    writer.node('camera_body', gimbal, mesh=meshes['camera'])
    for index, name in enumerate(ORDER):
        turn, place = thruster_basis(name)
        pose = dict(translation=place.tolist(), rotation=quaternion(turn))
        writer.node(f'thruster_{index}_{name}', mesh=meshes['thruster'], **pose)
        rotor = writer.node(f'Rotor_{index}', **pose,
                            extras={'role': 'rotor', 'thruster_index': index, 'local_axis': [0, 0, 1]})
        # Port and starboard propellers are opposite hands.
        mirror = {} if name.startswith('port') else {'scale': [1, 1, -1]}
        writer.node(f'Rotor_{index}_propeller', rotor, mesh=meshes['propeller'], **mirror)
    writer.anchors(ANCHORS, CABLE_REST)


# --- Deck gear of the work boat ---------------------------------------------------------------------------------

def deck_gear(sources: Path) -> None:
    """cad/deck_gear.glb: winch, A-frame and console for simulator/tools/build_support_assets.py."""
    visible = deck.visible_gear(sources)
    tracer = Tracer(deck.with_rebuilt(visible, 0).triangles)
    writer = GlbWriter('cad/pack_detailed_models.py')
    materials = {}
    places = deck.pivots()
    shapes = {}                              # level of detail: names and meshes of its nodes
    for lod, level in enumerate(deck.DRAWN):
        group = writer.node(f'LOD{lod}')
        if level in shapes:
            for name, mesh in shapes[level]:
                writer.node(f'{name}_LOD{lod}', group, mesh=mesh)
            continue
        shapes[level] = []
        targets, error, smallest = deck.LEVELS[level]
        gear = deck.with_rebuilt(visible, level)
        gear = gear.pick(deck.long_enough(gear, smallest))
        nodes = deck_nodes(writer, group, places) if level == 0 else {}
        count = 0
        for name, target in targets.items():
            pivot = places.get(name, np.zeros(3)) if level == 0 else np.zeros(3)
            chosen = gear.bodies_where(lambda body, wanted=name: body['node'] == wanted)
            low, owner = deck.reduce_node(gear, chosen, MODULES, WORK, target, error)
            count += len(low)
            normals = crease_normals(low, 40)
            for key, faces in by_material(gear, owner).items():
                offset = deck.hook_offset() if name == 'LiftHook' else np.zeros(3)
                turn = deck.ram_turn(places, name[-1]) if level == 0 and name.startswith('AFrameRam') else None
                mesh = shaded_mesh(writer, f'{name}_{key}_{level}', material_named(writer, materials, key), low[faces],
                                   normals[faces], tones(gear, owner[faces]), tracer, offset - pivot, turn)
                writer.node(f'{name}_{key}' + (f'_LOD{lod}' if lod else ''), nodes.get(name, group), mesh=mesh)
                shapes[level].append((f'{name}_{key}', mesh))
        points, axes, faces, uv = deck.screen_quads()
        screen = material_named(writer, materials, 'PilotScreen')
        mesh = writer.mesh(f'screens_{level}', screen, points, axes, faces, uv)
        writer.node('Console_screen' + (f'_LOD{lod}' if lod else ''), group, mesh=mesh)
        shapes[level].append(('Console_screen', mesh))
        print('deck gear level', level, count, 'triangles')
    raw = WORK / 'deck_gear_raw.glb'
    writer.write(raw)
    run_node('compress', raw, ROOT / 'cad' / 'deck_gear.glb')
    print('deck_gear.glb', (ROOT / 'cad' / 'deck_gear.glb').stat().st_size, 'bytes')


def deck_nodes(writer: GlbWriter, group: int, places: dict) -> dict:
    """Moving parts of the launch gear. The rams point along their own +Y at the lug on the frame."""
    nodes = {}

    def put(name, parent, origin, **fields):
        nodes[name] = writer.node(name, parent, translation=(places[name] - origin).tolist(), **fields)

    put('AFrame', group, 0)
    put('LiftBlock', nodes['AFrame'], places['AFrame'])
    put('SheaveBottom', nodes['LiftBlock'], places['LiftBlock'])
    for side in 'PS':
        put(f'RamAttach_{side}', nodes['AFrame'], places['AFrame'])
        put(f'AFrameRam_{side}', group, 0, rotation=quaternion(deck.ram_turn(places, side)))
    put('LiftHook', group, 0)
    put('TetherDrum', group, 0)
    return nodes


def shaded_mesh(writer, name, material, triangles, normals, tone, tracer, offset, turn=None) -> int:
    """Mesh with box-projected UVs (1 m tile) and baked shade as vertex colours."""
    corners = triangles.reshape(-1, 3)
    axes = normals.reshape(-1, 3)
    uv = deck.box_uv(corners, axes, 1.)
    rows = np.concatenate([corners, axes, uv, np.repeat(tone, 3)[:, None]], 1).round(5)
    unique, faces = np.unique(rows, axis=0, return_inverse=True)
    points, axes, uv = unique[:, :3], unique[:, 3:6], unique[:, 6:8]
    light_share = deck.shade(points, axes, tracer) * unique[:, 8]
    points = points + offset
    if turn is not None:
        points, axes = points @ turn, axes @ turn
    colour = np.repeat(light_share[:, None], 3, 1)
    if any(plain in name for plain in deck.PLAIN):
        uv = None
    return writer.mesh(name, material, points, axes, faces.reshape(-1, 3), uv, colour)


def by_material(gear: MeshSet, owner) -> dict:
    keys = [deck.node_material(gear.bodies[index]) for index in owner]
    return {key: np.array([i for i, other in enumerate(keys) if other == key]) for key in sorted(set(keys))}


def tones(gear: MeshSet, owner) -> np.ndarray:
    return np.array([deck.family(gear.bodies[index]['part'])[1] for index in owner])


def material_named(writer: GlbWriter, known: dict, name: str) -> int:
    """Placeholder that the boat's material of the same name replaces."""
    if name not in known:
        known[name] = writer.material({'name': name})
    return known[name]


def pen_fittings(sources: Path) -> None:
    """viewer/models/aquaculture/pen_fittings.glb: one of each repeated collar, sinker, buoy and anchor part."""
    writer = GlbWriter('cad/pack_detailed_models.py')
    paint = writer.material({'name': 'paint'})
    for name, (mesh, targets, error) in site.pen_parts(sources).items():
        add_painted(writer, name, paint, mesh, targets, (error, error * 3))
    finish_site(writer, MODELS / 'aquaculture' / 'pen_fittings.glb')


def jacket_topside(sources: Path) -> None:
    """viewer/models/offshore/jacket_topside.glb: the jacket above the water for viewer/site_topside.js."""
    writer = GlbWriter('cad/pack_detailed_models.py')
    paint = writer.material({'name': 'paint'})
    add_painted(writer, 'topside', paint, site.jacket_topside(sources), (13000, 3000), (.014, .035))
    finish_site(writer, MODELS / 'offshore' / 'jacket_topside.glb')


def add_painted(writer: GlbWriter, name: str, material: int, mesh: MeshSet, targets, errors) -> None:
    tracer = Tracer(mesh.triangles)
    for level, (target, error) in enumerate(zip(targets, errors)):
        points, normals, faces, colour = site.painted(mesh, tracer, MODULES, WORK, level, target, error)
        writer.node(f'{name}_{level}', mesh=writer.mesh(f'{name}_{level}', material, points, normals, faces,
                                                        None, colour))
        print(name, level, len(faces), 'triangles', points.min(0).round(2), points.max(0).round(2))


def finish_site(writer: GlbWriter, out: Path) -> None:
    raw = WORK / f'{out.stem}_raw.glb'
    out.parent.mkdir(parents=True, exist_ok=True)
    writer.write(raw)
    run_node('compress', raw, out)
    print(out.name, out.stat().st_size, 'bytes')


def training_rov(sources: Path) -> None:
    """models/rov*.glb: the X1 hull of the training edition at three levels."""
    detailed = x1.visible_bodies(sources)
    for level in x1.LEVELS:
        writer = GlbWriter('cad/pack_detailed_models.py')
        print(level.file)
        x1.write_level(writer, detailed, MODULES, WORK, level)
        # Dark paint times shade needs more than 8 linear bits.
        finish_glb(writer, level.file.removesuffix('.glb'), MODELS / level.file, 12)
    x1.write_report(ROOT / 'docs/design/vehicle/x1-lod-report.json', MODELS)


RECIPES = {'tools': tools, 'arm': work_arm, 'rov': observation_rov, 'deck': deck_gear, 'pen': pen_fittings,
           'jacket': jacket_topside, 'x1': training_rov}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('recipe', nargs='*', choices=[[], *RECIPES], help='recipes to build')
    parser.add_argument('--sources', type=Path, help='directory with the .npz mesh sets')
    parser.add_argument('--list', action='store_true')
    args = parser.parse_args()
    if args.list or not args.recipe:
        print('\n'.join(RECIPES))
        return 0
    if not args.sources:
        parser.error('--sources is required')
    ensure_modules()
    for name in args.recipe:
        RECIPES[name](args.sources)
    return 0


if __name__ == '__main__':
    sys.exit(main())
