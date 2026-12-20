"""Create an editable monopile and crew transfer boat using the game's near meshes.

blender -b --factory-startup -t 2 --python-exit-code 1 -P cad/build_wind_service.py [-- --preview]
Run with -- --check to verify the saved source against the live mesh generators without rebuilding.
The scene uses metres. X is transverse, -Y is out from the landing and Z is up.
"""
import json
import math
from pathlib import Path
import subprocess
import sys

import bpy
from mathutils import Vector

CAD = Path(__file__).resolve().parent
OUT = CAD.parent / 'simulator/output/blender'
SOURCE = CAD / 'wind_service.blend'
ARGS = sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else []
TURBINE = (
    'Transition piece', 'Splash coating', 'Service platform', 'Top rail', 'Mid rail',
    *(f'Stanchion {i:02d}' for i in range(1, 9)),
    'Landing tube L', 'Landing tube R', 'Davit column', 'Davit boom', 'Tower',
    'Nacelle', 'Generator cover', 'Roof grating', 'Cooling unit', 'Hub sleeve', 'Spinner',
    'Blade A', 'Pitch bearing A', 'Blade B', 'Pitch bearing B', 'Blade C', 'Pitch bearing C',
)
BOAT = ('Hull starboard', 'Hull port', 'Foredeck', 'Wheelhouse', 'Bridge roof', 'Bow pad', 'Aerial')
PAINT = {
    'efb90a': 'Safety yellow', '2b2924': 'Splash coating', '3b4045': 'Grating',
    'e6e9e9': 'Tower enamel', 'e8ebeb': 'Housing', 'eff1f1': 'Blade composite', 'c3261c': 'Tip markings',
    '2f3438': 'Hull graphite', 'e2a21a': 'Deck ochre', 'e9ecec': 'Cabin', '2c3238': 'Roof',
    '1d1f22': 'Rubber', 'd9dcdc': 'Mast', '193645': 'Glazing', 'aab7bb': 'Handrail',
    '0d394a': 'Sea', 'b8462f': 'Rescue equipment',
}


def material(code):
    name = PAINT[code]
    result = bpy.data.materials.get(name)
    if result:
        return result
    result = bpy.data.materials.new(name)
    channels = [int(code[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    rgb = tuple(c / 12.92 if c <= .04045 else ((c + .055) / 1.055) ** 2.4 for c in channels)
    result.diffuse_color = (*rgb, 1)
    result.use_nodes = True
    bsdf = result.node_tree.nodes['Principled BSDF']
    bsdf.inputs['Base Color'].default_value = (*rgb, 1)
    bsdf.inputs['Roughness'].default_value = .18 if name in ('Glazing', 'Sea') else .46
    bsdf.inputs['Metallic'].default_value = .72 if name in ('Handrail', 'Grating') else .05
    return result


def collection(name):
    result = bpy.data.collections.new(name)
    bpy.context.scene.collection.children.link(result)
    return result


def item(name, data, parent, group, location=(0, 0, 0)):
    obj = bpy.data.objects.new(name, data)
    group.objects.link(obj)
    obj.parent = parent
    obj.location = location
    if data is None:
        obj.empty_display_size = .6
    return obj


def mapped(part):
    return [Vector((x, -z, y)) for x, y, z in part['verts']]


def runtime_mesh(name, part, parent, group, pivot=None, link=None):
    verts = mapped(part)
    if pivot is None:
        pivot = sum(verts, Vector()) / len(verts)
    if link:
        mesh = link.data
    else:
        mesh = bpy.data.meshes.new(name)
        faces = [face[:3] for face in part['faces']]
        mesh.from_pydata([v - pivot for v in verts], [], faces)
        colors = list(dict.fromkeys(face[3] for face in part['faces']))
        for color in colors:
            mesh.materials.append(material(color))
        for face, poly in zip(part['faces'], mesh.polygons, strict=True):
            poly.material_index = colors.index(face[3])
            poly.use_smooth = part['spin'] or name in ('Tower', 'Transition piece', 'Splash coating')
        mesh.update()
    obj = item(name, mesh, parent, group, pivot)
    obj['source'] = 'game'
    obj['game_triangles'] = len(part['faces'])
    return obj


def control(obj, path, index, expression, keys):
    driver = obj.driver_add(path, index).driver
    driver.type = 'SCRIPTED'
    for name, default in keys.items():
        obj[name] = default
        var = driver.variables.new()
        var.name = name
        var.targets[0].id = obj
        var.targets[0].data_path = f'["{name}"]'
    driver.expression = expression


def assembly(data):
    foundation = collection('01  Foundation and landing')
    upper = collection('02  Tower and nacelle')
    rotor = collection('03  Rotor and linked blades')
    service = collection('04  Transfer vessel')
    base = item('Berth datum', None, None, foundation)
    tower = data['tower']
    base['game_seed'] = data['seed']
    base['game_position_xz_m'] = (tower['x'], tower['z'])
    base['game_yaw_radians'] = tower['yaw']
    base['game_site'] = 'monopile_current'
    base['berth_distance_m'] = data['berth']
    yaw = item('Yaw bearing', None, base, upper, (0, 0, data['type']['hub']))
    hx, hy, hz = data['hub']
    shaft = item('Shaft tilt', None, yaw, rotor, (hx, -hz, hy - yaw.location.z))
    shaft.rotation_euler.x = -math.radians(data['type']['tilt'])
    hub = item('Rotor axis', None, shaft, rotor)
    hub['diameter_m'] = data['type']['rotor']
    control(hub, 'rotation_euler', 1, 'omega * (frame - 1) / fps - phase',
            {'omega': tower['omega'], 'phase': tower['phase'], 'fps': 24.0})
    for index, (name, part) in enumerate(zip(TURBINE, data['turbine'], strict=True)):
        if index <= 17:
            runtime_mesh(name, part, base, upper if index == 17 else foundation)
        elif index <= 21:
            obj = runtime_mesh(name, part, yaw, upper)
            obj.location -= yaw.location
        elif index <= 23:
            runtime_mesh(name, part, hub, rotor)
        else:
            # One editable blade shape and bearing, three linked instances at 120 degree intervals.
            blade_index = (index - 24) // 2
            pivot = Vector((0, 0, data['type']['spinner'] * .47))
            source = bpy.data.objects.get(name[:-1] + 'A') if blade_index else None
            if source is None:
                obj = runtime_mesh(name, part, hub, rotor, pivot)
            else:
                obj = runtime_mesh(name, part, hub, rotor, pivot, source)
                obj.rotation_euler.y = -blade_index * math.tau / 3
                obj.location = obj.rotation_euler.to_matrix() @ pivot
    boat = item('Transfer boat', None, base, service, (0, -data['berth'], 0))
    boat.rotation_euler.z = math.pi
    control(boat, 'location', 2, 'heave * sin(rate * (frame - 1) / fps + phase)',
            {'heave': .3, 'rate': .6, 'phase': data['heavePhase'], 'fps': 24.0})
    for name, part in zip(BOAT, data['boat'], strict=True):
        runtime_mesh(name, part, boat, service)
    return base, boat, yaw


def additions(base, boat, yaw):
    """Separate optional modelling studies. No changes to the measured runtime meshes."""
    detail = collection('05  Design study | optional fittings')
    yellow = 'efb90a'
    steel = 'aab7bb'

    def block(name, parent, centre, size, color):
        bpy.ops.mesh.primitive_cube_add(size=1)
        obj = bpy.context.object
        obj.name = name
        for v in obj.data.vertices:
            v.co = Vector(tuple(a * b for a, b in zip(v.co, size)))
        obj.data.materials.append(material(color))
        obj.parent = parent
        obj.location = centre
        obj['source'] = 'design study'
        for group in list(obj.users_collection):
            group.objects.unlink(obj)
        detail.objects.link(obj)
        mod = obj.modifiers.new('Edge radius', 'BEVEL')
        mod.width = min(.03, min(size) * .12)
        mod.segments = 2
        return obj

    def bars(name, parent, radius, color, segments):
        curve = bpy.data.curves.new(name, 'CURVE')
        curve.dimensions = '3D'
        curve.bevel_depth = radius
        curve.bevel_resolution = 1
        curve.use_fill_caps = True
        curve.materials.append(material(color))
        for segment in segments:
            spline = curve.splines.new('POLY')
            spline.points.add(len(segment) - 1)
            for point, pos in zip(spline.points, segment, strict=True):
                point.co = (*pos, 1)
        obj = item(name, curve, parent, detail)
        obj['source'] = 'design study'
        return obj

    braces = []
    for x in [-1.1, 1.1]:
        for z in (-1, 4, 9, 14, 18.7):
            braces.append([(x, -3.4, z), (x, -4.6, z)])
    bars('Landing brackets', base, .11, yellow, braces)
    bars('Ladder stiles', base, .045, yellow, [[(x, -4.03, .5), (x, -4.03, 21.7)] for x in [-.34, .34]])
    bars('Ladder rungs', base, .024, steel,
         [[(-.34, -4.03, i * .3), (.34, -4.03, i * .3)] for i in range(2, 73)])
    for side in (-1, 1):
        block('Roof support', yaw, (side * 2.5, 11.2, 4.41), (.15, 5.7, .54), steel)
    block('Yaw collar', yaw, (0, 0, -3.7), (4, 4, .22), '3b4045')
    block('Bridge canopy', boat, (0, 1.75, 5.55), (6.95, 7.9, .14), 'e9ecec')
    for x in (-2.4, -1.2, 0, 1.2, 2.4):
        block('Forward window', boat, (x, -2.28, 4.48), (1.05, .08, 1.14), '193645')
    block('Cable tread', boat, (0, -7.45, 2.915), (1.45, 10.33, .035), '3b4045')
    for y in (-10, -7.5, -5):
        block('Tread marker', boat, (0, y, 2.939), (1.1, .09, .014), 'efb90a')
    for side in (-1, 1):
        for y in (-1.42, -.12, 1.18, 2.48, 3.78):
            block('Bridge window', boat, (side * 3.32, y, 4.48), (.08, 1.14, 1.14), '193645')
        block('Rescue locker', boat, (side * 2.2, 7.7, 3.36), (1.4, 2.5, .92), 'b8462f')
        block('Wheelhouse door', boat, (side * 3.32, 4.69, 3.93), (.09, 1.03, 1.99), 'aab7bb')
        block('Door pane', boat, (side * 3.38, 4.69, 4.4), (.04, .77, .77), '193645')
        block('Door lever', boat, (side * 3.42, 4.43, 3.82), (.06, .26, .06), '3b4045')
        block('Gunwale rubbing strip', boat, (side * 4.53, 0, 2.14), (.1, 23.9, .26), '1d1f22')
        block('Locker lid', boat, (side * 2.2, 7.7, 3.84), (1.49, 2.59, .09), 'b8462f')
        block('Locker latch', boat, (side * 2.2, 8.97, 3.68), (.26, .08, .22), 'aab7bb')
        for y in (-9, 10):
            x = side * 3.57
            block('Bollard foot', boat, (x, y, 2.97), (.57, 1.42, .14), '3b4045')
            for offset in (-.35, .35):
                bars('Bollard', boat, .122, '3b4045', [[(x, y + offset, 3), (x, y + offset, 3.48)]])
                bars('Bollard cap', boat, .16, '3b4045', [[(x, y + offset, 3.44), (x, y + offset, 3.5)]])
        ring = [(side * 4.34, 5.2 + .36 * math.cos(i * math.pi / 18), 3.44 + .36 * math.sin(i * math.pi / 18))
                for i in range(37)]
        bars('Lifebuoy', boat, .085, 'b8462f', [ring])
        bars('Lifebuoy bands', boat, .089, 'e9ecec', [ring[i:i + 3] for i in (3, 12, 21, 30)])
        x = side * 4.27
        rails = [[(x, y, 2.9), (x, y, 3.94)] for y in range(-12, 13, 2)]
        for xx in (side * 1.2, side * 2.7):
            rails.append([(xx, -12.35, 2.9), (xx, -12.35, 3.94)])
        for z in (3.42, 3.94):
            rails.append([(x, 12, z), (x, -12.35, z), (side * 1.2, -12.35, z)])
        bars('Deck rails', boat, .035, steel, rails)
    for x in (-2.2, 2.2):
        bars('Whip aerial', boat, .024, steel, [[(x, .8, 6.42), (x, .8, 8.55)]])
    for i in range(-3, 4):
        block('Vent grille', boat, (i * .59, -.785, 5.98), (.48, .08, .41), '3b4045')
    bars('Radar mast', boat, .065, steel, [[(-1.3, 3, 9), (1.3, 3, 9)]])
    block('Radar', boat, (0, 3, 9.1), (2.6, .3, .19), 'e9ecec')


def studio(scene):
    group = collection('06  Review | water, cameras and light')
    plane = bpy.data.meshes.new('Mean sea level')
    extent = 12500
    corners = [(x * extent, y * extent, 0) for x, y in [(-1, -1), (1, -1), (1, 1), (-1, 1)]]
    plane.from_pydata(corners, [], [(0, 1, 2, 3)])
    sea = item('Water datum', plane, None, group)
    sea.hide_select = True
    sea.display_type = 'WIRE'
    water = material('0d394a')
    plane.materials.append(water)
    nodes = water.node_tree.nodes
    link = water.node_tree.links.new
    coords = nodes.new('ShaderNodeTexCoord')
    noise = nodes.new('ShaderNodeTexNoise')
    noise.inputs['Scale'].default_value = 2.4
    noise.inputs['Detail'].default_value = 4
    bump = nodes.new('ShaderNodeBump')
    bump.inputs['Strength'].default_value = .25
    bump.inputs['Distance'].default_value = .07
    coords.location = (-840, -150)
    noise.location = (-630, -150)
    bump.location = (-360, -150)
    link(coords.outputs['Object'], noise.inputs['Vector'])
    link(noise.outputs['Fac'], bump.inputs['Height'])
    link(bump.outputs['Normal'], nodes['Principled BSDF'].inputs['Normal'])
    scene.world = bpy.data.worlds.new('Daylight')
    scene.world.use_nodes = True
    sky = scene.world.node_tree.nodes['Background']
    sky.inputs[0].default_value = (.43, .66, .94, 1)
    sky.inputs[1].default_value = .83
    light = item('Day sun', bpy.data.lights.new('Day sun', 'SUN'), None, group)
    light.rotation_euler = Vector((-.55, 1, -1.15)).to_track_quat('-Z', 'Y').to_euler()
    light.data.energy = 3.2
    light.data.angle = .065
    light.data.color = (1, .92, .79)

    def camera(name, location, target, lens):
        cam = item(name, bpy.data.cameras.new(name), None, group, location)
        cam.rotation_euler = (Vector(target) - cam.location).to_track_quat('-Z', 'Y').to_euler()
        cam.data.lens = lens
        cam.data.clip_end = 30000
        cam.data.display_size = .9
        return cam

    scene.camera = camera('Full assembly', (173, -394, 125), (0, 0, 126), 31)
    camera('Transfer landing', (33, -36, 16), (0, -14.7, 5.6), 31)
    camera('Fender contact', (14, -9, 5), (0, -5, 2.6), 52)
    scene.render.engine = 'CYCLES'
    scene.cycles.samples = 8
    scene.cycles.max_bounces = 3
    scene.cycles.use_denoising = False
    scene.render.resolution_x = 1600
    scene.render.resolution_y = 900
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = 'JPEG'
    scene.render.image_settings.quality = 90
    for screen in bpy.data.screens:
        for area in screen.areas:
            if area.type == 'VIEW_3D':
                space = area.spaces.active
                space.clip_end = 30000
                space.shading.color_type = 'MATERIAL'
                space.overlay.show_floor = False
                space.overlay.show_extras = False
                space.overlay.show_relationship_lines = False
                space.region_3d.view_perspective = 'CAMERA'


def build(data):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.unit_settings.system = 'METRIC'
    scene.render.fps = 24
    scene.frame_end = 480
    base, boat, yaw = assembly(data)
    additions(base, boat, yaw)
    studio(scene)
    scene.frame_set(101)
    bpy.ops.object.select_all(action='DESELECT')
    bpy.context.view_layer.objects.active = base
    intro = bpy.data.texts.new('READ ME')
    intro.write("""Offshore service berth | metres | 24 fps

The origin is the tower axis at mean sea level. The landing faces -Y.
Collections 01 through 04 contain the live game's near geometry, with welded seams.
Collection 05 contains optional design studies only. Collection 06 is the review setup.
Select a camera and use Ctrl Numpad 0 to inspect the entire unit, boat or fenders.
Animate the shaft with Rotor axis > omega (rad/s), and Transfer boat > heave (m).
Blade A/B/C share editable mesh data. Pitch bearings also share a mesh.
Berth datum stores the placement of this instance in the original game field.

Source uses the distant foundation model truncated at -4 m. No seabed design or collision.
Rebuild by running cad/build_wind_service.py with Blender in background mode.
""")
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from part_catalog import tag_parts
    tag_parts(bpy.context.scene.objects, 'wind')
    bpy.context.preferences.filepaths.save_version = 0
    bpy.ops.wm.save_as_mainfile(filepath=str(SOURCE), compress=True)


def verify(data):
    bpy.ops.wm.open_mainfile(filepath=str(SOURCE))
    scene = bpy.context.scene
    objects = bpy.data.objects
    if scene.unit_settings.system != 'METRIC' or scene.unit_settings.scale_length != 1:
        raise ValueError('The assembly is no longer in metres')
    if SOURCE.stat().st_size > 2_000_000:
        raise ValueError('Source file exceeds the repository size limit')
    if objects['Blade A'].data.users != 3 or objects['Pitch bearing A'].data.users != 3:
        raise ValueError('Blade or bearing linkage lost')
    for names, parts in [(TURBINE, data['turbine']), (BOAT, data['boat'])]:
        for name, part in zip(names, parts, strict=True):
            mesh = objects[name].data
            for poly, face in zip(mesh.polygons, part['faces'], strict=True):
                if mesh.materials[poly.material_index].name != PAINT[face[3]]:
                    raise ValueError(f'Paint mismatch on {name}')
    errors = []
    gaps = []
    for frame in (1, 71, 224):
        scene.frame_set(frame)
        t = (frame - 1) / 24
        groups = [(TURBINE, data['turbine']), (BOAT, data['boat'])]
        for names, parts in groups:
            for name, part in zip(names, parts, strict=True):
                obj = objects[name]
                if obj.get('source') != 'game' or len(obj.data.polygons) != len(part['faces']):
                    raise ValueError(name)
                for p, vertex in zip(mapped(part), obj.data.vertices, strict=True):
                    if part['spin']:
                        a = data['tower']['phase'] - t * data['tower']['omega']
                        tilt = math.radians(data['type']['tilt'])
                        x, y, z = p.x, p.z, -p.y
                        u = math.cos(a) * x - math.sin(a) * y
                        v = math.sin(a) * x + math.cos(a) * y
                        hx, hy, hz = data['hub']
                        p = Vector((hx + u, -hz + math.sin(tilt) * v - math.cos(tilt) * z,
                                    hy + math.cos(tilt) * v + math.sin(tilt) * z))
                    elif names is BOAT:
                        p = Vector((-p.x, -data['berth'] - p.y, p.z + .3 * math.sin(.6 * t + data['heavePhase'])))
                    errors.append((obj.matrix_world @ vertex.co - p).length)
        pad = objects['Bow pad']
        pad_y = max((pad.matrix_world @ v.co).y for v in pad.data.vertices)
        for side in ('L', 'R'):
            tube = objects['Landing tube ' + side]
            gaps.append(abs(pad_y - min((tube.matrix_world @ v.co).y for v in tube.data.vertices)))
    if max(errors) > .0002 or max(gaps) > .0001:
        raise ValueError(f'Invalid point error {max(errors)} or contact separation {max(gaps)}')
    result = dict(source_bytes=SOURCE.stat().st_size, equipment_parts=len(TURBINE) + len(BOAT),
                  max_vertex_error_m=max(errors), max_contact_error_m=max(gaps), vertex_checks=len(errors),
                  turbine_triangles=sum(len(obj['faces']) for obj in data['turbine']),
                  boat_triangles=sum(len(obj['faces']) for obj in data['boat']),
                  study_parts=sum(obj.get('source') == 'design study' for obj in objects))
    print(json.dumps(result))
    (OUT / 'wind_service_check.json').write_text(json.dumps(result, indent=2) + '\n')
    scene.frame_set(101)
    if '--preview' in ARGS:
        for camera, tag in [('Transfer landing', 'boat'), ('Full assembly', 'tower'), ('Fender contact', 'pad')]:
            scene.camera = objects[camera]
            scene.render.filepath = str(OUT / f'wind_service_{tag}.jpg')
            bpy.ops.render.render(write_still=True)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    data = json.loads(subprocess.check_output(['node', str(CAD / 'export_wind_service.mjs')]))
    if '--check' not in ARGS:
        build(data)
    verify(data)


if __name__ == '__main__':
    main()
