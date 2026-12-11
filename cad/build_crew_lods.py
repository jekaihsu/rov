"""Build distant skinned crew from the authored LOD0, preserving its silhouette and rig.

    python cad/build_crew_lods.py

Requires Blender and the build-time gltf-transform CLI. The distant mesh merges
material colors into vertex colors, then decimates geometry to <=1800 triangles.
No replacement box figures, photograph textures, or additional texture uploads.
"""
import argparse
import json
import subprocess
import struct
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CREW = ROOT / 'simulator/viewer/models/crew'
PEOPLE = ('lin_cen', 'zhou_kai', 'fang_qing', 'ma_li', 'yeh_li', 'weng_ci')
MAX_TRIANGLES = 1800


def build_inside(source, output):
    import bpy

    data = source.read_bytes()
    json_length = struct.unpack_from('<I', data, 12)[0]
    source_document = json.loads(data[20:20 + json_length])
    palette = {entry['name']: entry.get('pbrMetallicRoughness', {}).get('baseColorFactor', [1, 1, 1, 1])
               for entry in source_document['materials']}
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=str(source))
    meshes = [obj for obj in bpy.context.scene.objects if obj.type == 'MESH' and len(obj.data.materials)]
    for obj in list(bpy.context.scene.objects):
        if obj.type == 'MESH' and not len(obj.data.materials):
            bpy.data.objects.remove(obj, do_unlink=True)
    material = bpy.data.materials.new('CrewDistance')
    material.use_nodes = True
    shader = material.node_tree.nodes.get('Principled BSDF')
    shader.inputs['Roughness'].default_value = 0.86
    color_node = material.node_tree.nodes.new('ShaderNodeVertexColor')
    color_node.layer_name = 'CrewColor'
    material.node_tree.links.new(color_node.outputs['Color'], shader.inputs['Base Color'])
    for obj in meshes:
        mesh = obj.data
        previous = mesh.color_attributes.active_color
        existing = [tuple(value.color) for value in previous.data] if previous else None
        domain = previous.domain if previous else None
        colors = mesh.color_attributes.new(name='CrewColor', type='FLOAT_COLOR', domain='CORNER')
        for polygon in mesh.polygons:
            source_material = mesh.materials[polygon.material_index]
            base = palette.get(source_material.name, [1, 1, 1, 1])
            for loop_index in polygon.loop_indices:
                previous_color = (1, 1, 1, 1)
                if existing:
                    previous_index = loop_index if domain == 'CORNER' else mesh.loops[loop_index].vertex_index
                    previous_color = existing[previous_index]
                colors.data[loop_index].color = [base[i] * previous_color[i] for i in range(4)]
            polygon.material_index = 0
            polygon.use_smooth = True
        mesh.materials.clear()
        mesh.materials.append(material)
        mesh.color_attributes.active_color = colors
        # Only the shared color layer is needed by this LOD.
        for layer in list(mesh.color_attributes):
            if layer.name != 'CrewColor':
                mesh.color_attributes.remove(layer)
        for layer in list(mesh.uv_layers):
            mesh.uv_layers.remove(layer)
    bpy.ops.object.select_all(action='DESELECT')
    for obj in meshes:
        obj.select_set(True)
    bpy.context.view_layer.objects.active = meshes[0]
    bpy.ops.object.join()
    joined = bpy.context.object
    joined.name = 'CrewDistance'
    import bmesh
    welded = bmesh.new()
    welded.from_mesh(joined.data)
    bmesh.ops.remove_doubles(welded, verts=list(welded.verts), dist=0.00001)
    bmesh.ops.recalc_face_normals(welded, faces=list(welded.faces))
    welded.to_mesh(joined.data)
    welded.free()
    joined.data.calc_loop_triangles()
    original = len(joined.data.loop_triangles)
    modifier = joined.modifiers.new('Distance silhouette', 'DECIMATE')
    modifier.ratio = min(1.0, (MAX_TRIANGLES - 80) / original)
    # Preserve asymmetric equipment and the small differences between people.
    modifier.use_collapse_triangulate = True
    bpy.ops.object.modifier_apply(modifier=modifier.name)
    joined.data.validate(clean_customdata=False)
    joined.data.calc_loop_triangles()
    triangles = len(joined.data.loop_triangles)
    if triangles > MAX_TRIANGLES:
        raise RuntimeError(f'{output.name}: {triangles} exceeds {MAX_TRIANGLES}')
    bpy.context.scene['lodTriangles'] = triangles
    bpy.ops.export_scene.gltf(
        filepath=str(output), export_format='GLB', export_animations=False,
        export_skins=True, export_cameras=False, export_lights=False,
        export_attributes=False, export_yup=True,
    )
    print(json.dumps({'file': output.name, 'triangles': triangles, 'sourceTriangles': original}), flush=True)


def canonicalize_rig(source, output):
    """Restore the original bind frames after Blender's bone-axis normalization.

    Animation tracks are shared by name with the worker. Matching names alone is
    insufficient: Blender exports new local bone frames, so retained source clips
    would otherwise tear the decimated mesh when it is posed in the game.
    """
    import copy
    import numpy as np
    import build_crew_characters as crew
    from crew_surface import smooth_normals

    src, src_blob = crew.load_glb(source)
    lod, lod_blob = crew.load_glb(output)
    src_palettes, src_names = crew.skin_joints(src, src_blob, src['nodes'])
    lod_palettes, lod_names = crew.skin_joints(lod, lod_blob, lod['nodes'])
    primitive = lod['meshes'][0]['primitives'][0]
    attributes = primitive['attributes']
    positions = crew.read_acc(lod, lod_blob, attributes['POSITION'])
    joints = crew.read_acc(lod, lod_blob, attributes['JOINTS_0']).astype(int)
    weights = crew.read_acc(lod, lod_blob, attributes['WEIGHTS_0'])
    rest = crew.skin_rest(positions, joints, weights, lod_palettes[0])
    remap = np.array([src_names[0].index(name) for name in lod_names[0]])
    joints = remap[joints]
    blended = crew.blend_matrices(joints, weights, src_palettes[0])
    points = np.concatenate([rest, np.ones((len(rest), 1))], axis=1)
    positions = np.linalg.solve(blended, points[..., None])[:, :3, 0]
    indices = crew.read_acc(lod, lod_blob, primitive['indices']).astype(int).reshape(-1)
    normals = smooth_normals(positions, indices)
    colors = crew.read_acc(lod, lod_blob, attributes['COLOR_0'])
    binary = crew.Bin()
    packed = {
        'POSITION': binary.accessor(positions, 'VEC3', 5126),
        'NORMAL': binary.accessor(normals, 'VEC3', 5126),
        'COLOR_0': binary.accessor(colors, 'VEC3' if colors.shape[1] == 3 else 'VEC4', 5126),
        'JOINTS_0': binary.accessor(joints, 'VEC4', 5121),
        'WEIGHTS_0': binary.accessor(weights, 'VEC4', 5126),
    }
    index = binary.accessor(indices, 'SCALAR', 5125)
    skin = copy.deepcopy(src['skins'][0])
    inverse = crew.read_acc(src, src_blob, skin['inverseBindMatrices'])
    skin['inverseBindMatrices'] = binary.accessor(inverse, 'MAT4', 5126)
    nodes = copy.deepcopy(src['nodes'])
    for node in nodes:
        if node.get('mesh') == 0:
            node['skin'] = 0
        elif 'mesh' in node:
            del node['mesh']
            node.pop('skin', None)
    document = {
        'asset': {'version': '2.0', 'generator': 'cad/build_crew_lods.py'},
        'scene': 0, 'scenes': copy.deepcopy(src['scenes']), 'nodes': nodes, 'skins': [skin],
        'meshes': [{'name': 'CrewDistance', 'primitives': [
            {'attributes': packed, 'indices': index, 'material': 0}]}],
        'materials': [{'name': 'CrewDistance', 'pbrMetallicRoughness': {
            'baseColorFactor': [1, 1, 1, 1], 'roughnessFactor': 0.86, 'metallicFactor': 0}}],
        'accessors': binary.accessors, 'bufferViews': binary.views,
        'buffers': [{'byteLength': len(binary.data)}],
    }
    document['scenes'][0]['extras'] = {'lod': 2, 'lodTriangles': len(indices) // 3}
    crew.write_glb(output, document, bytes(binary.data))


def main():
    args = sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else sys.argv[1:]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--inside', nargs=2, type=Path)
    options = parser.parse_args(args)
    if options.inside:
        build_inside(*options.inside)
        return
    with tempfile.TemporaryDirectory(prefix='crew-lod-') as directory:
        for person in PEOPLE:
            source = CREW / f'{person}.glb'
            plain = Path(directory) / source.name
            subprocess.run(
                ['npx', '--yes', '@gltf-transform/cli@4.5.1', 'copy', str(source), str(plain)], check=True)
            output = CREW / f'{person}_lod2.glb'
            subprocess.run(
                ['blender', '--background', '--python-exit-code', '1', '--python', __file__, '--', '--inside',
                 str(plain), str(output)], check=True)
            canonicalize_rig(plain, output)


if __name__ == '__main__':
    main()
