"""Fit the CC0 anatomical head excerpt to the existing deck rig.

Source provenance and asset license: cad/assets/crew_head_source.md. No source
code from the upstream application is incorporated. To reproduce the excerpt:
  blender -b --python cad/crew_head.py -- --prepare /path/to/base.obj
"""
from pathlib import Path
import sys

import numpy as np

ASSET = Path(__file__).resolve().parent / 'assets' / 'crew_head_cc0.npz'


def prepare_source(path):
    """Extract only head/neck skin and eyeballs, simplify symmetrically, save data."""
    import bpy
    import bmesh

    points = []
    groups = {}
    group = None
    for line in Path(path).read_text().splitlines():
        if line.startswith('v '):
            points.append([float(x) for x in line.split()[1:4]])
        elif line.startswith('g '):
            group = line[2:].strip()
            groups[group] = []
        elif line.startswith('f '):
            groups[group].append([int(x.split('/')[0]) - 1 for x in line.split()[1:]])
    points = np.asarray(points, float)
    faces = [f for f in groups['body'] if points[f, 1].min() > 5.9]
    used = sorted({v for face in faces for v in face})
    mapping = {old: new for new, old in enumerate(used)}
    mesh = bpy.data.meshes.new('AnatomicalHeadExcerpt')
    mesh.from_pydata(points[used].tolist(), [], [[mapping[v] for v in face] for face in faces])
    mesh.update()
    obj = bpy.data.objects.new('AnatomicalHeadExcerpt', mesh)
    bpy.context.collection.objects.link(obj)
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    tri = obj.modifiers.new('Triangulate', 'TRIANGULATE')
    bpy.ops.object.modifier_apply(modifier=tri.name)
    simplify = obj.modifiers.new('Symmetric reduction', 'DECIMATE')
    simplify.ratio = 2800 / len(obj.data.polygons)
    simplify.use_symmetry = True
    simplify.symmetry_axis = 'X'
    bpy.ops.object.modifier_apply(modifier=simplify.name)
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    boundary = [e for e in bm.edges if e.is_boundary]
    neck_edges = [e for e in boundary if all(v.co.y < 6.2 for v in e.verts)]
    # A collar continuation hides the cut inside the shirt while preserving the
    # original neck loop's shape. Other boundaries (lips/eyes) remain untouched.
    extruded = bmesh.ops.extrude_edge_only(bm, edges=neck_edges)
    for vert in [v for v in extruded['geom'] if isinstance(v, bmesh.types.BMVert)]:
        vert.co.y = 5.11
        vert.co.z += .24
    bmesh.ops.triangulate(bm, faces=list(bm.faces))
    bm.to_mesh(obj.data)
    bm.free()
    p = np.array([v.co[:] for v in obj.data.vertices])
    f = np.array([poly.vertices[:] for poly in obj.data.polygons], np.int32)
    eye_faces = groups['helper-l-eye'] + groups['helper-r-eye']
    eye_used = sorted({v for face in eye_faces for v in face})
    eye_mapping = {old: new for new, old in enumerate(eye_used)}
    eye_triangles = []
    for face in eye_faces:
        for i in range(1, len(face) - 1):
            eye_triangles.append([eye_mapping[face[0]], eye_mapping[face[i]], eye_mapping[face[i + 1]]])
    ASSET.parent.mkdir(exist_ok=True)
    np.savez_compressed(ASSET, points=p, faces=f, eye_points=points[eye_used],
                        eye_faces=np.asarray(eye_triangles, np.int32))
    print('head excerpt', len(f), 'eye shell', len(eye_triangles), 'triangles ->', ASSET)


def fit(points, spec):
    """Uniform physical scale; small character variation leaves anatomy intact."""
    result = points.copy() * .25
    result += [0., 2.5425, -.205]
    # Skull/face variation is restrained; no photograph or identifiable person.
    index = {'lin_cen': 0, 'zhou_kai': 1, 'fang_qing': 2, 'ma_li': 3, 'yeh_li': 4, 'weng_ci': 5}[spec['id']]
    result[:, 0] *= [1.05, 1.00, .96, 1.03, .98, 1.02][index]
    return result


def primitive(kind, points, faces, colors):
    return {'kind': kind, 'rest': points, 'indices': faces.reshape(-1),
            'weights': [{'Head': 1.} for _ in points], 'colors': np.asarray(colors),
            'uv': np.column_stack((points[:, 0], points[:, 1]))}


def build_head(spec):
    source = np.load(ASSET)
    raw = source['points']
    points = fit(raw, spec)
    colors = np.ones((len(points), 4))
    # Lips are softly coloured; nostrils and the oral seam receive restrained
    # occlusion. Natural geometry, rather than painted white eyes, carries form.
    lip = (raw[:, 1] > 6.59) & (raw[:, 1] < 6.82) & (np.abs(raw[:, 0]) < .31) & (raw[:, 2] > 1.45)
    colors[lip, :3] = [1.02, .77, .72]
    # Subtle eyebrows and short hair are vertex tints on the anatomical surface.
    brow = (raw[:, 1] > 7.49) & (raw[:, 1] < 7.60) & (np.abs(raw[:, 0]) > .13)
    brow &= (np.abs(raw[:, 0]) < .55) & (raw[:, 2] > 1.30)
    colors[brow, :3] = [.20, .19, .17]
    hairline = (raw[:, 1] > 7.94) | ((raw[:, 2] < .4) & (raw[:, 1] > 7.12))
    hairline |= (np.abs(raw[:, 0]) > .63) & (raw[:, 1] > 7.40) & (raw[:, 2] < 1.02)
    hair = np.asarray(spec['hair']) / np.asarray(spec['skin'])
    colors[hairline, :3] = np.clip(hair, .025, 1.)
    # Eye helper spheres already fit the eyelid openings in the anatomical mesh.
    eye_raw = source['eye_points']
    eye_points = fit(eye_raw, spec)
    eye_colors = np.ones((len(eye_points), 4))
    eye_colors[:, :3] = [.18, .16, .14]
    eyes = primitive('Eyes', eye_points, source['eye_faces'], eye_colors)
    # Two curved iris disks sit on the anterior eye surface. Their dark colour
    # is restrained, with no oversized painted sclera or specular white spots.
    # The helper radius is 0.14955; 0.154 keeps the iris above the white shell.
    iris_points = []
    iris_faces = []
    iris_colors = []
    for side in (-1, 1):
        centre = np.array([side * .30777, 7.28414, 1.24536])
        offset = len(iris_points)
        iris_points.append(centre + [0., 0., .154])
        iris_colors.append([.022, .016, .012, 1.])
        for radius, color in ((.030, [.025, .018, .013, 1.]), (.068, [.075, .045, .025, 1.])):
            for angle in np.linspace(0, 2 * np.pi, 20, endpoint=False):
                iris_points.append(centre + [radius * np.cos(angle), radius * np.sin(angle),
                                            np.sqrt(.154 ** 2 - radius ** 2)])
                iris_colors.append(color)
        for i in range(20):
            nxt = (i + 1) % 20
            iris_faces.append([offset, offset + 1 + i, offset + 1 + nxt])
            a, b = offset + 1 + i, offset + 1 + nxt
            c, d = offset + 21 + i, offset + 21 + nxt
            iris_faces.extend(([a, c, d], [a, d, b]))
    iris = primitive('Eyes', fit(np.asarray(iris_points), spec), np.asarray(iris_faces), iris_colors)
    # One Eyes primitive keeps the existing material count.
    count = len(eyes['rest'])
    eyes['rest'] = np.vstack([eyes['rest'], iris['rest']])
    eyes['indices'] = np.concatenate([eyes['indices'], iris['indices'] + count])
    eyes['colors'] = np.vstack([eyes['colors'], iris['colors']])
    eyes['uv'] = np.vstack([eyes['uv'], iris['uv']])
    eyes['weights'] += iris['weights']
    skin = primitive('Skin', points, source['faces'], colors)
    for i, point in enumerate(points):
        y, z = point[1], point[2]
        if y >= 4.18 or (y >= 4.03 and z >= .06):
            continue
        if y < 4.03:
            blend = float(np.clip((y - 3.82) / .21, 0, 1))
            blend = blend * blend * (3 - 2 * blend)
            skin['weights'][i] = {'Torso': 1 - blend, 'Neck': blend}
        else:
            blend = float(np.clip((y - 4.03) / .15, 0, 1))
            blend = blend * blend * (3 - 2 * blend)
            skin['weights'][i] = {'Neck': 1 - blend, 'Head': blend}
    return [skin, eyes]


if __name__ == '__main__':
    args = sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else sys.argv[1:]
    if len(args) == 2 and args[0] == '--prepare':
        prepare_source(args[1])
    else:
        raise SystemExit('use --prepare /path/to/CC0/base.obj inside Blender')
