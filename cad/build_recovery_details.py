"""Original stern recovery hardware. Rebuild with blender -b --factory-startup -P cad/build_recovery_details.py.

Turned profiles are in mm about Blender +Z. The two independently selectable service assemblies
share mesh stock. Only the hardware and its local transforms are exported, not the animation or hull.
"""
import json
import math
import sys
from pathlib import Path

import bmesh
import bpy
from mathutils import Vector

ROOT = Path(__file__).resolve().parents[1] / "simulator"
OUT = ROOT / "output" / "blender"
MODULE = ROOT / "viewer" / "story" / "cinematic" / "recovery_details_data.js"


def stock(name, vertices, faces, smooth):
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata([Vector(p) * .001 for p in vertices], [], faces)
    bm = bmesh.new()
    bm.from_mesh(mesh)
    if not all(e.is_manifold for e in bm.edges):
        raise RuntimeError(name + " is not closed")
    bmesh.ops.recalc_face_normals(bm, faces=list(bm.faces))
    for face in bm.faces:
        face.smooth = smooth and len(face.verts) == 4
    for edge in bm.edges:
        edge.smooth = smooth and edge.calc_face_angle() < .65
    bm.to_mesh(mesh)
    bm.free()
    mesh.update()
    return mesh


def turn(name, profile, count=20, bore=True):
    """Closed meridian for an annular part. Solid stock has a cap at either end."""
    vertices = []
    faces = []
    for radius, height in profile:
        for i in range(count):
            phi = math.tau * i / count
            vertices.append((radius * math.cos(phi), radius * math.sin(phi), height))
    for j in range(len(profile) - int(not bore)):
        a = j * count
        b = ((j + 1) % len(profile)) * count
        for i in range(count):
            k = (i + 1) % count
            faces.append((a + i, a + k, b + k, b + i))
    if not bore:
        faces.append(tuple(reversed(range(count))))
        faces.append(tuple(range(len(vertices) - count, len(vertices))))
    return stock(name, vertices, faces, count > 8)


def saddle():
    """Asymmetric clamp around a 46 mm service line, with an extended foot against the barrel."""
    vertices = []
    faces = []
    for height, radius in ((-26, 24), (-26, 41), (26, 41), (26, 24)):
        for j in range(12):
            angle = math.tau * j / 12
            width = 78 if radius == 41 and math.cos(angle) < 0 else radius
            vertices.append((width * math.cos(angle), radius * math.sin(angle), height))
    for a in (0, 12, 24, 36):
        b = (a + 12) % 48
        for j in range(12):
            k = (j + 1) % 12
            faces.append((a + j, a + k, b + k, b + j))
    return stock("saddle", vertices, faces, True)


def elbow():
    """Forged 90 degree elbow with swept section, from axial hose to radial cylinder port."""
    vertices = []
    for i in range(5):
        theta = math.pi * i / 8
        for j in range(8):
            angle = math.pi * j / 4
            r = 68 + 31 * math.cos(angle)
            vertices.append((r * math.cos(theta) - 68, 31 * math.sin(angle), r * math.sin(theta)))
    faces = []
    for i in range(4):
        for j in range(8):
            a = 8 * i + j
            b = 8 * i + (j + 1) % 8
            faces.append((a, b, b + 8, a + 8))
    faces.append(tuple(range(8)))
    faces.append(tuple(range(32, 40)))
    return stock("forged-elbow", vertices, faces, True)


def cheek(name, radius, bore, thickness, length, base=False):
    """Drill a coaxial eye through a thick prismatic ear, with a relieved rim at both faces."""
    count = 24
    vertices = []
    faces = []
    half = thickness / 2
    rings = [(-half + 2, False, 0), (-half, False, 2), (-half, True, -2), (-half + 2, True, 0),
             (half - 2, True, 0), (half, True, -2), (half, False, 2), (half - 2, False, 0)]
    for x, outside, cut in rings:
        for i in range(count):
            a = i * math.tau / count
            y, z = math.cos(a), math.sin(a)
            r = bore + cut
            if outside:
                if z > .01:
                    width = abs(y) - (.47 * z if base else 0)
                    r = min((radius + cut) / max(.001, width), (length + cut) / z)
                else:
                    r = radius + cut
            vertices.append((x, y * r, (-1 if base else 1) * z * r))
    for i in range(count):
        j = (i + 1) % count
        for k in range(len(rings)):
            a, b = k * count, (k + 1) % len(rings) * count
            faces.append((a + i, a + j, b + j, b + i))
    return stock(name, vertices, faces, False)


def web():
    vertices = [(x, y, z) for y in (-13, 13) for x, z in ((0, 0), (243, 0), (243, 37), (48, 208), (0, 208))]
    faces = [(0, 1, 2, 3, 4), (5, 6, 7, 8, 9)]
    for i in range(5):
        j = (i + 1) % 5
        faces.append((i, j, j + 5, i + 5))
    return stock('gusset', vertices, faces, False)


def transverse(mesh):
    for vertex in mesh.vertices:
        x, y, z = vertex.co
        vertex.co = (z, x, y)
    mesh.update()
    return mesh


def box(name, dx, dy, dz):
    vertices = [(x * dx, y * dy, z * dz) for z in (-.5, .5) for x, y in
                ((-.5, -.5), (.5, -.5), (.5, .5), (-.5, .5))]
    faces = [(0, 1, 2, 3), (4, 5, 6, 7)]
    for i in range(4):
        j = (i + 1) % 4
        faces.append((i, j, j + 4, i + 4))
    return stock(name, vertices, faces, False)


def paint(name, colour, metallic):
    mat = bpy.data.materials.new(name)
    mat.diffuse_color = (*colour, 1)
    mat.metallic = metallic
    mat.roughness = .32 if name == 'steel' else .45
    mat.use_nodes = True
    shader = mat.node_tree.nodes.get('Principled BSDF')
    shader.inputs['Base Color'].default_value = (*colour, 1)
    shader.inputs['Metallic'].default_value = metallic
    shader.inputs['Roughness'].default_value = mat.roughness
    if name == 'enamel':
        tree = mat.node_tree
        grain = tree.nodes.new('ShaderNodeTexNoise')
        grain.location = (-505, -100)
        grain.inputs['Scale'].default_value = 245
        grain.inputs['Detail'].default_value = 3
        coord = tree.nodes.new('ShaderNodeTexCoord')
        coord.location = (-735, -100)
        tree.links.new(coord.outputs['Object'], grain.inputs['Vector'])
        relief = tree.nodes.new('ShaderNodeBump')
        relief.location = (-215, -100)
        relief.inputs['Strength'].default_value = .26
        relief.inputs['Distance'].default_value = .00027
        tree.links.new(grain.outputs['Fac'], relief.inputs['Height'])
        tree.links.new(relief.outputs['Normal'], shader.inputs['Normal'])
        tree.links.new(grain.outputs['Fac'], shader.inputs['Roughness'])
    return mat


def build():
    finishes = {
        "enamel": paint("enamel", (.74, .54, .23), .08),
        "frame": paint("frame", (.75, .396, .064), .09),
        "dark": paint("dark", (.027, .032, .036), .35),
        "steel": paint("steel", (.39, .43, .46), .6),
    }
    tube = turn("barrel", [(100, -2435), (154, -2435), (154, 2435), (174, 2470),
                           (174, 2555), (100, 2555)], 28)
    flange = turn("heel", [(118, 260), (156, 260), (169, 265), (169, 291), (165, 300), (149, 300)], 28, False)
    crown = turn("cast-neck", [(111, 210), (116, 219), (120, 250), (126, 260)], 28, False)
    seam = turn("parting-line", [(148, -3), (157, -3), (157, 3), (148, 3)], 28)
    ear = cheek("clevis", 112, 69, 46, 236)
    liner = transverse(turn("lined-bore", [(63, -24), (69, -24), (69, 24), (63, 24)], 24))
    seat = cheek("anchorage", 113, 54, 112, 355, True)
    gusset = web()
    sole = box("footplate", 780, 885, 50)
    keeper = transverse(turn("collar", [(48, -6), (77, -6), (77, 2), (70, 6), (48, 6)], 20))
    socket = turn("counterbore", [(7, 0), (11, 0), (14, 3), (14, 17), (7, 17)], 6)
    recess = turn("recess", [(7.2, 3.5), (7.2, 6)], 6, False)
    pad = box("foot-seat", 32, 50, 72)
    nipple = turn("purge", [(9, 0), (9, 11), (5, 13), (5, 26)], 6, False)
    cap = turn("head-flange", [(100, -50), (185, -50), (195, -40), (195, 37), (182, 50), (100, 50)], 28)
    guide = turn("guide-bush", [(73, -76), (126, -76), (126, -42), (109, -36),
                                (109, 43), (101, 55), (73, 55)], 24)
    seal = turn("rod-wiper", [(71, -10), (96, -10), (89, 12), (71, 12)], 20)
    bolt = turn("cap-screw", [(18, -15), (18, 9), (15, 15)], 6, False)
    nut = turn("hose-union", [(32, -45), (46, -37), (46, 19), (35, 28), (35, 45)], 6, False)
    pipe = turn("hardline", [(23, -1960), (23, 1960)], 10, False)
    bend = elbow()
    pivot = turn("cross-pin", [(50, -163), (52, -160), (52, 163)], 20, False)
    strap = turn("pipe-band", [(154, -14), (161, -14), (161, 14), (154, 14)], 18)
    clamp = saddle()
    cover = turn("pin-cover", [(64, -3), (68, 1), (68, 12), (64, 16)], 20, False)
    grease = turn("grease-port", [(16, 16), (16, 27), (11, 31), (7, 31), (7, 44)], 6, False)

    for side, sign in (("port", 1), ("starboard", -1)):
        assembly = "recovery." + side
        collection = bpy.data.collections.new(assembly)
        bpy.context.scene.collection.children.link(collection)

        def add(mesh, name, material, pos, purpose, mount="ram", flip=False):
            obj = bpy.data.objects.new(assembly + "." + name, mesh)
            collection.objects.link(obj)
            obj["part_id"] = obj.name
            obj["assembly"] = assembly + "." + mount
            obj["material"] = material
            obj["function"] = purpose
            obj["mount"] = mount
            obj["offset_mm"] = list(pos)
            obj["flip"] = flip
            if not mesh.materials:
                mesh.materials.append(finishes[material])
            if mesh.materials[0] != finishes[material]:
                raise ValueError(obj.name)
            # Display mounts in their installed relation to the barrel, outboard face first.
            obj.location = Vector((sign * .72, 0, 0))
            if mount == "pin":
                obj.rotation_euler.y = sign * math.pi / 2
            elif flip:
                obj.rotation_euler.z = math.pi
            offset = Vector(pos) * .001
            if mount == "pin":
                offset.rotate(obj.rotation_euler)
            obj.location += offset
            obj["pivot"] = list(obj.location)

        add(tube, "barrel", "enamel", (0, 0, 2735), "Cylinder pressure shell")
        add(cap, "head", "dark", (0, 0, 5340), "Retain guide and packing")
        add(guide, "gland", "steel", (0, 0, 5466), "Guide the extending rod")
        add(seal, "wiper", "dark", (0, 0, 5531), "Exclude seawater and dirt")
        add(pipe, "rod-pipe", "steel", (192, -90, 2920), "Feed the annular chamber")
        add(nut, "rod-base", "steel", (192, -90, 915), "Couple flexible supply to pipe")
        add(nut, "rod-end", "steel", (192, -90, 4925), "Couple pipe to elbow")
        add(nut, "cap-end", "steel", (-192, -90, 719), "Connect blind end supply")
        add(bend, "rod-elbow", "dark", (192, -90, 4970), "Route return into head port")
        add(bend, "cap-elbow", "dark", (-192, -90, 764), "Route pressure into cap port", flip=True)
        for i, level in enumerate((1050, 2920, 4670), 1):
            add(strap, f"band-{i}", "steel", (0, 0, level), "Anchor line supports to barrel")
            add(clamp, f"saddle-{i}", "enamel", (192, -90, level), "Restrain steel pipe")
        # Each end of the lower pin stays on the deck. The fork moves with the shell around a bored centre cheek.
        add(flange, "heel", "enamel", (0, 0, 0), "Bolted blind end flange")
        add(crown, "neck", "enamel", (0, 0, 0), "Cast transition from fork to cap")
        add(seam, "joint", "dark", (0, 0, 300), "Parting line on the blind cap")
        for i in range(26):
            phi = math.tau * (i + .5) / 26
            point = (147 * math.cos(phi), 147 * math.sin(phi), 243)
            add(socket, f"cap-bolt-{i+1:02}", "enamel", point, "Retain blind end")
            add(recess, f"socket-{i+1:02}", "dark", point, "Recessed socket floor")
        add(pad, "test-block", "enamel", (-154, 0, 392), "Gauge port boss")
        add(nipple, "purge", "steel", (-154, 0, 428), "Vent fitting")
        for hand, factor in (("a", 1), ("b", -1)):
            centre = (factor * 105, 0, 0)
            add(ear, "yoke-" + hand, "enamel", centre, "Twin fork cheek")
            add(liner, "bushing-" + hand, "dark", centre, "Press-fit bearing liner")
            add(keeper, "washer-" + hand, "steel", (factor * 150, 0, 0), "Locking washer", "seat")
            for j in (-1, 1):
                add(gusset, f"gusset-{hand}-{j}", "frame", (factor * 56, j * 131, -353),
                    "Deck stool stiffener", "seat", factor < 0)
                for k in (1, -1):
                    add(bolt, f"stud-{hand}-{j}-{k}", "steel", (factor * 328, j * (247 + k * 115), -340),
                        "Secure mounting plate", "seat")
        add(sole, "sole", "frame", (0, 0, -375), "Spread pin load into deck", "seat")
        add(seat, "pedestal", "frame", (0, 0, 0), "Stationary web between the fork ears", "seat")
        add(pivot, "cross-pin", "steel", (0, 0, 0), "Transfer actuator load to deck", "pin")
        add(cover, "pin-cover", "steel", (0, 0, 163), "Protect grease passage", "pin")
        add(grease, "grease-port", "dark", (0, 0, 163), "Lubricate oscillating pin", "pin")
        for i in range(12):
            phi = math.tau * i / 12
            point = (158 * math.cos(phi), 158 * math.sin(phi), 5405)
            add(bolt, f"ram-bolt-{i+1:02}", "steel", point, "Secure rod guide")


def axes(vec, scale):
    return [round(vec[0] * scale), round(vec[2] * scale), round(-vec[1] * scale)]


def geometry(mesh):
    # Export evaluated Blender corner normals so hex flats and the smooth turned surfaces stay distinct.
    mesh.calc_loop_triangles()
    lookup = {}
    points = []
    triangles = []
    for triangle in mesh.loop_triangles:
        for loop in triangle.loops:
            vertex = mesh.vertices[mesh.loops[loop].vertex_index]
            key = tuple(axes(vertex.co, 10000) + axes(mesh.corner_normals[loop].vector, 1000))
            if key not in lookup:
                lookup[key] = len(lookup)
                points.extend(key)
            triangles.append(lookup[key])
    return points, triangles


def array(values):
    rows = []
    for start in range(0, len(values), 18):
        rows.append("    " + ",".join(map(str, values[start:start + 18])))
    return "[\n" + ",\n".join(rows) + "\n  ]"


def export():
    # Both sides share stock, local positions and functions. The viewer supplies the final pin transform.
    parts = []
    meshes = {}
    for obj in sorted(bpy.data.objects, key=lambda o: o.name):
        if not obj.name.startswith("recovery.port."):
            continue
        name = obj.data.name
        if name not in meshes:
            meshes[name] = geometry(obj.data)
        parts.append([obj.name.split(".")[-1], name, obj["mount"], obj["material"],
                      axes(obj["offset_mm"], 10), bool(obj["flip"]), obj["function"]])
    lines = ["// Rebuild from cad/build_recovery_details.py. XYZ in 0.1 mm, corner normals in 0.001.",
             "export const stock = {"]
    for name, (points, triangles) in meshes.items():
        lines.append(f"  '{name}': [{array(points)}, {array(triangles)}],")
    lines.extend(["};", "export const fittings = ["])
    for part in parts:
        lines.append("  " + json.dumps(part, separators=(",", ":")) + ",")
    lines.append("];")
    MODULE.write_text("\n".join(lines) + "\n")
    OUT.mkdir(parents=True, exist_ok=True)
    bpy.context.preferences.filepaths.save_version = 0
    bpy.ops.wm.save_as_mainfile(filepath=str(OUT / "recovery-details.blend"), compress=True)
    faces = sum(len(meshes[p[1]][1]) // 3 for p in parts)
    print(f"Recovery details: {2 * len(parts)} objects, {len(meshes)} shared meshes, {2 * faces} triangles")


def workshop():
    """Photograph the same removable cylinder horizontally, with the pin out to expose both bores."""
    from mathutils import Matrix

    scene = bpy.context.scene
    rotation = Matrix(((0, 1, 0), (0, 0, 1), (1, 0, 0))).to_4x4()
    bpy.context.view_layer.update()
    for obj in scene.objects:
        if obj['mount'] != 'ram' or not obj.name.startswith('recovery.port.'):
            obj.hide_render = True
            continue
        obj.matrix_world = rotation @ Matrix.Translation((-.72, 0, 0)) @ obj.matrix_world
        # Leave the planar faces and the two bevels sharp. Smooth only the outside of each round end.
        if obj.name.split('.')[-1].startswith('yoke-'):
            for face in obj.data.polygons:
                if abs(face.normal.x) < .015 and face.center.z < 0:
                    face.use_smooth = True
    scene.render.engine = 'CYCLES'
    scene.cycles.use_denoising = False
    scene.cycles.samples = 22
    scene.cycles.max_bounces = 4
    scene.render.resolution_x = 1600
    scene.render.resolution_y = 900
    scene.render.resolution_percentage = 100
    scene.world = bpy.data.worlds.new('Workshop daylight')
    scene.world.color = (.36, .425, .53)
    deck = paint('Shop floor', (.102, .129, .15), .02)
    timber = paint('Packing', (.225, .135, .075), .02)
    for y in (1.33, 3.65):
        bpy.ops.mesh.primitive_cube_add(size=1, location=(0, y, -.22))
        block = bpy.context.object
        block.dimensions = (.77, .19, .132)
        block.data.materials.append(timber)
    bpy.ops.mesh.primitive_plane_add(size=40, location=(0, 0, -.286))
    bpy.context.object.data.materials.append(deck)
    for loc, width, energy in [((-.52, -.15, 2.3), 1.1, 85), ((1.2, 1.2, 1.5), .65, 61)]:
        bpy.ops.object.light_add(type='AREA', location=loc)
        light = bpy.context.object
        light.rotation_euler = (Vector((0, .6, 0)) - light.location).to_track_quat('-Z', 'Y').to_euler()
        light.data.energy = energy
        light.data.shape = 'RECTANGLE'
        light.data.size = width
        light.data.size_y = 3.5
    bpy.ops.object.camera_add(location=(-.645, -.88, .49))
    cam = bpy.context.object
    scene.camera = cam
    cam.data.lens = 42
    cam.rotation_euler = (Vector((0, .247, 0)) - cam.location).to_track_quat('-Z', 'Y').to_euler()
    scene.render.image_settings.file_format = 'JPEG'
    scene.render.image_settings.quality = 94
    scene.render.filepath = str(OUT / 'fork.jpg')
    bpy.ops.render.render(write_still=True)


if __name__ == "__main__":
    bpy.ops.wm.read_factory_settings(use_empty=True)
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from part_catalog import tag_parts
    build()
    tag_parts(bpy.context.scene.objects, 'recovery')
    export()
    if "--bench" in sys.argv:
        workshop()
