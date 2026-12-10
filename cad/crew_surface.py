"""Original garment surface and fitted five-digit hand geometry for the deck crew generator."""
import math
from pathlib import Path

import numpy as np
from PIL import Image


def weld_surface(points, joints, weights, indices):
    """Weld source flat-shaded vertices before subdivision; merge their normalized skin influences."""
    keys, inverse = np.unique(np.round(points, 5), axis=0, return_inverse=True)
    count = len(keys)
    result = np.zeros((count, 3))
    influence = np.zeros((count, 64))
    totals = np.bincount(inverse)
    np.add.at(result, inverse, points)
    result /= totals[:, None]
    for slot in range(4):
        np.add.at(influence, (inverse, joints[:, slot].astype(int)), weights[:, slot])
    influence /= totals[:, None]
    tri = inverse[indices].reshape(-1, 3)
    valid = (tri[:, 0] != tri[:, 1]) & (tri[:, 1] != tri[:, 2]) & (tri[:, 2] != tri[:, 0])
    return result, influence, tri[valid]


def refine_surface(points, joints, weights, indices, subdivide=False):
    """One conservative Loop step rounds garment/face silhouettes, retaining material boundary positions."""
    points, influence, triangles = weld_surface(points, joints, weights, indices)
    if subdivide:
        edges = {}
        neighbours = [set() for _ in points]
        for a, b, c in triangles:
            for first, second, opposite in ((a, b, c), (b, c, a), (c, a, b)):
                key = tuple(sorted((int(first), int(second))))
                edges.setdefault(key, []).append(int(opposite))
                neighbours[first].add(second)
                neighbours[second].add(first)
        boundary = set()
        for edge, opposite in edges.items():
            if len(opposite) != 2:
                boundary.update(edge)
        new_points = points.tolist()
        new_influence = influence.tolist()
        for i, adjacent in enumerate(neighbours):
            if i in boundary or not adjacent:
                continue
            adjacent = list(adjacent)
            beta = 3 / 16 if len(adjacent) == 3 else 3 / (8 * len(adjacent))
            # Half a full Loop relaxation keeps garment ease and the original anatomy.
            new_points[i] = ((1 - len(adjacent) * beta * .5) * points[i]
                             + beta * .5 * points[adjacent].sum(axis=0)).tolist()
        edge_ids = {}
        for (a, b), opposite in edges.items():
            edge_ids[(a, b)] = len(new_points)
            position = (points[a] + points[b]) * .5
            if len(opposite) == 2:
                smooth = .375 * (points[a] + points[b]) + .125 * points[opposite].sum(axis=0)
                position = .5 * (position + smooth)
            new_points.append(position.tolist())
            new_influence.append(((influence[a] + influence[b]) * .5).tolist())
        new_triangles = []
        for a, b, c in triangles:
            ab = edge_ids[tuple(sorted((int(a), int(b))))]
            bc = edge_ids[tuple(sorted((int(b), int(c))))]
            ca = edge_ids[tuple(sorted((int(c), int(a))))]
            new_triangles.extend(((a, ab, ca), (ab, b, bc), (ca, bc, c), (ab, bc, ca)))
        points = np.array(new_points)
        influence = np.array(new_influence)
        triangles = np.array(new_triangles)
    joints = np.argsort(influence, axis=1)[:, -4:][:, ::-1]
    weights = np.take_along_axis(influence, joints, axis=1)
    weights /= weights.sum(axis=1)[:, None]
    joints[weights == 0] = 0
    return points, joints, weights, triangles.reshape(-1)


def smooth_normals(points, indices):
    triangles = indices.reshape(-1, 3)
    face = np.cross(points[triangles[:, 1]] - points[triangles[:, 0]],
                    points[triangles[:, 2]] - points[triangles[:, 0]])
    normal = np.zeros_like(points)
    for corner in range(3):
        np.add.at(normal, triangles[:, corner], face)
    _, inverse = np.unique(np.round(points, 5), axis=0, return_inverse=True)
    buckets = np.zeros((inverse.max() + 1, 3))
    np.add.at(buckets, inverse, normal)
    normal = buckets[inverse]
    normal /= np.maximum(np.linalg.norm(normal, axis=1)[:, None], 1e-10)
    return normal


def garment_uv(points, normals):
    """UVs in model units. A 0.8-unit tile is about 29 cm on a 1.75 m adult."""
    axis = np.argmax(np.abs(normals), axis=1)
    uv = points[:, [0, 1]].copy()
    uv[axis == 0] = points[axis == 0][:, [2, 1]]
    uv[axis == 1] = points[axis == 1][:, [0, 2]]
    return uv / .8


def cloth_wrinkle_normal(path, size=512):
    """Deterministic original cotton twill with broad compression folds, not a borrowed photograph."""
    y, x = np.mgrid[0:size, 0:size] / size
    tau = 2 * math.pi
    height = .0015 * np.sin(tau * (x * 120 + y * 120))
    height += .0008 * np.sin(tau * (x * 120 - y * 120))
    # Seamless low-frequency creases sit under the weave; multiple wavelengths avoid a corrugated look.
    for frequency, amplitude, phase in ((3, .007, .3), (5, .003, 1.7), (9, .001, 2.4)):
        wave = tau * (frequency * y + .21 * np.sin(tau * 2 * x)) + phase
        ridge = np.sin(wave)
        height += amplitude * np.tanh(ridge * 2.4) * (.45 + .55 * np.cos(tau * x) ** 2)
    dx = (np.roll(height, -1, axis=1) - np.roll(height, 1, axis=1)) * size / 2
    dy = (np.roll(height, -1, axis=0) - np.roll(height, 1, axis=0)) * size / 2
    normal = np.stack((-dx, -dy, np.ones_like(dx)), axis=-1)
    normal /= np.linalg.norm(normal, axis=-1, keepdims=True)
    image = np.uint8(np.clip((normal * .5 + .5) * 255, 0, 255))
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(image, 'RGB').save(path, optimize=True)


def make_gloves(bone_positions):
    """Closed palms, four separately modelled fingers and an opposed thumb in the source T-pose.

    Index follows MiddleHand; other digits follow Fingers, allowing a pointing pose without extra rig bones.
    All measurements are source units (4.84 units per adult), with an approximately 19 x 9 cm glove.
    """
    points = []
    triangles = []
    skin = []

    def tube(centres, radii, named_weights, side, flatten=1.0, segments=10):
        offset = len(points)
        centres = np.array(centres, float)
        for row, (centre, radius, named) in enumerate(zip(centres, radii, named_weights)):
            tangent = centres[min(row + 1, len(centres) - 1)] - centres[max(row - 1, 0)]
            tangent /= np.linalg.norm(tangent)
            up = np.array([0., 1., 0.])
            width = np.cross(tangent, up)
            width /= np.linalg.norm(width)
            for ring in range(segments):
                theta = ring * 2 * math.pi / segments
                point = centre + radius * (math.cos(theta) * up * flatten + math.sin(theta) * width)
                points.append(point.tolist())
                skin.append({f'{name}.{side}': value for name, value in named.items()})
        for row in range(len(centres) - 1):
            for ring in range(segments):
                a = offset + row * segments + ring
                b = offset + row * segments + (ring + 1) % segments
                c = b + segments
                d = a + segments
                triangles.extend(((a, b, c), (a, c, d)))
        for row in (0, len(centres) - 1):
            center_index = len(points)
            points.append(centres[row].tolist())
            skin.append({f'{name}.{side}': value for name, value in named_weights[row].items()})
            for ring in range(segments):
                a = offset + row * segments + ring
                b = offset + row * segments + (ring + 1) % segments
                triangles.append((center_index, b, a) if row == 0 else (center_index, a, b))

    for side, sign in (('L', 1), ('R', -1)):
        palm = bone_positions[f'Palm.{side}'].copy()
        # Coordinate along the forearm to fingertips, with a slight natural downward arc.
        def position(distance, depth=0., drop=0.):
            return palm + np.array([distance * sign, drop, depth])
        tube([position(-.055), position(.01), position(.12), position(.23), position(.285)],
             [.060, .077, .106, .112, .087],
             [{'Palm': 1}, {'Palm': 1}, {'Palm': .6, 'MiddleHand': .4},
              {'Palm': .25, 'MiddleHand': .75}, {'MiddleHand': 1}], side, flatten=.43, segments=16)
        # From ulnar little finger to radial index finger. The separate roots overlap the palm by 2 mm.
        for finger, (depth, length) in enumerate(((-.079, .164), (-.026, .212), (.027, .232), (.080, .206))):
            start = .253 if finger == 0 else .267
            bone = 'MiddleHand' if finger == 3 else 'Fingers'
            centres = [position(start, depth), position(start + length * .23, depth),
                       position(start + length * .52, depth, -.007),
                       position(start + length * .84, depth, -.018),
                       position(start + length, depth, -.023)]
            tube(centres, [.027, .028, .026, .023, .009],
                 [{'MiddleHand': 1}, {'MiddleHand': .7, bone: .3} if bone != 'MiddleHand' else {bone: 1},
                  {bone: 1}, {bone: 1}, {bone: 1}], side, flatten=.86)
        tube([position(.07, .065), position(.12, .127), position(.19, .171),
              position(.248, .188, -.009), position(.273, .184, -.019)],
             [.038, .035, .030, .026, .009],
             [{'Palm': .6, 'Thumb1': .4}, {'Thumb1': 1}, {'Thumb1': .5, 'Thumb2': .5},
              {'Thumb2': 1}, {'Thumb2': 1}], side, flatten=.88)
    return {'kind': 'Gloves', 'rest': np.array(points), 'indices': np.array(triangles).reshape(-1), 'weights': skin}
