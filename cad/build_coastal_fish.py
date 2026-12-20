"""Build and verify the three editable, metre-scale coastal fish from the viewer's own meshes and painted UV maps.

    blender -b -t 2 --factory-startup --python-exit-code 1 -P cad/build_coastal_fish.py [-- --render]

The ordinary Python interpreter on PATH runs the repository browser helper for offline Canvas drawing.
The Blender interpreter builds the file. No server, game modifications or third-party meshes are required.
"""
import base64
import hashlib
import json
import math
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT / 'simulator/output/blender/coastal_fish'
SOURCE = WORK / 'coastal_fish.json'
BLEND = ROOT / 'cad/coastal_fish.blend'
SPECIES = {'mullet': ('鯔魚', .174), 'bannerfish': ('馬夫魚', -.018), 'barracuda': ('金梭魚', -.182)}
EXTRACT = """async ids => {
  const {COASTAL, loadCoastal} = await import('/coastal_fish.js');
  const {kitMaterial} = await import('/fish_kit.js');
  const result = {};
  for (const id of ids) {
    const asset = await loadCoastal(id);
    const mesh = asset.full;
    const material = kitMaterial(asset, 'full');
    const {position, normal, uv, aSheen} = mesh.attributes;
    const rows = (values, n) => Array.from({length: values.length/n},
      (_, i) => Array.from(values.slice(i*n, i*n+n)));
    result[id] = {
      spec: COASTAL[id], swim: mesh.userData.fishSwim,
      vertices: rows(position.array, 3), normals: rows(normal.array, 3), uv: rows(uv.array, 2),
      surface: Array.from({length: position.count}, (_, i) => [aSheen.getX(i), aSheen.getY(i)]),
      faces: rows(mesh.index.array, 3), atlas: asset.map.image.toDataURL('image/png').split(',')[1],
      roughness: material.roughness, metalness: material.metalness,
      albedo: material.userData.fishPhoto.value.toArray()
    };
  }
  return result;
}"""


def extract():
    from viewer_canvas import read_canvas
    WORK.mkdir(parents=True, exist_ok=True)
    data = read_canvas(EXTRACT, list(SPECIES))
    for key, fish in data.items():
        (WORK / f'{key}.png').write_bytes(base64.b64decode(fish.pop('atlas')))
    SOURCE.write_text(json.dumps(data), encoding='utf-8')


if __name__ == '__main__' and '--extract' in sys.argv:
    extract()
    sys.exit(0)

import bpy
from mathutils import Matrix, Vector


def xyz(point):
    """Preserve handedness. Viewer nose +Z, up +Y becomes modelling nose +X, up +Z."""
    x, y, z = point
    return Vector((z, x, y))


def partitions(fish):
    """Match each disconnected triangle island to its actual contour, independent of island order."""
    vertices = fish['vertices']
    neighbours = [set() for p in vertices]
    for a, b, c in fish['faces']:
        neighbours[a].update([b, c])
        neighbours[b].update([a, c])
        neighbours[c].update([a, b])
    islands = []
    remaining = set(range(len(vertices)))
    while remaining:
        start = remaining.pop()
        island = {start}
        pending = [start]
        while pending:
            adjacent = neighbours[pending.pop()] & remaining
            pending.extend(adjacent)
            island.update(adjacent)
            remaining.difference_update(adjacent)
        islands.append(sorted(island))
    spec = fish['spec']
    length = spec['length']
    parts = {'body': max(islands, key=len)}
    islands.remove(parts['body'])
    for key in ('caudal', 'dorsal', 'dorsal2', 'anal', 'pelvic', 'pectoral'):
        outline = spec[key]
        for side in ([-1, 1] if len(outline[0]) == 3 else [0]):
            points = [Vector(((p[2] if side else 0) * side, p[1], .47 - p[0])) * length for p in outline]
            name = key + {-1: '.R', 1: '.L', 0: ''}[side]
            for indices in islands:
                if len(points) == len(indices) and all(
                        (p - Vector(vertices[i])).length < 1e-6 for p, i in zip(points, indices)):
                    parts[name] = indices
                    islands.remove(indices)
                    break
            else:
                raise ValueError(f'Unmatched fin contour {name}')
    if islands:
        raise ValueError('Unexpected disconnected mesh component')
    return parts


def make_surface(key, fish):
    image = bpy.data.images.load(str(WORK / f'{key}.png'))
    image.pack()
    image.filepath_raw = f'//textures/{key}.png'
    image.packed_files[0].filepath = image.filepath_raw
    material = bpy.data.materials.new(f'{key}.flank_and_fins')
    material['atlas_sha256'] = hashlib.sha256((WORK / f'{key}.png').read_bytes()).hexdigest()
    material.use_nodes = True
    nodes = material.node_tree.nodes
    link = material.node_tree.links.new
    bsdf = nodes.get('Principled BSDF')
    atlas = nodes.new('ShaderNodeTexImage')
    atlas.image = image
    atlas.extension = 'EXTEND'
    atlas.location = (-860, 430)
    link(atlas.outputs['Color'], bsdf.inputs['Base Color'])
    reflection = nodes.new('ShaderNodeAttribute')
    reflection.attribute_name = 'fish_sheen'
    reflection.location = (-860, 90)
    # Match the material endpoints. The water's optical path and the shader's chroma gate stay in the game.
    for slot, (name, end) in enumerate([('Metallic', .5), ('Roughness', .38)]):
        mix = nodes.new('ShaderNodeMapRange')
        mix.location = (-540, 190 - 270 * slot)
        mix.inputs['To Min'].default_value = fish['metalness' if slot == 0 else 'roughness']
        mix.inputs['To Max'].default_value = end
        link(reflection.outputs['Fac'], mix.inputs['Value'])
        link(mix.outputs['Result'], bsdf.inputs[name])
    nodes.active = atlas
    material['game_albedo'] = fish['albedo']
    return material


def build_part(key, name, parent, material, fish, ids):
    index = {i: j for j, i in enumerate(ids)}
    faces = [[index[i] for i in f] for f in fish['faces'] if f[0] in index]
    points = [xyz(fish['vertices'][i]) for i in ids]
    # Local Z runs along the attachment edge. Local Z rotation therefore keeps BOTH sockets still.
    fin = name != 'body'
    pivot = points[0] if fin else Vector()
    axis = (points[-1] - pivot).normalized() if fin else Vector((0, 0, 1))
    frame = Vector((0, 0, 1)).rotation_difference(axis)
    local = frame.inverted()
    mesh = bpy.data.meshes.new(f'{key}.{name}')
    mesh.from_pydata([local @ (point - pivot) for point in points], [], faces)
    mesh.update()
    uv = mesh.uv_layers.new(name='Game atlas')
    for loop in mesh.loops:
        u, v = fish['uv'][ids[loop.vertex_index]]
        uv.data[loop.index].uv = (u, 1 - v)
    for poly in mesh.polygons:
        poly.use_smooth = True
    mesh.normals_split_custom_set_from_vertices([local @ xyz(fish['normals'][i]) for i in ids])
    for field, dtype, values in (
        ('viewer_index', 'INT', ids),
        ('fish_sheen', 'FLOAT', [fish['surface'][i][0] for i in ids]),
        ('pectoral_mask', 'FLOAT', [fish['surface'][i][1] for i in ids]),
    ):
        attr = mesh.attributes.new(field, dtype, 'POINT')
        attr.data.foreach_set('value', values)
    mesh.materials.append(material)
    obj = bpy.data.objects.new(mesh.name, mesh)
    parent.users_collection[0].objects.link(obj)
    obj.parent = parent
    obj.location = pivot
    obj.rotation_mode = 'QUATERNION'
    obj.rotation_quaternion = frame
    obj['species'] = key
    obj['part'] = name
    obj['triangles'] = len(faces)
    if fin:
        obj['hinge_start_m'] = list(pivot)
        obj['hinge_end_m'] = list(points[-1])
        obj['hinge_direction'] = list(axis)
        obj['swim_side'] = 1 if name.endswith('.L') else -1 if name.endswith('.R') else 0
        obj.vertex_groups.new(name='Hinge').add([0, len(ids) - 1], 1, 'REPLACE')
    return obj


def build_species(scene, key, fish):
    label, z = SPECIES[key]
    collection = bpy.data.collections.new(f'{label}  ·  {key}')
    scene.collection.children.link(collection)
    root = bpy.data.objects.new(key, None)
    root.empty_display_size = .012
    collection.objects.link(root)
    length = fish['spec']['length']
    root.location = (.03 * length, 0, z)
    root['length_m'] = length
    root['snout_m'] = fish['swim']['body']['snout']
    root['swim_envelope'] = fish['swim']['envelope']
    root['wave_number'] = fish['swim']['body']['wave']
    root['source'] = 'simulator/viewer/coastal_fish.js'
    material = make_surface(key, fish)
    for name, ids in partitions(fish).items():
        build_part(key, name, root, material, fish, ids)


def setup_studio(scene):
    scene.unit_settings.system = 'METRIC'
    scene.unit_settings.scale_length = 1
    scene.unit_settings.length_unit = 'MILLIMETERS'
    scene.world = bpy.data.worlds.new('Open water')
    scene.world.color = (.012, .042, .063)
    rig = bpy.data.collections.new('Studio')
    scene.collection.children.link(rig)
    camera = bpy.data.objects.new('Side elevation', bpy.data.cameras.new('Orthographic'))
    camera.data.type = 'ORTHO'
    camera.data.ortho_scale = .69
    camera.location = (0, -1, 0)
    camera.rotation_euler.x = math.pi / 2
    rig.objects.link(camera)
    scene.camera = camera
    for name, location, power, color in [
        ('Softbox', (.32, -.51, .6), 6, (1, .95, .86)),
        ('Fill', (-.34, -.6, -.22), 3, (.75, .9, 1)),
        ('Rim', (-.18, .4, .42), 7, (.53, .83, 1)),
    ]:
        lamp = bpy.data.lights.new(name, 'AREA')
        lamp.energy = power
        lamp.color = color
        lamp.size = .46
        obj = bpy.data.objects.new(name, lamp)
        rig.objects.link(obj)
        obj.location = location
        obj.rotation_euler = (-obj.location).to_track_quat('-Z', 'Y').to_euler()
    for obj in rig.objects:
        obj.hide_set(True)
    scene.render.engine = 'CYCLES'
    scene.cycles.samples = 8
    scene.cycles.use_denoising = False
    scene.render.resolution_x = 1440
    scene.render.resolution_y = 1080
    scene.render.resolution_percentage = 100
    scene.render.filepath = '//../simulator/output/blender/coastal_fish/coastal_fish.png'
    for screen in bpy.data.screens:
        for area in screen.areas:
            if area.type != 'VIEW_3D':
                continue
            space = area.spaces.active
            space.shading.type = 'SOLID'
            space.shading.color_type = 'TEXTURE'
            space.overlay.show_ortho_grid = False
            space.overlay.show_floor = False
            view = space.region_3d
            view.view_perspective = 'ORTHO'
            view.view_location = (0, 0, 0)
            view.view_rotation = camera.rotation_euler.to_quaternion()
            view.view_distance = .95
    note = bpy.data.texts.new('沿岸魚群 · 編輯說明')
    note.write('空物件可移動整尾魚。魚頭朝 +X，背部朝 +Z。單位公尺，介面顯示毫米。\n'
               '鰭的局部 Z 軸沿固定邊。選取魚鰭後按 R Z Z 轉動，Hinge 群組標示兩端根點。\n'
               '近景網格保留 UV、反光與胸鰭遮罩。遊戲不會讀回這份編輯檔。\n')


def verify(data):
    """Validate the reopened file against the source, including attachment endpoints and UV orientation."""
    bpy.context.view_layer.update()
    for key, fish in data.items():
        root = bpy.data.objects[key]
        parts = partitions(fish)
        assert len(parts) == len(root.children) == 9
        faces = []
        drift = 0
        error = 0
        along = []
        for obj in root.children:
            mesh = obj.data
            ids = parts[obj['part']]
            assert len(mesh.vertices) == len(ids)
            faces.extend(tuple(ids[i] for i in poly.vertices) for poly in mesh.polygons)
            assert obj['triangles'] == len(mesh.polygons)
            for point, i in zip(mesh.vertices, ids):
                idx = point.index
                assert mesh.attributes['viewer_index'].data[idx].value == i
                assert abs(mesh.attributes['fish_sheen'].data[idx].value - fish['surface'][i][0]) < 1e-6
                assert mesh.attributes['pectoral_mask'].data[idx].value == fish['surface'][i][1]
                p = obj.matrix_local @ point.co
                along.append(p.x)
                error = max(error, (p - xyz(fish['vertices'][i])).length)
            for loop in mesh.loops:
                u, v = mesh.uv_layers.active.data[loop.index].uv
                ref = Vector(fish['uv'][ids[loop.vertex_index]])
                assert (Vector((u, 1 - v)) - ref).length < 1e-6
                normal = obj.rotation_quaternion @ mesh.corner_normals[loop.index].vector
                expected = xyz(fish['normals'][ids[loop.vertex_index]])
                assert normal.dot(expected) > .999
            if obj['part'] != 'body':
                pose = obj.matrix_local @ Matrix.Rotation(.6, 4, 'Z')
                for idx in (0, len(ids) - 1):
                    p = mesh.vertices[idx].co
                    drift = max(drift, ((pose @ p) - (obj.matrix_local @ p)).length)
                    assert obj.vertex_groups['Hinge'].weight(idx) == 1
            material = obj.active_material
            image = material.node_tree.nodes.active.image
            assert image.packed_file and tuple(image.size) == (256, 256)
            assert material['atlas_sha256'] == hashlib.sha256(image.packed_file.data).hexdigest()
        length = max(along) - min(along)
        assert abs(length - fish['spec']['length']) < 1e-6 and error < 1e-6
        assert drift < 1e-6
        assert sorted(faces) == sorted(map(tuple, fish['faces']))
        print(f'{key}: {length * 1000:.1f} mm, {len(parts)} parts, {len(faces)} triangles, '
              f'max error {error:.3g} m, max hinge drift {drift:.3g} m')


def main():
    if not bpy.app.background:
        raise RuntimeError('Use a fresh background session to preserve open work')
    args = sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else []
    python = shutil.which('python') or shutil.which('python3')
    subprocess.run([python, str(Path(__file__).resolve()), '--extract'], check=True)
    data = json.loads(SOURCE.read_text(encoding='utf-8'))
    if '--verify' not in args:
        bpy.ops.wm.read_factory_settings(use_empty=True)
        scene = bpy.context.scene
        for key, fish in data.items():
            build_species(scene, key, fish)
        setup_studio(scene)
        verify(data)
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from part_catalog import tag_parts
        tag_parts(bpy.context.scene.objects, 'fish')
        bpy.context.preferences.filepaths.save_version = 0
        bpy.ops.wm.save_as_mainfile(filepath=str(BLEND), compress=True)
    bpy.ops.wm.open_mainfile(filepath=str(BLEND))
    verify(data)
    assert BLEND.stat().st_size < 2_000_000
    print(f'Verified packed file, {BLEND.stat().st_size} bytes')
    if '--render' in args:
        bpy.context.scene.render.filepath = str(WORK / 'coastal_fish.png')
        bpy.ops.render.render(write_still=True)


if __name__ == '__main__':
    main()
