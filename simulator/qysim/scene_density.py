"""Collidable details that fill the open-water and wreck scenes (task T1, scene density).

Each builder returns ordinary obstacles for one scenario only; no other site, terrain or habitat changes.
The viewer (viewer/scene_density.js and structures.js) draws them by ``kind``:

- open water: a permanent site mooring a few metres off the start: a concrete sinker, ground chain, a short chain
  leg off the sinker, a synthetic rope riser and a short chain pendant under a fouled marker buoy (the usual
  make-up of a buoy mooring: chain where it chafes on the bed and under the float, light rope between).
  Moorings like this are where dive and survey boats tie up at an offshore site, and fish gather round them
  (the scenario places one school there).
- wreck survey: the bow anchor chain still runs from the windlass across the listed forecastle and over the
  starboard rail to the seabed, and a debris band of fallen plates, a collapsed derrick boom and a loose chain
  lies along the starboard side (wreck frame: +x bow, +y port, +z up, seabed at z = 1.2).

Chain and plates carry ``snag_hold`` for the tether snag model, like the other seabed fittings in
site_dressing.py. Dimensions are illustrative, not survey data.
"""

from __future__ import annotations

import math

from .site_dressing import SNAG_HOLD_DEBRIS, snaggable
from .world import Box, Cylinder

CHAIN_RADIUS = 0.09         # m, capsule round a stud-link chain of about 50 mm bar (same as the harbour chain)
ROPE_RADIUS = 0.024         # m, 48 mm synthetic mooring rope
PENDANT = 1.0               # m, chain pendant (with its swivel) hanging under the buoy
BUOY_RADIUS = 0.45          # m, 0.9 m diameter spar-shaped mooring buoy
BUOY_DRAFT = 0.95           # m, depth of the buoy's lower pole
SINKER_HALF = (0.6, 0.6, 0.35)


def _round(p) -> tuple:
    return tuple(round(float(x), 4) for x in p)


def _chain(prefix: str, nodes) -> list:
    return [Cylinder(f"{prefix} {i}", _round(a), _round(b), CHAIN_RADIUS, "mooring_chain")
            for i, (a, b) in enumerate(zip(nodes, nodes[1:]))]


def site_mooring(name: str, north: float, east: float, seabed: float) -> list:
    """Sinker, ground chain and a slightly curved riser (chain leg, then rope) to a marker buoy at the surface."""
    sinker = Box(f"{name} sinker", _round((north, east, seabed - SINKER_HALF[2])), SINKER_HALF, 25.0, "debris_block")
    ground = [(north + 0.5, east - 0.3, seabed - CHAIN_RADIUS), (north - 1.6, east + 1.2, seabed - CHAIN_RADIUS),
              (north - 3.4, east + 1.6, seabed - CHAIN_RADIUS)]
    # The riser leaves the sinker and rises with a little scope towards the buoy, which the current sets down-drift.
    top = (north - 0.8, east + 0.5, BUOY_DRAFT)
    riser = []
    bottom = seabed - SINKER_HALF[2] * 2
    rope_top = top[2] + PENDANT
    for i in range(7):
        t = i / 6
        bow = 0.9 * math.sin(math.pi * t)
        riser.append((north + (top[0] - north) * t - bow * 0.4, east + (top[1] - east) * t + bow,
                      bottom + (rope_top - bottom) * t))
    riser.append(top)
    buoy = Cylinder(f"{name} buoy", _round((top[0], top[1], -0.45)), _round(top), BUOY_RADIUS, "marker_buoy")
    seabed_parts = snaggable([sinker] + _chain(f"{name} ground chain", ground), SNAG_HOLD_DEBRIS)
    last = len(riser) - 2
    legs = [Cylinder(f"{name} riser {i}", _round(a), _round(b), *_riser_make_up(i, last))
            for i, (a, b) in enumerate(zip(riser, riser[1:]))]
    return seabed_parts + legs + [buoy]


def _riser_make_up(index: int, last: int) -> tuple:
    """Radius and kind of one riser segment: a chain leg off the sinker, rope, then the buoy's chain pendant."""
    if index in (0, last):
        return CHAIN_RADIUS, "mooring_chain"
    return ROPE_RADIUS, "hawser"


# Wreck-frame nodes (metres). The deck run follows the listed forecastle 0.07 m above the plating.
WRECK_ANCHOR_CHAIN = ((18.3, -1.4, 6.05), (19.0, -2.0, 4.82), (20.0, -3.0, 4.47), (21.0, -3.8, 4.25),
                      (21.6, -4.6, 3.95), (22.3, -5.6, 1.3), (23.4, -7.4, 1.29), (23.0, -9.8, 1.29))
# (centre, half size, yaw in the wreck frame, z tilt) of hull plates fallen along the starboard side.
WRECK_PLATES = (((12.0, -8.2), (1.1, 0.7, 0.03), 18.0), ((6.5, -9.4), (0.8, 0.55, 0.03), -32.0),
                ((-3.0, -8.0), (1.3, 0.6, 0.03), 64.0), ((-11.5, -9.0), (0.9, 0.7, 0.03), 8.0),
                ((16.5, -10.5), (0.7, 0.5, 0.03), -58.0))
WRECK_BOOM = ((1.5, -7.0, 1.45), (8.2, -10.8, 1.38))
WRECK_LOOSE_CHAIN = ((-6.0, -7.4, 1.29), (-7.8, -8.8, 1.29), (-9.0, -8.4, 1.29), (-10.4, -10.2, 1.29))
# A lost crab pot fetched up against the anchor chain on the seabed (the viewer draws the harbour crab-pot model
# inside this capsule, as for the harbour's mooring block).
WRECK_LOST_POT = (21.2, -8.6, 1.2)
POT_RADIUS = 0.5


def wreck_scatter(wreck) -> list:
    """Anchor chain, fallen plates, a derrick boom and a loose chain for the wreck ``wreck`` (a FieldMesh)."""
    def world(p):
        return _round(wreck.world_point(p))

    out = _chain("Wreck anchor chain", [world(p) for p in WRECK_ANCHOR_CHAIN])
    heading = wreck.heading_deg
    for i, ((x, y), half, yaw) in enumerate(WRECK_PLATES):
        centre = wreck.world_point((x, y, 1.2 + half[2]))
        # Box yaw is a compass bearing in NED; the wreck frame turns by the wreck heading (its y axis mirrored).
        out.append(Box(f"Wreck fallen plate {i + 1}", _round(centre), half, round(heading - yaw, 2), "wreck_plate"))
    out.append(Cylinder("Wreck derrick boom", world(WRECK_BOOM[0]), world(WRECK_BOOM[1]), 0.16, "debris_pipe"))
    out += _chain("Wreck loose chain", [world(p) for p in WRECK_LOOSE_CHAIN])
    x, y, z = WRECK_LOST_POT
    out.append(Cylinder("Wreck lost pot", world((x, y, z)), world((x, y, z + 0.1)), POT_RADIUS, "debris_block"))
    return snaggable(out, SNAG_HOLD_DEBRIS)
