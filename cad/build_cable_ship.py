"""Build the editable cable ship from the game's unbatched geometry, deck paints and loaded rig.

blender -b -t 2 --factory-startup --python-exit-code 1 -P cad/build_cable_ship.py [-- --preview]
Use -- --check to compare the saved objects, animation and hydraulics to the current game without overwriting.
"""
import base64
import json
import shutil
import subprocess
import sys
from pathlib import Path

CAD = Path(__file__).resolve().parent
WORK = CAD.parent / 'simulator/output/blender'
SOURCE = CAD / 'cable_ship.blend'
DATA = WORK / 'cable_ship.json'
PAINT = """async () => {
  const {buildCableShip} = await import('/story/cinematic/cable_ship.js');
  const ship = buildCableShip({working: true, separateParts: true});
  const hull = ship.group.getObjectByName('hull');
  const jpeg = obj => obj.material.map.image.toDataURL('image/jpeg', .91).split(',')[1];
  return {shell: jpeg(hull.children.find(m => m.userData.shell)),
    deck: jpeg(hull.children.find(m => m.material.name === 'deck'))};
}"""


def paint():
    from viewer_canvas import read_canvas
    for name, image in read_canvas(PAINT).items():
        (WORK / f'{name}.jpg').write_bytes(base64.b64decode(image))


if __name__ == '__main__' and '--paint' in sys.argv:
    paint()
    sys.exit(0)

import bmesh
import bpy
from mathutils import Quaternion, Vector

FIELDS = ['port_pressure_Pa', 'starboard_pressure_Pa', 'haul_m', 'tension_N']
CHANNELS = ['location', 'rotation_quaternion', 'scale']
DISTANCE = 0.00005


def material(spec):
    name = spec['paint']
    result = bpy.data.materials.new(name)
    result.use_nodes = True
    result.roughness = spec['roughness']
    result.metallic = spec['metalness']
    color = {'shell': [.025, .065, .12], 'deck': [.055, .14, .112]}.get(name, spec['color'])
    result.diffuse_color = (*color, 1.)
    tree = result.node_tree
    coat = tree.nodes.get('Principled BSDF')
    coat.inputs['Base Color'].default_value = result.diffuse_color
    coat.inputs['Roughness'].default_value = result.roughness
    coat.inputs['Metallic'].default_value = result.metallic
    coat.inputs['Emission Color'].default_value = (*spec['light'], 1.)
    coat.inputs['Emission Strength'].default_value = spec['intensity']
    if name in ('shell', 'deck'):
        tex = tree.nodes.new('ShaderNodeTexImage')
        tex.location = (-410, 300)
        tex.image = bpy.data.images.load(str(WORK / f'{name}.jpg'))
        tex.image.pack()
        tex.image.filepath = f'//{name}.jpg'
        tree.links.new(tex.outputs['Color'], coat.inputs['Base Color'])
    return result


def stock(record, finish, label):
    mesh = bpy.data.meshes.new(label)
    raw = record['xyz']
    vertices = [(-x, z, y) for x, y, z in zip(*[iter(raw)] * 3)]
    indices = record['index'] or range(len(vertices))
    mesh.from_pydata(vertices, [], list(zip(*[iter(indices)] * 3)))
    mesh.materials.append(finish)
    if record['uv']:
        layer = mesh.uv_layers.new(name='Paint')
        coord = record['uv']
        for loop in mesh.loops:
            i = loop.vertex_index * 2
            layer.data[loop.index].uv = coord[i:i + 2]
    if 'hose' in label:
        original = mesh.attributes.new('hose_ring', 'INT', 'POINT')
        original.data.foreach_set('value', list(range(len(vertices))))
    if record['normal']:
        normal = mesh.attributes.new('stock_normal', 'FLOAT_VECTOR', 'CORNER')
        for loop in mesh.loops:
            index = loop.vertex_index * 3
            x, y, z = record['normal'][index:index + 3]
            normal.data[loop.index].vector = (-x, z, y)
    bm = bmesh.new()
    bm.from_mesh(mesh)
    bmesh.ops.remove_doubles(bm, verts=list(bm.verts), dist=.000005)
    if record['type'] in ('BoxGeometry', 'CylinderGeometry', 'ExtrudeGeometry'):
        bmesh.ops.dissolve_limit(bm, angle_limit=1e-5, verts=list(bm.verts), edges=list(bm.edges))
    bm.normal_update()
    if record['type'] in ('TorusGeometry', 'TubeGeometry', 'SphereGeometry', 'CapsuleGeometry') or record['uv']:
        for face in bm.faces:
            face.smooth = True
    if record['type'] == 'CylinderGeometry':
        for face in bm.faces:
            face.smooth = abs(face.normal.z) < .95
    bm.to_mesh(mesh)
    bm.free()
    if record['normal']:
        attr = mesh.attributes['stock_normal']
        for face in mesh.polygons:
            face.use_smooth = True
        mesh.normals_split_custom_set([element.vector[:] for element in attr.data])
        mesh.attributes.remove(mesh.attributes['stock_normal'])
    mesh.update()
    return mesh


def pose(values):
    x, y, z, i, j, k, w, a, b, c = values
    return Vector((-x, z, y)), Quaternion((w, -i, k, j)).normalized(), Vector((a, c, b))


def keys(node):
    values = node.get('keys', [])
    previous = None
    for i in range(0, len(values), 11):
        xyz, rotation, size = pose(values[i + 1:i + 11])
        if previous and rotation.dot(previous) < 0:
            rotation.negate()
        previous = rotation
        yield values[i], (xyz, rotation, size)


def animate(obj, node, actions):
    initial = pose(node['pose'])
    obj.rotation_mode = 'QUATERNION'
    obj.location, obj.rotation_quaternion, obj.scale = initial
    if 'keys' not in node:
        return
    sequence = list(keys(node))
    tracks = {}
    for i, channel in enumerate(CHANNELS):
        if any((v[i] - initial[i]).magnitude > 1e-6 for frame, v in sequence):
            tracks[channel] = tuple((frame, tuple(v[i])) for frame, v in sequence)
    # Link identical rotations without keying each roller's station or fusing the physical pieces.
    signature = tuple(tracks.items())
    if signature in actions:
        obj.animation_data_create().action = actions[signature]
        return
    for channel, track in tracks.items():
        for frame, value in track:
            setattr(obj, channel, value)
            obj.keyframe_insert(data_path=channel, frame=frame)
    if tracks:
        actions[signature] = obj.animation_data.action


def bend_hose(obj, hose):
    """Save the three live displacements as editable shape keys after welding the longitudinal seam."""
    obj.shape_key_add(name='Rest')
    ring = obj.data.attributes['hose_ring']
    for axis, label in enumerate('XYZ'):
        key = obj.shape_key_add(name='Socket ' + label)
        key.slider_min = -1
        for vertex in obj.data.vertices:
            weight = hose['weights'][ring.data[vertex.index].value]
            key.data[vertex.index].co[axis] += weight
        for frame, vector in enumerate(hose['offsets']):
            key.value = vector[axis]
            key.keyframe_insert(data_path='value', frame=frame)


def assemble(data):
    scene = bpy.context.scene
    scene.unit_settings.system = 'METRIC'
    scene.render.fps = data['fps']
    scene.frame_start = 0
    scene.frame_end = round(data['fps'] * data['duration'])
    root = bpy.data.objects.new('Cable ship', None)
    root.empty_display_size = .6
    root['part_id'] = 'cable-ship'
    scene.collection.objects.link(root)
    for key, value in data['hull'].items():
        root[key + '_m'] = float(value)
    root.rotation_mode = 'QUATERNION'
    for frame, sample in enumerate(data['samples']):
        root.location, root.rotation_quaternion, _ = pose(data['motion'][frame])
        root.keyframe_insert(data_path='location', frame=frame)
        root.keyframe_insert(data_path='rotation_quaternion', frame=frame)
        for name, value in zip(FIELDS, sample):
            root[name] = float(value)
            root.keyframe_insert(data_path=f'["{name}"]', frame=frame)
    finishes = [material(spec) for spec in data['styles']]
    objects = []
    groups = {}
    shapes = {}
    actions = {}
    for node in data['nodes']:
        label, group = node['id'], node['section']
        if group not in groups:
            groups[group] = bpy.data.collections.new(group)
            scene.collection.children.link(groups[group])
        index, style = node['geo'], node['style']
        mesh = None
        if index is not None:
            spec = data['geometry'][index]
            key = index, style
            if key not in shapes:
                shapes[key] = stock(spec, finishes[style], label)
            mesh = shapes[key]
        obj = bpy.data.objects.new(label, mesh)
        groups[group].objects.link(obj)
        parent = node['parent']
        obj.parent = root if parent == -1 else objects[parent]
        objects.append(obj)
        obj['part_id'] = label
        obj['assembly'] = group
        obj['function'] = node['role']
        obj['connected_to'] = obj.parent['part_id']
        obj['pivot_m'] = tuple(pose(node['pose'])[0])
        if mesh:
            obj['material'] = mesh.materials[0].name
            if spec['type'] == 'BoxGeometry':
                bevel = obj.modifiers.new('Painted edge', 'BEVEL')
                bevel.width = min(.025, .08 * min(obj.dimensions))
                bevel.segments = 2
                bevel.harden_normals = True
        else:
            obj.empty_display_size = .18
        if label in ('ram-port', 'ram-starboard'):
            obj['bore_m'] = .2
            obj['rod_m'] = .14
            obj['pressure_limit_Pa'] = 5e6
        animate(obj, node, actions)
        if 'hose' in node:
            bend_hose(obj, node['hose'])
    for action in bpy.data.actions:
        for curve in action.fcurves:
            for point in curve.keyframe_points:
                point.interpolation = 'LINEAR'
    for frame, name in [(0, 'On brake'), (51, 'Deploy'), (202, 'Haul'), (300, 'Hold')]:
        scene.timeline_markers.new(name, frame=frame)
    scene.frame_set(147)
    print('Assembly:', len(objects), 'parts and groups,', len(groups), 'collections,', len(actions), 'motion tracks')


def studio():
    scene = bpy.context.scene
    target = Vector((0, 0, 5))
    bpy.ops.object.camera_add(location=(71, -73, 54))
    camera = bpy.context.object
    camera.name = 'Aft quarter'
    camera.rotation_euler = (target - camera.location).to_track_quat('-Z', 'Y').to_euler()
    camera.data.type = 'ORTHO'
    camera.data.ortho_scale = 94
    camera.data.clip_end = 500
    for name, eye, aim, lens in [
        ('Deck pin', (6.44, -30.14, 6.76), (4.85, -32.15, 5.95), 49),
        ('Inboard bearing', (3.83, -30.76, 6.36), (4.85, -32.22, 6), 65),
        ('Deck watch', (11, -44, 14), (0, -31.9, 8.5), 30),
    ]:
        bpy.ops.object.camera_add(location=eye)
        shot = bpy.context.object
        shot.name = name
        shot.data.lens = lens
        shot.data.clip_start = .02
        shot.rotation_euler = (Vector(aim) - shot.location).to_track_quat('-Z', 'Y').to_euler()
        shot.parent = bpy.data.objects['Cable ship']
    scene.camera = camera
    bpy.ops.object.light_add(type='SUN', location=(0, 0, 36))
    sun = bpy.context.object
    sun.rotation_euler = Vector((-.5, .18, -.65)).to_track_quat('-Z', 'Y').to_euler()
    sun.data.energy = 3.2
    sun.data.angle = .09
    scene.world = bpy.data.worlds.new('North light')
    scene.world.color = (.77, .85, .98)
    scene.render.engine = 'CYCLES'
    scene.cycles.use_denoising = False
    scene.cycles.samples = 26
    scene.cycles.max_bounces = 4
    scene.render.resolution_x = 1600
    scene.render.resolution_y = 900
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = 'JPEG'
    scene.render.image_settings.quality = 93
    scene.render.filepath = '//cable_ship.jpg'
    for area in bpy.context.screen.areas:
        if area.type == 'VIEW_3D':
            space = area.spaces.active
            space.shading.color_type = 'MATERIAL'
            space.shading.show_cavity = True
            space.overlay.show_extras = False
            space.overlay.show_relationship_lines = False
            region = space.region_3d
            region.view_distance = 95
            region.view_rotation = camera.rotation_euler.to_quaternion()
            region.view_location = target
    bpy.ops.object.select_all(action='DESELECT')
    chosen = bpy.data.objects['ram-starboard.piston']
    bpy.context.view_layer.objects.active = chosen
    chosen.select_set(True)


def verify(data):
    bpy.ops.wm.open_mainfile(filepath=str(SOURCE))
    objects = [obj for obj in bpy.data.objects if 'part_id' in obj]
    assert len(objects) == len(data['nodes']) + 1
    assert len({obj['part_id'] for obj in objects}) == len(objects)
    assert all(img.packed_file for img in bpy.data.images if img.source == 'FILE')
    scene = bpy.context.scene
    root = bpy.data.objects['Cable ship']
    maximum = 0
    checks = 0
    for node in data['nodes']:
        obj = bpy.data.objects[node['id']]
        assert obj.parent['part_id'] == obj['connected_to']
        assert obj['assembly'] == node['section'] and obj['function'] == node['role']
        if node['geo'] is not None:
            assert obj.type == 'MESH' and obj.active_material.name == obj['material']
        if 'hose' in node:
            curves = obj.data.shape_keys.animation_data.action.fcurves
            assert len(curves) == 3
            for frame, target in enumerate(node['hose']['offsets']):
                for axis, curve in enumerate(curves):
                    assert abs(curve.evaluate(frame) - target[axis]) < DISTANCE
        if 'keys' in node:
            assert obj.animation_data and obj.animation_data.action
        for frame, expected in keys(node):
            for path, values in zip(CHANNELS, expected):
                curve = obj.animation_data.action.fcurves
                for i, value in enumerate(values):
                    track = curve.find(path, index=i)
                    actual = track.evaluate(frame) if track else getattr(obj, path)[i]
                    maximum = max(maximum, abs(actual - value))
            checks += 1
    assert maximum < DISTANCE, maximum
    assert all(mod.width > 0 for obj in objects for mod in obj.modifiers if mod.type == 'BEVEL')
    for frame in (0, 111, 208, 276, 324):
        scene.frame_set(frame)
        xyz, rot, _ = pose(data['motion'][frame])
        assert (root.location - xyz).length < DISTANCE
        assert (root.rotation_quaternion - rot).magnitude < DISTANCE
        for key, expected in zip(FIELDS, data['samples'][frame]):
            assert abs(root[key] - expected) <= max(1e-6, abs(expected) * 1e-6), (frame, key, root[key], expected)
    print('Verified', len(objects), 'IDs, packed paint,', checks, 'moving poses. Max channel error:', maximum)
    scene.frame_set(147)


def main():
    WORK.mkdir(parents=True, exist_ok=True)
    subprocess.run(['node', str(CAD / 'export_cable_ship.mjs'), str(DATA)], check=True)
    data = json.loads(DATA.read_text())
    if '--check' not in sys.argv:
        subprocess.run([shutil.which('python') or shutil.which('python3'), __file__, '--paint'], check=True)
        bpy.ops.wm.read_factory_settings(use_empty=True)
        bpy.context.preferences.filepaths.save_version = 0
        assemble(data)
        studio()
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from part_catalog import tag_parts
        tag_parts(bpy.context.scene.objects, 'ship')
        bpy.ops.wm.save_as_mainfile(filepath=str(SOURCE), compress=True)
    verify(data)
    if '--preview' in sys.argv:
        for name, path in [('Aft quarter', 'cable_ship'), ('Deck pin', 'hydraulics'), ('Deck watch', 'working_deck')]:
            bpy.context.scene.camera = bpy.data.objects[name]
            bpy.context.scene.render.filepath = str(WORK / f'{path}.jpg')
            bpy.ops.render.render(write_still=True)


if __name__ == '__main__':
    main()
