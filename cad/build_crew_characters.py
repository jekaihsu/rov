"""Build one GLB per deck character from the CC0 dressed worker.

    python cad/build_crew_characters.py [--plain worker_plain.glb]

The source is simulator/viewer/models/worker.glb: Quaternius "Animated Men" (CC0), already dressed by
cad/build_deck_crew.py. Meshopt is decompressed with gltf-transform (MIT, build-time only). Each output keeps
that skeleton and those skin weights, then differs by body width, hair, a painted face (vertex colors, not a
photograph) and clothing colors. Clips stay on worker.glb; the viewer retargets them by bone name. Textures
are not copied, so four people on deck share the one worker map set.

Outputs simulator/viewer/models/crew/<id>.glb. LOD0 stays at or under 15_000 triangles; no image is embedded.
"""
import argparse
import json
import shutil
import struct
import subprocess
import tempfile
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'simulator' / 'viewer' / 'models' / 'worker.glb'
OUT_DIR = ROOT / 'simulator' / 'viewer' / 'models' / 'crew'
GLTF_TRANSFORM = '@gltf-transform/cli@4.5.1'
MAX_TRIS = 15_000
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
    """Widen or narrow the body in rest pose. Head scale includes the hard hat, which shares the head bone."""
    out = rest.copy()
    y = rest[:, 1]
    x = rest[:, 0]
    z = rest[:, 2]
    shoulder = np.isin(joint_names, ('Shoulder.L', 'Shoulder.R', 'UpperArm.L', 'UpperArm.R'))
    torso_top = (joint_names == 'Torso') & (y > 1.32)
    hip = np.isin(joint_names, ('Hips', 'UpperLeg.L', 'UpperLeg.R')) & (y > 0.65) & (y < 1.22)
    waist = (joint_names == 'Abdomen') & (y > 0.9) & (y < 1.32)
    chest = (joint_names == 'Torso') & (z > 0.01) & (y > 1.15) & (y < 1.52)
    head = joint_names == HEAD_JOINT
    scale_x = np.ones(len(rest))
    scale_x[shoulder] = spec['shoulder']
    blend = np.clip((y - 1.32) / 0.28, 0.0, 1.0)
    scale_x[torso_top] = 1.0 + (spec['shoulder'] - 1.0) * blend[torso_top]
    scale_x[hip] = spec['hip']
    scale_x[waist] = spec['waist']
    out[:, 0] = x * scale_x
    out[chest, 2] = z[chest] + spec['chest']
    if spec['head'] != 1.0 and head_center is not None:
        center = head_center
        out[head] = center + (out[head] - center) * spec['head']
    return out


def face_colors(kind, rest, joint_names, spec, eye_guide):
    """Vertex colors so eyes, brows and a mouth read at a few metres. Not a photograph."""
    count = len(rest)
    color = np.ones((count, 4), np.float64)
    if kind == 'Eyes':
        # Stray eye-material verts on the boots stay dark. The face uses the skin tone so the
        # socket is not a black mask with two white disks.
        color[:] = (0.03, 0.025, 0.02, 1)
        head = joint_names == HEAD_JOINT
        skin = spec['skin']
        if np.any(head):
            color[head] = (skin[0] * 0.72, skin[1] * 0.72, skin[2] * 0.72, 1)
        if eye_guide is None or not np.any(head):
            return color
        for side in (1, -1):
            guide = eye_guide.get(side)
            if guide is None:
                continue
            pick = head & (np.sign(rest[:, 0] - eye_guide['mid']) == side)
            if not np.any(pick):
                continue
            radial = np.hypot(rest[:, 0] - guide['center'][0], rest[:, 1] - guide['center'][1])
            front = rest[:, 2] > guide['front_z']
            pupil = pick & front & (radial < guide['pupil'])
            iris = pick & front & (radial < guide['iris']) & ~pupil
            white = pick & front & (radial < guide['white']) & ~iris & ~pupil
            lid = pick & (radial < guide['white'] * 1.7) & ~pupil & ~iris & ~white
            color[white] = (0.80, 0.74, 0.68, 1)
            color[iris] = (0.16, 0.09, 0.05, 1)
            color[pupil] = (0.03, 0.02, 0.018, 1)
            color[lid] = (skin[0] * 0.58, skin[1] * 0.58, skin[2] * 0.58, 1)
        return color
    if kind == 'Skin':
        head = joint_names == HEAD_JOINT
        if eye_guide is None:
            return color
        center_y = eye_guide['eye_y']
        front = rest[:, 2] > eye_guide['face_z']
        brow = head & front & (np.abs(rest[:, 0]) < 0.07) & (rest[:, 1] > center_y + 0.012) & (
            rest[:, 1] < center_y + 0.045)
        mouth = head & front & (np.abs(rest[:, 0]) < 0.028) & (rest[:, 1] < center_y - 0.045) & (
            rest[:, 1] > center_y - 0.085)
        skin = spec['skin']
        color[brow] = (skin[0] * 0.42, skin[1] * 0.38, skin[2] * 0.34, 1)
        color[mouth] = (min(skin[0] * 1.25, 0.52), skin[1] * 0.78, skin[2] * 0.72, 1)
        return color
    if kind == 'Hair' and spec['grey_hair']:
        wave = np.sin(rest[:, 0] * 55.0 + rest[:, 1] * 40.0)
        tone = 0.55 + 0.45 * (0.5 + 0.5 * wave)
        color[:, 0] = tone
        color[:, 1] = tone
        color[:, 2] = tone * 0.97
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


def recompute_normals(positions, indices):
    normal = np.zeros_like(positions)
    tris = indices.reshape(-1, 3)
    a = positions[tris[:, 0]]
    b = positions[tris[:, 1]]
    c = positions[tris[:, 2]]
    face = np.cross(b - a, c - a)
    for corner in range(3):
        np.add.at(normal, tris[:, corner], face)
    length = np.linalg.norm(normal, axis=1)
    length[length < 1e-12] = 1.0
    return normal / length[:, None]


def apply_shape(positions, joints, weights, indices, palette, names, spec, head_center, kind):
    joint_index = dominant_joint(joints, weights)
    joint_names = np.array(names, dtype=object)[joint_index]
    rest = skin_rest(positions, joints, weights, palette)
    desired = deform_rest(rest, joint_names, spec, head_center)
    mixed = blend_matrices(joints, weights, palette)
    point = np.concatenate([desired, np.ones((len(desired), 1))], axis=1)
    try:
        updated = np.linalg.solve(mixed, point[..., None])[:, :3, 0]
    except np.linalg.LinAlgError:
        updated = positions.copy()
        for row in range(len(positions)):
            try:
                updated[row] = np.linalg.solve(mixed[row], point[row])[:3]
            except np.linalg.LinAlgError:
                updated[row] = positions[row]
    check = skin_rest(updated, joints, weights, palette)
    error = np.linalg.norm(check - desired, axis=1)
    normals = recompute_normals(updated, indices)
    return updated, normals, desired, joint_names, float(error.max())


def append_ponytail(positions, normals, joints, weights, indices, rest, spec, palette, names):
    """A tied tail under the rear brim, skinned to the head. Women in the bible keep their hair tied for a helmet."""
    if spec['ponytail'] <= 0:
        return positions, normals, joints, weights, indices, rest
    head = names.index(HEAD_JOINT)
    center = rest.mean(axis=0)
    tri = indices.reshape(-1, 3)
    centroid = rest[tri].mean(axis=1)
    pick = (centroid[:, 2] < center[2] - 0.01) & (centroid[:, 1] < center[1])
    chosen = tri[pick]
    if len(chosen) == 0:
        return positions, normals, joints, weights, indices, rest
    # Cap the tail so the character stays under the triangle budget.
    if len(chosen) > 180:
        chosen = chosen[:180]
    used = np.unique(chosen)
    remap = {int(old): new for new, old in enumerate(used)}
    extra_rest = rest[used].copy()
    extra_rest[:, 1] -= spec['ponytail']
    extra_rest[:, 2] -= 0.055
    joint_col = np.zeros((len(used), 4))
    joint_col[:, 0] = head
    weight_col = np.zeros((len(used), 4))
    weight_col[:, 0] = 1.0
    mixed = blend_matrices(joint_col, weight_col, palette)
    point = np.concatenate([extra_rest, np.ones((len(used), 1))], axis=1)
    extra_pos = np.zeros((len(used), 3))
    for row in range(len(used)):
        extra_pos[row] = np.linalg.solve(mixed[row], point[row])[:3]
    extra_index = np.array([[remap[int(v)] for v in face] for face in chosen], np.int32)
    extra_index += len(positions)
    positions = np.vstack([positions, extra_pos])
    rest = np.vstack([rest, extra_rest])
    joints = np.vstack([joints, joint_col])
    weights = np.vstack([weights, weight_col])
    indices = np.concatenate([indices, extra_index.reshape(-1)])
    normals = recompute_normals(positions, indices)
    return positions, normals, joints, weights, indices, rest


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
        material('Eyes', (1, 1, 1), 0.28, 0.0, double=True),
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
    source_mesh = doc['meshes'][0]
    # The lower shirt primitive is the trousers (negative mesh-space height in the dressed worker).
    body_kinds = list(KIND_BY_SOURCE)
    body_kinds[4] = 'Pants'
    head_center = None
    eye_guide = None
    # First pass on the skin primitive to locate the head, then again inside the write loop.
    skin_prim = source_mesh['primitives'][0]
    skin_pos = read_acc(doc, blob, skin_prim['attributes']['POSITION'])
    skin_joints = read_acc(doc, blob, skin_prim['attributes']['JOINTS_0'])
    skin_weights = read_acc(doc, blob, skin_prim['attributes']['WEIGHTS_0'])
    skin_index = dominant_joint(skin_joints, skin_weights)
    skin_names = np.array(name_lists[0], dtype=object)[skin_index]
    skin_pose = skin_rest(skin_pos, skin_joints, skin_weights, palettes[0])
    head_pts = skin_pose[skin_names == HEAD_JOINT]
    head_center = head_pts.mean(axis=0)

    meshes_out = []
    bin_data = Bin()
    triangles = 0
    max_error = 0.0
    # Capture the eye guide from the eye primitive after a dry deform.
    eye_prim = source_mesh['primitives'][1]
    eye_pos = read_acc(doc, blob, eye_prim['attributes']['POSITION'])
    eye_joints = read_acc(doc, blob, eye_prim['attributes']['JOINTS_0'])
    eye_weights = read_acc(doc, blob, eye_prim['attributes']['WEIGHTS_0'])
    eye_dom = dominant_joint(eye_joints, eye_weights)
    eye_names = np.array(name_lists[0], dtype=object)[eye_dom]
    eye_rest = deform_rest(skin_rest(eye_pos, eye_joints, eye_weights, palettes[0]), eye_names, spec, head_center)
    eye_guide = eye_guide_from(eye_rest, eye_names)

    def write_mesh(mesh, palette, names, kinds):
        nonlocal triangles, max_error
        primitives = []
        for prim_index, prim in enumerate(mesh['primitives']):
            positions = read_acc(doc, blob, prim['attributes']['POSITION'])
            indices = read_acc(doc, blob, prim['indices']).astype(np.int32).reshape(-1)
            joints = read_acc(doc, blob, prim['attributes']['JOINTS_0'])
            weights = read_acc(doc, blob, prim['attributes']['WEIGHTS_0'])
            updated, normals, rest, joint_names, error = apply_shape(
                positions, joints, weights, indices, palette, names, spec, head_center, kinds[prim_index])
            max_error = max(max_error, error)
            if kinds[prim_index] == 'Hair':
                updated, normals, joints, weights, indices, rest = append_ponytail(
                    updated, normals, joints, weights, indices, rest, spec, palette, names)
                joint_names = np.array(names, dtype=object)[dominant_joint(joints, weights)]
            colors = face_colors(kinds[prim_index], rest, joint_names, spec, eye_guide)
            attributes = {
                'POSITION': bin_data.accessor(updated, 'VEC3', 5126),
                'NORMAL': bin_data.accessor(normals, 'VEC3', 5126),
                'JOINTS_0': bin_data.accessor(joints, 'VEC4', 5121),
                'WEIGHTS_0': bin_data.accessor(weights, 'VEC4', 5126),
            }
            if kinds[prim_index] in ('Skin', 'Eyes', 'Hair'):
                attributes['COLOR_0'] = bin_data.accessor(
                    (np.clip(colors, 0, 1) * 255.0 + 0.5).astype(np.uint8), 'VEC4', 5121, normalized=True)
            primitives.append({
                'attributes': attributes,
                'indices': bin_data.accessor(indices.astype(np.uint32), 'SCALAR', 5125),
                'material': {'Skin': 0, 'Eyes': 1, 'Hair': 2, 'Shirt': 3, 'Pants': 4, 'Boots': 5,
                             'Gloves': 6, 'Tape': 7, 'Helmet': 8, 'HatBand': 9, 'Vest': 10,
                             'VestTape': 11}[kinds[prim_index]],
                'mode': 4,
            })
            triangles += len(indices) // 3
        return {'name': mesh.get('name', 'Crew'), 'primitives': primitives}

    body = write_mesh(doc['meshes'][0], palettes[0], name_lists[0], body_kinds)
    hat_kinds = ('Helmet', 'HatBand')
    vest_kinds = ('Vest', 'VestTape')
    hat = write_mesh(doc['meshes'][1], palettes[1], name_lists[1], hat_kinds)
    vest = write_mesh(doc['meshes'][2], palettes[2], name_lists[2], vest_kinds)
    meshes_out.extend((body, hat, vest))

    # Inverse bind matrices stay in file order so the skeleton still matches the source clips.
    skins = []
    for skin in doc['skins']:
        inverse = read_acc(doc, blob, skin['inverseBindMatrices'])
        skins.append({
            'joints': list(skin['joints']),
            'inverseBindMatrices': bin_data.accessor(inverse, 'MAT4', 5126),
        })

    nodes = json.loads(json.dumps(doc['nodes']))
    scene = {'name': spec['id'], 'nodes': list(doc['scenes'][0]['nodes']),
             'extras': {'character': spec['id'], 'lod0Triangles': triangles,
                        'generator': 'cad/build_crew_characters.py'}}
    out = {
        'asset': {'version': '2.0', 'generator': 'cad/build_crew_characters.py'},
        'scene': 0,
        'scenes': [scene],
        'nodes': nodes,
        'skins': skins,
        'meshes': meshes_out,
        'materials': build_materials(spec),
        'accessors': bin_data.accessors,
        'bufferViews': bin_data.views,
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
    parser.add_argument('--no-compress', action='store_true')
    args = parser.parse_args()
    plain = decompress(SOURCE, args.plain)
    doc, blob = load_glb(plain)
    palettes, name_lists = skin_joints(doc, blob, doc['nodes'])
    if any(names != name_lists[0] for names in name_lists):
        raise SystemExit('skin joint order differs between meshes; refusing to retarget')
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for spec in CREW:
        out_doc, out_blob, triangles, error = pack_character(doc, blob, palettes, name_lists, spec)
        if triangles > MAX_TRIS:
            raise SystemExit(f"{spec['id']}: {triangles} triangles exceeds {MAX_TRIS}")
        path = OUT_DIR / f"{spec['id']}.glb"
        write_glb(path, out_doc, out_blob)
        if not args.no_compress:
            compress(path)
        print(f"{spec['id']}: {triangles} triangles, skin error {error * 1000:.2f} mm, "
              f"{path.stat().st_size / 1024:.0f} KiB")


if __name__ == '__main__':
    main()
