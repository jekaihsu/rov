"""Build editable, metre-scale inspection equipment and its viewer mesh table with Blender 4.3.

From the repository root, regenerate the five assemblies and four detachable mount variants:
    blender -b -t 2 --factory-startup --python-exit-code 1 -P cad/build_inspection_tools.py -- --build --render
After editing and saving the source file, export evaluated meshes without overwriting the .blend:
    blender -b cad/inspection_tools.blend -t 2 --python-exit-code 1 -P cad/build_inspection_tools.py -- --export

Object transforms are relative to each socket. Move a socket to arrange the display, move its parts to edit a kit.
All modifiers, curve shapes, mesh edits and material base colours are baked on export. Retain the named datums.
The viewer uses one shared surface finish per tool. Dimensions describe original game art, not measured hardware.
"""
import argparse
import base64
import json
import math
import struct
import sys
from pathlib import Path

import bmesh
import bpy
from mathutils import Vector

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'cad' / 'inspection_tools.blend'
OUTPUT = ROOT / 'simulator' / 'output' / 'blender'
MODULE = ROOT / 'simulator' / 'viewer' / 'career' / 'inspection_meshes.js'
# Layout per rail in mm: half-spread, rearward length, drop below camera axis.
RAILS = {
    'observation': (32, 76, 90), 'legacy': (32, 46, 90),
    'compact': (175, 62, 90), 'work': (64, 43, 120),
}
TOOLS = ('laser_scaler', 'imaging_sonar', 'cp_probe', 'ut_gauge', 'gripper')
# The game draws these from the detailed CAD instead (cad/pack_detailed_models.py). They stay editable here.
DETAILED = ('imaging_sonar', 'cp_probe', 'ut_gauge')
PALETTE = {
    'Steel': ('b4c3c3', .31, .68), 'Elastomer': ('19272c', .73, .02), 'Alloy': ('526872', .41, .43),
    'Safety paint': ('e8a032', .39, .18), 'Optic': ('b83923', .14, .33), 'Bronze': ('bd8c54', .32, .64),
    'Acoustic window': ('354850', .43, .14), 'Ceramic': ('e5ddc8', .32, .08), 'Enamel': ('428397', .35, .14),
    'Backdrop': ('27333c', .76, .01),
}


def linear(channel):
    v = channel / 255.
    return v / 12.92 if v <= .04045 else ((v + .055) / 1.055) ** 2.4


def materials():
    for name, (rgb, roughness, metal) in PALETTE.items():
        mat = bpy.data.materials.new(name)
        mat.diffuse_color = (*[linear(c) for c in bytes.fromhex(rgb)], 1.)
        mat.use_nodes = True
        bsdf = mat.node_tree.nodes.get('Principled BSDF')
        bsdf.inputs['Base Color'].default_value = mat.diffuse_color
        bsdf.inputs['Roughness'].default_value = roughness
        bsdf.inputs['Metallic'].default_value = metal


def axes(x, y, z):
    """Game coordinates (port, up, forward) in millimetres to Blender metres."""
    return Vector((x, -z, y)) * .001


def part(owner, name, xyz, mesh=None, finish=None):
    obj = bpy.data.objects.new(name, mesh)
    if isinstance(owner, bpy.types.Collection):
        owner.objects.link(obj)
    else:
        owner.users_collection[0].objects.link(obj)
        obj.parent = owner
    obj.location = axes(*xyz)
    if mesh:
        obj.data.materials.append(bpy.data.materials[finish])
        obj['component'] = name
    else:
        obj.empty_display_size = .012
        obj.empty_display_type = 'ARROWS'
        obj['datum'] = name
    return obj


def solid(owner, name, finish, xyz, dims, bevel=0, segments=0):
    bm = bmesh.new()
    if segments:
        r, length = dims
        bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=segments, radius1=.001 * r,
                              radius2=.001 * r, depth=.001 * length)
        for face in bm.faces:
            face.smooth = len(face.verts) == 4
    else:
        bmesh.ops.create_cube(bm, size=1.)
        w, h, d = dims
        bmesh.ops.scale(bm, vec=(.001 * w, .001 * d, .001 * h), verts=list(bm.verts))
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    obj = part(owner, name, xyz, mesh, finish)
    if segments:
        obj.rotation_euler.x = math.pi / 2
    if bevel:
        edge = obj.modifiers.new('Machined edges', 'BEVEL')
        edge.width = .001 * bevel
        edge.segments = 2 if bevel > 2 else 1
        edge.harden_normals = True
    return obj


def barrel(owner, name, finish, xyz, radius, length, sides=16):
    return solid(owner, name, finish, xyz, (radius, length), segments=sides)


def lead(owner, x):
    curve = bpy.data.curves.new('Service loop', 'CURVE')
    curve.dimensions = '3D'
    curve.bevel_depth = .0036
    curve.bevel_resolution = 1
    curve.resolution_u = 2
    path = curve.splines.new('BEZIER')
    coords = [(x, 0, -8), (x, -14, -29), (x * .72, -28, -33), (x * .35, -23, -23), (x * .26, -9, -8)]
    path.bezier_points.add(len(coords) - 1)
    for point, coord in zip(path.bezier_points, coords):
        point.co = axes(*coord)
        point.handle_left_type = 'AUTO'
        point.handle_right_type = 'AUTO'
    part(owner, 'Wet lead', (0, 0, 0), curve, 'Elastomer')
    barrel(owner, 'Cable gland', 'Bronze', (x, 0, -14), 7, 9, 8)


def rail(parent, variant):
    spread, depth, drop = RAILS[variant]
    root = part(parent, 'Rail ' + variant, (0, 0, 0))
    root['mesh_key'] = 'rail_' + variant
    root['camera_drop_mm'] = drop
    root['camera_forward_mm'] = 24
    half = max(83, spread + 16)
    solid(root, 'Slotted beam', 'Alloy', (0, 0, 0), (2 * half, 33, 23), 1.5)
    for sign in [-1, 1]:
        x = sign * spread
        solid(root, 'Frame clamp', 'Alloy', (x, 0, -depth / 2), (22, 24, depth))
        part(root, 'Frame seat', (x, 0, -depth))
        screw = sign * (half - 16)
        solid(root, 'Keeper plate', 'Steel', (screw, 0, 12), (27, 31, 6))
        barrel(root, 'Lock nut', 'Elastomer', (screw, 0, 18), 6, 7, 6)
    return root


def lasers(root):
    root['baseline_mm'] = 100
    for x in [-50, 50]:
        body = part(root, 'Emitter', (x, 0, 0))
        barrel(body, 'Pressure can', 'Alloy', (0, 0, 16), 19, 59)
        barrel(body, 'Yellow sleeve', 'Safety paint', (0, 0, 28), 20.5, 16)
        barrel(body, 'Compression ring', 'Steel', (0, 0, 52), 22, 16, 20)
        barrel(body, 'Rubber seal', 'Elastomer', (0, 0, 61), 16, 4)
        barrel(body, 'Lens seat', 'Bronze', (0, 0, 63), 10, 3)
        barrel(body, 'Coated window', 'Elastomer', (0, 0, 64.6), 8.5, 1.6)
        barrel(body, 'Aperture', 'Optic', (0, 0, 65.5), 4, 1, 12)
        for sign in [-1, 1]:
            barrel(body, 'Ring screw', 'Steel', (sign * 13, 0, 63), 1.8, 1.8, 6)
        part(body, 'Optical centre', (0, 0, 66))
        lead(root, x)


def sonar(root):
    solid(root, 'Cast body', 'Safety paint', (0, 0, 40), (153, 83, 59), 5)
    solid(root, 'Perimeter seal', 'Elastomer', (0, 0, 70), (146, 69, 12), 2)
    solid(root, 'Transducer face', 'Acoustic window', (0, 0, 78), (111, 50, 9), 2)
    part(root, 'Acoustic centre', (0, 0, 82.5))
    for side in [-1, 1]:
        for row in [-1, 1]:
            screw = part(root, 'Face fastener', (side * 64, row * 23, 76))
            barrel(screw, 'Seat washer', 'Alloy', (0, 0, .5), 6, 2, 10)
            barrel(screw, 'Socket head', 'Steel', (0, 0, 3), 4, 5, 10)
            barrel(screw, 'Hex insert', 'Elastomer', (0, 0, 5.5), 2, .3, 6)
        lead(root, side * 52)


def probe(root, ut):
    x = -62
    body = part(root, 'Probe axis', (x, 0, 0))
    solid(body, 'Mounting shoe', 'Alloy', (0, 0, 24), (60, 62, 34), 3)
    for sign in [-1, 1]:
        for row in [-1, 1]:
            barrel(body, 'Shoe bolt', 'Steel', (sign * 23, row * 23, 41), 3.5, 4, 6)
    barrel(body, 'Sealed cartridge', 'Enamel' if ut else 'Safety paint', (0, 0, 64), 27, 96, 20)
    for z in [50, 103]:
        barrel(body, 'Retaining band', 'Steel', (0, 0, z), 29, 12, 20)
    barrel(body, 'Insulation', 'Elastomer', (0, 0, 121), 19, 34)
    for z in [116, 124, 132]:
        barrel(body, 'Strain relief', 'Acoustic window', (0, 0, z), 20.5, 3)
    barrel(body, 'Contact pin', 'Steel', (0, 0, 149), 16 if ut else 5, 35)
    if ut:
        barrel(body, 'Contact pad', 'Ceramic', (0, 0, 167), 13, 4)
    else:
        barrel(body, 'Insulator boss', 'Bronze', (0, 0, 139), 8, 6)
    part(body, 'Contact datum', (0, 0, 169 if ut else 166.5))
    lead(root, x)


def basket(root):
    for y in [-65, 65]:
        for side in [-1, 1]:
            solid(root, 'Side rim', 'Safety paint', (side * 95, y, 0), (10, 12, 210), 1)
            solid(root, 'Cross rim', 'Safety paint', (0, y, side * 100), (180, 12, 10), 1)
    for x in [-94, 94]:
        for z in [-99, 99]:
            solid(root, 'Corner sleeve', 'Alloy', (x, 0, z), (10, 129, 10))
            for y in [-60, 60]:
                barrel(root, 'Corner rivet', 'Steel', (x, y, z * 1.06), 3, 3, 6)
    for i in range(-3, 4):
        solid(root, 'Floor slat', 'Alloy', (i * 30, -65, 0), (7, 8, 200))
        for side in [-1, 1]:
            solid(root, 'Cross stay', 'Steel', (i * 30, 0, side * 100), (6, 130, 6))
            solid(root, 'Side stay', 'Steel', (side * 95, 0, i * 31), (6, 130, 6))
    for x in [-70, 70]:
        solid(root, 'Suspension clamp', 'Alloy', (x, 65, -116), (18, 24, 34), 1)
        barrel(root, 'Clamp bolt', 'Steel', (x, 65, -93), 5, 8, 6)
        part(root, 'Basket seat', (x, 65, -133))


def assemble():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.context.scene.unit_settings.system = 'METRIC'
    bpy.context.scene.unit_settings.length_unit = 'MILLIMETERS'
    materials()
    for index, key in enumerate(TOOLS):
        group = bpy.data.collections.new(key)
        bpy.context.scene.collection.children.link(group)
        pos = [(-245, 0, -130), (28, 0, -130), (-155, 0, 125), (178, 0, 125), (300, 0, -131)][index]
        root = part(group, 'Socket ' + key, pos)
        root['mesh_key'] = key
        root['attachment'] = 'recovery' if key == 'gripper' else 'instrument'
        root['far_cull_m'] = 12
        if index < 4:
            rail(root, list(RAILS)[index])
        if key == 'laser_scaler':
            lasers(root)
        elif key == 'imaging_sonar':
            sonar(root)
        elif key == 'gripper':
            basket(root)
        else:
            probe(root, key == 'ut_gauge')
    bpy.context.view_layer.update()


def studio():
    scene = bpy.context.scene
    scene.render.engine = 'CYCLES'
    scene.cycles.samples = 42
    scene.cycles.max_bounces = 4
    scene.cycles.use_denoising = False
    scene.render.resolution_x = 1280
    scene.render.resolution_y = 800
    scene.render.resolution_percentage = 100
    scene.world = bpy.data.worlds.new('Soft fill')
    scene.world.color = (.17, .22, .28)
    group = bpy.data.collections.new('Studio (excluded from game)')
    scene.collection.children.link(group)
    solid(group, 'Matte plinth', 'Backdrop', (0, -98, 0), (1600, 10, 1400))
    # Removable bench fixtures keep all rail feet and the looped leads clear. Studio parts are never exported.
    for tool in TOOLS:
        socket = bpy.data.objects['Socket ' + tool]
        x, y, z = socket.location
        if tool == 'gripper':
            socket.location.z = -.022
            continue
        socket.location.z = -.043
        for side in [-1, 1]:
            foot = x * 1000 + side * 52
            base = -y * 1000
            solid(group, 'Bench saddle', 'Elastomer', (foot, -76.25, base), (26, 33.5, 21), 1)
            solid(group, 'Saddle foot', 'Alloy', (foot, -90, base + 8), (37, 6, 84), 1)
    scene.view_settings.look = 'AgX - Medium High Contrast'
    aim = Vector((.018, -.044, -.039))
    camera = bpy.data.cameras.new('Assembly overview')
    camera.type = 'ORTHO'
    camera.ortho_scale = .98
    scene.camera = bpy.data.objects.new('Overview', camera)
    group.objects.link(scene.camera)
    scene.camera.location = (.39, -1.52, 1.22)
    scene.camera.rotation_euler = (aim - scene.camera.location).to_track_quat('-Z', 'Y').to_euler()
    for name, pos, strength, tint in [
        ('Key', (-.66, -.8, .95), 28, (1., .94, .86)),
        ('Edge', (.42, .4, .6), 19, (.72, .87, 1.)),
        ('Fill', (.4, -.65, .35), 9, (.83, .91, 1.)),
    ]:
        lamp = bpy.data.lights.new(name, 'AREA')
        lamp.energy = strength
        lamp.color = tint
        lamp.shape = 'DISK'
        lamp.size = .58
        obj = bpy.data.objects.new(name, lamp)
        group.objects.link(obj)
        obj.location = pos
        obj.rotation_euler = (aim - obj.location).to_track_quat('-Z', 'Y').to_euler()
    for area in bpy.context.screen.areas:
        if area.type == 'VIEW_3D':
            space = area.spaces.active
            space.overlay.show_overlays = False
            space.shading.color_type = 'MATERIAL'
            space.region_3d.view_location = aim
            space.region_3d.view_rotation = scene.camera.rotation_euler.to_quaternion()
            space.region_3d.view_distance = .8
            space.clip_start = .001
    text = bpy.data.texts.new('Assembly guide')
    text.write(__doc__)
    scene['inspection_schema'] = 1
    bpy.context.view_layer.update()


def components(root):
    for child in sorted(root.children, key=lambda item: item.name):
        if 'mesh_key' in child:
            continue
        if child.type in {'MESH', 'CURVE'}:
            yield child
        yield from components(child)


def game(v, scale):
    return [round(scale * n) for n in (v.x, v.z, -v.y)]


def tint(material):
    node = material.node_tree.nodes.get('Principled BSDF') if material.use_nodes else None
    colour = node.inputs['Base Color'].default_value if node else material.diffuse_color
    return [min(255, max(0, round(v * 255))) for v in colour[:3]]


def encode(root, graph):
    """12 bytes per split vertex: signed 0.01 mm position, signed unit normal and linear RGB. Indices are u16."""
    vertices = {}
    indices = []
    part_count = 0
    for obj in components(root):
        evaluated = obj.evaluated_get(graph)
        mesh = evaluated.to_mesh()
        transform = root.matrix_world.inverted() @ evaluated.matrix_world
        normal = transform.to_3x3().inverted().transposed()
        flip = transform.determinant() < 0
        colours = [tint(material) for material in mesh.materials]
        for tri in mesh.loop_triangles:
            for i in reversed(tri.loops) if flip else tri.loops:
                point = transform @ mesh.vertices[mesh.loops[i].vertex_index].co
                axis = (normal @ mesh.corner_normals[i].vector).normalized()
                vertex = struct.pack('<3h3b3B', *game(point, 100000), *game(axis, 127), *colours[tri.material_index])
                indices.append(vertices.setdefault(vertex, len(vertices)))
        evaluated.to_mesh_clear()
        part_count += 1
    if not vertices:
        raise ValueError('Empty socket ' + root.name)
    binary = b''.join(vertices) + struct.pack('<' + 'H' * len(indices), *indices)
    metrics = dict(parts=part_count, vertices=len(vertices), triangles=len(indices) // 3)
    return base64.b64encode(binary).decode('ascii'), metrics


def validate(scene, roots):
    if scene.get('inspection_schema') != 1 or set(roots) != {*TOOLS, *['rail_' + key for key in RAILS]}:
        raise ValueError('Open the complete inspection_tools.blend before exporting.')
    optics = [o for o in scene.objects if o.get('datum') == 'Optical centre']
    if len(optics) != 2 or abs((optics[0].matrix_world.translation - optics[1].matrix_world.translation).length
                              - .100) > .00001:
        raise ValueError('The optical centres must remain 100 mm apart.')


def export():
    scene = bpy.context.scene
    graph = bpy.context.evaluated_depsgraph_get()
    roots = {o['mesh_key']: o for o in scene.objects if 'mesh_key' in o}
    validate(scene, roots)
    lines = ['// Mesh data exported from cad/inspection_tools.blend by cad/build_inspection_tools.py.',
             '// Each entry holds a vertex count and base64 vertex/index data. See tool_models.js for decoding.',
             'export const INSPECTION_MESHES = {']
    report = {}
    for key, root in sorted(roots.items()):
        data, metrics = encode(root, graph)
        report[key] = metrics
        if key in DETAILED:
            continue
        lines.append(f"  {key}: [{metrics['vertices']},")
        for i in range(0, len(data), 104):
            suffix = ' +' if i + 104 < len(data) else '],'
            lines.append(f"    '{data[i:i + 104]}'{suffix}")
    lines.append('};')
    max_rail = max(report['rail_' + key]['triangles'] for key in RAILS)
    for key in TOOLS:
        count = report[key]['triangles'] + (0 if key == 'gripper' else max_rail)
        if count >= 1600:
            raise ValueError(f'{key} is over budget at {count} triangles')
    MODULE.write_text('\n'.join(lines) + '\n', encoding='utf8')
    (OUTPUT / 'inspection_tools.json').write_text(json.dumps(report, indent=2) + '\n', encoding='utf8')
    print(json.dumps(report))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--build', action='store_true')
    mode.add_argument('--export', action='store_true')
    parser.add_argument('--render', action='store_true')
    args = parser.parse_args(sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else [])
    OUTPUT.mkdir(parents=True, exist_ok=True)
    if args.build:
        assemble()
        studio()
    export()
    if args.build:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from part_catalog import tag_parts
        tag_parts(bpy.context.scene.objects, 'tools')
        bpy.context.preferences.filepaths.save_version = 0
        bpy.ops.wm.save_as_mainfile(filepath=str(SOURCE), compress=True)
    if args.render:
        bpy.context.scene.render.filepath = str(OUTPUT / 'inspection_tools.png')
        bpy.ops.render.render(write_still=True)


if __name__ == '__main__':
    main()
