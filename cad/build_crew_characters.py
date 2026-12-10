"""Build one GLB per deck character from the CC0 dressed worker.

    python cad/build_crew_characters.py [--plain worker_plain.glb]

The source is simulator/viewer/models/worker.glb: Quaternius "Animated Men" (CC0), already dressed by
cad/build_deck_crew.py. Meshopt is decompressed with gltf-transform (MIT, build-time only). Each output keeps
the animation skeleton, but rebuilds hands and PPE with new weights and fitted topology. Garment
silhouettes are subdivided and smooth shaded. The anatomical CC0 head excerpt in cad/assets is fitted
by crew_head.py; faces use restrained vertex colors, not photographs.
Clips stay on worker.glb; the viewer retargets them by bone name. The original 512² cloth normal is shared
by the cast; other maps reuse the worker materials.

Outputs simulator/viewer/models/crew/<id>.glb. LOD0 stays at or under 25_000 triangles; no image is embedded.
"""
import argparse
import json
import struct
import subprocess
import tempfile
from pathlib import Path

import numpy as np

from crew_head import build_head
from crew_ppe import build_ppe, ponytail
from crew_surface import cloth_wrinkle_normal, garment_uv, make_gloves, refine_surface, smooth_normals

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'simulator' / 'viewer' / 'models' / 'worker.glb'
OUT_DIR = ROOT / 'simulator' / 'viewer' / 'models' / 'crew'
GLTF_TRANSFORM = '@gltf-transform/cli@4.5.1'
MAX_TRIS = 25_000
HEAD_JOINT = 'Head'

# Linear base colors. Clothing follows the story bible: deck crew in coveralls and high-visibility PPE,
# the supervisor in a white hat, the tender in tan cable gloves, the pilot in a darker suit, and the two
# clients in visitor clothes rather than a full deck coverall. No logos.
CREW = (
    {
        'id': 'lin_cen', 'name': '林岑', 'shoulder': 1.07, 'hip': 1.03, 'waist': 1.04, 'chest': 0.006,
        'head': 1.0, 'ponytail': 0.0, 'grey_hair': True,
        'skin': (0.30, 0.20, 0.15), 'hair': (0.42, 0.41, 0.38),
        'shirt': (0.10, 0.15, 0.22), 'pants': (0.07, 0.09, 0.12),
        'gloves': (0.11, 0.11, 0.12), 'vest': (0.92, 0.36, 0.05), 'helmet': (0.93, 0.93, 0.90),
        'boots': (0.04, 0.04, 0.045), 'tape': (0.80, 0.82, 0.84), 'vest_tape': (0.84, 0.85, 0.86),
    },
    {
        'id': 'zhou_kai', 'name': '周楷', 'shoulder': 0.96, 'hip': 0.96, 'waist': 0.94, 'chest': 0.0,
        'head': 1.0, 'ponytail': 0.0, 'grey_hair': False,
        'skin': (0.36, 0.24, 0.18), 'hair': (0.045, 0.040, 0.036),
        'shirt': (0.28, 0.31, 0.34), 'pants': (0.16, 0.17, 0.18),
        'gloves': (0.55, 0.38, 0.18), 'vest': (0.86, 0.68, 0.08), 'helmet': (0.90, 0.90, 0.86),
        'boots': (0.05, 0.05, 0.05), 'tape': (0.80, 0.82, 0.84), 'vest_tape': (0.84, 0.85, 0.86),
    },
    {
        'id': 'fang_qing', 'name': '方晴', 'shoulder': 0.84, 'hip': 1.12, 'waist': 0.84, 'chest': 0.028,
        'head': 0.98, 'ponytail': 0.24, 'grey_hair': False,
        'skin': (0.35, 0.23, 0.17), 'hair': (0.040, 0.032, 0.028),
        'shirt': (0.12, 0.18, 0.28), 'pants': (0.08, 0.11, 0.16),
        'gloves': (0.08, 0.08, 0.09), 'vest': (0.95, 0.42, 0.08), 'helmet': (0.90, 0.74, 0.08),
        'boots': (0.04, 0.04, 0.045), 'tape': (0.80, 0.82, 0.84), 'vest_tape': (0.84, 0.85, 0.86),
    },
    {
        'id': 'ma_li', 'name': '馬力', 'shoulder': 1.03, 'hip': 1.01, 'waist': 1.02, 'chest': 0.004,
        'head': 1.0, 'ponytail': 0.0, 'grey_hair': False,
        'skin': (0.32, 0.21, 0.16), 'hair': (0.10, 0.062, 0.038),
        'shirt': (0.08, 0.14, 0.26), 'pants': (0.07, 0.09, 0.13),
        'gloves': (0.16, 0.11, 0.08), 'vest': (0.55, 0.16, 0.10), 'helmet': (0.18, 0.22, 0.28),
        'boots': (0.04, 0.04, 0.045), 'tape': (0.80, 0.82, 0.84), 'vest_tape': (0.84, 0.85, 0.86),
    },
    {
        'id': 'yeh_li', 'name': '葉理', 'shoulder': 0.86, 'hip': 1.08, 'waist': 0.86, 'chest': 0.020,
        'head': 0.98, 'ponytail': 0.16, 'grey_hair': False,
        'skin': (0.38, 0.26, 0.20), 'hair': (0.055, 0.042, 0.034),
        'shirt': (0.32, 0.36, 0.40), 'pants': (0.14, 0.15, 0.17),
        'gloves': (0.38, 0.26, 0.20), 'vest': (0.95, 0.45, 0.10), 'helmet': (0.94, 0.94, 0.92),
        'boots': (0.10, 0.10, 0.11), 'tape': (0.32, 0.36, 0.40), 'vest_tape': (0.95, 0.45, 0.10),
    },
    {
        'id': 'weng_ci', 'name': '翁慈', 'shoulder': 0.88, 'hip': 1.10, 'waist': 0.88, 'chest': 0.016,
        'head': 0.99, 'ponytail': 0.14, 'grey_hair': False,
        'skin': (0.34, 0.22, 0.16), 'hair': (0.16, 0.13, 0.11),
        'shirt': (0.16, 0.26, 0.24), 'pants': (0.12, 0.16, 0.14),
        'gloves': (0.34, 0.34, 0.30), 'vest': (0.78, 0.62, 0.10), 'helmet': (0.62, 0.58, 0.42),
        'boots': (0.10, 0.12, 0.08), 'tape': (0.16, 0.26, 0.24), 'vest_tape': (0.78, 0.62, 0.10),
    },
)


def decompress(source, plain):
    """Meshopt GLB to a plain GLB. gltf-transform is a build tool, not a runtime dependency."""
    if plain is not None and Path(plain).is_file():
        return Path(plain)
    out = Path(tempfile.mkdtemp()) / 'worker_plain.glb'
    subprocess.run(
        ['npx', '--yes', GLTF_TRANSFORM, 'copy', str(source), str(out)],
        check=True,
    )
    return out


def load_glb(path):
    data = Path(path).read_bytes()
    length = struct.unpack_from('<I', data, 12)[0]
    doc = json.loads(data[20:20 + length])
    bin_off = 20 + length
    bin_len = struct.unpack_from('<I', data, bin_off)[0]
    blob = data[bin_off + 8:bin_off + 8 + bin_len]
    return doc, blob


def read_acc(doc, blob, index):
    acc = doc['accessors'][index]
    if acc.get('sparse'):
        raise ValueError('sparse accessors are not supported')
    view = doc['bufferViews'][acc['bufferView']]
    start = view.get('byteOffset', 0) + acc.get('byteOffset', 0)
    components = {'SCALAR': 1, 'VEC2': 2, 'VEC3': 3, 'VEC4': 4, 'MAT4': 16}[acc['type']]
    dtype = {5120: np.int8, 5121: np.uint8, 5122: np.int16, 5123: np.uint16,
             5125: np.uint32, 5126: np.float32}[acc['componentType']]
    count = acc['count']
    stride = view.get('byteStride', dtype().itemsize * components)
    item = dtype().itemsize * components
    out = np.empty((count, components), dtype)
    for row in range(count):
        out[row] = np.frombuffer(blob[start + row * stride:start + row * stride + item], dtype=dtype)
    if acc.get('normalized'):
        info = np.iinfo(dtype)
        out = out.astype(np.float64) / info.max
        if np.issubdtype(dtype, np.signedinteger):
            out = np.clip(out, -1.0, 1.0)
    else:
        out = out.astype(np.float64)
    return out


def node_parent(nodes):
    parent = {}
    for index, node in enumerate(nodes):
        for child in node.get('children', ()):
            parent[child] = index
    return parent


def local_matrix(node):
    if 'matrix' in node:
        return np.array(node['matrix'], np.float64).reshape(4, 4).T
    matrix = np.eye(4)
    rotation = node.get('rotation', (0, 0, 0, 1))
    scale = node.get('scale', (1, 1, 1))
    x, y, z, w = rotation
    matrix[:3, :3] = np.array([
        [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
        [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
        [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)],
    ], np.float64)
    matrix[:3, 0] *= scale[0]
    matrix[:3, 1] *= scale[1]
    matrix[:3, 2] *= scale[2]
    matrix[:3, 3] = node.get('translation', (0, 0, 0))
    return matrix


def world_matrices(nodes):
    parent = node_parent(nodes)
    world = [None] * len(nodes)

    def resolve(index):
        if world[index] is None:
            matrix = local_matrix(nodes[index])
            above = parent.get(index)
            world[index] = matrix if above is None else resolve(above) @ matrix
        return world[index]

    for index in range(len(nodes)):
        resolve(index)
    return world


def skin_joints(doc, blob, nodes):
    """Per-skin joint palette: list of 4x4 joint matrices (world * inverse bind)."""
    world = world_matrices(nodes)
    palettes = []
    names = []
    for skin in doc['skins']:
        inverse = read_acc(doc, blob, skin['inverseBindMatrices']).reshape(-1, 4, 4)
        inverse = np.transpose(inverse, (0, 2, 1))
        joints = skin['joints']
        palette = np.stack([world[joints[i]] @ inverse[i] for i in range(len(joints))])
        palettes.append(palette)
        names.append([nodes[joint].get('name') for joint in joints])
    return palettes, names


def skin_rest(positions, joints, weights, palette):
    rest = np.zeros((len(positions), 3))
    point = np.concatenate([positions, np.ones((len(positions), 1))], axis=1)
    for slot in range(4):
        weight = weights[:, slot][:, None]
        if not np.any(weight):
            continue
        mixed = palette[joints[:, slot].astype(np.int32)]
        rest += weight * np.einsum('nij,nj->ni', mixed, point)[:, :3]
    return rest


def blend_matrices(joints, weights, palette):
    count = len(joints)
    mixed = np.zeros((count, 4, 4))
    for slot in range(4):
        weight = weights[:, slot]
        if not np.any(weight):
            continue
        mixed += weight[:, None, None] * palette[joints[:, slot].astype(np.int32)]
    return mixed


def dominant_joint(joints, weights):
    return joints[np.arange(len(joints)), np.argmax(weights, axis=1)].astype(np.int32)


def deform_rest(rest, joint_names, spec, head_center):
    """Fit in source units (4.84 units per adult), with continuous transitions across garment seams."""
    out = rest.copy()
    y = rest[:, 1]
    x = rest[:, 0]
    # Torso width transitions into the arm; the wrist anchors remain at the existing rig's palms.
    shoulder = np.clip((y - 2.9) / .8, 0, 1) * np.clip((2.05 - np.abs(x)) / 1.4, 0, 1)
    waist = np.exp(-((y - 2.85) / .42) ** 2) * np.clip((.9 - np.abs(x)) / .4, 0, 1)
    hip = np.exp(-((y - 2.1) / .48) ** 2)
    factor = 1 + shoulder * (spec['shoulder'] - 1) + waist * (spec['waist'] - 1) + hip * (spec['hip'] - 1)
    body = ~np.isin(joint_names, ('Head', 'Neck'))
    out[body, 0] *= factor[body]
    chest = body & (y > 3.0) & (y < 3.8) & (rest[:, 2] > .04) & (np.abs(x) < .5)
    out[chest, 2] += spec['chest'] * 2.76
    head = joint_names == HEAD_JOINT
    if head_center is not None:
        out[head] = head_center + (out[head] - head_center) * spec['head']
    return out


def face_colors(kind, rest, joint_names, spec, eye_guide):
    """Quiet mid-distance face values: recessed almond eyes, no white discs or painted smile."""
    color = np.ones((len(rest), 4), np.float64)
    if kind == 'Eyes':
        color[:] = (.035, .030, .025, 1)
        head = joint_names == HEAD_JOINT
        skin = np.array(spec['skin'])
        color[head, :3] = skin * .96
        if eye_guide is None:
            return color
        for side in (1, -1):
            guide = eye_guide.get(side)
            if guide is None:
                continue
            pick = head & (np.sign(rest[:, 0] - eye_guide['mid']) == side)
            dx = rest[:, 0] - guide['center'][0]
            dy = rest[:, 1] - guide['center'][1]
            front = rest[:, 2] > guide['front_z'] - .004
            aperture = (dx / .026) ** 2 + (dy / .008) ** 2
            iris = (dx / .010) ** 2 + (dy / .010) ** 2
            sclera = pick & front & (aperture < 1.0)
            color[sclera] = (.34, .30, .26, 1)
            color[sclera & (iris < 1)] = (.055, .038, .025, 1)
            pupil = pick & front & (aperture < 1) & (dx * dx + dy * dy < .004 ** 2)
            color[pupil] = (.018, .015, .012, 1)
        return color
    if kind == 'Skin':
        # Mild warm cheek variation in linear color; surface relief carries lips and brows.
        cheek = np.exp(-((np.abs(rest[:, 0]) - .13) / .07) ** 2 - ((rest[:, 1] - 4.29) / .09) ** 2)
        cheek *= np.clip((rest[:, 2] - .08) / .1, 0, 1)
        color[:, 1] -= .05 * cheek
        color[:, 2] -= .06 * cheek
    if kind == 'Hair' and spec['grey_hair']:
        tone = .76 + .16 * np.sin(rest[:, 0] * 55 + rest[:, 1] * 40)
        color[:, :3] = tone[:, None]
    return color


def eye_guide_from(rest, joint_names):
    head = joint_names == HEAD_JOINT
    if not np.any(head):
        return None
    pts = rest[head]
    mid = float(np.median(pts[:, 0]))
    guide = {'mid': mid, 'eye_y': float(np.percentile(pts[:, 1], 72)),
             'face_z': float(np.percentile(pts[:, 2], 60))}
    for side, sign in ((1, 1), (-1, -1)):
        pick = head & (np.sign(rest[:, 0] - mid) == sign)
        if not np.any(pick):
            continue
        group = rest[pick]
        front_z = float(np.percentile(group[:, 2], 82))
        front = group[group[:, 2] >= front_z]
        center = front.mean(axis=0)
        radial = np.hypot(front[:, 0] - center[0], front[:, 1] - center[1])
        white = float(np.percentile(radial, 40)) * 0.55
        guide[side] = {
            'center': center,
            'front_z': front_z - 0.002,
            'white': max(white, 0.004),
            'iris': max(white * 0.58, 0.0024),
            'pupil': max(white * 0.26, 0.0012),
        }
    return guide



class Bin:
    def __init__(self):
        self.data = bytearray()
        self.views = []
        self.accessors = []

    def pad(self):
        while len(self.data) % 4:
            self.data.append(0)

    def view(self, array, dtype):
        self.pad()
        raw = np.ascontiguousarray(array, dtype=dtype).tobytes()
        offset = len(self.data)
        self.data += raw
        self.views.append({'buffer': 0, 'byteOffset': offset, 'byteLength': len(raw)})
        return len(self.views) - 1

    def accessor(self, array, gl_type, component, normalized=False):
        dtype = {5121: np.uint8, 5123: np.uint16, 5125: np.uint32, 5126: np.float32}[component]
        flat = array.reshape(len(array), -1) if array.ndim == 1 else array
        view = self.view(flat, dtype)
        acc = {
            'bufferView': view,
            'componentType': component,
            'count': int(len(array)),
            'type': gl_type,
        }
        if normalized:
            acc['normalized'] = True
        values = flat.astype(np.float64)
        acc['min'] = values.min(axis=0).tolist()
        acc['max'] = values.max(axis=0).tolist()
        self.accessors.append(acc)
        return len(self.accessors) - 1


def material(name, color, rough, metal, double=False):
    entry = {
        'name': name,
        'pbrMetallicRoughness': {
            'baseColorFactor': [float(c) for c in color] + [1.0],
            'metallicFactor': float(metal),
            'roughnessFactor': float(rough),
        },
    }
    if double:
        entry['doubleSided'] = True
    return entry


def build_materials(spec):
    return [
        material('Skin', spec['skin'], 0.62, 0.0, double=True),
        material('Eyes', (1, 1, 1), 0.72, 0.0, double=True),
        material('Hair', spec['hair'], 0.72, 0.0, double=True),
        material('Shirt', spec['shirt'], 1.0, 0.0),
        material('Pants', spec['pants'], 1.0, 0.0),
        material('Boots', spec['boots'], 0.7, 0.0),
        material('Gloves', spec['gloves'], 0.85, 0.0),
        material('Tape', spec['tape'], 0.35, 0.2),
        material('Helmet', spec['helmet'], 0.4, 0.0),
        material('HatBand', (0.08, 0.08, 0.09), 0.7, 0.0),
        material('Vest', spec['vest'], 0.75, 0.0),
        material('VestTape', spec['vest_tape'], 0.32, 0.25),
    ]


KIND_BY_SOURCE = ('Skin', 'Eyes', 'Hair', 'Shirt', 'Shirt', 'Boots', 'Gloves', 'Tape')


def pack_character(doc, blob, palettes, name_lists, spec):
    """Author new PPE and hands in rest space, then solve back into each skin's bind space."""
    source_mesh = doc['meshes'][0]
    skin_prim = source_mesh['primitives'][0]
    attributes = skin_prim['attributes']
    skin_joints_array = read_acc(doc, blob, attributes['JOINTS_0'])
    skin_weights = read_acc(doc, blob, attributes['WEIGHTS_0'])
    skin_names = np.array(name_lists[0], dtype=object)[dominant_joint(skin_joints_array, skin_weights)]
    skin_pose = skin_rest(read_acc(doc, blob, attributes['POSITION']), skin_joints_array, skin_weights, palettes[0])
    head_center = skin_pose[skin_names == HEAD_JOINT].mean(axis=0)
    anatomical_head = {part['kind']: part for part in build_head(spec)}
    head_points = anatomical_head['Skin']['rest']
    world = world_matrices(doc['nodes'])
    bone_positions = {node.get('name'): world[i][:3, 3] for i, node in enumerate(doc['nodes'])}
    bin_data = Bin()
    triangles = 0
    max_error = 0.0
    kinds = ('Skin', 'Eyes', 'Hair', 'Shirt', 'Pants', 'Boots', 'Gloves', 'Tape',
             'Helmet', 'HatBand', 'Vest', 'VestTape')
    eye_guide = None

    def emit(kind, rest, indices, joints, weights, palette, uv=None, colors=None):
        nonlocal triangles, max_error, eye_guide
        mixed = blend_matrices(joints, weights, palette)
        point = np.column_stack((rest, np.ones(len(rest))))
        updated = np.linalg.solve(mixed, point[..., None])[:, :3, 0]
        error = np.linalg.norm(skin_rest(updated, joints, weights, palette) - rest, axis=1).max()
        max_error = max(max_error, float(error))
        normals = smooth_normals(updated, indices)
        rest_normal = smooth_normals(rest, indices)
        if uv is None:
            uv = garment_uv(rest, rest_normal)
        named = np.array(name_lists[0], dtype=object)[dominant_joint(joints, weights)]
        if kind == 'Eyes':
            eye_guide = eye_guide_from(rest, named)
        if colors is None:
            colors = face_colors(kind, rest, named, spec, eye_guide)
        attributes = {
            'POSITION': bin_data.accessor(updated, 'VEC3', 5126),
            'NORMAL': bin_data.accessor(normals, 'VEC3', 5126),
            'TEXCOORD_0': bin_data.accessor(uv, 'VEC2', 5126),
            'JOINTS_0': bin_data.accessor(joints, 'VEC4', 5121),
            'WEIGHTS_0': bin_data.accessor(weights, 'VEC4', 5126),
        }
        if kind in ('Skin', 'Eyes', 'Hair', 'Vest', 'VestTape', 'HatBand', 'Helmet'):
            attributes['COLOR_0'] = bin_data.accessor(
                (np.clip(colors, 0, 1) * 255 + .5).astype(np.uint8), 'VEC4', 5121, normalized=True)
        triangles += len(indices) // 3
        return {'attributes': attributes,
                'indices': bin_data.accessor(indices.astype(np.uint32), 'SCALAR', 5125),
                'material': kinds.index(kind), 'mode': 4}

    def named_weights(part, names):
        joints = np.zeros((len(part['rest']), 4), dtype=np.uint8)
        weights = np.zeros((len(part['rest']), 4))
        for row, influences in enumerate(part['weights']):
            for slot, (bone, weight) in enumerate(influences.items()):
                joints[row, slot] = names.index(bone)
                weights[row, slot] = weight
        return joints, weights

    def authored(part, palette, names):
        joints, weights = named_weights(part, names)
        return emit(part['kind'], part['rest'], part['indices'], joints, weights, palette,
                    part.get('uv'), part.get('colors'))

    body = []
    body_kinds = ('Skin', 'Eyes', 'Hair', 'Shirt', 'Pants', 'Boots', 'Gloves', 'Tape')
    for prim, kind in zip(source_mesh['primitives'], body_kinds):
        if kind == 'Hair':
            if spec['ponytail'] > 0:
                body.append(authored(ponytail(spec, head_points), palettes[0], name_lists[0]))
            continue
        if kind == 'Gloves':
            body.append(authored(make_gloves(bone_positions), palettes[0], name_lists[0]))
            continue
        a = prim['attributes']
        joints = read_acc(doc, blob, a['JOINTS_0'])
        weights = read_acc(doc, blob, a['WEIGHTS_0'])
        indices = read_acc(doc, blob, prim['indices']).astype(np.int32).reshape(-1)
        rest = skin_rest(read_acc(doc, blob, a['POSITION']), joints, weights, palettes[0])
        if kind in ('Skin', 'Eyes'):
            faces = indices.reshape(-1, 3)
            centre = rest[faces].mean(axis=1)
            old_head = (centre[:, 1] > 3.9) & (np.abs(centre[:, 0]) < .6)
            faces = faces[~old_head]
            used, inverse = np.unique(faces.reshape(-1), return_inverse=True)
            rest, joints, weights = rest[used], joints[used], weights[used]
            indices = inverse
        named = np.array(name_lists[0], dtype=object)[dominant_joint(joints, weights)]
        rest = deform_rest(rest, named, spec, head_center)
        if kind == 'Hair':
            crown = rest[:, 1] > 4.4
            rest[crown, 1] = 4.4 + (rest[crown, 1] - 4.4) * .75
        if kind == 'Boots':
            rim = rest[:, 1] > .63
            rest[rim, 1] = .69
        if kind == 'Eyes':
            head = named == HEAD_JOINT
            rest[head, 2] -= .009
        rest, joints, weights, indices = refine_surface(rest, joints, weights, indices, kind in ('Shirt', 'Pants'))
        colors = None
        if kind in anatomical_head:
            part = anatomical_head[kind]
            extra_joints, extra_weights = named_weights(part, name_lists[0])
            named = np.array(name_lists[0], dtype=object)[dominant_joint(joints, weights)]
            colors = face_colors(kind, rest, named, spec, None)
            colors = np.vstack((colors, part['colors']))
            indices = np.concatenate((indices, part['indices'] + len(rest)))
            rest = np.vstack((rest, part['rest']))
            joints = np.vstack((joints, extra_joints))
            weights = np.vstack((weights, extra_weights))
        body.append(emit(kind, rest, indices, joints, weights, palettes[0], colors=colors))
    hat = [authored(part, palettes[1], name_lists[1]) for part in build_ppe('helmet', spec, head_points)]
    vest = [authored(part, palettes[2], name_lists[2]) for part in build_ppe('vest', spec)]
    skins = []
    for skin in doc['skins']:
        skins.append({'joints': list(skin['joints']),
                      'inverseBindMatrices': bin_data.accessor(
                          read_acc(doc, blob, skin['inverseBindMatrices']), 'MAT4', 5126)})
    materials = build_materials(spec)
    for item in materials:
        if item['name'] in ('Shirt', 'Pants', 'Gloves', 'Vest'):
            item['normalTexture'] = {'index': 0, 'scale': .3}
    scene = {'name': spec['id'], 'nodes': list(doc['scenes'][0]['nodes']),
             'extras': {'character': spec['id'], 'lod0Triangles': triangles,
                        'generator': 'cad/build_crew_characters.py', 'sourceUnitsPerAdult': 4.84,
                        'vestWeights': ['Abdomen', 'Torso'], 'separateDigitsPerHand': 5}}
    out = {
        'asset': {'version': '2.0', 'generator': 'cad/build_crew_characters.py'},
        'scene': 0, 'scenes': [scene], 'nodes': json.loads(json.dumps(doc['nodes'])),
        'skins': skins,
        'meshes': [{'name': 'CrewBody', 'primitives': body}, {'name': 'HardHat', 'primitives': hat},
                   {'name': 'LifeVest', 'primitives': vest}],
        'materials': materials,
        'images': [{'uri': 'cloth-normal.png'}],
        'textures': [{'sampler': 0, 'source': 0}],
        'samplers': [{'magFilter': 9729, 'minFilter': 9987, 'wrapS': 10497, 'wrapT': 10497}],
        'accessors': bin_data.accessors, 'bufferViews': bin_data.views,
        'buffers': [{'byteLength': len(bin_data.data)}],
    }
    return out, bytes(bin_data.data), triangles, max_error


def write_glb(path, doc, blob):
    text = json.dumps(doc, separators=(',', ':')).encode('utf-8')
    while len(text) % 4:
        text += b' '
    binary = blob
    while len(binary) % 4:
        binary += b'\x00'
    total = 12 + 8 + len(text) + 8 + len(binary)
    out = bytearray()
    out += struct.pack('<4sII', b'glTF', 2, total)
    out += struct.pack('<I4s', len(text), b'JSON')
    out += text
    out += struct.pack('<I4s', len(binary), b'BIN\x00')
    out += binary
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(out)


def compress(path):
    staged = path.with_suffix('.plain.glb')
    path.replace(staged)
    subprocess.run(
        ['npx', '--yes', GLTF_TRANSFORM, 'meshopt', str(staged), str(path), '--level', 'medium'],
        check=True,
    )
    staged.unlink()


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--plain', type=Path, default=None, help='already-decompressed worker GLB')
    parser.add_argument('--no-compress', action='store_true',
                        help='compatibility flag; inspectable raw GLBs are now the default')
    parser.add_argument('--compress', action='store_true', help='optionally meshopt-compress the output')
    args = parser.parse_args()
    plain = decompress(SOURCE, args.plain)
    doc, blob = load_glb(plain)
    palettes, name_lists = skin_joints(doc, blob, doc['nodes'])
    if any(names != name_lists[0] for names in name_lists):
        raise SystemExit('skin joint order differs between meshes; refusing to retarget')
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    cloth_wrinkle_normal(OUT_DIR / 'cloth-normal.png')
    for spec in CREW:
        out_doc, out_blob, triangles, error = pack_character(doc, blob, palettes, name_lists, spec)
        if triangles > MAX_TRIS:
            raise SystemExit(f"{spec['id']}: {triangles} triangles exceeds {MAX_TRIS}")
        path = OUT_DIR / f"{spec['id']}.glb"
        write_glb(path, out_doc, out_blob)
        if args.compress and not args.no_compress:
            compress(path)
        print(f"{spec['id']}: {triangles} triangles, skin error {error * 1000:.2f} mm, "
              f"{path.stat().st_size / 1024:.0f} KiB")


if __name__ == '__main__':
    main()
