"""Create the editable observation vehicle before mesh joining or texture baking, using Blender 4.3.

From the repository root:
  blender -b -t 2 --factory-startup --python-exit-code 1 -P cad/build_rov_workshop.py -- --build [--render]
  blender -b cad/observation_rov.blend -t 2 --python-exit-code 1 -P cad/build_rov_workshop.py -- --verify

The five View Layers select mutually exclusive tools, including the vehicle without its rail.
All parts are local to this file. No linked libraries, Python drivers, external textures or game writes.
Rig axes are local. Rotate Rotor_0 through Rotor_5 about local Z, camera_gimbal and lamp_pivot_0/1 about X.
Each assembly can also be moved by its empty. Shared fasteners and thruster meshes can be made single-user.
The source vehicle dimensions are simulator assumptions. The front rail uses the same datum as the viewer.
The recovery basket belongs on the separate manipulator vehicle and is intentionally omitted.
"""
import argparse
import importlib.util
import json
import sys
from pathlib import Path

import bpy
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree

CAD = Path(__file__).resolve().parent
sys.path.insert(0, str(CAD))
from part_catalog import tag_parts  # noqa: E402

OUTPUT = CAD.parent / 'simulator' / 'output' / 'blender'
FILENAME = 'observation_rov.blend'
KITS = {
    'laser_scaler': '01  Laser pair',
    'imaging_sonar': '02  Imaging sonar',
    'cp_probe': '03  Potential probe',
    'ut_gauge': '04  Thickness gauge',
    'bare': '00  Bare frame',
}
LABELS = {
    'structure': '01  Frame, skids and lifting points',
    'float': '02  Buoyancy and top rails',
    'electronics': '03  Pressure housing and connectors',
    'power': '04  Battery',
    'optics': '05  Camera and gimbal',
    'lamp_0': '06  Port lamp',
    'lamp_1': '07  Starboard lamp',
    'velocity': '08  Doppler head',
    'tether': '09  Tether termination',
    'datums': '10  Body references',
}


def generate_hull():
    """Run the upstream geometry-only report path in its own module with the requested repository root."""
    argv = sys.argv
    paths = sys.path.copy()
    try:
        sys.argv = ['blender', '--', str(CAD.parent), '--report']
        spec = importlib.util.spec_from_file_location('prejoin', CAD / 'build_observation_rov.py')
        source = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(source)
        # The source also targets Blender 5. Blender 4 creates the shader tree only after use_nodes.
        if bpy.app.version < (5, 0, 0):
            class WorkshopNodes(source.Nodes):
                def __init__(self, material):
                    material.use_nodes = True
                    super().__init__(material)

            source.Nodes = WorkshopNodes
        source.build()
        bpy.context.view_layer.update()
        return source
    finally:
        sys.argv = argv
        sys.path[:] = paths


def group(parent, label):
    collection = bpy.data.collections.new(label)
    parent.children.link(collection)
    return collection


def empty(collection, name, parent=None, pos=(0, 0, 0)):
    obj = bpy.data.objects.new(name, None)
    collection.objects.link(obj)
    obj.parent = parent
    obj.location = pos
    obj.empty_display_type = 'PLAIN_AXES'
    obj.empty_display_size = .024
    return obj


def label(obj, assembly, purpose):
    obj['part_id'] = 'rov.' + obj.name.replace(' ', '_')
    obj['assembly'] = assembly
    obj['function'] = purpose
    obj['length_unit'] = 'm'


def prepare_shaders(source, cg):
    """Keep editable procedural Principled materials. A clean unbaked surface has no cavity or wear mask."""
    for mat in bpy.data.materials:
        if not mat.node_tree:
            continue
        tree = mat.node_tree
        shader = next((n for n in tree.nodes if n.type == 'BSDF_PRINCIPLED'), None)
        if not shader:
            continue
        mask = tree.nodes.get('mask_source')
        if mask:
            for link in list(mask.outputs['Color'].links):
                link.to_socket.default_value = (0, 1, 1, 1)
            tree.nodes.remove(mask)
            tree.nodes.remove(tree.nodes['bake_target'])
            key = mat.name.split('_', 2)[2]
            mat.diffuse_color = (*source.SURFACES[key]['base'], 1.)
            mat.name = key.replace('_', ' ').title() + ' finish'
            # A stable space for float tape and machined seams after each part gets its own origin.
            for node in tree.nodes:
                if node.type == 'TEX_COORD':
                    node.object = cg
        else:
            rgba = list(shader.inputs['Base Color'].default_value)
            rgba[3] = shader.inputs['Alpha'].default_value
            mat.diffuse_color = rgba
            if mat in (source.FLAT['acrylic'], source.FLAT['glass']):
                # Transparent sightline with an angle-dependent reflected highlight on the dome.
                shader.inputs['Alpha'].default_value = 1
                shader.inputs['Metallic'].default_value = 1
                output = next(node for node in tree.nodes if node.type == 'OUTPUT_MATERIAL')
                fresnel = tree.nodes.new('ShaderNodeFresnel')
                fresnel.inputs['IOR'].default_value = 1.49
                glass = tree.nodes.new('ShaderNodeBsdfTransparent')
                mix = tree.nodes.new('ShaderNodeMixShader')
                tree.links.new(fresnel.outputs[0], mix.inputs[0])
                tree.links.new(glass.outputs[0], mix.inputs[1])
                tree.links.new(shader.outputs[0], mix.inputs[2])
                tree.links.new(mix.outputs[0], output.inputs['Surface'])
                output.location = (500, 0)
                mix.location = (260, 0)
                fresnel.location = (0, 380)
                glass.location = (0, 200)


def assembly_of(obj):
    name = obj.name.lower()
    if name.startswith('anchor_'):
        return 'datums'
    if name.startswith(('thruster_', 'rotor_')):
        return 'drive_' + name.split('_')[1]
    if name.startswith('lamp_'):
        return 'lamp_' + next(n for n in name.split('_') if n.isdigit())
    for prefixes, key in [
        (('accessory_', 'foam_'), 'float'),
        (('camera_',), 'optics'),
        (('dvl_',), 'velocity'),
        (('housing_', 'penetrator_'), 'electronics'),
        (('battery_',), 'power'),
        (('tether_',), 'tether'),
    ]:
        if name.startswith(prefixes):
            return key
    return 'structure'


def fastener_map(parts):
    """Find the mating assembly in the original CAD coordinates. Existing pivot children stay attached."""
    points = []
    polygons = []
    keys = []
    for obj in parts:
        if obj.type != 'MESH' or obj.name.startswith('fastener_'):
            continue
        start = len(points)
        points.extend(obj.matrix_world @ v.co for v in obj.data.vertices)
        polygons.extend(tuple(start + i for i in face.vertices) for face in obj.data.polygons)
        keys.extend([assembly_of(obj)] * len(obj.data.polygons))
    surface = BVHTree.FromPolygons(points, polygons)
    result = {}
    for obj in parts:
        if obj.name.startswith('fastener_') and not obj.parent:
            index = surface.find_nearest(obj.matrix_world.translation)[2]
            result[obj.name] = keys[index]
    return result


def world_points(obj):
    transform = obj.matrix_world
    return [transform @ v.co for v in obj.data.vertices]


def centre(objects):
    corners = [o.matrix_world @ Vector(c) for o in objects if o.type == 'MESH' for c in o.bound_box]
    if not corners:
        return Vector((0, 0, 0))
    return Vector((min(values) + max(values)) / 2 for values in zip(*corners))


def pivot(obj, axis):
    obj['local_axis'] = axis
    obj['body_pivot_m'] = list(obj.matrix_world.translation)
    obj['angle_unit'] = 'rad'
    obj.lock_location = (True, True, True)
    obj.lock_scale = (True, True, True)
    obj.lock_rotation = tuple(not v for v in axis)
    obj.empty_display_type = 'ARROWS'
    obj.empty_display_size = .035


def organize(source):
    scene = bpy.context.scene
    scene.unit_settings.length_unit = 'MILLIMETERS'
    scene['workshop_version'] = 1
    scene['unit'] = '1 Blender unit = 1 m'
    scene['coordinate_system'] = '+X port, -Y forward, +Z up, CG origin'
    hull = source.COLLECTION
    parts = list(hull.objects)
    scene['source_objects'] = len(parts)
    scene['source_triangles'] = source.triangle_count()
    points = {o.name: world_points(o) for o in parts if o.type == 'MESH'}
    cg = empty(hull, 'vehicle_cg')
    label(cg, 'datums', 'rigid_body_origin')
    cg.empty_display_type = 'ARROWS'
    cg.empty_display_size = .11
    prepare_shaders(source, cg)
    grouped = {}
    fasteners = fastener_map(parts)
    for obj in parts:
        name = obj.name
        key = fasteners.get(name) or assembly_of(obj.parent or obj)
        grouped.setdefault(key, []).append(obj)
        label(obj, key, obj.get('role') or ('fastener' if name.startswith('fastener_') else name))
        if obj.get('role') == 'rotor':
            pivot(obj, [0., 0., 1.])
        if obj.get('role') in {'camera_gimbal', 'lamp_pivot'}:
            pivot(obj, [1., 0., 0.])
        if obj.get('anchor'):
            obj.empty_display_type = 'SPHERE'
            obj.empty_display_size = .008
    hubs = {}
    for key, members in sorted(grouped.items()):
        if key.startswith('drive_'):
            title = f"11  Thruster {key[-1]}"
        else:
            title = LABELS[key]
        target = group(hull, title)
        axis = next((o for o in members if o.get('role') in {'rotor', 'lamp_pivot', 'camera_gimbal'}), None)
        pos = axis.matrix_world.translation if axis else centre(members)
        hub = empty(target, 'assembly_' + key, cg, pos)
        if axis:
            # Align a stationary hub to the original axis so the rotor's own rest Euler angles are zero.
            hub.matrix_world = axis.matrix_world
        label(hub, key, 'assembly_origin')
        hubs[key] = hub
        for obj in members:
            target.objects.link(obj)
            hull.objects.unlink(obj)
    bpy.context.view_layer.update()
    for obj in parts:
        world = obj.matrix_world.copy()
        if not obj.parent:
            obj.parent = hubs[obj['assembly']]
        if obj.type == 'MESH' and obj.data.users == 1 and not obj.children:
            midpoint = sum((Vector(c) for c in obj.bound_box), Vector()) / 8
            obj.data.transform(Matrix.Translation(-midpoint))
            world = world @ Matrix.Translation(midpoint)
        obj.matrix_world = world
    bpy.context.view_layer.update()
    drift = max((v - w).length for o in parts if o.type == 'MESH'
                for v, w in zip(points[o.name], world_points(o)))
    if drift > 1e-6:
        raise ValueError(f'Origin conversion changed hull geometry by {drift} m')
    scene['origin_drift_m'] = drift
    return cg


def equip(source, cg):
    """Append independent editable objects, never link or modify the standalone tools file."""
    with bpy.data.libraries.load(str(CAD / 'inspection_tools.blend'), link=False) as (src, dst):
        dst.collections = [key for key in KITS if key != 'bare']
    bank = group(bpy.context.scene.collection, '12  Front equipment')
    buckets = {}
    roots = {}
    for collection in dst.collections:
        for obj in collection.objects:
            key = obj.get('mesh_key')
            if key in KITS or key == 'rail_observation':
                roots[key] = obj
            elif key and key.startswith('rail_'):
                obj.parent = None
    rail = roots['rail_observation']
    forward, lateral, down = source.DEF.camera_body
    origin = (forward + rail['camera_forward_mm'] / 1000, lateral, down + rail['camera_drop_mm'] / 1000)
    socket = empty(bank, 'anchor_inspection', cg, source.to_blender(origin))
    label(socket, 'datums', 'instrument_socket')
    socket['compatible'] = ','.join(key for key in KITS if key != 'bare')
    socket['body_frd_m'] = list(origin)
    socket.empty_display_type = 'ARROWS'
    for key, obj in roots.items():
        obj.parent = socket
        obj.location = (0, 0, 0)
        buckets[key] = group(bank, 'Kit ' + key)
    for key, root in roots.items():
        for obj in [root, *root.children_recursive]:
            buckets[key].objects.link(obj)
            label(obj, key, obj.get('component', obj.get('datum', 'tool')))
    for collection in dst.collections:
        bpy.data.collections.remove(collection)
    bpy.data.orphans_purge(do_recursive=True)
    for library in list(bpy.data.libraries):
        if not library.users:
            bpy.data.libraries.remove(library)
    scene = bpy.context.scene
    for index, (key, title) in enumerate(KITS.items()):
        layer = scene.view_layers.new(title) if index else scene.view_layers[0]
        layer.name = title
        layer.use = index == 0
        children = layer.layer_collection.children[bank.name].children
        for item, bucket in buckets.items():
            show = key != 'bare' and item in {'rail_observation', key}
            children[bucket.name].exclude = not show
        layer.update()


def verify_joint(obj):
    """Exercise a local-axis rotation and restore it, including the original Euler representation."""
    index = next(i for i, value in enumerate(obj['local_axis']) if value)
    body = obj.matrix_world.translation.copy()
    if (body - Vector(obj['body_pivot_m'])).length > 1e-6:
        raise ValueError('Pivot moved: ' + obj.name)
    child = next(o for o in obj.children if o.type == 'MESH')
    before = world_points(child)
    rest = obj.rotation_euler.copy()
    try:
        obj.rotation_euler[index] += .35
        bpy.context.view_layer.update()
        if (obj.matrix_world.translation - body).length > 1e-6:
            raise ValueError('Rotating eccentric pivot: ' + obj.name)
        after = world_points(child)
        drift = max(abs((v - body).length - (w - body).length) for v, w in zip(before, after))
        motion = max((v - w).length for v, w in zip(before, after))
        if drift > 1e-6 or motion < .0005:
            raise ValueError('Disconnected rotating part: ' + child.name)
    finally:
        obj.rotation_euler = rest
        bpy.context.view_layer.update()


def check_rail(scene):
    beam = scene.objects['front_tube_upper']
    inv = beam.matrix_world.inverted()
    seats = [obj for obj in scene.objects if obj.get('datum') == 'Frame seat']
    contacts = []
    for obj in seats:
        location = obj.matrix_world.translation
        start = location + Vector((0, -.1, 0))
        hit, point, _, _ = beam.ray_cast(inv @ start, inv.to_3x3() @ Vector((0, 1, 0)))
        if not hit:
            raise ValueError('No crossmember under ' + obj.name)
        contacts.append(round(1000 * (location.y - (beam.matrix_world @ point).y), 3))
    if len(contacts) != 2 or not all(0 < value < 6 for value in contacts):
        raise ValueError('Invalid rail engagement in mm: ' + str(contacts))
    return contacts


def verify():
    scene = bpy.context.scene
    if scene.get('workshop_version') != 1:
        raise ValueError('Open the vehicle workshop source first.')
    for key, title in KITS.items():
        layer = scene.view_layers[title]
        layer.update()
        actual = {obj['mesh_key'] for obj in layer.objects if obj.get('mesh_key')}
        expected = set() if key == 'bare' else {'rail_observation', key}
        if actual != expected:
            raise ValueError(f'{title} has incompatible or missing tools: {actual}')
    if any(obj.library or obj.data and obj.data.library for obj in scene.objects):
        raise ValueError('All components must be editable locally')
    tagged = [obj for obj in scene.objects if obj.get('part_id')]
    if len({obj['part_id'] for obj in tagged}) != len(tagged):
        raise ValueError('Repeated part identifier')
    for obj in tagged:
        if obj.get('connected_to') != (obj.parent['part_id'] if obj.parent else ''):
            raise ValueError('Attachment mismatch: ' + obj.name)
    pivots = [o for o in tagged if o.get('role') in {'rotor', 'camera_gimbal', 'lamp_pivot'}]
    if len(pivots) != 9:
        raise ValueError('Six rotors, two lamps and one camera pivot are required')
    for obj in pivots:
        verify_joint(obj)
    report = dict(parts=len(tagged), assemblies=len({o['assembly'] for o in tagged}), pivots=len(pivots),
                  hull_objects=scene['source_objects'], hull_triangles=scene['source_triangles'],
                  hull_max_drift_m=scene['origin_drift_m'], rail_engagement_mm=check_rail(scene),
                  variants=list(KITS), external_objects=sum(bool(o.library) for o in scene.objects))
    print(json.dumps(report))
    (OUTPUT / 'observation_rov.json').write_text(json.dumps(report, indent=2) + '\n', encoding='utf8')


def studio():
    scene = bpy.context.scene
    scene.world.name = 'Workshop fill'
    scene.world.color = (.14, .17, .21)
    scene.cycles.samples = 18
    scene.cycles.use_denoising = False
    scene.cycles.max_bounces = 4
    scene.render.resolution_x = 1280
    scene.render.resolution_y = 800
    scene.render.resolution_percentage = 100
    scene.view_settings.look = 'AgX - Medium High Contrast'
    rig = group(scene.collection, 'Studio (excluded from catalogue)')
    floor = min(v.z for v in world_points(scene.objects['skid_port'])) - .0001
    stage = bpy.data.meshes.new('Bench')
    stage.from_pydata([(x, y, floor) for x, y in [(-6, -6), (6, -6), (6, 6), (-6, 6)]], [], [(0, 1, 2, 3)])
    backdrop = bpy.data.materials.new('Matte deck')
    backdrop.diffuse_color = (.039, .06, .075, 1.)
    stage.materials.append(backdrop)
    table = bpy.data.objects.new('Workshop bench', stage)
    rig.objects.link(table)
    table.hide_select = True
    target = Vector((-.026, .015, -.064))
    camera = bpy.data.cameras.new('Review lens')
    camera.lens = 60
    scene.camera = bpy.data.objects.new('Review camera', camera)
    rig.objects.link(scene.camera)
    scene.camera.location = (1.16, -1.83, .82)
    scene.camera.rotation_euler = (target - scene.camera.location).to_track_quat('-Z', 'Y').to_euler()
    for title, position, power, color in [
        ('Workshop key', (-.6, -1.3, 1.9), 65, (1., .94, .83)),
        ('Workspace fill', (1.2, -.84, .34), 44, (.84, .92, 1.)),
        ('Top rim', (.69, .96, 1.4), 78, (.64, .84, 1.)),
    ]:
        light = bpy.data.lights.new(title, 'AREA')
        light.shape = 'DISK'
        light.size = .93
        light.energy = power
        light.color = color
        obj = bpy.data.objects.new(title, light)
        rig.objects.link(obj)
        obj.location = position
        obj.rotation_euler = (target - obj.location).to_track_quat('-Z', 'Y').to_euler()
    for area in bpy.context.screen.areas:
        if area.type == 'VIEW_3D':
            view = area.spaces.active
            view.overlay.show_overlays = False
            view.shading.color_type = 'MATERIAL'
            view.shading.show_cavity = True
            view.region_3d.view_distance = 1.5
            view.region_3d.view_location = target
            view.region_3d.view_rotation = scene.camera.rotation_euler.to_quaternion()
            view.clip_start = .001
    guide = bpy.data.texts.new('Workshop instructions')
    guide.write(__doc__)
    bpy.context.view_layer.update()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument('--build', action='store_true')
    modes.add_argument('--verify', action='store_true')
    parser.add_argument('--render', action='store_true')
    args = parser.parse_args(sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else [])
    OUTPUT.mkdir(parents=True, exist_ok=True)
    if args.build:
        source = generate_hull()
        cg = organize(source)
        equip(source, cg)
        studio()
        scene = bpy.context.scene
        for obj in scene.objects:
            if 'part_id' in obj:
                obj['pivot_m'] = tuple(obj.location)
        tag_parts(scene.objects, 'rov')
    verify()
    if args.build:
        bpy.context.preferences.filepaths.save_version = 0
        target = OUTPUT / FILENAME
        bpy.ops.wm.save_as_mainfile(filepath=str(target), compress=True)
        if target.stat().st_size < 2_000_000:
            target = target.replace(CAD / FILENAME)
        print('Saved', target, target.stat().st_size, 'bytes')
    if args.render:
        bpy.context.scene.render.filepath = str(OUTPUT / 'observation_rov.png')
        bpy.ops.render.render(write_still=True, layer=KITS['laser_scaler'])


if __name__ == '__main__':
    main()
