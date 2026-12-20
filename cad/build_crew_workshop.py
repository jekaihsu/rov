"""Create editable crew workshops from the actual game assets, with baked runtime actions.

Run: blender -b -t 2 --python cad/build_crew_workshop.py
Output: simulator/output/blender/crew/*.blend, plus cad/crew_zhou_kai.blend when below 2 MiB.
No game assets are changed. The headless capture uses the game's Humanoid and actionPose modules.
"""
import argparse
import functools
import http.server
import json
from pathlib import Path
import shutil
import subprocess
import struct
import sys
import threading

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / 'simulator/output/blender/crew'
PEOPLE = ('lin_cen', 'zhou_kai', 'fang_qing', 'ma_li', 'yeh_li', 'weng_ci')
ACTIONS = ('idle', 'cable', 'screen', 'point', 'radio', 'grab')
PREFERRED = dict(zip(PEOPLE, ('radio', 'cable', 'point', 'screen', 'point', 'radio')))
PARTS = {
    'Skin': ('skin', '臉部、頸部與手腕皮膚'),
    'Eyes': ('eyes', '眼球、虹膜與鞋頭的原始共用材質'),
    'Hair': ('hair', '束起的頭髮'),
    'Shirt': ('coverall_top', '工作服上身與袖子'),
    'Pants': ('trousers', '工作長褲'),
    'Boots': ('boots', '工作靴'),
    'Gloves': ('gloves', '分指工作手套'),
    'Tape': ('reflective_clothing', '衣袖與褲管反光條'),
    'Helmet': ('helmet_shell', '安全帽外殼與帽舌'),
    'HatBand': ('helmet_straps', '安全帽內帶與下頷帶'),
    'Vest': ('lifevest', '救生衣泡棉、包邊與扣帶'),
    'VestTape': ('reflective_vest', '救生衣反光條'),
}

CAPTURE_JS = r"""async () => {
  const THREE = await import('three');
  const {loadCrewMember, spawnCrew} = await import('/crew/stage.js');
  const {actionPose, CREW_ACTIONS} = await import('/crew/actions.js');
  const {ROSTER} = await import('/crew/roster.js');
  const output = {};
  const matrix = new THREE.Matrix4();
  for (const person of ROSTER) {
    const lib = await loadCrewMember(person.id);
    const entry = {height: person.height, actions: {}, source: person.file};
    for (const action of CREW_ACTIONS) {
      const human = spawnCrew(lib, person);
      human.root.updateMatrixWorld(true);
      const inverseModel = human.model.matrixWorld.clone().invert();
      const capture = () => Object.fromEntries(Object.entries(human.b).map(([name, bone]) =>
        [name, matrix.multiplyMatrices(inverseModel, bone.matrixWorld).toArray()]));
      if (!entry.rest) entry.rest = capture();
      human.play('Idle', {fade: 0});
      const frames = [];
      for (let index = 0; index <= 24; index++) {
        const time = index / 12;
        human.action.time = time;
        human.update(0, actionPose(action, time, person.height).pose);
        human.root.updateMatrixWorld(true);
        frames.push({frame: 1 + index * 2, bones: capture()});
      }
      entry.actions[action] = frames;
      human.mixer.stopAllAction();
    }
    output[person.id] = entry;
  }
  return output;
}"""


def capture_runtime(path):
    """Capture matrix poses without a renderer, boat, backend or changes to the game."""
    sys.path.insert(0, str(ROOT / 'simulator/tools'))
    from _browser import launch
    from playwright.sync_api import sync_playwright

    class QuietHandler(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *_args):
            pass

    handler = functools.partial(QuietHandler, directory=str(ROOT / 'simulator/viewer'))
    server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    html = '''<!doctype html><script type="importmap">{"imports":{
      "three":"/vendor/three/build/three.module.js",
      "three/addons/":"/vendor/three/examples/jsm/"}}</script>'''
    try:
        with sync_playwright() as playwright:
            browser = launch(playwright)
            page = browser.new_page()
            page.route('**/__crew_bake', lambda route: route.fulfill(body=html, content_type='text/html'))
            page.goto(f'http://127.0.0.1:{server.server_port}/__crew_bake')
            data = page.evaluate(CAPTURE_JS)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(data, separators=(',', ':')))
            browser.close()
    finally:
        server.shutdown()
        server.server_close()
    print(f'Captured six game actions for {len(data)} crew: {path}', flush=True)


def matrix_from_column_major(values):
    from mathutils import Matrix
    return Matrix([values[index:index + 4] for index in range(0, 16, 4)]).transposed()


def asset_meshes(bpy):
    return [obj for obj in bpy.context.scene.objects if obj.type == 'MESH' and obj.get('crew_asset')]


def split_parts(bpy, person):
    """The native separation operator preserves skin groups, UVs, vertex colors and armature modifiers."""
    originals = [obj for obj in bpy.context.scene.objects if obj.type == 'MESH' and len(obj.data.materials)]
    for obj in list(bpy.context.scene.objects):
        if obj.type == 'MESH' and not len(obj.data.materials):
            bpy.data.objects.remove(obj, do_unlink=True)
    for obj in originals:
        bpy.ops.object.select_all(action='DESELECT')
        obj.select_set(True)
        bpy.context.view_layer.objects.active = obj
        bpy.ops.object.mode_set(mode='EDIT')
        bpy.ops.mesh.select_all(action='SELECT')
        bpy.ops.mesh.separate(type='MATERIAL')
        bpy.ops.object.mode_set(mode='OBJECT')
    used = {}
    for obj in bpy.context.scene.objects:
        if obj.type != 'MESH' or not obj.data.polygons:
            continue
        material = obj.data.materials[obj.data.polygons[0].material_index].name
        key, purpose = PARTS.get(material, (material.lower(), material))
        number = used.get(key, 0)
        used[key] = number + 1
        suffix = f'_{number + 1}' if number else ''
        obj.name = f'{person} · {key}{suffix} · {purpose}'
        obj.data.name = f'{person}_{key}{suffix}_editable_mesh'
        obj['crew_asset'] = True
        obj['part_id'] = f'{person}/{key}{suffix}'
        obj['purpose'] = purpose
        obj['function'] = purpose
        obj['assembly'] = person
        obj['source_material'] = material
        obj['source_asset'] = f'simulator/viewer/models/crew/{person}.glb'
        obj['editing'] = 'Edit mesh or vertex groups; preserve armature modifier for animation.'
        for mod in obj.modifiers:
            if mod.type == 'ARMATURE':
                mod.show_in_editmode = True
                mod.show_on_cage = True
        bpy.context.view_layer.objects.active = obj
        bpy.ops.object.material_slot_remove_unused()


def bake_actions(bpy, rig, entry, person):
    """Apply exact game deformation with rest-basis compensation for Blender's bone-axis conversion."""
    from mathutils import Matrix
    conversion = Matrix(((1, 0, 0, 0), (0, 0, -1, 0), (0, 1, 0, 0), (0, 0, 0, 1)))
    rest = {name: matrix_from_column_major(value) for name, value in entry['rest'].items()}
    armature_world = rig.matrix_world.copy()
    prefix = armature_world.inverted() @ conversion
    suffix = conversion.inverted() @ armature_world
    ordered = list(rig.data.bones)
    rig.animation_data_create()
    expected = {}
    action_order = [PREFERRED[person]] + [name for name in ACTIONS if name != PREFERRED[person]]
    actions = []
    for name in action_order:
        action = bpy.data.actions.new(f'{person} / {name}')
        action.use_fake_user = True
        action['purpose'] = f'Exact sampled game action: {name}; 24 fps, 12 samples/sec.'
        action['source'] = 'simulator/viewer/crew/actions.js + humanoid.js'
        rig.animation_data.action = action
        previous = {}
        for sample in entry['actions'][name]:
            desired = {}
            for bone in ordered:
                key = bone.name.replace('.', '')
                target = matrix_from_column_major(sample['bones'][key])
                desired[bone.name] = prefix @ target @ rest[key].inverted() @ suffix @ bone.matrix_local
            for bone in ordered:
                pose = rig.pose.bones[bone.name]
                kwargs = {}
                if bone.parent:
                    kwargs = {'parent_matrix': desired[bone.parent.name],
                              'parent_matrix_local': bone.parent.matrix_local}
                basis = bone.convert_local_to_pose(desired[bone.name], bone.matrix_local, invert=True, **kwargs)
                location, rotation, scale = basis.decompose()
                if bone.name in previous:
                    rotation.make_compatible(previous[bone.name])
                previous[bone.name] = rotation.copy()
                pose.rotation_mode = 'QUATERNION'
                pose.location = location
                pose.rotation_quaternion = rotation
                pose.scale = scale
                for property_name in ('location', 'rotation_quaternion', 'scale'):
                    pose.keyframe_insert(data_path=property_name, frame=sample['frame'], group=bone.name)
            if sample['frame'] == 13:
                expected[name] = {key: [list(row) for row in value] for key, value in desired.items()}
        for curve in action.fcurves:
            for keyframe in curve.keyframe_points:
                keyframe.interpolation = 'LINEAR'
        actions.append((name, action))
    rig.animation_data.action = None
    track = rig.animation_data.nla_tracks.new()
    track.name = 'WORKSHOP — six editable game actions'
    for index, (name, action) in enumerate(actions):
        start = index * 60 + 1
        strip = track.strips.new(name, start, action)
        strip.name = f'{name} / {start}–{start + 48}'
        strip.blend_type = 'REPLACE'
        strip.extrapolation = 'NOTHING'
        bpy.context.scene.timeline_markers.new(name.upper(), frame=start)
    return expected, action_order


def configure_workshop(bpy, person, entry):
    from mathutils import Vector
    scene = bpy.context.scene
    scene.unit_settings.system = 'METRIC'
    scene.unit_settings.scale_length = 1.0
    unit = entry['height'] / 4.84
    for obj in scene.objects:
        if obj.type == 'ARMATURE':
            obj.scale *= unit
        if obj.type in ('MESH', 'ARMATURE', 'EMPTY'):
            obj['pivot_m'] = tuple(obj.location * unit)
    scene.render.fps = 24
    scene.frame_start = 1
    scene.frame_end = 349
    scene.frame_set(13)
    scene['character_id'] = person
    scene['purpose'] = 'Editable game character workshop; each garment/PPE material is a separate mesh object.'
    scene['source_model_units_per_person'] = 4.84
    scene['real_height_m'] = entry['height']
    scene['animation_source'] = 'Actual game bone matrices, sampled without rendering and compensated for Blender axes.'
    scene['editing_notes'] = 'Geometry remains the game mesh, not the upstream authoring modifiers or high-poly sculpt.'
    scene['default_action'] = PREFERRED[person]
    if scene.world is None:
        scene.world = bpy.data.worlds.new('Crew workshop world')
    scene.world.color = (.13, .16, .19)
    text = bpy.data.texts.new('READ ME — crew workshop')
    text.write('''CREW WORKSHOP / 可逐物件編輯角色\n\n
Objects are split by the actual game material, with preserved UVs, vertex colors,
vertex groups and armature modifiers. Object Custom Properties contain part_id,
purpose and source_asset. Helmet, chin straps, gloves, vest and reflective bands
are individually selectable. Tab edits vertices; Weight Paint edits rig weights.

Playback: Space plays six sampled game actions in the NLA timeline. The preferred
working action is first. Markers identify the remaining clips; each action is also
available in the Action Editor. For rest-pose editing select the rig, Armature Data
Properties -> Skeleton -> Rest Position; switch back to Pose Position for playback.

The source skeleton uses 4.84 model units per adult. Its armature root carries
height / 4.84 scale; scene units are metres (scale 1). Do not apply mesh-only scale.

All textures referenced by the game GLB are packed. Runtime-shared worker surface
maps are not embedded in the character GLB; this file keeps the actual GLB material
and its packed cloth normal. The full game renderer and live IK are not included.
Animations are editable sampled bone keys, not live gameplay controllers.

This is an editable reconstruction from the shipped GLB. It does not recreate the
upstream sculpt, procedural construction history, or modifiers that were baked away.
Licensing: simulator/viewer/models/CREDITS.md and cad/assets/crew_head_source.md.
''')
    for screen in bpy.data.screens:
        for area in screen.areas:
            if area.type == 'VIEW_3D':
                area.spaces.active.clip_end = 100
                area.spaces.active.region_3d.view_distance = 2.6
                area.spaces.active.region_3d.view_location = Vector((0, 0, .95))
                area.spaces.active.shading.type = 'MATERIAL'
    bpy.ops.object.select_all(action='DESELECT')
    rig = next(obj for obj in scene.objects if obj.type == 'ARMATURE')
    rig.select_set(True)
    bpy.context.view_layer.objects.active = rig
    rig.show_in_front = True
    for bone in rig.data.bones:
        bone.show_wire = True


def verify_opened(bpy, path, expected, order):
    from mathutils import Matrix
    bpy.ops.wm.open_mainfile(filepath=str(path))
    meshes = asset_meshes(bpy)
    parts = [obj['part_id'] for obj in meshes]
    assert len(parts) == len(set(parts)) and len(parts) >= 10, parts
    total = 0
    for obj in meshes:
        obj.data.calc_loop_triangles()
        total += len(obj.data.loop_triangles)
        modifiers = [mod for mod in obj.modifiers if mod.type == 'ARMATURE']
        assert len(modifiers) == 1 and modifiers[0].object is not None, obj.name
        bones = modifiers[0].object.data.bones
        for vertex in obj.data.vertices:
            weights = [group.weight for group in vertex.groups if obj.vertex_groups[group.group].name in bones]
            assert weights and abs(sum(weights) - 1) < .002, (obj.name, vertex.index, weights)
    source = ROOT / f"simulator/viewer/models/crew/{bpy.context.scene['character_id']}.glb"
    binary = source.read_bytes()
    length = struct.unpack_from('<I', binary, 12)[0]
    document = json.loads(binary[20:20 + length])
    source_triangles = sum(document['accessors'][primitive['indices']]['count'] // 3
                           for mesh in document['meshes'] for primitive in mesh['primitives'])
    assert total == source_triangles and total <= 25000, (total, source_triangles)
    rig = next(obj for obj in bpy.context.scene.objects if obj.type == 'ARMATURE')
    error = 0.
    for index, name in enumerate(order):
        bpy.context.scene.frame_set(index * 60 + 13)
        bpy.context.view_layer.update()
        for bone, values in expected[name].items():
            actual = rig.pose.bones[bone].matrix
            target = Matrix(values)
            error = max(error, max(abs(actual[r][c] - target[r][c]) for r in range(4) for c in range(4)))
    assert error < .0002, error
    for image in bpy.data.images:
        if image.source == 'FILE':
            assert image.packed_file or image.packed_files, image.name
    bpy.context.scene.frame_set(13)
    return {'file': str(path.relative_to(ROOT)), 'parts': len(parts), 'triangles': total,
            'bones': len(rig.data.bones), 'actions': len(order), 'max_baked_matrix_error': error,
            'packed_images': len([image for image in bpy.data.images if image.packed_file]),
            'bytes': path.stat().st_size, 'reopened': True}


def build_all(pose_path, output, people):
    import bpy
    data = json.loads(pose_path.read_text())
    reports = []
    output.mkdir(parents=True, exist_ok=True)
    for person in people:
        bpy.ops.wm.read_factory_settings(use_empty=True)
        bpy.ops.import_scene.gltf(filepath=str(ROOT / f'simulator/viewer/models/crew/{person}.glb'))
        split_parts(bpy, person)
        rigs = [obj for obj in bpy.context.scene.objects if obj.type == 'ARMATURE']
        assert len(rigs) == 1, 'Imported rig layout changed; preserve and bake all rigs before proceeding.'
        rig = rigs[0]
        rig['part_id'] = f'{person}/rig'
        rig['purpose'] = 'Shared animation skeleton; original game skin weights retained.'
        rig['function'] = rig['purpose']
        rig['assembly'] = person
        expected, order = bake_actions(bpy, rig, data[person], person)
        configure_workshop(bpy, person, data[person])
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from part_catalog import tag_parts
        tag_parts(bpy.context.scene.objects, 'crew')
        bpy.ops.file.pack_all()
        path = output / f'{person}.blend'
        bpy.ops.wm.save_as_mainfile(filepath=str(path), compress=True)
        report = verify_opened(bpy, path, expected, order)
        reports.append(report)
        print(json.dumps(report, ensure_ascii=False), flush=True)
        if person == 'zhou_kai' and path.stat().st_size < 2 * 1024 * 1024:
            shutil.copy2(path, ROOT / 'cad/crew_zhou_kai.blend')
    (output / 'verification.json').write_text(json.dumps(reports, ensure_ascii=False, indent=2))


def main():
    if '--' in sys.argv:
        argv = sys.argv[sys.argv.index('--') + 1:]
    else:
        argv = [] if 'blender' in Path(sys.argv[0]).name else sys.argv[1:]
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--capture-only', type=Path)
    parser.add_argument('--pose-data', type=Path)
    parser.add_argument('--output', type=Path, default=OUTPUT)
    parser.add_argument('--people', nargs='+', default=PEOPLE, choices=PEOPLE)
    args = parser.parse_args(argv)
    if args.capture_only:
        capture_runtime(args.capture_only)
        return
    pose_path = args.pose_data or args.output / 'crew_game_poses.json'
    if not args.pose_data:
        subprocess.run([shutil.which('python'), str(Path(__file__).resolve()),
                        '--capture-only', str(pose_path)], check=True)
    build_all(pose_path, args.output, args.people)


if __name__ == '__main__':
    main()
