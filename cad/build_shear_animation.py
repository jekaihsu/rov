"""Assemble the film's cable cut as an editable, self-contained Blender 4.3 timeline.

From simulator/ after exporting the frame samples and building cad/repair_shear.blend:
    blender -b -t 2 --factory-startup --python-exit-code 1 -P ../cad/build_shear_animation.py
Optional arguments after -- are --input DIR, --output PATH and --check (verify a saved file).
The film uses jacket radii, with +X along the cable. No physical dimensions are inferred.
"""
import argparse
import csv
import json
import math
import sys
from pathlib import Path

import bpy
import numpy as np
from mathutils import Vector

CAD = Path(__file__).resolve().parent
sys.path.insert(0, str(CAD))
from part_catalog import tag_parts  # noqa: E402

TOOL = CAD / 'repair_shear.blend'
OUTPUT = CAD.parent / 'simulator/output/blender/shear_animation.blend'
TINT = 'Strand tint'


def point(xyz):
    x, y, z = xyz
    return Vector((x, -z, y))


def group(scene, name):
    collection = bpy.data.collections.new(name)
    scene.collection.children.link(collection)
    return collection


def animate_tool(scene, frames):
    """Append the tool hierarchy locally, leaving its review studio in the source file."""
    with bpy.data.libraries.load(str(TOOL), link=False) as (source, target):
        target.objects = source.objects
    objects = {obj.name: obj for obj in target.objects}
    root = objects['repair_shear']
    slide = objects['slide']
    if slide.parent != root or objects['fixed'].parent != root:
        raise ValueError('Unexpected tool hierarchy')
    collection = group(scene, '01  Hydraulic shear')
    for obj in [root, *root.children_recursive]:
        collection.objects.link(obj)
    for i, sample in enumerate(frames):
        root.location = point(sample['tool'])
        root.keyframe_insert(data_path='location', frame=i)
        slide.location.z = sample['edge']
        slide.keyframe_insert(data_path='location', index=2, frame=i)
    edges = [sample['edge'] for sample in frames]
    scene.timeline_markers.new('Jacket contact', frame=next(i for i, e in enumerate(edges) if e <= 1))
    scene.timeline_markers.new('Full stroke', frame=edges.index(min(edges)))
    retreat = next(i for i, sample in enumerate(frames) if sample['tool'] != frames[0]['tool'])
    scene.timeline_markers.new('Withdraw shear', frame=retreat)


def linear(byte):
    value = byte / 255
    return value / 12.92 if value <= .04045 else ((value + .055) / 1.055) ** 2.4


def jacket_finish(mesh, tree, rest, indices):
    """Bind the helical tracer to the undeformed outer skin and unwrap the last arc across the UV seam."""
    layer = mesh.uv_layers.new(name='Jacket lay')
    uv = np.empty((indices.size, 2), dtype=np.float32)
    uv[:, 0] = rest[indices, 0] / 7
    steps = (indices % 144).reshape(-1, 3)
    seam = steps.max(axis=1) == 143
    steps[(steps == 0) & seam[:, None]] = 144
    uv[:, 1] = steps.ravel() / 144
    layer.data.foreach_set('uv', uv.ravel())

    coords = tree.nodes.new('ShaderNodeUVMap')
    coords.uv_map = layer.name
    coords.location = (-1710, 210)
    pitch = tree.nodes.new('ShaderNodeVectorMath')
    pitch.operation = 'DOT_PRODUCT'
    pitch.inputs[1].default_value = (2, -1, 0)
    pitch.location = (-1510, 180)
    phase = tree.nodes.new('ShaderNodeMath')
    phase.operation = 'FRACT'
    phase.location = (-1300, 180)
    paint = tree.nodes.new('ShaderNodeValToRGB')
    paint.location = (-1090, 180)
    colors = paint.color_ramp.elements
    colors[0].position = .1
    colors[1].position = .196
    colors[0].color = colors[1].color = (.019, .024, .028, 1)
    colors.new(.105).color = colors.new(.191).color = (.44, .241, .047, 1)
    tree.links.new(coords.outputs['UV'], pitch.inputs[0])
    tree.links.new(pitch.outputs['Value'], phase.inputs[0])
    tree.links.new(phase.outputs[0], paint.inputs[0])
    # Keep tracer ink off the bore and the fresh cut. The outer skin falls away at the bevel.
    outside = mesh.attributes.new('Exterior', 'FLOAT', 'POINT')
    radius = np.linalg.norm(rest[:, 1:], axis=1)
    outside.data.foreach_set('value', np.clip((radius - .98) / .01, 0, 1))
    mask = tree.nodes.new('ShaderNodeAttribute')
    mask.attribute_name = outside.name
    mask.location = (-1050, 430)
    jacket = tree.nodes.new('ShaderNodeMixRGB')
    jacket.location = (-720, 190)
    jacket.inputs[1].default_value = (.033, .036, .037, 1)
    tree.links.new(mask.outputs['Fac'], jacket.inputs[0])
    tree.links.new(paint.outputs['Color'], jacket.inputs[2])
    grain = tree.nodes.new('ShaderNodeTexNoise')
    grain.location = (-730, -80)
    grain.inputs['Scale'].default_value = 185
    bump = tree.nodes.new('ShaderNodeBump')
    bump.location = (-410, -80)
    bump.inputs['Strength'].default_value = .23
    bump.inputs['Distance'].default_value = .005
    tree.links.new(coords.outputs['UV'], grain.inputs['Vector'])
    tree.links.new(grain.outputs['Fac'], bump.inputs['Height'])
    tree.links.new(bump.outputs['Normal'], tree.nodes['Principled BSDF'].inputs['Normal'])
    return jacket.outputs['Color']


def finish(mesh, record, rest, indices):
    """Match the viewer's linear vertex tint times its sRGB material swatch."""
    rgba = (*map(linear, bytes.fromhex(record['color'].lstrip('#'))), 1.)
    mat = bpy.data.materials.new(mesh.name + ' finish')
    mat.use_nodes = True
    mat.diffuse_color = rgba
    mat.metallic = record['metalness']
    mat.roughness = record['roughness']
    tree = mat.node_tree
    shader = tree.nodes.get('Principled BSDF')
    shader.inputs['Base Color'].default_value = rgba
    shader.inputs['Metallic'].default_value = mat.metallic
    shader.inputs['Roughness'].default_value = mat.roughness
    if record.get('colors'):
        colors = np.ones((record['count'], 4), dtype=np.float32)
        colors[:, :3] = np.asarray(record['colors'], dtype=np.float32).reshape(-1, 3)
        layer = mesh.color_attributes.new(name=TINT, type='FLOAT_COLOR', domain='POINT')
        layer.data.foreach_set('color', colors.ravel())
        tint = tree.nodes.new('ShaderNodeVertexColor')
        tint.layer_name = TINT
        tint.location = (-680, 420)
        mix = tree.nodes.new('ShaderNodeMixRGB')
        mix.blend_type = 'MULTIPLY'
        mix.inputs[0].default_value = 1
        mix.inputs[1].default_value = rgba
        mix.location = (-410, 420)
        if record['name'].startswith('jacket-'):
            mat.diffuse_color = (.019, .024, .028, 1)
            tree.links.new(jacket_finish(mesh, tree, rest, indices), mix.inputs[1])
        tree.links.new(tint.outputs['Color'], mix.inputs[2])
        tree.links.new(mix.outputs['Color'], shader.inputs['Base Color'])
    mesh.materials.append(mat)


def samples(folder, record, length):
    shape = (length, record['count'], 3)
    path = folder / record['file']
    if path.stat().st_size != math.prod(shape) * 4:
        raise ValueError(f'Unexpected vertex cache size for {record["name"]}')
    return np.memmap(path, mode='r', dtype='<f4', shape=shape)


def coordinates(raw):
    if not np.isfinite(raw).all():
        raise ValueError('Non-finite vertex in cable sample')
    xyz = np.empty_like(raw, subok=False)
    xyz[:, 0] = raw[:, 0]
    xyz[:, 1] = -raw[:, 2]
    xyz[:, 2] = raw[:, 1]
    return xyz.ravel()


def cable_part(collection, record, raw, index):
    """Absolute keys store every changed pose. Holds reuse the same evaluation time."""
    count = record['count']
    triangles = np.asarray(record['indices'], dtype=np.int32)
    if not triangles.size or triangles.size % 3 or triangles.min() < 0 or triangles.max() >= count:
        raise ValueError(f'Invalid faces on {record["name"]}')
    mesh = bpy.data.meshes.new(record['name'])
    mesh.vertices.add(count)
    mesh.vertices.foreach_set('co', coordinates(raw[0]))
    mesh.loops.add(triangles.size)
    mesh.loops.foreach_set('vertex_index', triangles)
    mesh.polygons.add(triangles.size // 3)
    mesh.polygons.foreach_set('loop_start', np.arange(0, triangles.size, 3, dtype=np.int32))
    mesh.polygons.foreach_set('use_smooth', np.ones(len(mesh.polygons), dtype=bool))
    mesh.update(calc_edges=True)
    finish(mesh, record, raw[0], triangles)
    obj = bpy.data.objects.new(mesh.name, mesh)
    collection.objects.link(obj)
    obj['part_id'] = f'cut.cable.{index:03d}'
    obj['function'] = record['name']
    key = obj.shape_key_add(name='Frame 000', from_mix=False)
    key.interpolation = 'KEY_LINEAR'
    keys = mesh.shape_keys
    keys.use_relative = False
    times = [key.frame]
    for i in range(1, len(raw)):
        if not np.array_equal(raw[i], raw[i - 1]):
            key = obj.shape_key_add(name=f'Frame {i:03d}', from_mix=False)
            key.data.foreach_set('co', coordinates(raw[i]))
            key.interpolation = 'KEY_LINEAR'
        times.append(key.frame)
    for i, value in enumerate(times):
        keys.eval_time = value
        keys.keyframe_insert(data_path='eval_time', frame=i)
    print(obj.name, count, 'vertices,', len(keys.key_blocks), 'poses', flush=True)


def animate_camera(scene, studio, frames):
    lens = bpy.data.cameras.new('Underwater camera')
    lens.sensor_fit = 'VERTICAL'
    lens.clip_start = .01
    camera = bpy.data.objects.new(lens.name, lens)
    studio.objects.link(camera)
    scene.camera = camera
    camera.rotation_mode = 'QUATERNION'
    previous = None
    for i, sample in enumerate(frames):
        camera.location = point(sample['camera'])
        direction = point(sample['target']) - camera.location
        rotation = direction.to_track_quat('-Z', 'Y')
        if previous and previous.dot(rotation) < 0:
            rotation.negate()
        previous = rotation
        camera.rotation_quaternion = rotation
        camera.keyframe_insert(data_path='location', frame=i)
        camera.keyframe_insert(data_path='rotation_quaternion', frame=i)
        lens.lens = .5 * lens.sensor_height / math.tan(math.radians(sample['fov']) / 2)
        lens.keyframe_insert(data_path='lens', frame=i)


def area(studio, name, xyz, color, energy, diameter):
    data = bpy.data.lights.new(name, 'AREA')
    data.shape = 'DISK'
    data.size = diameter
    data.color = color
    data.energy = energy
    lamp = bpy.data.objects.new(name, data)
    studio.objects.link(lamp)
    lamp.location = xyz
    lamp.rotation_euler = (-lamp.location).to_track_quat('-Z', 'Y').to_euler()


def light_water(scene, studio):
    """A directional water gradient with broad work lamps and blue light from above."""
    water = bpy.data.worlds.new('Open water')
    scene.world = water
    water.color = (.008, .054, .082)
    water.use_nodes = True
    tree = water.node_tree
    direction = tree.nodes.new('ShaderNodeTexCoord')
    direction.location = (-1060, 0)
    split = tree.nodes.new('ShaderNodeSeparateXYZ')
    split.location = (-830, 0)
    scale = tree.nodes.new('ShaderNodeMapRange')
    scale.location = (-620, 0)
    scale.inputs['From Min'].default_value = -.48
    scale.inputs['From Max'].default_value = .8
    gradient = tree.nodes.new('ShaderNodeValToRGB')
    gradient.location = (-390, 0)
    gradient.color_ramp.elements[0].color = (.0015, .009, .022, 1)
    gradient.color_ramp.elements[1].color = (.035, .21, .285, 1)
    tree.links.new(direction.outputs['Generated'], split.inputs[0])
    tree.links.new(split.outputs['Z'], scale.inputs[0])
    tree.links.new(scale.outputs[0], gradient.inputs[0])
    tree.links.new(gradient.outputs[0], tree.nodes['Background'].inputs['Color'])
    area(studio, 'Work lamp', (-4, -6, 5), (1, .93, .8), 1050, 4)
    area(studio, 'Flood fill', (5, -4, 1), (.56, .8, 1), 430, 5)
    area(studio, 'Surface light', (1, 3, 6), (.24, .76, 1), 1600, 5)


def build(folder, data):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.unit_settings.system = 'NONE'
    scene['length_unit'] = 'Cable jacket radius'
    scene.frame_start = 0
    frames = data['frames']
    scene.frame_end = len(frames) - 1
    scene.render.fps = data['fps']
    scene.render.resolution_percentage = 100
    scene.render.resolution_x = 1920
    scene.render.resolution_y = 1080
    scene.render.engine = 'CYCLES'
    scene.cycles.use_denoising = False
    scene.cycles.samples = 32
    scene.cycles.max_bounces = 4
    scene.render.filepath = '//shear_frames/cut_'
    animate_tool(scene, frames)
    cable = group(scene, '02  Cable layers')
    for index, record in enumerate(data['meshes']):
        cable_part(cable, record, samples(folder, record, len(frames)), index)
    studio = group(scene, '03  Underwater lighting and camera')
    animate_camera(scene, studio, frames)
    light_water(scene, studio)
    for action in bpy.data.actions:
        for curve in action.fcurves:
            for key in curve.keyframe_points:
                key.interpolation = 'LINEAR'
    scene.frame_set(0)
    tag_parts(scene.objects, 'cut')
    # The general catalogue assumes metre-scale hulls. This insert is normalized to jacket radii.
    for obj in scene.objects:
        if 'part_id' in obj:
            obj['normalized_pivot'] = tuple(obj.get('normalized_pivot', obj['pivot_m']))
            obj['unit'] = 'fictional cable radius'
            del obj['pivot_m']
    for area_view in bpy.context.screen.areas:
        if area_view.type == 'VIEW_3D':
            view = area_view.spaces.active
            view.region_3d.view_perspective = 'CAMERA'
            view.overlay.show_overlays = False
            view.shading.color_type = 'MATERIAL'
            view.shading.background_type = 'WORLD'


def verify(folder, data, exhaustive):
    """Check the stroke extrema on build and all evaluated frames on reopening with --check."""
    scene = bpy.context.scene
    frames = data['frames']
    if scene.frame_end != len(frames) - 1 or scene.render.fps != data['fps']:
        raise ValueError('Timeline differs from game samples')
    parts = {obj['part_id']: obj for obj in scene.objects if 'part_id' in obj}
    if len(parts) != sum(obj.type not in ('CAMERA', 'LIGHT') for obj in scene.objects):
        raise ValueError('Missing or duplicate part identifiers')
    if any(obj.library for obj in scene.objects):
        raise ValueError('Linked external object')
    for obj in parts.values():
        if 'pivot_m' in obj or obj.get('unit') != 'fictional cable radius':
            raise ValueError(f'Missing normalized units on {obj.name}')
        if not all(math.isfinite(v) for v in obj['normalized_pivot']):
            raise ValueError(f'Invalid pivot on {obj.name}')
        if obj['connected_to'] != (obj.parent['part_id'] if obj.parent else ''):
            raise ValueError(f'Invalid parent on {obj.name}')
    indices = {scene.frame_end * i // 4 for i in range(5)}
    edges = [sample['edge'] for sample in frames]
    indices.update([edges.index(min(edges)), edges.index(max(edges))])
    checks = range(len(frames)) if exhaustive else sorted(indices)
    meshes = [samples(folder, record, len(frames)) for record in data['meshes']]
    for i in checks:
        scene.frame_set(i)
        sample = frames[i]
        tool = point(sample['tool'])
        if (tool - scene.objects['repair_shear'].matrix_world.translation).length > 1e-5:
            raise ValueError(f'Tool offset at frame {i}')
        expected = tool + Vector((0, 0, sample['edge']))
        slide = scene.objects['slide'].matrix_world.translation
        if (expected - slide).length > 1e-5:
            raise ValueError(f'Slide offset at frame {i}')
        camera = scene.camera
        direction = (point(sample['target']) - point(sample['camera'])).normalized()
        if (point(sample['camera']) - camera.location).length > 1e-5:
            raise ValueError(f'Camera offset at frame {i}')
        if (camera.rotation_quaternion @ Vector((0, 0, -1)) - direction).length > 1e-5:
            raise ValueError(f'Camera aim at frame {i}')
        if abs(camera.data.angle_y - math.radians(sample['fov'])) > 1e-5:
            raise ValueError(f'Camera field of view at frame {i}')
        graph = bpy.context.evaluated_depsgraph_get()
        for index, raw in enumerate(meshes):
            mesh = parts[f'cut.cable.{index:03d}'].evaluated_get(graph).data
            actual = np.empty(raw[i].size, dtype=np.float32)
            mesh.vertices.foreach_get('co', actual)
            np.testing.assert_allclose(actual, coordinates(raw[i]), atol=1e-5, rtol=0)
    scene.frame_set(0)
    print('Verified', len(checks), 'frames and', len(parts), 'part IDs')


def write_catalog(path):
    """Keep the unitless insert separate from the metric fleet inventory."""
    fields = ('part_id', 'assembly', 'function', 'material', 'connected_to', 'unit')
    with path.open('w', newline='', encoding='utf-8-sig') as handle:
        writer = csv.writer(handle)
        writer.writerow(['object', *fields, 'pivot_x', 'pivot_y', 'pivot_z'])
        for obj in sorted(bpy.context.scene.objects, key=lambda item: item.name):
            if 'part_id' in obj:
                writer.writerow([obj.name, *(obj[f] for f in fields), *obj['normalized_pivot']])


def main():
    if not bpy.app.background:
        raise RuntimeError('Run in a background session to protect unsaved work.')
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input', type=Path, default=Path('/tmp/shear_anim'))
    parser.add_argument('--output', type=Path, default=OUTPUT)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args(sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else [])
    data = json.loads((args.input / 'scene.json').read_text(encoding='utf-8'))
    if args.check:
        bpy.ops.wm.open_mainfile(filepath=str(args.output.resolve()))
    else:
        build(args.input, data)
    verify(args.input, data, args.check)
    if not args.check:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        bpy.context.preferences.filepaths.save_version = 0
        bpy.ops.wm.save_as_mainfile(filepath=str(args.output.resolve()), compress=True)
        write_catalog(args.output.with_suffix('.csv'))


if __name__ == '__main__':
    main()
