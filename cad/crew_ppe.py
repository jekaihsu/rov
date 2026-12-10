"""Original closed work-PPE surfaces in the inherited rig's rest coordinates.

The source rig is 4.84 units tall. Foam panels are weighted only to the spine;
helmet, suspension and chin strap share the head transform. All opening edges
are authored curves, not face selections from the clothing triangulation.
"""
import math

import numpy as np


def spine_weights(point):
    """A continuous field shared by foam, binding and reflective patches."""
    blend = float(np.clip((point[1] - 2.70) / 0.52, 0.0, 1.0))
    blend = blend * blend * (3.0 - 2.0 * blend)
    return {'Abdomen': 1.0 - blend, 'Torso': blend}


class Surface:
    def __init__(self, kind, rigid=False):
        self.kind = kind
        self.rigid = rigid
        self.points = []
        self.faces = []
        self.uv = []
        self.colors = []
        self.color = (1., 1., 1., 1.)

    def grid(self, rows, uv=None, closed=False):
        offset = len(self.points)
        nr = len(rows)
        nc = len(rows[0])
        self.points.extend(point for row in rows for point in row)
        self.colors.extend([self.color] * (nr * nc))
        self.uv.extend(uv if uv is not None else [
            (c / max(1, nc - 1), r / max(1, nr - 1)) for r in range(nr) for c in range(nc)])
        for r in range(nr - 1):
            for c in range(nc if closed else nc - 1):
                nxt = (c + 1) % nc
                a = offset + r * nc + c
                b = offset + r * nc + nxt
                d = offset + (r + 1) * nc + c
                e = offset + (r + 1) * nc + nxt
                self.faces.extend(((a, b, e), (a, e, d)))

    def solid_grid(self, front, back):
        """Closed foam panel: back winding reversed, seam vertices welded."""
        offset = len(self.points)
        nr = len(front)
        nc = len(front[0])
        self.grid(front)
        back_offset = len(self.points)
        self.grid(back)
        back_faces = 2 * (nr - 1) * (nc - 1)
        self.faces[-back_faces:] = [tuple(reversed(face)) for face in self.faces[-back_faces:]]
        boundary = list(range(nc))
        boundary += [r * nc + nc - 1 for r in range(1, nr)]
        boundary += [(nr - 1) * nc + c for c in range(nc - 2, -1, -1)]
        boundary += [r * nc for r in range(nr - 2, 0, -1)]
        for i, local in enumerate(boundary):
            nxt = boundary[(i + 1) % len(boundary)]
            a, b = offset + local, offset + nxt
            c, d = back_offset + local, back_offset + nxt
            self.faces.extend(((a, c, d), (a, d, b)))

    def tube(self, path, radius, segments=6):
        points = np.asarray(path, float)
        rows = []
        for i, point in enumerate(points):
            tangent = points[min(i + 1, len(points) - 1)] - points[max(0, i - 1)]
            tangent /= np.linalg.norm(tangent)
            reference = np.array([0., 0., 1.]) if abs(tangent[2]) < .8 else np.array([1., 0., 0.])
            across = np.cross(tangent, reference)
            across /= np.linalg.norm(across)
            up = np.cross(tangent, across)
            thickness = radius[i] if hasattr(radius, '__len__') else radius
            rows.append([point + thickness * (math.cos(a) * across + math.sin(a) * up)
                         for a in np.linspace(0, 2 * math.pi, segments, endpoint=False)])
        self.grid(rows, closed=True)

    def result(self):
        points = np.asarray(self.points, float)
        weight = ({'Head': 1.0} if self.rigid else None)
        return {'kind': self.kind, 'rest': points,
                'indices': np.asarray(self.faces, np.int32).reshape(-1),
                'weights': [weight.copy() if weight is not None else spine_weights(p) for p in points],
                'uv': np.asarray(self.uv, float), 'colors': np.asarray(self.colors, float)}


def build_vest(spec):
    foam = Surface('Vest')
    tape = Surface('VestTape')
    # Front panels curve around the ribs. Narrow upper tabs leave real armholes.
    heights = np.array([2.72, 2.76, 2.88, 3.02, 3.18, 3.35, 3.48, 3.62, 3.76, 3.88, 3.95])
    inner = np.array([.045, .035, .035, .035, .035, .040, .065, .125, .185, .215, .230])
    outer = np.array([.425, .450, .455, .445, .445, .455, .445, .405, .370, .345, .330])
    width = float(spec.get('shoulder', 1))
    waist = float(spec.get('waist', 1))
    chest = float(spec.get('chest', 0)) * (4.84 / 1.75)
    for side in (-1, 1):
        front = []
        back = []
        for y, lo, hi in zip(heights, inner, outer):
            k = waist + (width - waist) * np.clip((y - 2.72) / 1.23, 0, 1)
            row = []
            rear = []
            for u in np.linspace(0, 1, 9):
                x = lo + (hi - lo) * u
                z = .025 + .405 * math.sqrt(max(.05, 1 - (x / .56) ** 2))
                z += chest * np.clip((y - 3.0) / .5, 0, 1)
                taper = np.clip((y - 3.60) / .35, 0, 1)
                z -= .22 * taper * taper * (3 - 2 * taper)
                # Broad, shallow sewn foam channels, not a hard featureless block.
                z += .006 * math.sin(u * math.pi) * math.sin((y - 2.72) * 9.0)
                row.append([side * x * k, y, z])
                rear.append([side * x * k, y, z - .075])
            front.append(row if side == 1 else row[::-1])
            back.append(rear if side == 1 else rear[::-1])
        foam.solid_grid(front, back)
        perimeter = list(front[0])
        perimeter += [row[-1] for row in front[1:]]
        perimeter += list(front[-1][-2::-1])
        perimeter += [row[0] for row in front[-2:0:-1]]
        perimeter.append(perimeter[0])
        foam.color = (.035, .035, .035, 1.)
        foam.tube(perimeter, .008, segments=5)
        foam.color = (1., 1., 1., 1.)
        for low, high in ((2.96, 3.045), (3.38, 3.465)):
            rows = []
            for y in (low, (low + high) / 2, high):
                k = waist + (width - waist) * np.clip((y - 2.72) / 1.23, 0, 1)
                row = []
                for x in np.linspace(.075, .405, 9):
                    z = .025 + .405 * math.sqrt(max(.05, 1 - (x / .56) ** 2))
                    z += chest * np.clip((y - 3.0) / .5, 0, 1) + .009
                    row.append([side * x * k, y, z])
                rows.append(row if side == 1 else row[::-1])
            tape.grid(rows)
    # Broad back panel, with a shallow curved neck opening and rounded lower corners.
    front = []
    rear = []
    for v in np.linspace(0, 1, 13):
        row = []
        back_row = []
        for u in np.linspace(-1, 1, 17):
            y = 2.72 + v * (1.20 - .12 * (1 - u * u) * v ** 5)
            x = u * (.455 - .12 * v ** 4) * (waist + (width - waist) * v)
            depth = np.interp(y, [2.72, 2.9, 3.15, 3.5, 3.9], [.46, .37, .34, .40, .45])
            z = -.025 - depth * math.sqrt(max(.15, 1 - (x / (.57 * width)) ** 2))
            row.append([x, y, z])
            back_row.append([x, y, z + .065])
        front.append(row[::-1])
        rear.append(back_row[::-1])
    foam.solid_grid(front, rear)
    # Foam shoulder bridges connect front tabs to the rear, away from the arm.
    for side in (-1, 1):
        front = []
        rear = []
        for t in np.linspace(0, 1, 13):
            row = []
            lower = []
            for x in np.linspace(.23, .33, 5):
                start_z = .025 + .405 * math.sqrt(1 - (x / .56) ** 2) + chest - .22
                end_z = -.025 - .45 * math.sqrt(1 - (x / .57) ** 2)
                z = start_z + (end_z - start_z) * t
                end_y = 3.92 - .12 * (1 - (x / .335) ** 2)
                y = 3.95 + (end_y - 3.95) * t + .21 * math.sin(math.pi * t)
                row.append([side * x * width, y, z])
                lower.append([side * x * width, y - .045, z])
            front.append(row if side == 1 else row[::-1])
            rear.append(lower if side == 1 else lower[::-1])
        foam.solid_grid(front, rear)
    # Rear reflective bars follow exactly the same smooth spine weight field.
    for low, high in ((2.98, 3.06), (3.38, 3.46)):
        rows = []
        for y in (low, high):
            row = []
            for x in np.linspace(-.39 * width, .39 * width, 15):
                depth = np.interp(y, [2.72, 2.9, 3.15, 3.5, 3.9], [.46, .37, .34, .40, .45])
                z = -.035 - depth * math.sqrt(max(.15, 1 - (x / (.57 * width)) ** 2))
                row.append([x, y, z])
            rows.append(row[::-1])
        tape.grid(rows)
    # Two front retention straps and their small rectangular adjuster frames.
    foam.color = (.025, .027, .030, 1.)
    for y in (2.83, 3.19):
        rows = []
        for yy in (y - .025, y + .025):
            row = []
            for x in np.linspace(-.445 * waist, .445 * waist, 23):
                zz = .045 + .405 * math.sqrt(max(.05, 1 - (x / (.56 * waist)) ** 2))
                zz += chest * np.clip((yy - 3.0) / .5, 0, 1)
                row.append([x, yy, zz])
            rows.append(row)
        foam.grid(rows)
        foam.color = (.065, .065, .065, 1.)
        z = .468 + chest * np.clip((y - 3.0) / .5, 0, 1)
        frame = [[-.042, y - .035, z], [.042, y - .035, z], [.042, y + .035, z],
                 [-.042, y + .035, z], [-.042, y - .035, z]]
        foam.tube(frame, .008, segments=5)
        foam.color = (.025, .027, .030, 1.)
    # Retention webbing continues around both ribs to the rear foam. Each closed
    # ribbon has three path stations (20 triangles); four straps add only 80.
    foam.color = (.025, .027, .030, 1.)
    for y in (2.83, 3.19):
        fit = waist + (width - waist) * np.clip((y - 2.72) / 1.23, 0, 1)
        depth = np.interp(y, [2.72, 2.9, 3.15, 3.5, 3.9], [.46, .37, .34, .40, .45])
        front_z = .045 + .405 * math.sqrt(1 - (.445 / .56) ** 2)
        front_z += chest * np.clip((y - 3.0) / .5, 0, 1)
        back_x = .445 * fit
        back_z = -.035 - depth * math.sqrt(max(.15, 1 - (back_x / (.57 * width)) ** 2))
        for side in (-1, 1):
            path = [(side * .445 * waist, front_z), (side * .415 * fit, -.020),
                    (side * back_x, back_z)]
            outer = []
            inner = []
            offsets = (.025, -.025) if side == 1 else (-.025, .025)
            for x, z in path:
                outer.append([[x, y + dy, z] for dy in offsets])
                inner.append([[x - side * .009, y + dy, z] for dy in offsets])
            foam.solid_grid(outer, inner)
    return [foam.result(), tape.result()]


def build_helmet(spec, head_points=None):
    shell = Surface('Helmet', rigid=True)
    straps = Surface('HatBand', rigid=True)
    scale = float(spec.get('head', 1.0))
    # The scalp is ~0.50 units wide; shell clearance is 0.025 units per side.
    cx, cy, cz = 0., 4.49, -.065
    rx, rz, rise = .295 * scale, .345 * scale, .310 * scale
    if head_points is not None and len(head_points):
        points = np.asarray(head_points)
        crown = points[points[:, 1] > np.percentile(points[:, 1], 65)]
        if len(crown):
            cx = float((crown[:, 0].min() + crown[:, 0].max()) / 2)
    rows = []
    for phi in np.linspace(0, math.pi / 2 - .03, 12):
        rows.append([[cx + rx * math.cos(phi) * math.cos(a), cy + rise * math.sin(phi),
                      cz + rz * math.cos(phi) * math.sin(a)]
                     for a in np.linspace(0, 2 * math.pi, 40, endpoint=False)])
    shell.grid(rows[::-1], closed=True)
    pole = len(shell.points)
    shell.points.append([cx, cy + rise, cz])
    shell.colors.append((1., 1., 1., 1.))
    shell.uv.append((.5, 1.))
    for i in range(40):
        shell.faces.append((pole, (i + 1) % 40, i))
    # A rolled lip and short front peak. The rear and sides stay close to the shell.
    rows = []
    for t in (0., .3, .7, 1.):
        row = []
        for a in np.linspace(0, 2 * math.pi, 40, endpoint=False):
            extension = .018 + .065 * max(0, math.sin(a)) ** 5
            x = cx + (rx + extension * t * .45) * math.cos(a)
            z = cz + (rz + extension * t) * math.sin(a)
            row.append([x, cy - .008 - .010 * math.sin(t * math.pi), z])
        rows.append(row)
    shell.grid(rows, closed=True)
    # Narrow central stiffening ridge, following the dome rather than hovering above it.
    ridge = []
    for a in np.linspace(-1.35, 1.35, 27):
        ridge.append([cx, cy + rise * math.cos(a) + .012, cz + rz * math.sin(a)])
    shell.tube(ridge, .012, segments=6)
    # Visible lower suspension band.
    rows = []
    for y in (cy - .025, cy + .014):
        rows.append([[cx + (rx - .010) * math.cos(a), y, cz + (rz - .010) * math.sin(a)]
                     for a in np.linspace(0, 2 * math.pi, 40, endpoint=False)])
    straps.grid(rows, closed=True)
    # Webbing follows the temples, jaw and chin. A flat ribbon has the width of a
    # work-helmet strap (about 8 mm after runtime scaling), rather than a rope.
    for side in (-1, 1):
        path = np.asarray([[side * .262, 4.49, .015], [side * .255, 4.36, .015],
                           [side * .245, 4.22, .035], [side * .175, 4.14, .080],
                           [side * .065, 4.09, .130], [0., 4.09, .130]])
        rows = []
        for p in path:
            rows.append([p + [0., 0., -.012], p + [0., 0., .012]])
        front = rows
        back = []
        for i, row in enumerate(rows):
            tangent = path[min(i + 1, len(path) - 1)] - path[max(0, i - 1)]
            normal = np.cross(tangent, [0., 0., 1.])
            normal /= np.linalg.norm(normal)
            back.append([p + normal * .008 for p in row])
        straps.solid_grid(front, back)
        # Rear stabilising branch meets the main strap below the ear.
        straps.tube([[side * .24, 4.48, -.21], [side * .26, 4.36, -.11],
                     [side * .245, 4.22, .035]], .008, segments=5)
    return [shell.result(), straps.result()]


def build_ppe(kind, spec, head_points=None):
    if kind == 'vest':
        return build_vest(spec)
    if kind == 'helmet':
        return build_helmet(spec, head_points)
    raise ValueError(f'unknown PPE kind: {kind}')


def ponytail(spec, head_points=None):
    """A compact tied tail below the rear suspension; closed and head-weighted."""
    tail = Surface('Hair', rigid=True)
    length = .32 + min(float(spec.get('ponytail', 0)), .24) * .65
    path = []
    radius = []
    for t in np.linspace(0, 1, 10):
        path.append([.010 * math.sin(t * 3), 4.42 - length * t, -.32 - .10 * math.sin(t * 1.6)])
        radius.append(.075 * (1 - .76 * t) + .018 * math.sin(t * math.pi))
    tail.tube(path, radius, segments=12)
    # Flat end caps reuse ring vertices; normals remain smooth along the strands.
    for ring, point, reverse in ((0, path[0], True), (9 * 12, path[-1], False)):
        centre = len(tail.points)
        tail.points.append(point)
        tail.uv.append((.5, .5))
        tail.colors.append((1., 1., 1., 1.))
        for i in range(12):
            face = (centre, ring + i, ring + (i + 1) % 12)
            tail.faces.append(tuple(reversed(face)) if reverse else face)
    # Tie stays in the hair primitive and follows the same rigid head binding.
    tail.color = (.13, .13, .13, 1.)
    ring = []
    for a in np.linspace(0, 2 * math.pi, 17):
        ring.append([.077 * math.cos(a), 4.37, -.337 + .077 * math.sin(a)])
    tail.tube(ring, .009, segments=5)
    return tail.result()
