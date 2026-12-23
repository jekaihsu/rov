"""Mesh-set to game-asset library: hidden-surface removal, simplification, unwrapping and texture baking.

Used by cad/pack_detailed_models.py. A mesh set is an .npz file with two entries:
  triangles  float32 (n, 3, 3), millimetres, bodies stored one after the other
  bodies     JSON list; each body has name, part, group, color, material, finish, start, count

Build-time dependencies (not shipped): numpy, scipy, pillow, embreex (BSD-3) and xatlas (MIT).
"""
from __future__ import annotations

import json
import math
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import xatlas
from embreex import rtcore_scene
from embreex.mesh_construction import TriangleMesh
from scipy.ndimage import distance_transform_edt, gaussian_filter
from scipy.spatial import cKDTree

HERE = Path(__file__).resolve().parent
SIMPLIFIER = HERE / 'pack_detailed_models.mjs'
RAY_CHUNK = 2_000_000
RELIEF_CHUNK = 200_000
UNWRAP_UNITS = 100
# First matching keyword wins: roughness, metalness, painted. A finish text overrides the base material.
FINISHES = (
    (('漆', '塗裝', '塗層', '環氧'), .46, .0, True),
    (('陽極',), .42, .55, False),
    (('電解拋光', '鍍鉻', '硬鉻'), .2, .95, False),
    (('磷化', '化學鎳'), .5, .7, False),
)
MATERIALS = (
    (('glass', 'PMMA', 'Acrylic', 'Polycarbonate'), .12, .0),
    (('stainless', '17-4PH', 'chrome'), .3, .9),
    (('Zinc-plated', 'galvan'), .45, .8),
    (('Zinc',), .7, .55),
    (('brass', 'bronze', 'Copper', 'copper alloy'), .36, .85),
    (('iron', 'steel', '6061', '7075', '5052', '6063', 'luminium'), .42, .8),
    (('NBR', 'EPDM', 'rubber', 'Silicone', 'TPU'), .86, .0),
    (('urethane', 'PUR'), .62, .0),
    (('ceramic', 'Alumina', 'alumina'), .3, .0),
    (('plywood', 'foam'), .8, .0),
)


@dataclass
class MeshSet:
    """Triangle soup in metres with one body index and, if set, three smooth corner normals per triangle."""

    triangles: np.ndarray
    owner: np.ndarray
    bodies: list
    normals: np.ndarray | None = None

    def pick(self, keep: np.ndarray) -> 'MeshSet':
        normals = None if self.normals is None else self.normals[keep]
        return MeshSet(self.triangles[keep], self.owner[keep], self.bodies, normals)

    def bodies_where(self, test) -> np.ndarray:
        flags = np.array([bool(test(body)) for body in self.bodies])
        return flags[self.owner]


def load_mesh_set(path: Path, matrix) -> MeshSet:
    """Read a mesh set and move it to game axes in metres. ``matrix`` is 4x4 and takes millimetres."""
    data = np.load(path)
    bodies = json.loads(str(data['bodies']))
    matrix = np.asarray(matrix, float)
    triangles = data['triangles'].astype(float) @ matrix[:3, :3].T + matrix[:3, 3]
    if np.linalg.det(matrix[:3, :3]) < 0:
        triangles = triangles[:, ::-1]
    owner = np.repeat(np.arange(len(bodies)), [body['count'] for body in bodies])
    area = np.linalg.norm(np.cross(triangles[:, 1] - triangles[:, 0], triangles[:, 2] - triangles[:, 0]), axis=1)
    solid = area > 1e-13
    return MeshSet(triangles[solid], owner[solid], bodies)


def linear(hex_colour: str) -> np.ndarray:
    value = np.array([int(hex_colour[i:i + 2], 16) for i in (1, 3, 5)]) / 255
    return np.where(value <= .04045, value / 12.92, ((value + .055) / 1.055) ** 2.4)


def srgb(value: np.ndarray) -> np.ndarray:
    value = np.clip(value, 0, 1)
    return np.where(value <= .0031308, value * 12.92, 1.055 * value ** (1 / 2.4) - .055)


def surface(body: dict) -> tuple:
    """Linear base colour, roughness, metalness and whether the surface is painted."""
    override = body.get('surface')
    if override:
        return linear(override[0]), override[1], override[2], bool(override[3])
    colour = linear(body['color'])
    for words, rough, metal, painted in FINISHES:
        if any(word in body['finish'] for word in words):
            return colour, rough, metal, painted
    for words, rough, metal in MATERIALS:
        if any(word in body['material'] for word in words):
            return colour, rough, metal, False
    return colour, .55, .0, False


def repaint(mesh: MeshSet, rules: dict) -> MeshSet:
    """Game finishes by part name: hex colour, roughness, metalness, painted. CAD colours are drawing colours."""
    for body in mesh.bodies:
        for pattern, finish in rules.items():
            if re.fullmatch(pattern, body['part']):
                body['surface'] = finish
    return mesh


def unit(vectors: np.ndarray) -> np.ndarray:
    return vectors / np.maximum(np.linalg.norm(vectors, axis=-1, keepdims=True), 1e-20)


def face_normals(triangles: np.ndarray) -> np.ndarray:
    return unit(np.cross(triangles[:, 1] - triangles[:, 0], triangles[:, 2] - triangles[:, 0]))


class Tracer:
    """Nearest-hit and occlusion queries. Geometry is centred to keep float32 rays accurate."""

    def __init__(self, triangles: np.ndarray):
        self.centre = triangles.reshape(-1, 3).mean(0)
        # Embree tolerances behave better when the shapes are not millimetre sized.
        self.scale = 1000.
        self.scene = rtcore_scene.EmbreeScene()
        self.mesh = TriangleMesh(self.scene, ((triangles - self.centre) * self.scale).astype(np.float32))

    def _run(self, origins, directions, **options):
        start = ((origins - self.centre) * self.scale).astype(np.float32)
        return self.scene.run(start, directions.astype(np.float32), **options)

    def hit(self, origins, directions):
        """Triangle index (-1 for a miss) and distance in metres."""
        index = np.empty(len(origins), np.int64)
        distance = np.empty(len(origins))
        for at in range(0, len(origins), RAY_CHUNK):
            part = slice(at, at + RAY_CHUNK)
            result = self._run(origins[part], directions[part], output=1)
            index[part] = result['primID'].astype(np.int32)
            distance[part] = result['tfar'] / self.scale
        return index, distance

    def open_fraction(self, points, normals, rays, reach=None, seed=1):
        """Cosine-weighted share of directions that leave the surface without a hit."""
        random = np.random.default_rng(seed)
        side = unit(np.cross(normals, np.where(np.abs(normals[:, :1]) < .8, [[1., 0, 0]], [[0, 1., 0]])))
        up = np.cross(normals, side)
        total = np.zeros(len(points))
        for ray in range(rays):
            # Stratified over the disc, with a random turn per point against banding.
            radius = math.sqrt((ray + .5) / rays)
            angle = ray * 2.399963 + random.random(len(points)) * 2 * math.pi
            away = (side * (radius * np.cos(angle))[:, None] + up * (radius * np.sin(angle))[:, None]
                    + normals * math.sqrt(max(1 - radius * radius, 1e-4)))
            index, distance = self.hit(points + normals * 2e-5, away)
            free = index < 0
            if reach:
                free = free | (distance > reach)
                total += np.where(free, 1., np.clip(distance / reach, 0, 1) ** 1.5)
            else:
                total += free
        return total / rays


def drop_hidden(mesh: MeshSet, rays: int = 24, seen: float = .0, step: float = .0) -> MeshSet:
    """Remove triangles that no outside viewpoint can see. With ``step`` a long one stays if just its tip shows."""
    tracer = Tracer(mesh.triangles)
    normals = face_normals(mesh.triangles)
    a, b, c = mesh.triangles[:, 0], mesh.triangles[:, 1], mesh.triangles[:, 2]
    visible = np.zeros(len(a), bool)
    hopeless = ~outside_bodies(mesh, tracer, normals, rays) if len(a) > 400_000 else np.zeros(len(a), bool)
    for index, (u, v) in enumerate(((1 / 3, 1 / 3), (.08, .08), (.84, .08), (.08, .84))):
        rest = ~visible & ~hopeless
        if not rest.any():
            break
        point = a[rest] * (1 - u - v) + b[rest] * u + c[rest] * v
        visible[rest] = tracer.open_fraction(point, normals[rest], rays, seed=index) > seen
    if step:
        rest = np.nonzero(~visible & ~hopeless)[0]
        visible[rest] = partly_open(mesh.triangles[rest], normals[rest], tracer, rays, step)
    return mesh.pick(visible)


def partly_open(triangles: np.ndarray, normals: np.ndarray, tracer: Tracer, rays: int, step: float) -> np.ndarray:
    """Whether any of a grid of points about ``step`` metres apart on a triangle reaches daylight."""
    longest = np.linalg.norm(triangles - np.roll(triangles, -1, 1), axis=2).max(1)
    parts = np.clip(np.ceil(longest / step), 1, 24).astype(int)
    result = np.zeros(len(triangles), bool)
    for count in np.unique(parts[parts > 1]):
        group = np.nonzero(parts == count)[0]
        i, j = np.nonzero(np.add.outer(np.arange(count), np.arange(count)) < count)
        u, v = ((k + 1 / 3) / count for k in (i, j))
        share = np.stack([1 - u - v, u, v], 1)
        point = np.einsum('pk,tkc->tpc', share, triangles[group]).reshape(-1, 3)
        light = tracer.open_fraction(point, np.repeat(normals[group], len(share), 0), rays, seed=int(count))
        result[group] = light.reshape(len(group), -1).max(1) > 0
    return result


def outside_bodies(mesh: MeshSet, tracer: Tracer, normals, rays: int, samples: int = 300) -> np.ndarray:
    """Per triangle, whether a sample of its body reaches daylight. Skips bearings and electronics quickly."""
    order = np.random.default_rng(3).permutation(len(mesh.owner))
    owner = mesh.owner[order]
    ranked = np.argsort(owner, kind='stable')
    first = np.searchsorted(owner[ranked], owner[ranked])
    pick = order[ranked[np.arange(len(ranked)) - first < samples]]
    lit = tracer.open_fraction(mesh.triangles[pick].mean(1), normals[pick], rays, seed=9) > 0
    flags = np.zeros(len(mesh.bodies), bool)
    flags[mesh.owner[pick[lit]]] = True
    return flags[mesh.owner]


def weld(triangles: np.ndarray, step: float = 2e-6):
    """Indexed mesh from a soup. Vertices closer than ``step`` metres become one."""
    keys = np.round(triangles.reshape(-1, 3) / step).astype(np.int64)
    _, first, inverse = np.unique(keys, axis=0, return_index=True, return_inverse=True)
    faces = inverse.reshape(-1, 3)
    good = (faces[:, 0] != faces[:, 1]) & (faces[:, 1] != faces[:, 2]) & (faces[:, 0] != faces[:, 2])
    return triangles.reshape(-1, 3)[first], faces[good]


def simplify(node_cwd: Path, triangles: np.ndarray, target: int, error: float, work: Path, prune: bool = True,
             normals: np.ndarray | None = None, bend: float = 0.):
    """meshoptimizer edge collapse. ``error`` is in metres. Returns a triangle soup.

    With corner ``normals`` it also keeps the shading: normals that are off by ``bend`` count as the whole error.
    """
    points, faces = weld(triangles)
    work.mkdir(parents=True, exist_ok=True)
    points.astype('<f4').tofile(work / 'points.bin')
    faces.astype('<u4').tofile(work / 'faces.bin')
    command = ['node', str(SIMPLIFIER), 'simplify', str(work), str(target), str(error), '1' if prune else '0']
    if normals is not None:
        vertex_normals(triangles, points, normals).astype('<f4').tofile(work / 'normals.bin')
        command.append(str(error / bend))
    subprocess.run(command, check=True, env=node_environment(node_cwd))
    result = np.fromfile(work / 'faces.out', '<u4').reshape(-1, 3)
    return points[result]


def vertex_normals(triangles: np.ndarray, points: np.ndarray, normals: np.ndarray) -> np.ndarray:
    """Mean of the corner normals that meet in each welded point."""
    _, vertex = cKDTree(points).query(triangles.reshape(-1, 3))
    mean = np.stack([np.bincount(vertex, normals.reshape(-1, 3)[:, axis], len(points)) for axis in range(3)], 1)
    return unit(mean)


def node_environment(modules: Path) -> dict:
    import os
    return {**os.environ, 'ROV_PACK_MODULES': str(modules.resolve())}


def crease_normals(triangles: np.ndarray, degrees: float = 38.) -> np.ndarray:
    """Per-corner normals: area-weighted over the faces around a vertex that turn less than the crease."""
    points, inverse = np.unique(np.round(triangles.reshape(-1, 3) / 2e-6).astype(np.int64), axis=0,
                                return_inverse=True)
    raw = np.cross(triangles[:, 1] - triangles[:, 0], triangles[:, 2] - triangles[:, 0])
    flat = unit(raw)
    corner_face = np.repeat(np.arange(len(triangles)), 3)
    order = np.argsort(inverse, kind='stable')
    starts = np.searchsorted(inverse[order], np.arange(len(points) + 1))
    limit = math.cos(math.radians(degrees))
    out = np.empty((len(corner_face), 3))
    for vertex in range(len(points)):
        corners = order[starts[vertex]:starts[vertex + 1]]
        faces = corner_face[corners]
        near = flat[faces] @ flat[faces].T > limit
        out[corners] = near @ raw[faces]
    out = unit(out).reshape(-1, 3, 3)
    bad = ~np.isfinite(out).all(-1) | (np.abs(np.linalg.norm(out, axis=-1) - 1) > .01)
    out[bad] = np.repeat(flat[:, None], 3, 1)[bad]
    return out


def unwrap(triangles: np.ndarray, normals: np.ndarray, size: int, padding: int):
    """Unique atlas layout. Returns vertex data split along seams: position, normal, uv, faces."""
    keys = np.concatenate([np.round(triangles.reshape(-1, 3) / 2e-6), np.round(normals.reshape(-1, 3) * 500)], 1)
    _, first, inverse = np.unique(keys.astype(np.int64), axis=0, return_index=True, return_inverse=True)
    points = triangles.reshape(-1, 3)[first]
    axes = normals.reshape(-1, 3)[first]
    atlas = xatlas.Atlas()
    # The library skips triangles below a fixed area. In units of a hundredth of the model that is no visible one.
    scale = UNWRAP_UNITS / np.ptp(points, axis=0).max()
    atlas.add_mesh((points * scale).astype(np.float32), inverse.reshape(-1, 3).astype(np.uint32),
                   axes.astype(np.float32))
    chart = xatlas.ChartOptions()
    chart.max_iterations = 3
    chart.max_cost = 3.
    chart.normal_seam_weight = 2.
    pack = xatlas.PackOptions()
    pack.resolution = size
    pack.padding = padding
    pack.bilinear = True
    pack.bruteForce = size <= 1024
    atlas.generate(chart, pack)
    mapping, faces, uv = atlas[0]
    if atlas.atlas_count != 1:
        # The requested size was too tight for one sheet: let the packer choose the density.
        return unwrap_loose(points, axes, inverse.reshape(-1, 3), size, padding, chart, scale)
    return points[mapping], axes[mapping], uv.astype(float), faces.astype(np.int64)


def unwrap_loose(points, axes, faces, size, padding, chart, scale):
    """Search the largest texel density that still fits one sheet."""
    low, high, best = 0., 4. * size / UNWRAP_UNITS, None
    for _ in range(12):
        density = (low + high) / 2
        atlas = xatlas.Atlas()
        atlas.add_mesh((points * scale).astype(np.float32), faces.astype(np.uint32), axes.astype(np.float32))
        pack = xatlas.PackOptions()
        pack.resolution = size
        pack.padding = padding
        pack.texels_per_unit = density
        atlas.generate(chart, pack)
        if atlas.atlas_count == 1:
            low, best = density, atlas[0]
        else:
            high = density
    if best is None:
        raise ValueError(f'{len(faces)} triangles do not fit a {size} px sheet')
    mapping, result, uv = best
    return points[mapping], axes[mapping], uv.astype(float), result.astype(np.int64)


def texel_map(uv: np.ndarray, faces: np.ndarray, size: int):
    """Triangle index and barycentrics for every covered texel centre."""
    owner = np.full((size, size), -1, np.int64)
    weights = np.zeros((size, size, 3))
    corners = uv[faces] * size
    for index, (a, b, c) in enumerate(corners):
        area = (b[0] - a[0]) * (c[1] - a[1]) - (c[0] - a[0]) * (b[1] - a[1])
        if abs(area) < 1e-9:
            continue
        low = np.maximum(np.floor(np.minimum(np.minimum(a, b), c) - .5), 0).astype(int)
        high = np.minimum(np.ceil(np.maximum(np.maximum(a, b), c) + .5), size - 1).astype(int)
        x, y = np.meshgrid(np.arange(low[0], high[0] + 1) + .5, np.arange(low[1], high[1] + 1) + .5)
        wb = ((x - a[0]) * (c[1] - a[1]) - (c[0] - a[0]) * (y - a[1])) / area
        wc = ((b[0] - a[0]) * (y - a[1]) - (x - a[0]) * (b[1] - a[1])) / area
        wa = 1 - wb - wc
        inside = (wa >= -1e-6) & (wb >= -1e-6) & (wc >= -1e-6)
        rows, columns = np.nonzero(inside)
        owner[low[1] + rows, low[0] + columns] = index
        weights[low[1] + rows, low[0] + columns] = np.stack([wa, wb, wc], -1)[inside]
    cover_edges(corners, size, owner, weights)
    return owner, weights


def cover_edges(corners, size: int, owner, weights) -> None:
    """Give each triangle the free texels that its edges cross, or thin ends would show a neighbour's colour."""
    steps = (np.linalg.norm(corners - np.roll(corners, -1, 1), axis=2) * 2).astype(int).reshape(-1) + 2
    edge = np.repeat(np.arange(len(steps)), steps)
    along = np.arange(len(edge)) - np.repeat(np.cumsum(steps) - steps, steps)
    along = .02 + .96 * along / (steps[edge] - 1)
    triangle, start = edge // 3, edge % 3
    rows = np.arange(len(edge))
    share = np.full((len(edge), 3), .02)
    share[rows, start] = (1 - along) * .98
    share[rows, (start + 1) % 3] = along * .98
    column, row = np.clip((corners[triangle] * share[..., None]).sum(1).astype(int), 0, size - 1).T
    free = owner[row, column] < 0
    owner[row[free], column[free]] = triangle[free]
    weights[row[free], column[free]] = share[free]


def noise(points: np.ndarray, scale: float, seed: int) -> np.ndarray:
    """Smooth value noise in [0, 1], continuous in space so atlas seams do not show."""
    cell = points / scale
    base = np.floor(cell).astype(np.int64)
    part = cell - base
    part = part * part * (3 - 2 * part)
    total = np.zeros(len(points))
    for corner in range(8):
        offset = np.array([(corner >> axis) & 1 for axis in range(3)])
        at = (base + offset).astype(np.uint64)
        mixed = (at[:, 0] * np.uint64(73856093)) ^ (at[:, 1] * np.uint64(19349663)) ^ (at[:, 2] * np.uint64(83492791))
        mixed = (mixed + np.uint64(seed * 2654435761)) * np.uint64(6364136223846793005)
        value = (mixed >> np.uint64(40)).astype(float) / float(1 << 24)
        total += value * np.where(offset, part, 1 - part).prod(1)
    return total


def bake(high: MeshSet, vertices, axes, uv, faces, size: int, *, cage: float, ao_reach: float, ao_rays: int = 48,
         wear: float = 1., split: int = 2, grime: float = 1., low_group=None, high_group=None) -> dict:
    """Project the detailed bodies on the simplified mesh. ``split`` supersamples the surface lookup.

    ``low_group`` (per face) and ``high_group`` (per detailed triangle) keep moving parts from catching the
    surface of a neighbour that only happens to be close in the rest pose.
    """
    dense = size * split
    owner, weights = texel_map(uv, faces, dense)
    rows, columns = np.nonzero(owner >= 0)
    triangle = faces[owner[rows, columns]]
    weight = weights[rows, columns][:, :, None]
    point = (vertices[triangle] * weight).sum(1)
    normal = unit((axes[triangle] * weight).sum(1))
    tracer = Tracer(high.triangles)
    flat = face_normals(high.triangles)
    group = np.zeros(len(faces), int) if low_group is None else np.asarray(low_group)
    dense_group = np.zeros(len(flat), int) if high_group is None else np.asarray(high_group)
    texel_group = group[owner[rows, columns]]
    index = np.empty(len(point), np.int64)
    distance = np.empty(len(point))
    good = np.empty(len(point), bool)
    for part in np.unique(texel_group):
        mine = texel_group == part
        index[mine], distance[mine], good[mine] = nearest_surface(
            high.triangles, flat, np.nonzero(dense_group == part)[0], point[mine], normal[mine], cage)
    smooth = high_normals(high)
    corner = high.triangles[index]
    landed = np.where(good[:, None], point + normal * (cage - np.where(good, distance, 0))[:, None], point)
    detail = unit((smooth[index] * barycentric(landed, corner)[:, :, None]).sum(1))
    wrong = (detail * normal).sum(1) < .05
    detail[wrong] = normal[wrong]
    shade = emboss(high.bodies, high.owner[index], landed, detail)
    looks = [surface(body) for body in high.bodies]
    colour = np.array([look[0] for look in looks])[high.owner[index]] * shade[:, None]
    rough = np.array([look[1] for look in looks])[high.owner[index]]
    metal = np.array([look[2] for look in looks])[high.owner[index]]
    painted = np.array([look[3] for look in looks])[high.owner[index]]
    tangent = tangent_normal(vertices, uv, faces, owner[rows, columns], normal, detail)

    def sheet(values):
        image = np.zeros((dense, dense, values.shape[1]))
        image[rows, columns] = values
        return image

    mask = (owner >= 0).astype(float)
    down = shrink(mask[..., None], split)[..., 0]
    cover = np.maximum(down, 1e-9)[..., None]
    base = shrink(sheet(colour), split) / cover
    surface_map = shrink(sheet(np.stack([rough, metal, painted.astype(float)], 1)), split) / cover
    bump = unit(shrink(sheet(tangent), split) / cover)
    place = shrink(sheet(landed), split) / cover
    facing = unit(shrink(sheet(detail), split) / cover)
    filled = down > 0
    spot, look = place[filled], facing[filled]
    occlusion = tracer.open_fraction(spot + look * 1e-4, look, ao_rays, reach=ao_reach)
    ao = np.ones((size, size))
    ao[filled] = occlusion
    ao = smooth_masked(ao, filled, .8)
    edge = edge_mask(facing, place, filled)
    base, surface_map = weather(base, surface_map, ao, edge, spot, filled, wear, grime)
    return dilate(base, surface_map, bump, ao, filled)


def emboss(bodies, owner, points, detail, step: float = .0004) -> np.ndarray:
    """Tilt the normals in place by the fine relief some bodies have, a function of place. Returns its shade."""
    shade = np.ones(len(points))
    for index in np.unique(owner):
        relief = bodies[index].get('relief')
        if relief is None:
            continue
        texels = np.nonzero(owner == index)[0]
        for mine in np.array_split(texels, len(texels) // RELIEF_CHUNK + 1):
            spot = points[mine]
            slope = np.stack([relief(spot + move)[0] - relief(spot - move)[0]
                              for move in np.eye(3) * step], 1) / (2 * step)
            facing = detail[mine]
            detail[mine] = unit(facing - slope + facing * (slope * facing).sum(1, keepdims=True))
            shade[mine] = relief(spot)[1]
    return shade


def nearest_surface(triangles, flat, members, point, normal, cage):
    """Detailed triangle under each point: along the normal first, else the closest one facing the same way."""
    index, distance = Tracer(triangles[members]).hit(point + normal * cage, -normal)
    index = members[index]
    good = (distance < 2.5 * cage) & (distance > 0) & ((flat[index] * normal).sum(1) > .05)
    if not good.all():
        count = min(12, len(members))
        near = members[cKDTree(triangles[members].mean(1)).query(point[~good], k=count)[1].reshape(-1, count)]
        facing = (flat[near] * normal[~good][:, None]).sum(2) > .3
        pick = np.where(facing.any(1), facing.argmax(1), 0)
        index[~good] = near[np.arange(len(near)), pick]
    return index, distance, good


def high_normals(high: MeshSet) -> np.ndarray:
    """Smooth normals per detailed corner, computed inside each body."""
    if not hasattr(high, '_smooth'):
        # Offset bodies so touching parts never share a vertex.
        spread = high.triangles + (high.owner * 7.)[:, None, None]
        high._smooth = crease_normals(spread, 32.)
    return high._smooth


def barycentric(points: np.ndarray, corners: np.ndarray) -> np.ndarray:
    a, b, c = corners[:, 0], corners[:, 1], corners[:, 2]
    v0, v1, v2 = b - a, c - a, points - a
    d00, d01, d11 = (v0 * v0).sum(1), (v0 * v1).sum(1), (v1 * v1).sum(1)
    d20, d21 = (v2 * v0).sum(1), (v2 * v1).sum(1)
    scale = np.maximum(d00 * d11 - d01 * d01, 1e-30)
    v = (d11 * d20 - d01 * d21) / scale
    w = (d00 * d21 - d01 * d20) / scale
    result = np.clip(np.stack([1 - v - w, v, w], 1), 0, 1)
    return result / result.sum(1, keepdims=True)


def tangent_normal(vertices, uv, faces, owner, normal, detail):
    """Detail normal in the frame the viewer rebuilds from screen derivatives (three.js getTangentFrame)."""
    a, b, c = (vertices[faces[:, i]] for i in range(3))
    ua, ub, uc = (uv[faces[:, i]] for i in range(3))
    e1, e2 = b - a, c - a
    s1, s2 = ub - ua, uc - ua
    plane = np.cross(e1, e2)
    size2 = np.maximum((plane * plane).sum(1, keepdims=True), 1e-30)
    p1, p2 = np.cross(e2, plane) / size2, np.cross(plane, e1) / size2
    # Rows of the atlas grow downwards, as glTF texture coordinates do; green points up the image.
    grad_u = p1 * s1[:, :1] + p2 * s2[:, :1]
    grad_v = p1 * s1[:, 1:] + p2 * s2[:, 1:]
    t = grad_u[owner]
    k = -grad_v[owner]
    t = t - normal * (t * normal).sum(1, keepdims=True)
    k = k - normal * (k * normal).sum(1, keepdims=True)
    largest = np.maximum(np.linalg.norm(t, axis=1), np.linalg.norm(k, axis=1))[:, None]
    t, k = t / np.maximum(largest, 1e-20), k / np.maximum(largest, 1e-20)
    matrix = np.stack([t, k, normal], 2)
    broken = np.abs(np.linalg.det(matrix)) < 1e-4
    matrix[broken] = np.eye(3)
    solved = np.linalg.solve(matrix, detail[:, :, None])[:, :, 0]
    solved[broken] = [0, 0, 1]
    solved[:, 2] = np.maximum(solved[:, 2], .05)
    return unit(solved)


def shrink(image: np.ndarray, split: int) -> np.ndarray:
    height, width, depth = image.shape
    return image.reshape(height // split, split, width // split, split, depth).mean((1, 3))


def smooth_masked(image, mask, sigma):
    weight = gaussian_filter(mask.astype(float), sigma)
    return np.where(mask, gaussian_filter(image * mask, sigma) / np.maximum(weight, 1e-6), image)


def edge_mask(facing, place, filled):
    """Convexity from neighbouring texels of the same chart: 0 flat, 1 sharp outside edge."""
    total = np.zeros(filled.shape)
    for axis in (0, 1):
        shifted_n = np.roll(facing, -1, axis)
        shifted_p = np.roll(place, -1, axis)
        both = filled & np.roll(filled, -1, axis)
        step = shifted_p - place
        length = np.linalg.norm(step, axis=-1)
        bend = ((shifted_n - facing) * step).sum(-1) / np.maximum(length, 1e-9)
        bend = np.where(both & (length < .02), np.maximum(bend, 0), 0)
        total = np.maximum(total, np.maximum(bend, np.roll(bend, 1, axis)))
    return np.clip(gaussian_filter(np.clip(total * 1.6, 0, 1), .7) * 1.6, 0, 1)


def weather(base, surface_map, ao, edge, spot, filled, wear, grime):
    """Light service wear: rubbed paint edges, salt film, dirt in corners. All original, seeded noise."""
    span = np.ptp(spot, axis=0).max()
    coarse = np.zeros(filled.shape)
    fine = np.zeros(filled.shape)
    coarse[filled] = noise(spot, span / 7, 3) * .6 + noise(spot, span / 17, 5) * .4
    fine[filled] = noise(spot, span / 60, 7) * .6 + noise(spot, span / 140, 9) * .4
    rough, metal, painted = surface_map[..., 0], surface_map[..., 1], surface_map[..., 2]
    chipped = np.clip((edge * (.55 + fine) - .62) * 4, 0, 1) * painted * wear
    film = np.clip(coarse * 1.5 - .55, 0, 1) * (.35 + .65 * fine) * .07 * grime
    dirt = np.clip(1 - ao, 0, 1) ** 1.4 * (.55 + .45 * fine) * .55 * grime
    bright = 1 + (fine - .5) * .1 + edge * (1 - painted) * .16 * wear
    colour = base * bright[..., None]
    colour = colour * (1 - chipped[..., None]) + np.array([.42, .44, .45]) * chipped[..., None]
    colour = colour * (1 - film[..., None]) + np.array([.42, .47, .46]) * film[..., None]
    colour = colour * (1 - dirt[..., None]) + np.array([.030, .034, .030]) * dirt[..., None]
    rough = np.clip(rough + (coarse - .5) * .16 + film * 1.2 + dirt * .5 - edge * .08, .08, 1)
    metal = np.clip(metal * (1 - film * 1.5) * (1 - dirt) + chipped * .75, 0, 1)
    return colour, np.stack([rough, metal], -1)


def dilate(base, surface_map, bump, ao, filled) -> dict:
    """Extend every chart into the gaps so mipmaps do not pick up the background."""
    rows, columns = distance_transform_edt(~filled, return_distances=False, return_indices=True)

    def spread(image):
        return image[rows, columns]

    colour = np.round(srgb(spread(base)) * 255).astype(np.uint8)
    bumps = np.round((spread(bump) * .5 + .5) * 255).astype(np.uint8)
    orm = np.stack([spread(ao), spread(surface_map[..., 0]), spread(surface_map[..., 1])], -1)
    return {'base': colour, 'normal': bumps, 'orm': np.round(np.clip(orm, 0, 1) * 255).astype(np.uint8)}
