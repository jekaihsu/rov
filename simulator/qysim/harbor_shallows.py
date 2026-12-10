"""Harbour shallows: a calm in-port training site for the directed prologue.

Real ROV teams often run first watches inside a sheltered harbour rather than in a pool. This site is ordinary
scenario data for the existing physics (AGENTS.md): piles and debris reuse the same builders as
``harbor_inspection``; currents, visibility and holding forces are provisional presentation choices, not surveys.

Layout (NED metres, origin at the launch lane):

* seabed 6 m (within the 4–8 m training band), overcast morning, slack tide, visibility 7 m as in
  ``harbor_inspection`` (the same harbour water);
* the vehicle starts just after the splash, settling at 3.5 m below the transom about 9 m short of pile 2. It is
  slightly buoyant and rises about 0.05 m/s while locked, so it is still under water when the pilot takes over
  (the waterline view is not a place to hand over control);
* three concrete piles on a short jetty face, pile 2 dead ahead and inside the start visibility cone;
* a floating pontoon with marker, anchor chain and a mid-depth shackle (the last photo station);
* a crab pot (about 0.75 m across, 0.66 m tall) on the bed beside pile 2, a tyre, cut cable and rubble;
* fish schools parked between the piles (a jetty is an artificial reef);
* the spool sits south of the start so the tether rises aft of the camera when the pilot faces the piles;
* a light northward set at mid-water (0.18 kn) drifts an unlocked vehicle toward pile 2 when the sticks are
  released at working depth. The surface layer is near still (0.03 kn) in the lee of the jetty (provisional
  values, not a survey).

No full quay Wall (kind=quay): the viewer's 20 m quay back-face only matches harbour_inspection's wide cope.
A plain backdrop wall, 2 m above the water like a working quay, keeps a depth cue without that mesh/collision
mismatch; the viewer dresses it as a quay face (viewer/harbor_shallows_scene.js). Objectives are stand-off poses
2.3 m short of each landmark, facing it, so every photo station puts the landmark in the middle of the frame.
"""
from __future__ import annotations

from . import site_dressing as dressing
from .scenarios import TI_SHELTERED, Objective, Scenario
from .weather import story_weather
from .world import Box, CurrentProfile, Cylinder, SnagFeature, Wall

STRINGS = {
    "name": "港內避風淺水區",
    "brief": "陰天上午、平潮的港內淺水訓練：先認樁、蟹籠與浮碼頭錨鏈，不出港。",
    "pile_2": "2 號樁編號牌",
    "crab_pot": "海底蟹籠",
    "shackle": "浮碼頭錨鏈卸扣",
    "surface": "回投放點",
}

SEABED = 6.0
VISIBILITY_M = 7.0
START = (-3.5, 0.0, 3.5)
START_HEADING = 0.0
SPOOL = (-9.0, 0.0, 0.0)
TETHER_LENGTH = 22.0
CURRENT_KN = 0.18
SURFACE_KN = 0.03
BOTTOM_KN = 0.08
CURRENT_DIR = 0.0
# Number plate on pile 2's south face (pile radius 0.65 m at north 6 m).
PILE_2_FACE = (5.3, 0.0, 2.8)
PILE_2 = (3.0, 0.0, 2.8)
# Crab pot on the bed off pile 2's east toe; the station sits half a metre above its lid.
CRAB_POT_BASE = (5.0, 1.9, SEABED)
CRAB_POT_FACE = (5.0, 1.9, 5.5)
CRAB_POT = (2.9, 1.1, 5.1)
SHACKLE_FACE = (7.0, -2.8, 2.8)
SHACKLE = (5.0, -1.9, 2.8)
FISH = (
    {"home": (4.0, -1.8, 2.8), "count": 48},
    {"home": (5.5, 1.6, 2.6), "count": 56},
    {"home": (3.2, 0.4, 3.4), "count": 40},
)


def _piles(sea: float) -> list:
    specs = (
        ("Harbor pile 1", 5.0, -3.2, 0.55),
        ("Harbor pile 2", 6.0, 0.0, 0.65),
        ("Harbor pile 3", 5.0, 3.2, 0.55),
    )
    obs = []
    for name, north, east, radius in specs:
        obs.append(Cylinder(name, (north, east, -1.2), (north, east, sea), radius, "pile"))
    obs.append(Box("Jetty deck", (5.5, 0.0, -1.5), (2.8, 5.0, 0.35), 0, "deck"))
    return obs


def _pontoon_and_chain(sea: float) -> list:
    obs = [
        Box("Pontoon float", (7.8, -2.8, -0.35), (2.2, 1.3, 0.45), 15, "deck"),
        Cylinder("Pontoon marker", (7.8, -2.8, 0.4), (7.8, -2.8, 1.2), 0.22, "debris_pipe"),
        Cylinder("Pontoon chain upper", (7.0, -2.8, 0.4), (7.0, -2.8, 2.5), 0.045, "debris_pipe"),
        Cylinder("Pontoon chain lower", (7.0, -2.8, 3.1), (7.0, -2.8, sea - 0.15), 0.045, "debris_pipe"),
        Box("Pontoon shackle", SHACKLE_FACE, (0.12, 0.1, 0.3), 35, "debris_block"),
        Box("Pontoon anchor block", (7.0, -2.8, sea - 0.25), (0.55, 0.45, 0.25), 10, "debris_block"),
    ]
    dressing.snaggable(obs[-2:], dressing.SNAG_HOLD_DEBRIS)
    return obs


def _bed_props(sea: float) -> list:
    # Same snag capsule as harbour_inspection's crab pot; the viewer seats the pot model on it.
    crab = SnagFeature("Harbor crab pot", CRAB_POT_BASE, 0.4, 0.66, item="debris")
    tyre = Box("Harbor tyre", (3.5, -2.2, sea - 0.13), (0.45, 0.45, 0.13), 40, "tyre")
    cable = Cylinder("Harbor cut cable", (3.0, 1.2, sea - 0.08), (5.2, 0.3, sea - 0.08), 0.06, "debris_pipe")
    rubble = SnagFeature("Harbor rubble", (8.5, 1.2, sea), 0.35, 0.4, item="rock")
    rope = SnagFeature("Harbor rope tangle", (5.5, -1.6, sea), 0.22, 0.28, item="rope")
    return dressing.snaggable([tyre, cable], dressing.SNAG_HOLD_DEBRIS) + [crab, rubble, rope]


def harbor_obstacles_shallows(sea: float) -> list:
    """Piles, pontoon gear, bed props and a plain backdrop wall (not kind=quay)."""
    # Plain wall: poolWall mesh, no 20 m quay back-face. Faces the start so it reads as a quay line.
    # Reuse dress_quay / quay_debris for fenders, bollards, toe rock and bed clutter without the quay mesh.
    backdrop = Wall("Harbor backdrop", (14.0, 0.0, 0.0), 180, 60, -2.0, "wall")
    obs = [backdrop] + _piles(sea)
    obs += dressing.dress_quay(backdrop, sea, keep_clear=(0.0,))
    obs += dressing.quay_debris(backdrop, sea)
    obs += _pontoon_and_chain(sea)
    obs += _bed_props(sea)
    return obs


def harbor_shallows() -> Scenario:
    sea = SEABED
    return Scenario(
        "harbor_shallows", STRINGS["name"], STRINGS["brief"],
        seabed_depth=sea, biome="harbor", visibility_m=VISIBILITY_M, seabed_type="mud",
        water_type="harbour",
        # Same near-bed turbid layer as harbor_inspection: the same harbour water, no documented reason to differ.
        bnl_height_m=2.0, bnl_mg_l=2.0,
        obstacles=harbor_obstacles_shallows(sea),
        current=CurrentProfile(
            SURFACE_KN, CURRENT_DIR,
            CURRENT_KN, CURRENT_DIR,
            BOTTOM_KN, CURRENT_DIR,
            TI_SHELTERED,
        ),
        start_pos=START, start_heading_deg=START_HEADING, spool_pos=SPOOL,
        tether_length=TETHER_LENGTH,
        # The location card reads "Overcast morning" (viewer/story/prologue_copy.js).
        weather=story_weather("morning", 0.9, 1),
        objectives=[
            Objective("inspect", STRINGS["pile_2"], PILE_2, 1.2, hold_s=3, face_point=PILE_2_FACE),
            Objective("inspect", STRINGS["crab_pot"], CRAB_POT, 1.2, hold_s=3, face_point=CRAB_POT_FACE),
            Objective("inspect", STRINGS["shackle"], SHACKLE, 1.2, hold_s=3, face_point=SHACKLE_FACE),
            Objective("surface", STRINGS["surface"], (SPOOL[0] + 2.0, 0.0, 0.5), 3),
        ],
        fish_schools=[dict(spec) for spec in FISH],
        time_limit_s=1200,
    )
