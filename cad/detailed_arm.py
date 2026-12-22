"""Geometry of the stand-in work arm: original links in the style of the detailed gripper, plus that gripper.

Joint positions, link lengths and motion are those of viewer/vehicle_models.js manipulator(): shoulder to elbow
0.32 m, elbow to wrist 0.30 m, wrist to finger tips 0.165 m. The CAD gripper is drawn at 70 % so that its clamp
sits on the wrist hinge and its tips keep that reach. Its four-bar linkage moves in viewer/work_arm.js.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from detailed_bake import MeshSet, drop_hidden, load_mesh_set, repaint, simplify
from detailed_shapes import capsule, lathe, move, prism, rounded, tube

SHOULDER_TO_ELBOW = 320.
ELBOW_TO_WRIST = 300.
GRIP_SCALE = .7
CLAMP = 83.
PLATE = ('#59656d', .4, .5, False)
DARK = ('#23292d', .48, 0, False)
STEEL = ('#c3c9ce', .28, .9, False)
PAINT = ('#d98412', .42, 0, True)
GRIP_FINISH = {
    'cheek': PAINT,
    'finger|front_cap|rear_cap': PLATE,
    'tube': ('#465159', .4, .5, False),
    'clamp_.*': ('#6b7880', .4, .5, False),
    'drive_arm|idle_arm|pad_plate|link|crosshead': ('#aab3b9', .32, .85, False),
    'plug_sleeve': DARK,
}
# Port-side bodies of each moving gripper part. The starboard side reuses the same meshes, turned half a turn.
GRIP_PARTS = {
    'grip_crosshead': (r'(crosshead|lead_nut|nut_screws.*)$', 260),
    'grip_link': (r'(link_p[ab]|pin_f_p|clips_f_p.*)$', 260),
    'grip_drive': (r'(arm_drive_p|pin_e_p|clips_e_p.*)$', 420),
    'grip_idle': (r'arm_idle_p$', 240),
    'grip_finger': (r'(finger_p|pad_p|pad_plate_p|pad_screws_p.*|pin_[cd]_p|clips_[cd]_p.*)$', 700),
}
SKIPPED = r'(port_cable|bush_.*|(link|arm_drive|arm_idle|pin_[cdef]|clips_[cdef]|finger|pad.*)_s.*)$'
# Linkage pivots in CAD millimetres (port, forward).
PIVOTS = {'grip_crosshead': (0, 32), 'grip_link': (13, 32), 'grip_drive': (32, 54), 'grip_idle': (46, 44),
          'grip_finger': (48.838, 94.651)}


@dataclass
class Part:
    """A rigid node: light mesh and detailed bodies in the rest pose, in metres."""

    name: str
    parent: str | None
    pivot: tuple
    low: np.ndarray | None = None
    high: MeshSet | None = None
    crease: float = 38.


def bolt_ring(count, radius, size, height, base, axis, centre=(0, 0)):
    """Socket-head screws on a circle. Only the detailed version carries them."""
    parts = []
    for index in range(count):
        angle = (index + .5) * 2 * np.pi / count
        spot = (centre[0] + radius * np.cos(angle), centre[1] + radius * np.sin(angle))
        profile = [(base, size), (base + height * .8, size), (base + height, size * .85), (base + height, size * .5),
                   (base + height * .4, size * .45), (base + height * .4, 0)]
        parts.append(lathe(profile, 18, spot, axis))
    return parts


def plate(length, start, end, inner, thickness, side, detail):
    """One side plate with lightening slots."""
    steps = 10 if detail else 5
    outline = capsule(length, start, end, steps)
    third = (length - 90) / 3
    slots = [rounded(third - 16, 17, 8.4, 5 if detail else 2, (45 + third * (i + .5), 0)) for i in range(3)]
    slab = prism(outline, 0, thickness, slots)
    # Extrude outwards along +X or -X; the outline's width runs along the link (+Z).
    x = inner + slab[..., 2]
    turned = np.stack([side * x, slab[..., 1], slab[..., 0]], -1)
    return turned if side < 0 else turned[:, ::-1]


def hinge(reach, detail):
    """Pin with two capped ends along X."""
    sides = 36 if detail else 16
    profile = [(-reach - 7, 0), (-reach - 7, 9), (-reach - 5, 13), (-reach, 13), (-reach, 10), (reach, 10),
               (reach, 13), (reach + 5, 13), (reach + 7, 9), (reach + 7, 0)]
    return lathe(profile, sides, axis='x')


def actuator(start, body, rod, y, detail):
    """Electric cylinder: painted band, dark barrel, polished rod and end eyes."""
    sides = 32 if detail else 14
    barrel = lathe([(start, 0), (start, 11), (start + 4, 15), (body - 4, 15), (body, 11), (body, 0)], sides, (0, y))
    shaft = lathe([(body, 6), (rod, 6)], sides // 2 * 2, (0, y))
    band = lathe([(start + 16, 15.6), (start + 40, 15.6)], sides, (0, y))
    eyes = [move(prism(rounded(22, 26, 6, 3), -9, 9), y=y, z=z) for z in (start - 6, rod + 2)]
    return [(DARK, barrel), (STEEL, shaft), (PAINT, band), *[(PLATE, eye) for eye in eyes]]


def link_shapes(length, inner, detail, body, rod):
    """Fork of two plates, cross tubes, the actuator and two clipped hoses."""
    items = [(PLATE, plate(length, 24, 21, inner, 6, side, detail)) for side in (-1, 1)]
    sides = 24 if detail else 8
    spots = [length * .27, length * .5] if length < 310 else [length * .25, length * .5, length * .76]
    for z in spots:
        items.append((STEEL, move(lathe([(-inner, 5.5), (inner, 5.5)], sides, axis='x'), y=-13, z=z)))
        if detail:
            for side in (-1, 1):
                cap = lathe([(inner + 5, 6), (inner + 7.6, 6), (inner + 8.2, 5), (inner + 8.2, 0)], 18, axis='x')
                items.append((STEEL, move(cap if side > 0 else cap * [-1, 1, -1], y=-13, z=z)))
    items += actuator(38, body, rod, 13, detail)
    for x in (-9, 9):
        # Upper hoses run on through the elbow; the forearm pair meets the gripper's rear connector.
        end = [(x, -19, length - 45), (x, -12, length - 14)] if length > 310 else [(x * .7, -8, 172), (x * .3, 3, 194)]
        path = [(x, -12, 14), (x, -21, 52), (x, -21, spots[-1]), *end]
        items.append((DARK, tube(path, 4.2, 14 if detail else 6)))
    items.append((PAINT, hinge(inner + 6, detail)))
    return items


def base_shapes(detail):
    """Slewing base: flange, turret and the shoulder clevis."""
    sides = 56 if detail else 26
    items = [
        (PLATE, lathe([(-44, 0), (-44, 70), (-42, 72), (-32, 72), (-30, 70), (-30, 46)], sides, axis='y')),
        (DARK, lathe([(-30, 46), (-22, 44), (-20, 42), (-20, 0)], sides, axis='y')),
    ]
    for side in (-1, 1):
        ear = prism(np.concatenate([[(-24, -20), (24, -20)], arc(21)]), 0, 8)
        x = 17 + ear[..., 2]
        turned = np.stack([side * x, ear[..., 1], ear[..., 0]], -1)
        items.append((PLATE, turned if side < 0 else turned[:, ::-1]))
    if detail:
        items += [(STEEL, ring) for ring in bolt_ring(8, 60, 5, 2.4, -30, 'y')]
    return items


def arc(radius):
    turns = np.linspace(0, np.pi, 7)
    return np.stack([radius * np.cos(turns), radius * np.sin(turns)], 1)


def joint_part(name, parent, pivot, builder) -> Part:
    """Light and detailed versions of one authored link, moved to its place in the straight rest pose."""
    detailed, bodies, owner = [], [], []
    for finish, triangles in builder(True):
        owner.append(np.full(len(triangles), len(bodies)))
        bodies.append(dict(part=name, color=finish[0], material='', finish='', surface=finish))
        detailed.append(triangles)
    offset = np.array(pivot, float)
    high = MeshSet(np.concatenate(detailed) * .001 + offset, np.concatenate(owner), bodies)
    low = np.concatenate([triangles for _, triangles in builder(False)]) * .001 + offset
    return Part(name, parent, pivot, low, high, 32.)


def gripper_parts(sources: Path, modules: Path, work: Path, wrist: float) -> list:
    """The whole CAD gripper split at its joints."""
    scale = GRIP_SCALE / 1000
    axes = np.array([[scale, 0, 0, 0], [0, 0, scale, 0], [0, -scale, 0, CLAMP * scale + wrist], [0, 0, 0, 1]])
    cad = repaint(load_mesh_set(sources / 'gripper.npz', axes), GRIP_FINISH)
    names = {body['name']: next((key for key, (pattern, _) in GRIP_PARTS.items()
                                 if re.match(pattern, body['name'])), 'grip_body') for body in cad.bodies}
    parts = []
    for key, budget in [('grip_body', 2800), *[(key, value[1]) for key, value in GRIP_PARTS.items()]]:
        keep = cad.bodies_where(lambda body: names[body['name']] == key and not re.match(SKIPPED, body['name']))
        high = drop_hidden(cad.pick(keep), rays=24)
        low = simplify(modules, high.triangles, budget, .0006, work / 'simplify')
        x, z = PIVOTS.get(key, (0, -CLAMP))
        parent = {'grip_body': 'arm_wrist', 'grip_link': 'grip_crosshead'}.get(key, 'grip_body')
        parts.append(Part(key, parent, (x * scale, 0, (z + CLAMP) * scale + wrist), low, high))
    return parts


def work_arm_parts(sources: Path, modules: Path, work: Path) -> list:
    elbow = SHOULDER_TO_ELBOW / 1000
    wrist = elbow + ELBOW_TO_WRIST / 1000
    parts = [
        joint_part('arm_yaw', None, (0, 0, 0), base_shapes),
        joint_part('arm_shoulder', 'arm_yaw', (0, 0, 0),
                   lambda detail: link_shapes(SHOULDER_TO_ELBOW, 27, detail, 190, 268)),
        joint_part('arm_elbow', 'arm_shoulder', (0, 0, elbow),
                   lambda detail: link_shapes(ELBOW_TO_WRIST, 39, detail, 118, 168)),
        joint_part('arm_wrist', 'arm_elbow', (0, 0, wrist), lambda detail: [(PAINT, hinge(45, detail))]),
    ]
    parts += gripper_parts(sources, modules, work, wrist)
    parts.append(Part('arm_tip', 'arm_wrist', (0, 0, wrist + .12)))
    return parts
