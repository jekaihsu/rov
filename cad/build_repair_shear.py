"""Build an original editable hydraulic shear for the fictional cable-cut close-up.

blender -b -t 2 --python cad/build_repair_shear.py
Coordinates in the exported GLB: X cable axis, Y up, +Z open mouth/camera side.
One unit is the fictional cable radius, not a claim about any real equipment dimensions.
The slide group is exported at zero; the viewer drives its Y position from +1.72 to -1.10.
"""
import json
import math
from pathlib import Path
import sys
import subprocess
import tempfile

import bpy
from mathutils import Matrix, Vector

ROOT = Path(__file__).resolve().parents[1]
BLEND = ROOT / 'cad/repair_shear.blend'
GLB = ROOT / 'simulator/viewer/story/cinematic/repair_shear.glb'
C = Matrix(((1, 0, 0), (0, 0, -1), (0, 1, 0)))
MATERIALS = {}
COLLECTION = None


def point(value):
    return C @ Vector(value)


def material(name, color, metal, rough):
    item = bpy.data.materials.new(name)
    item.diffuse_color = (*color, 1)
    item.use_nodes = True
    shader = item.node_tree.nodes.get('Principled BSDF')
    shader.inputs['Base Color'].default_value = (*color, 1)
    shader.inputs['Metallic'].default_value = metal
    shader.inputs['Roughness'].default_value = rough
    MATERIALS[name] = item
    return item


def group(name, parent=None):
    obj = bpy.data.objects.new(name, None)
    COLLECTION.objects.link(obj)
    obj.parent = parent
    obj['part_id'] = f'shear/{name}'
    obj['assembly'] = 'hydraulic_shear'
    obj['function'] = 'Animated blade carriage' if name == 'slide' else 'Shear assembly'
    obj['connected_to'] = parent['part_id'] if parent else ''
    obj['material'] = 'assembly'
    obj['pivot_m'] = (0., 0., 0.)
    return obj


def finish(obj, name, mat, parent, purpose, bevel=0., smooth=False):
    obj.name = name
    if obj.name not in COLLECTION.objects:
        for collection in list(obj.users_collection):
            collection.objects.unlink(obj)
        COLLECTION.objects.link(obj)
    obj.parent = parent
    obj.data.materials.append(MATERIALS[mat])
    obj['part_id'] = f'shear/{name}'
    obj['assembly'] = 'hydraulic_shear'
    obj['function'] = purpose
    obj['connected_to'] = parent['part_id']
    obj['material'] = mat
    obj['normalized_pivot'] = tuple(obj.location)
    obj['unit'] = 'fictional cable radius'
    if bevel:
        mod = obj.modifiers.new('Machined edge radii', 'BEVEL')
        mod.width = bevel
        mod.segments = 3
        mod.limit_method = 'ANGLE'
        mod.affect = 'EDGES'
        mod.harden_normals = True
        normals = obj.modifiers.new('Face weighted normals', 'WEIGHTED_NORMAL')
        normals.keep_sharp = True
        normals.weight = 40
    if smooth and obj.type == 'MESH':
        for polygon in obj.data.polygons:
            polygon.use_smooth = len(polygon.vertices) <= 4
    return obj


def mesh(name, vertices, faces, mat, parent, purpose, bevel=0.):
    data = bpy.data.meshes.new(name + '_editable')
    data.from_pydata([point(value) for value in vertices], [], faces)
    data.update()
    import bmesh
    edit = bmesh.new()
    edit.from_mesh(data)
    bmesh.ops.recalc_face_normals(edit, faces=list(edit.faces))
    edit.to_mesh(data)
    edit.free()
    obj = bpy.data.objects.new(name, data)
    COLLECTION.objects.link(obj)
    return finish(obj, name, mat, parent, purpose, bevel)


def box(name, center, size, mat, parent, purpose, bevel=.04):
    bpy.ops.mesh.primitive_cube_add(size=1, location=point(center))
    obj = bpy.context.object
    obj.dimensions = (size[0], size[2], size[1])
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    return finish(obj, name, mat, parent, purpose, bevel)


def cylinder(name, start, end, radius, mat, parent, purpose, vertices=40, bevel=.018):
    direction = point(end) - point(start)
    bpy.ops.mesh.primitive_cylinder_add(vertices=vertices, radius=radius, depth=direction.length,
                                       location=(point(start) + point(end)) * .5)
    obj = bpy.context.object
    obj.rotation_euler = direction.to_track_quat('Z', 'Y').to_euler()
    return finish(obj, name, mat, parent, purpose, bevel, smooth=True)


def c_plate(name, x, thickness, parent):
    # Original open-front outline. The entire inner spine stays behind z=-1.48.
    profile = [(-2.30, -1.68), (1.72, -1.68), (1.72, -1.26), (-1.60, -1.26),
               (-1.60, 3.65), (1.58, 3.65), (1.58, 4.38), (-2.30, 4.38)]
    vertices = [(xx, y, z) for xx in (x - thickness / 2, x + thickness / 2) for z, y in profile]
    count = len(profile)
    faces = [tuple(reversed(range(count))), tuple(range(count, count * 2))]
    for index in range(count):
        nxt = (index + 1) % count
        faces.append((index, nxt, nxt + count, index + count))
    return mesh(name, vertices, faces, 'shear_paint_yellow', parent,
                'Open C-frame cheek plate carrying cylinder and opposed saddle', .07)


def ring(name, center, axis, radius, width, depth, mat, parent, segments=32):
    axis = Vector(axis).normalized()
    u = axis.cross(Vector((0, 1, 0)))
    if u.length < .1:
        u = axis.cross(Vector((0, 0, 1)))
    u.normalize()
    v = axis.cross(u).normalized()
    origin = Vector(center)
    vertices = []
    edge = min(.004, depth * .2, width * .2)
    profile = [(-depth / 2 + edge, radius), (depth / 2 - edge, radius),
               (depth / 2, radius - edge), (depth / 2, radius - width + edge),
               (depth / 2 - edge, radius - width), (-depth / 2 + edge, radius - width),
               (-depth / 2, radius - width + edge), (-depth / 2, radius - edge)]
    for distance, r in profile:
        for index in range(segments):
            a = 2 * math.pi * index / segments
            vertices.append(origin + axis * distance + r * (math.cos(a) * u + math.sin(a) * v))
    faces = []
    for row in range(len(profile)):
        nxt_row = (row + 1) % len(profile)
        for index in range(segments):
            nxt = (index + 1) % segments
            faces.append((row * segments + index, row * segments + nxt,
                          nxt_row * segments + nxt, nxt_row * segments + index))
    return mesh(name, vertices, faces, mat, parent,
                'Machined annular washer, seal or retaining shoulder with explicit chamfers', 0)


def socket_bolt(name, position, axis, parent, radius=.105):
    """Closed socket screw with a genuinely recessed hex drive, not a painted black dot."""
    axis = Vector(axis).normalized()
    u = axis.cross(Vector((0, 1, 0)))
    if u.length < .1:
        u = axis.cross(Vector((0, 0, 1)))
    u.normalize()
    v = axis.cross(u).normalized()
    origin = Vector(position)
    n = 24
    vertices = []
    rows = [(0., radius), (.10, radius), (.125, radius * .88), (.125, radius * .47),
            (.065, radius * .47)]
    for row, (height, r) in enumerate(rows):
        for index in range(n):
            a = index * 2 * math.pi / n
            effective = r
            if row >= 3:
                effective = r / math.cos((a % (math.pi / 3)) - math.pi / 6)
            vertices.append(origin + axis * height + effective * (math.cos(a) * u + math.sin(a) * v))
    faces = [tuple(reversed(range(n)))]
    for row in range(4):
        for index in range(n):
            nxt = (index + 1) % n
            faces.append((row * n + index, row * n + nxt, (row + 1) * n + nxt, (row + 1) * n + index))
    faces.append(tuple(range(4 * n, 5 * n)))
    obj = mesh(name, vertices, faces, 'shear_fastener_steel', parent, 'Recessed hex-socket fastener')
    obj.data.materials.append(MATERIALS['shear_socket_dark'])
    obj.data.polygons[-1].material_index = 1
    ring(name + '_washer', origin + axis * .012, axis, radius * 1.35, radius * .38, .032,
         'shear_fastener_steel', parent, segments=24)
    return obj


def hose(name, points, radius, parent):
    curve = bpy.data.curves.new(name + '_editable_path', 'CURVE')
    curve.dimensions = '3D'
    curve.resolution_u = 8
    curve.bevel_depth = radius
    curve.bevel_resolution = 3
    curve.use_fill_caps = True
    spline = curve.splines.new('BEZIER')
    spline.bezier_points.add(len(points) - 1)
    for knot, coordinate in zip(spline.bezier_points, points):
        knot.co = point(coordinate)
        knot.handle_left_type = 'AUTO'
        knot.handle_right_type = 'AUTO'
    obj = bpy.data.objects.new(name, curve)
    COLLECTION.objects.link(obj)
    finish(obj, name, 'shear_hose_rubber', parent, 'Hydraulic pressure hose with smooth bend radius')
    return obj


def hydraulic_connector(name, center, parent):
    x, y, z = center
    cylinder(name + '_union', (x - .12, y, z), (x + .15, y, z), .13,
             'shear_fastener_steel', parent, 'Wrench-flat hydraulic union', 6, .012)
    cylinder(name + '_ferrule', (x + .13, y, z), (x + .42, y, z), .095,
             'shear_tool_steel', parent, 'Swaged pressure hose ferrule', 28, .01)
    for index in range(3):
        ring(name + f'_crimp_{index}', (x + .20 + index * .065, y, z), (1, 0, 0), .098, .014, .018,
             'shear_fastener_steel', parent, 24)


def blade(parent):
    # Edge is exactly y=0 over z[-1.42,+1.42]. Thickness grows to .26 over the first .42 height.
    profile = [(0., 0.), (.13, .42), (.13, 2.22), (-.13, 2.22), (-.13, .42)]
    vertices = [(x, y, z) for z in (-1.42, 1.42) for x, y in profile]
    count = len(profile)
    faces = [tuple(reversed(range(count))), tuple(range(count, count * 2))]
    for index in range(count):
        nxt = (index + 1) % count
        faces.append((index, nxt, nxt + count, index + count))
    obj = mesh('blade_wedge', vertices, faces, 'shear_tool_steel', parent,
               'Straight hardened wedge with a ground .42-high bevel and .26 body thickness')
    obj.data.materials.append(MATERIALS['shear_cutting_edge'])
    obj.data.polygons[2].material_index = 1
    obj.data.polygons[-1].material_index = 1
    obj['edge_y'] = 0.
    obj['edge_z_min'] = -1.42
    obj['edge_z_max'] = 1.42
    obj['body_thickness_x'] = .26
    # Fine full-length witness lines imply grinding without using decals or photographic textures.
    for side in (-1, 1):
        for index in range(8):
            box(f'grind_witness_{side}_{index}', (side * .1307, .55 + index * .165, 0),
                (.0015, .004, 2.48), 'shear_cutting_edge', parent, 'Subtle machining witness on blade face', 0)


def build():
    global COLLECTION
    bpy.ops.wm.read_factory_settings(use_empty=True)
    COLLECTION = bpy.data.collections.new('Hydraulic shear — editable components')
    bpy.context.scene.collection.children.link(COLLECTION)
    palette = [
        ('shear_paint_yellow', (.58, .36, .027), .08, .42),
        ('shear_cast_steel', (.055, .068, .077), .80, .42),
        ('shear_tool_steel', (.16, .19, .21), 1., .29),
        ('shear_cutting_edge', (.58, .60, .62), 1., .32),
        ('shear_chrome_rod', (.58, .62, .65), 1., .16),
        ('shear_fastener_steel', (.115, .14, .16), 1., .26),
        ('shear_hose_rubber', (.012, .019, .022), .0, .86),
        ('shear_seal_rubber', (.006, .010, .012), .0, .74),
        ('shear_socket_dark', (.004, .006, .007), .20, .72),
        ('shear_bronze_guide', (.25, .16, .055), .85, .35),
    ]
    for args in palette:
        material(*args)
    root = group('repair_shear')
    root['unit'] = 'fictional cable radius'
    root['cable_radius'] = 1.
    root['open_toward'] = '+Z in Three coordinates'
    root['withdraw_toward'] = '-Z in Three coordinates'
    fixed = group('fixed', root)
    moving = group('slide', root)
    moving['travel_y'] = [1.72, -1.10]
    moving['blender_travel_axis'] = 'Z'
    c_plate('frame_cheek_left', -.67, .24, fixed)
    c_plate('frame_cheek_right', .67, .24, fixed)
    box('rear_load_spine', (0, 1.35, -1.98), (1.35, 5.74, .51),
        'shear_cast_steel', fixed, 'Back load path joining upper cylinder seat and lower anvil', .09)
    box('cylinder_seat', (0, 4.30, -.05), (1.12, .54, 2.98),
        'shear_cast_steel', fixed, 'Hydraulic cylinder mounting header', .055)
    box('anvil_carrier', (0, -1.45, 0), (1.48, .37, 3.32),
        'shear_paint_yellow', fixed, 'Lower saddle carrier below the full cutting stroke', .055)
    for side in (-1, 1):
        box(f'saddle_insert_{side}', (side * .39, -1.11, .02), (.44, .22, 3.10),
            'shear_tool_steel', fixed, 'Replaceable opposed anvil leaving a .34-wide central blade slot', .025)
        box(f'guide_gib_{side}', (side * .22, 2.51, -1.40), (.14, 3.12, .30),
            'shear_bronze_guide', fixed, 'Low-friction blade guide behind the cable opening', .018)
        for y, z in ((-1.45, -1.90), (.0, -1.96), (1.45, -1.96), (2.9, -1.96),
                     (4.04, -1.96), (4.04, .95), (-1.45, 1.20)):
            socket_bolt(f'frame_bolt_{side}_{y}_{z}', (side * .805, y, z), (side, 0, 0), fixed)
        for z in (-1.12, 1.12):
            socket_bolt(f'saddle_retainer_{side}_{z}', (side * .39, -1.0, z), (0, 1, 0), fixed, .075)
    # Long-stroke actuator; the polished rod is part of slide and retracts into this fixed barrel.
    cylinder('cylinder_barrel', (0, 4.30, 0), (0, 7.36, 0), .58,
             'shear_paint_yellow', fixed, 'Double-acting hydraulic barrel', 56, .045)
    ring('lower_gland', (0, 4.27, 0), (0, 1, 0), .63, .35, .38,
         'shear_cast_steel', fixed, 48)
    ring('rod_wiper', (0, 4.075, 0), (0, 1, 0), .33, .11, .055,
         'shear_seal_rubber', fixed, 40)
    ring('gland_retaining_lip', (0, 4.09, 0), (0, 1, 0), .40, .08, .05,
         'shear_tool_steel', fixed, 40)
    cylinder('cylinder_end_cap', (0, 7.30, 0), (0, 7.55, 0), .65,
             'shear_cast_steel', fixed, 'Bolted pressure end cap', 48, .025)
    for index in range(6):
        angle = index * math.tau / 6
        x, z = .46 * math.cos(angle), .46 * math.sin(angle)
        socket_bolt(f'end_cap_bolt_{index}', (x, 7.565, z), (0, 1, 0), fixed, .075)
    for y, name in ((4.65, 'return'), (7.04, 'pressure')):
        hydraulic_connector(name, (.60, y, 0), fixed)
    hose('pressure_hose', [(1.02, 7.04, 0), (1.45, 7.04, -.15), (1.55, 6.30, -.8),
                           (1.38, 4.8, -2.65), (.9, 3.65, -2.85), (1.02, 2.1, -3.25)], .075, fixed)
    hose('return_hose', [(1.02, 4.65, 0), (1.40, 4.65, -.3), (1.48, 4.2, -1.5),
                         (1.19, 3.45, -2.60), (1.02, 1.76, -3.25)], .068, fixed)
    for y in (3.5, 4.5):
        box(f'hose_standoff_{y}', (.83, y, -2.32), (.35, .16, .39),
            'shear_cast_steel', fixed, 'Hose clamp standoff on the rear spine', .025)
    # Side lifting handle and rear mounting pads remain behind the unobstructed cutting mouth.
    hose('lift_handle', [(-.82, 2.9, -2.1), (-1.18, 3.0, -2.1), (-1.30, 3.7, -2.1),
                        (-1.16, 4.25, -2.1), (-.82, 4.25, -2.1)], .09, fixed)
    bpy.data.objects['lift_handle'].data.materials[0] = MATERIALS['shear_paint_yellow']
    bpy.data.objects['lift_handle']['function'] = 'Rigid service lifting handle behind the mouth'
    for y in (.0, 2.25):
        box(f'back_mount_{y}', (0, y, -2.42), (1.60, .50, .32),
            'shear_cast_steel', fixed, 'ROV mounting interface pad', .045)
        for x in (-.53, .53):
            socket_bolt(f'back_mount_bolt_{y}_{x}', (x, y, -2.60), (0, 0, -1), fixed)
    box('rear_support_arm', (0, 1.5, -6.8), (.78, .90, 8.2),
        'shear_cast_steel', fixed, 'Rear support continuing toward the carrier outside the close-up', .055)
    box('rear_bulkhead', (.25, 1.95, -3.25), (.75, .75, .45),
        'shear_cast_steel', fixed, 'Pressure and return manifold secured to the rear support', .035)
    hydraulic_connector('bulkhead_pressure', (.60, 2.1, -3.25), fixed)
    hydraulic_connector('bulkhead_return', (.60, 1.76, -3.25), fixed)
    for index, x in enumerate((-.10, .18)):
        cylinder(f'supply_ferrule_{index}', (x, 2.1, -3.45), (x, 2.1, -3.92), .09,
                 'shear_fastener_steel', fixed, 'Rear-facing supply ferrule connected to carrier hoses', 24, .01)
        hose(f'carrier_hose_{index}', [(x, 2.1, -3.90), (x, 2.16, -5.1),
                                      (x, 2.14, -9.0), (x, 2.10, -14.0)], .065, fixed)
    blade(moving)
    box('blade_crosshead', (0, 2.08, 0), (.94, .38, 2.90),
        'shear_cast_steel', moving, 'Moving clamp retaining the replaceable blade', .04)
    for side in (-1, 1):
        for z in (-1.03, -.36, .36, 1.03):
            socket_bolt(f'blade_clamp_bolt_{side}_{z}', (side * .48, 2.08, z), (side, 0, 0), moving, .075)
    cylinder('ram_rod', (0, 2.29, 0), (0, 5.40, 0), .255,
             'shear_chrome_rod', moving, 'Moving polished hydraulic rod entering the fixed gland', 48, .012)
    cylinder('rod_locknut', (0, 2.26, 0), (0, 2.50, 0), .37,
             'shear_fastener_steel', moving, 'Wrench-flat crosshead rod locknut', 6, .02)
    scene = bpy.context.scene
    scene.unit_settings.system = 'NONE'
    scene['unit'] = 'fictional cable radius = 1; normalized cinematic geometry, not metric equipment claims'
    scene['purpose'] = 'Original open-front hydraulic subsea shear; actual animated cable supplied by viewer'
    scene['slide_range_three_y'] = [1.72, -1.10]
    scene['source_coordinates'] = 'Blender=(Three X,-Three Z,Three Y)'
    scene['asset_path'] = str(GLB.relative_to(ROOT))
    text = bpy.data.texts.new('Shear coordinate and editing contract')
    text.write(__doc__ + '\nBlender slide.location.z corresponds to Three slide.position.y.\n'
               'No external images or textures. No live hydraulic simulation.\n'
               'All mechanical parts remain separate, with editable bevels and hose paths.\n')
    bpy.ops.object.select_all(action='DESELECT')
    for obj in COLLECTION.objects:
        obj.select_set(True)
    bpy.context.view_layer.objects.active = root
    bpy.context.view_layer.update()
    total = 0
    depsgraph = bpy.context.evaluated_depsgraph_get()
    for obj in COLLECTION.objects:
        if obj.type in ('MESH', 'CURVE'):
            evaluated = obj.evaluated_get(depsgraph)
            data = evaluated.to_mesh()
            data.calc_loop_triangles()
            total += len(data.loop_triangles)
            evaluated.to_mesh_clear()
    assert total <= 60000, total
    GLB.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.export_scene.gltf(filepath=str(GLB), export_format='GLB', use_selection=True, export_yup=True,
                              export_apply=True, export_animations=False, export_extras=True,
                              export_cameras=False, export_lights=False)
    with tempfile.TemporaryDirectory() as temp:
        quantized = Path(temp) / 'repair_shear.glb'
        subprocess.run(['npx', '--yes', '@gltf-transform/cli@4.5.1', 'quantize', str(GLB),
                        str(quantized), '--quantize-position', '14', '--quantize-normal', '10'], check=True)
        GLB.write_bytes(quantized.read_bytes())
    object_count = len(COLLECTION.objects)
    bpy.ops.wm.save_as_mainfile(filepath=str(BLEND), compress=True)
    assert GLB.stat().st_size < 2_000_000, GLB.stat().st_size
    assert BLEND.stat().st_size < 2_000_000, BLEND.stat().st_size
    bpy.ops.wm.open_mainfile(filepath=str(BLEND))
    assert bpy.data.objects['slide'].parent.name == 'repair_shear'
    assert bpy.data.objects['blade_wedge'].parent.name == 'slide'
    assert min(vertex.co.z for vertex in bpy.data.objects['blade_wedge'].data.vertices) == 0.
    print(json.dumps({'triangles': total, 'objects': object_count,
                      'blend_bytes': BLEND.stat().st_size, 'glb_bytes': GLB.stat().st_size,
                      'materials': list(MATERIALS), 'glb': str(GLB), 'reopened': True}), flush=True)


if __name__ == '__main__':
    build()
