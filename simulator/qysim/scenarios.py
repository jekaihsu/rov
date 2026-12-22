"""Training scenarios, random scenario generator, objectives and scoring.

A scenario defines the site (obstacles, seabed, current profile, visibility), the
start state (ROV pose, spool position, tether length, optional pre-wrapped cable)
and an ordered list of objectives. ``Scorer`` tracks objectives and penalties
(impacts, tether over-tension, tether break) during the run.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

import json
from pathlib import Path

from . import site_dressing as dressing
from . import scene_density
from .cable_watch import crossing, repaired_crossing
from .fleet_names import WRECK_NAME
from .flow import Tide
from .sea import IrregularSea
from .silt import seabed_type_for as silt_seabed_type
from .weather import story_weather
from .wind_watch import wind_return, wind_set, wind_shadow
from .world import Box, Cylinder, CurrentProfile, FieldMesh, SnagFeature, Wall

ASSETS = Path(__file__).resolve().parent / "assets"
STRINGS = {
    "pool_name": "室內測試水池",
    "pool_brief": "潮間帶工作隊的首次操控練習。",
    "pool_walls": ("池北壁", "池南壁", "池東壁", "池西壁"),
}


@dataclass
class Objective:
    kind: str                      # checkpoint / inspect / station_keep / untangle / surface
    label: str
    point: tuple = (0.0, 0.0, 0.0)  # NED
    radius: float = 1.5
    hold_s: float = 0.0
    face_point: tuple | None = None   # inspect: the ROV must face this point
    standoff: tuple = (0.8, 2.5)      # inspect: allowed distance to the target surface
    target: str = ""                  # untangle: obstacle name
    done: bool = False
    progress: float = 0.0

    def as_dict(self) -> dict:
        return {"kind": self.kind, "label": self.label, "point": list(self.point), "radius": self.radius,
                "hold_s": self.hold_s, "done": self.done, "progress": round(self.progress, 2),
                "target": self.target}


@dataclass
class Scenario:
    key: str
    name: str
    brief: str
    seabed_depth: float = 30.0
    obstacles: list = field(default_factory=list)
    current: CurrentProfile = field(default_factory=CurrentProfile)
    visibility_m: float = 12.0
    start_pos: tuple = (0.0, 0.0, 3.0)
    start_heading_deg: float = 0.0
    spool_pos: tuple = (-3.0, 0.0, 0.0)
    tether_length: float = 40.0
    prewrap: dict | None = None          # {"pile": name, "turns": 1.25, "depth": 10}
    tether: dict | None = None           # optional TetherParams overrides, e.g. {"density": 1150}
    objectives: list = field(default_factory=list)
    time_limit_s: float = 900.0
    seed: int | None = None
    biome: str = "temperate"
    # Optional simulated vehicle-link setup (see comms.CommsLink); None keeps a healthy link.
    link: dict | None = None
    # Sediment and near-bed turbid layer (silt.py). Provisional site values, not measurements.
    seabed_type: str | None = None      # fluff / mud / silt / sand / gravel / rock; None: from biome
    bnl_height_m: float = 0.0           # e-folding height of the near-bed turbid layer
    bnl_mg_l: float = 0.0               # extra suspended sediment at the bed, mg/L
    water: str = "salt"                  # "salt" or "fresh": pressure-to-depth density of the site
    # Optional trim inputs. Absent: buoyancy stays the published residual. See qysim/trim.py.
    water_density: float | None = None   # kg/m³; None does not change physics
    equipment: tuple = ()                # extra tools: gripper, camera, lamp
    enclosed: bool = False               # walled pool or tank: DVL beams reverberate off the walls
    # Optical water type for the viewer's colour (oceanic / coastal / shelf / harbour / fresh_clear);
    # None: from the biome (water_type_for). Presentation only; it does not change physics or visibility_m.
    water_type: str | None = None
    # Optional scenario-placed fish schools ({"home": (n, e, d), "count": int}); None: the biome's random schools.
    fish_schools: list | None = None
    # Optional dense habitat patches added to the biome layout (ecology.add_patches); None: the layout alone.
    habitat_patches: list | None = None

    # Preserve the seeded benthic layout when moving a launch point horizontally.
    habitat_origin: tuple | None = None
    # Horizontal approach used by the assisted near-start. None uses start_pos. A launch that already
    # sits beside the subject keeps the original surface approach so the near point stays in open water.
    near_from: tuple | None = None
    start_pitch_deg: float = 0.0
    # Arm depth hold on the spawn depth once the motors are free, and keep the launch attitude until the
    # pilot moves heave, pitch or yaw. Presentation of the launch only: the depth loop itself is unchanged.
    start_depth_hold: bool = False
    # The pilot's lamp switch at launch (rc right_switch 0, 1 or 2): a deep, dark site is entered with the lamps
    # already on, as a pilot switches them on during the descent. The pilot can switch them off at any time.
    start_lamps: int = 0
    # Optional presentation weather (qysim/weather.py). Story scenarios only; None: the viewer's clear morning.
    weather: dict | None = None

    def summary(self) -> dict:
        from .aquaculture import layout
        return {"key": self.key, "name": self.name, "brief": self.brief, "seed": self.seed,
                "visibility_m": self.visibility_m, "time_limit_s": self.time_limit_s,
                "tether_length": self.tether_length, "biome": self.biome,
                "seabed_type": silt_seabed_type(self.biome, self.seabed_type),
                "bnl_height_m": self.bnl_height_m, "bnl_mg_l": self.bnl_mg_l,
                "water_type": water_type_for(self.biome, self.water_type, self.water),
                **({"weather": dict(self.weather)} if self.weather else {}),
                **({"start_depth_hold": True} if self.start_depth_hold else {}),
                **({"start_lamps": int(self.start_lamps)} if self.start_lamps else {}),
                **({"aquaculture": _aquaculture_summary(self.key)}
                   if is_pen_site(self.key) else {})}


WATER_TYPES = ("oceanic", "coastal", "shelf", "harbour", "fresh_clear")


def water_type_for(biome: str, explicit: str | None = None, water: str = "salt") -> str:
    """Optical water type of a site, loosely after Jerlov's classes (assumed per biome, not measured):
    clear tropical reef water is oceanic (Jerlov I-III), seagrass flats clear coastal (1-3), temperate shelf
    sites such as offshore wind, jackets and wrecks coastal 3-7 ("shelf"), harbours coastal 7-9; a pool is
    clear fresh water."""
    if explicit in WATER_TYPES:
        return explicit
    if water == "fresh":
        return "fresh_clear"
    return {"reef": "oceanic", "seagrass": "coastal", "harbor": "harbour"}.get(biome, "shelf")


# Scenario currents are provisional assumptions, not site measurements (AGENTS.md: replace with
# X1 / site data when available). Streamwise turbulence intensity per setting: tidal channels about
# 10-15 % (Islay 12-13 %), open shelf ~10 %, sheltered harbours ~5-8 % (assumed).
TI_TIDAL = 0.12
TI_OFFSHORE = 0.10
TI_SHELTERED = 0.08
# Random scenarios draw a sea type: (surface knots range, turbulence range, tide kind or None).
RANDOM_SEAS = {
    "harbour": ((0.2, 1.0), (0.05, 0.10), "rectilinear"),
    "tidal_channel": ((1.0, 3.0), (0.10, 0.15), "rectilinear"),
    "offshore": ((0.3, 1.5), (0.08, 0.12), "rotary"),
}


# ── site builders ──────────────────────────────────────────────────────────
def jacket(cx: float, cy: float, seabed: float, half: float = 6.0, leg_r: float = 0.6,
           prefix: str = "J") -> list:
    """Four-legged jacket with horizontal and X braces."""
    top, bot = -3.0, seabed + 1.0
    legs = []
    obs = []
    for i, (sx, sy) in enumerate(((1, 1), (1, -1), (-1, -1), (-1, 1))):
        p_top = (cx + sx * half * 0.8, cy + sy * half * 0.8, top)
        p_bot = (cx + sx * half, cy + sy * half, bot)
        legs.append((p_top, p_bot))
        obs.append(Cylinder(f"{prefix} leg {'ABCD'[i]}", p_top, p_bot, leg_r, "jacket_leg"))

    def on_leg(i, z):
        (a, b) = legs[i]
        t = (z - a[2]) / (b[2] - a[2])
        return tuple(a[k] + (b[k] - a[k]) * t for k in range(3))

    levels = [z for z in (8.0, 18.0, 28.0) if z < seabed - 1.5]
    for z in levels:
        for i in range(4):
            obs.append(Cylinder(f"{prefix} brace {z:.0f}m {'ABCD'[i]}{'ABCD'[(i + 1) % 4]}",
                                on_leg(i, z), on_leg((i + 1) % 4, z), 0.25, "brace"))
    for z0, z1 in zip(levels[:-1], levels[1:]):
        for i in range(4):
            j = (i + 1) % 4
            obs.append(Cylinder(f"{prefix} X {z0:.0f}-{z1:.0f} {'ABCD'[i]}", on_leg(i, z0), on_leg(j, z1), 0.2, "brace"))
    return obs


def _leg_point(ob: Cylinder, depth: float) -> tuple:
    a, b = np.asarray(ob.p0), np.asarray(ob.p1)
    t = (depth - a[2]) / (b[2] - a[2])
    return tuple(float(v) for v in a + (b - a) * t)


def _inspect_leg(ob: Cylinder, depth: float, cx: float, cy: float, label: str) -> Objective:
    c = np.asarray(_leg_point(ob, depth))
    out = c[:2] - np.array([cx, cy])
    out = out / np.linalg.norm(out)
    stand = c.copy()
    stand[:2] += out * (ob.radius + 1.5)
    return Objective("inspect", label, tuple(stand), radius=1.2, hold_s=5.0, face_point=tuple(c),
                     standoff=(0.8, 2.5))


# ── scenario library ───────────────────────────────────────────────────────
def route_post(name: str, north: float, east: float, reach: float = 7.0) -> Cylinder:
    """A slim pile that breaks the surface beside a lane. No snag_hold: it is a landmark, not a trap."""
    return Cylinder(name, (north, east, -0.5), (north, east, reach), 0.16, "pile")


def open_water() -> Scenario:
    # One circuit: out along the west side, back along the east side, each leg under 12 m.
    # Fish mark the points. A post here would put a wake into the empty-water current.
    pts = [(9, 0, 4), (17, 5, 5), (10, 11, 5), (1, 6, 4)]
    return Scenario(
        "open_water", "開放水域熟悉", "四個檢查點圍成一圈，每段不到十二公尺。出去走西側，回來走東側，不要原路折返。",
        seabed_depth=25.0, current=CurrentProfile(0.3, 45, 0.3, 45, 0.1, 45, TI_SHELTERED),
        # The launch pose is main's; the physics bench pins it with main's layout (docs/physics/bench.md). The
        # site mooring stands off the first leg so its buoy stands on the right third of the onboard frame, about
        # 4.5 m off once the vehicle has settled, the riser dropping out of frame below.
        water_type="oceanic", visibility_m=16, start_pos=(0, 0, 2), start_heading_deg=0,
        tether_length=30.0, obstacles=scene_density.site_mooring("Site mooring", 5.8, 2.5, 25.0),
        # The last school holds station round the mooring riser, as fish do round buoys and their lines. Its home
        # is deep (17 m), so the spawn frame draws it at card detail (no extra atlas load).
        fish_schools=[{"home": p, "count": 12} for p in pts] + [{"home": (5.4, 3.2, 17.0), "count": 26}],
        objectives=[Objective("checkpoint", f"檢查點 {i + 1}", p, radius=2.2) for i, p in enumerate(pts)]
                   + [Objective("surface", "回到投放點上浮", (-2, 0, 0.8), radius=3.5)])


def jacket_inspection() -> Scenario:
    sea = 32.0
    obs = jacket(20.0, 0.0, sea)
    legs = [o for o in obs if o.kind == "jacket_leg"]
    objs = [_inspect_leg(l, d, 20.0, 0.0, f"{l.name} 陽極塊 @{d:.0f}m") for l, d in zip(legs, (6, 12, 16, 10))]
    obs += dressing.dress_jacket(obs, 20.0, 0.0, sea, {l.name: (d, 24.0) for l, d in zip(legs, (6, 12, 16, 10))})
    return Scenario(
        "jacket_inspection", "導管架樁腿巡檢", "四腳導管架＋水平/X 斜撐，表層 1.5 kn 洋流。逐一在 0.8–2.5 m 距離內面向樁腿陽極塊停留 5 秒。注意斜撐會卡纜。",
        seabed_depth=sea, obstacles=obs, current=CurrentProfile(1.5, 80, 1.0, 95, 0.4, 110, TI_OFFSHORE,
                                                              tide=Tide(kind="rotary", minor_ratio=0.3),
                                                              wave=IrregularSea(0.45, 4.0, 75)),
        visibility_m=8.0,
        # Launch 4.5 m off leg C, looking square at the south face, where the legs hardly turn the compass (2 deg).
        # The stream runs along that face: while the pilot settles, the legs and braces pass at 4-8 m and one of
        # them stays in view for some 25 s. Down-current of leg D the wake is too short to shelter a waiting
        # vehicle: it lost sight of the jacket within 10 s. Depth hold keeps depth and attitude.
        start_pos=(9.8, -5.2, 6.0), start_heading_deg=350, start_pitch_deg=-4, start_depth_hold=True,
        near_from=(0.0, 0.0, 3.0), spool_pos=(-4, 0, 0), tether_length=60.0,
        # Jackets work as artificial reefs: schools hold round the legs and braces (fish_kit offshore species).
        fish_schools=[{"home": p, "count": 30} for p in ((13.0, -1.5, 4.0), (27.5, 6.5, 12.0),
                                                         (20.0, -9.5, 18.0), (12.0, 7.5, 24.0))],
        objectives=objs + [Objective("surface", "回收上浮", (-3, 0, 0.5), radius=3.0)], time_limit_s=1200)


def monopile_current() -> Scenario:
    sea = 28.0
    pile = Cylinder("Monopile M1", (15.0, 0.0, -3.0), (15.0, 0.0, sea + 1.0), 3.0, "monopile")
    stand = (15.0 - 3.0 - 1.5, 0.0, 12.0)
    return Scenario(
        "monopile_current", "單樁抗流懸停", "直徑 6 m 單樁，1.8 kn 橫流（纜線拖曳會吃掉大半推力）。在樁前 1.5 m、深 12 m 處抗流懸停 30 秒，不可碰樁。",
        seabed_depth=sea, obstacles=[pile] + dressing.dress_monopile(pile, sea),
        current=CurrentProfile(1.8, 180, 1.6, 185, 0.8, 190, TI_TIDAL, tide=Tide()),
        visibility_m=10.0,
        # Launch in the lee of the pile, motors locked (a depth-hold launch would pin the vehicle to this point until
        # it is unlocked). The water is nearly still there, and the eddies take some 15 s to carry a waiting vehicle
        # out of sight. At the edge of the wake, 6 m further out, the stream takes it away in half that time.
        start_pos=(8.4, 0.0, 3.5), start_heading_deg=11,
        near_from=(0.0, 0.0, 3.0), spool_pos=(-4, 0, 0), tether_length=30.0,
        # Schools hold round the pile, the transition piece and the scour apron (fish_kit offshore species).
        fish_schools=[{"home": p, "count": 30} for p in ((11.0, 4.5, 6.0), (9.5, -4.0, 15.0), (16.0, 6.0, 24.0))],
        objectives=[Objective("station_keep", "樁前 12 m 懸停 30 秒", stand, radius=1.0, hold_s=30.0,
                              face_point=(15.0, 0.0, 12.0))])


def tether_untangle() -> Scenario:
    sea = 25.0
    pile = Cylinder("Pile P1", (8.0, 0.0, -3.0), (8.0, 0.0, sea + 1.0), 0.9, "pile")
    return Scenario(
        "tether_untangle", "纜線纏繞脫困", "纜線已在 P1 樁繞了一圈多，張力持續上升。判斷纏繞方向，反向繞樁把纜線解開（剩不到 0.25 圈），再回投放點。",
        seabed_depth=sea, obstacles=[pile, SnagFeature("P1 base debris", (9.6, -1.4, sea), 0.3, 0.5, item="debris")],
        current=CurrentProfile(0.8, 90, 0.8, 90, 0.3, 90, TI_OFFSHORE),
        visibility_m=9.0, start_pos=(8.0, 2.8, 10.0), start_heading_deg=180, spool_pos=(-3, 0, 0),
        tether_length=35.0, prewrap={"pile": "Pile P1", "turns": 1.25, "depth": 10.0},
        objectives=[Objective("untangle", "解開 P1 纏繞", target="Pile P1"),
                    Objective("surface", "回投放點上浮", (-2, 0, 0.5), radius=3.0)])


def hull_inspection() -> Scenario:
    sea = 20.0
    hull = dressing.ship_hull("Hull 貨輪船殼", (50.0, 0.0), 0.0, 80.0, 18.0, 8.0, inspection_screw=True)
    pts = [(18, 0, 9.5), (45, 0, 9.5), (70, -6, 9.5), (70, 6, 9.5), (50, 12, 5)]
    return Scenario(
        "hull_inspection", "船殼底部檢查", "80 m 貨輪吃水 8 m。從船底下穿過沿龍骨檢查，再繞到右舷。纜線可能卡在船底邊緣。",
        seabed_depth=sea, obstacles=hull, current=CurrentProfile(0.6, 0, 0.5, 10, 0.2, 20, TI_SHELTERED,
                                                            bypass_flow=True),
        visibility_m=7.0,
        # Starboard midships, just outside the side plating: level enough to fill the frame with the
        # shell, nose down so the bilge keel sits in the lower third. Depth hold keeps this pose.
        start_pos=(49.0, 13.0, 5.6), start_heading_deg=270, start_pitch_deg=-12, start_depth_hold=True,
        near_from=(0.0, 0.0, 3.0),
        spool_pos=(-5, 0, 0), tether_length=70.0,
        objectives=[Objective("checkpoint", f"船底 {i + 1}", p, radius=1.8) for i, p in enumerate(pts)])


def wreck_debris(cx: float, cy: float, seabed: float, prefix: str = "Wreck", yaw_deg: float = 0.0) -> list:
    """Snaggable debris round a wreck (offsets in the wreck frame): plates, a rope tangle and rocks.

    Holding forces use the SnagFeature default range, a provisional training setting."""
    items = (((-10.0, -6.5), 0.35, 0.6, "debris"), ((6.0, -6.0), 0.25, 0.3, "rope"),
             ((12.0, 6.5), 0.45, 0.7, "boulder"), ((-15.0, 6.0), 0.3, 0.4, "rock"))
    c, s = math.cos(math.radians(yaw_deg)), math.sin(math.radians(yaw_deg))
    return [SnagFeature(f"{prefix} {item} {i + 1}", (cx + c * dx - s * dy, cy + s * dx + c * dy, seabed), r, h,
                        item=item)
            for i, ((dx, dy), r, h, item) in enumerate(items)]


def wreck_survey() -> Scenario:
    sea = 30.0
    from .wreck_chenjiao import snag_features
    wreck = FieldMesh("Chenjiao", ASSETS / "wreck_chenjiao_field.npz", origin=(25.0, 5.0, sea + 1.2),
                      heading_deg=35.0, kind="wreck", model="models/wreck_chenjiao.glb")
    c, s = math.cos(math.radians(35)), math.sin(math.radians(35))
    pts = []
    for lx, ly in ((27, 0), (0, 8), (-27, 0), (0, -8)):
        pts.append((25 + c * lx - s * ly, 5 + s * lx + c * ly, sea - 4.0))
    return Scenario(
        "wreck_survey", "沉船調查", "水深 30 m、能見度 4 m，繞沉船一圈拍攝四個面。碰到海床會揚起泥沙；注意桅桿。",
        seabed_depth=sea,
        obstacles=[wreck] + snag_features(wreck) + wreck_debris(25.0, 5.0, sea, yaw_deg=35.0)
        + scene_density.wreck_scatter(wreck),
        # Site-attached schools over the forecastle, the starboard debris band, the stern and the port side.
        fish_schools=[{"home": tuple(round(float(v), 2) for v in wreck.world_point(p)), "count": 28}
                      for p in ((19.5, -1.0, 8.0), (4.0, -9.0, 3.6), (-18.0, -5.0, 4.5), (2.0, 7.0, 4.5))],
        current=CurrentProfile(0.8, 200, 0.6, 210, 0.3, 220, TI_OFFSHORE),
        visibility_m=4.0,
        # Low off the starboard bow, 2-3 m from the flare in the 4 m visibility, lamps on as a pilot has them at
        # 28 m (without them the hull is lost in the gloom beyond 2 m): the bow's side and the anchor chain draped
        # down it fill the left of the frame, a fallen plate lies at its foot and the lost pot on the silt to the right.
        start_pos=(36.2, 22.12, 28.2), start_heading_deg=340, start_pitch_deg=-14, start_depth_hold=True,
        start_lamps=2,
        near_from=(67.0, 20.5, 3.0),
        spool_pos=(-4, 0, 0), tether_length=80.0,
        seabed_type="silt", bnl_height_m=1.5, bnl_mg_l=1.0,      # provisional silted wreck site
        objectives=[Objective("checkpoint", n, p, radius=2.0) for n, p in zip(("艏", "左舷", "艉", "右舷"), pts)])


def korean_castle() -> Scenario:
    """The korean_castle wreck, shown to players as WRECK_NAME (illustrative poster reconstruction, not a
    survey): 150 m cargo ship broken in three on a 32 m seabed. Inspection targets use the model's grid
    cells (C01-C15 every 10 m bow to stern, R01-R04 across)."""
    sea = 32.0
    # local frame: X bow->stern, Y across, Z up from the seabed; bow to the west, stern to the east
    wreck = FieldMesh(WRECK_NAME, ASSETS / "korean_castle_field.npz", origin=(28.0, -70.0, sea),
                      heading_deg=90.0, kind="wreck", model="models/korean_castle.glb", snag_hold=(250.0, 700.0))
    W = lambda x, y, z: tuple(float(v) for v in wreck.world_point((x, y, z)).round(2))
    objs = [
        Objective("inspect", "BOW-C05 艏段斷裂面（左舷）", W(45.5, -14.8, 6.0), radius=1.6, hold_s=5.0,
                  face_point=W(45.5, -10.4, 6.0)),
        Objective("checkpoint", "MID-C07 二號貨艙開口（艙外俯視，勿入艙）", W(61.0, 1.5, 15.0), radius=2.5, hold_s=5.0),
        Objective("inspect", "STERN-C11 艉段斷裂面（右舷）", W(108.5, 16.8, 7.0), radius=1.6, hold_s=5.0,
                  face_point=W(108.5, 12.8, 7.0)),
        Objective("inspect", "STERN-C14 艉樓窗框", W(137.0, 14.0, 12.0), radius=1.6, hold_s=5.0,
                  face_point=W(137.0, 10.2, 12.0)),
        Objective("surface", "回投放點上浮", (-2.0, 0.0, 0.5), radius=3.0),
    ]
    return Scenario(
        "korean_castle", f"{WRECK_NAME}沉船調查",
        "150 m 貨輪斷成三截躺在 32 m 海床，船身長滿附著物、貨艙開口朝上。依格網編號檢查兩處斷裂面、"
        "二號貨艙與艉樓窗框。不要進入貨艙：纜線很容易卡在艙口圍板。模型為海報推估的示意，非實測。",
        seabed_depth=sea, obstacles=[wreck], current=CurrentProfile(0.9, 250, 0.6, 260, 0.3, 270, TI_OFFSHORE),
        visibility_m=10.0, start_pos=(0.0, 0.0, 4.0), start_heading_deg=90.0, spool_pos=(-4.0, 0.0, 0.0),
        tether_length=90.0, objectives=objs, time_limit_s=1500.0,
        seabed_type="silt")                      # silted wreck site, as wreck_survey (assumed)


def korean_castle_route() -> list:
    """The model's preview ROV route (a lap round the wreck) as world NED waypoints."""
    meta = json.loads((ASSETS / "korean_castle.json").read_text(encoding="utf-8"))
    wreck = korean_castle().obstacles[0]
    return [tuple(float(v) for v in wreck.world_point(p).round(2)) for p in meta["route"]]


def random_current(seed: int, flood_dir: float) -> tuple[CurrentProfile, float]:
    """Current for a random scenario from a sea type (assumed ranges, see RANDOM_SEAS)."""
    rng = np.random.default_rng([int(seed), 0xC0FFEE])
    sea_type = list(RANDOM_SEAS)[int(rng.integers(len(RANDOM_SEAS)))]
    (lo, hi), (ti_lo, ti_hi), tide_kind = RANDOM_SEAS[sea_type]
    base = float(rng.uniform(lo, hi))
    veer = float(rng.uniform(-15, 15))
    tide = Tide(kind=tide_kind, minor_ratio=float(rng.uniform(0.2, 0.5)) if tide_kind == "rotary" else 0.0,
                start=float(rng.uniform(-6.2, 6.2)))
    current = CurrentProfile(base, flood_dir, base * float(rng.uniform(0.6, 0.9)), flood_dir + veer,
                             base * float(rng.uniform(0.3, 0.6)), flood_dir + 2 * veer,
                             float(rng.uniform(ti_lo, ti_hi)), tide=tide)
    return current, base


def random_scenario(seed: int | None = None) -> Scenario:
    rng = np.random.default_rng(seed)
    seed = int(seed if seed is not None else rng.integers(0, 10 ** 6))
    rng = np.random.default_rng(seed)
    sea = float(rng.uniform(18, 40))
    kind = rng.choice(["jacket", "piles", "hull", "wall"])
    obs: list = []
    objs: list = []
    if kind == "jacket":
        cx, cy = float(rng.uniform(15, 30)), float(rng.uniform(-8, 8))
        obs = jacket(cx, cy, sea)
        legs = [o for o in obs if o.kind == "jacket_leg"]
        anodes: dict = {}
        for l in rng.permutation(len(legs))[:3]:
            d = float(rng.uniform(5, sea - 5))
            objs.append(_inspect_leg(legs[int(l)], d, cx, cy, f"{legs[int(l)].name} @{d:.0f}m"))
            anodes[legs[int(l)].name] = (d,)
        obs += dressing.dress_jacket(obs, cx, cy, sea, anodes)
    elif kind == "piles":
        for i in range(int(rng.integers(3, 7))):
            p = (float(rng.uniform(8, 35)), float(rng.uniform(-15, 15)))
            r = float(rng.uniform(0.5, 2.0))
            obs.append(Cylinder(f"Pile R{i + 1}", (p[0], p[1], -3.0), (p[0], p[1], sea + 1), r, "pile"))
        for i in range(3):
            objs.append(Objective("checkpoint", f"檢查點 {i + 1}",
                                  (float(rng.uniform(5, 38)), float(rng.uniform(-14, 14)), float(rng.uniform(4, sea - 4))), 1.8))
    elif kind == "hull":
        L, B, T = float(rng.uniform(40, 120)), float(rng.uniform(10, 24)), float(rng.uniform(4, 10))
        cx = L / 2 + 8
        obs += dressing.ship_hull("Hull 船殼", (cx, 0.0), float(rng.uniform(-20, 20)), L, B, T)
        for i in range(3):
            objs.append(Objective("checkpoint", f"船底 {i + 1}", (float(rng.uniform(10, L)), float(rng.uniform(-B / 3, B / 3)), T + 1.5), 1.8))
    else:
        obs.append(Wall("Quay 岸壁", (float(rng.uniform(12, 25)), 0.0, 0.0), 180.0, 120.0, -2.0, "quay"))
        for i in range(3):
            objs.append(Objective("checkpoint", f"岸壁 {i + 1}", (obs[0].point[0] - 1.8, float(rng.uniform(-20, 20)), float(rng.uniform(3, sea - 3))), 1.5))
        lane = tuple(-o.point[1] for o in objs)
        obs += dressing.dress_quay(obs[0], sea, keep_clear=lane)
        obs += dressing.quay_debris(obs[0], sea)
    # Legacy draws keep every seed's layout, visibility and tether length unchanged.
    dirs = rng.uniform(0, 360, 3)
    rng.uniform(0.0, 3.0, 6)
    current, base = random_current(seed, float(dirs[0]))
    return Scenario(
        "random", f"隨機情境 #{seed}", f"隨機生成（{kind}），水深 {sea:.0f} m、表層流 {base:.1f} kn。完成所有檢查點，避免碰撞與纜線過載。",
        seabed_depth=sea, obstacles=obs, current=current, visibility_m=float(rng.uniform(3, 14)),
        start_pos=(0, 0, 3), spool_pos=(-4, 0, 0), tether_length=float(rng.uniform(40, 120)),
        objectives=objs, time_limit_s=1200, seed=seed,
        seabed_type="mud" if kind == "wall" else None)          # harbour quay: muddy bed (assumed)


def coral_reef() -> Scenario:
    return Scenario("coral_reef", "珊瑚礁生態觀察", "沿珊瑚礁觀測帶拍攝珊瑚與魚群，保持離底距離，避免接觸生物。",
                    seabed_depth=14, biome="reef", visibility_m=18,
                    current=CurrentProfile(.55, 60, .35, 75, .12, 90, TI_OFFSHORE),
                    # Launch over the reef edge, nose down at a bommie field on the way to the west transect. No
                    # depth-hold launch: this is the default free dive, where the pilot unlocks the motors themself.
                    start_pos=(0, 0, 8.5), start_heading_deg=340, start_pitch_deg=-14,
                    habitat_origin=(0, 0, 3), near_from=(0.0, 0.0, 3.0), tether_length=70,
                    habitat_patches=[{"centre": (8.5, -3.0), "radius": 5.5,
                                      "counts": {"coral": 30, "rock": 6, "seastar": 8}}],
                    objectives=[Objective("inspect", "礁區西側觀測", (16, -12, 9), 2.5, hold_s=8),
                                Objective("inspect", "礁區東側魚群調查", (35, 12, 9), 2.5, hold_s=8),
                                Objective("surface", "回到投放區", (-2, 0, .5), 3)])


def seagrass_meadow() -> Scenario:
    return Scenario("seagrass_meadow", "海草床低干擾調查", "淺水海草床與沙地，緩速離底航行；近底推進器會揚起局部泥沙。",
                    seabed_depth=9, biome="seagrass", visibility_m=12,
                    current=CurrentProfile(.4, 110, .3, 100, .10, 95, TI_SHELTERED),
                    # Launch above the meadow edge, nose down over a dense bed with a few rocks and sea stars.
                    start_pos=(0, 0, 5.0), start_heading_deg=10, start_pitch_deg=-16,
                    habitat_origin=(0, 0, 2), near_from=(0.0, 0.0, 2.0), tether_length=60,
                    habitat_patches=[{"centre": (8.0, 1.5), "radius": 6.0,
                                      "counts": {"seagrass": 320, "rock": 4, "seastar": 10}}],
                    objectives=[Objective("inspect", "海草床樣區 A", (14, -9, 6), 2, hold_s=8),
                                Objective("inspect", "海星與沙地樣區 B", (32, 8, 6), 2, hold_s=8),
                                Objective("surface", "返回投放區", (-2, 0, .5), 3)])


def harbor_obstacles(sea: float) -> list:
    """Quay wall with its fittings, two rows of jetty piles under a deck, and debris off the quay toe."""
    quay = Wall("Quay", (42, 0, 0), 180, 70, -2, "quay")
    obs = [quay]
    # Remnants of the old berth flank the launch approach, clear of the inspection track.
    for name, n, e, top, radius in (("Outer dolphin", 3.6, -.45, -0.8, .48),
                                    ("Outer dolphin twin", 4.4, 1.15, -.8, .39),
                                    ("Cutwater", 11, -4, 2.1, .72), ("Cutwater twin", 12, -3, 2.4, .58),
                                    ("Old lead pile", 16, -7, .6, .44)):
        obs.append(Cylinder(name, (n, e, top), (n, e, sea), radius))
    # Splayed cross-braces and an old access ladder give the entry dolphin a recognizable profile.
    for i, (a, b) in enumerate([((3.6, -.45, 1.0), (4.4, 1.15, 5.2)),
                                ((4.4, 1.15, 1.0), (3.6, -.45, 5.2)),
                                ((11, -4, 3.1), (12, -3, 7.4))]):
        obs.append(Cylinder(f"Dolphin brace {i}", a, b, .115, "brace"))
    # Two slack, retired hawsers hang along the starboard side of the inbound lane.
    for span, (start, end, sag) in enumerate([((3.6, -.75, 1.5), (11, -4.55, 2.9), 2.8),
                                              ((11, -4.55, 3.2), (16, -7.35, 1.4), 4.0)]):
        previous = start
        for i in range(1, 9):
            t = i / 8
            node = tuple(a + (b - a) * t for a, b in zip(start, end))
            node = (*node[:2], node[2] + 4 * sag * t * (1 - t))
            obs.append(Cylinder(f"Retired mooring line {span}-{i}", previous, node, .092, "hawser"))
            previous = node
    obs.append(Box("Dolphin access ladder", (3.1, -.45, 1.75), (.09, .28, 2.95), 180, "ladder"))
    for label, east in (("A", -10), ("B", 10)):
        for bay, north in enumerate(range(21, 42, 5)):
            # The inspected outer pile retains its name and face point.
            for offset in (0, 4):
                name = f"Harbor pile {label}" + (str(bay + 1) if bay else "")
                if offset:
                    name += " inner"
                y = east + offset
                obs.append(Cylinder(name, (north, y, -1.45), (north, y, sea), .6))
            obs.append(Box(f"Cap {label}{bay}", (north, east + 2, -1.55), (.58, 2.85, .45), 0, "deck"))
        for offset in (0, 4):
            obs.append(Box(f"Stringer {label}{offset}", (30.5, east + offset, -2.15),
                           (11.5, .32, .28), 0, "deck"))
        obs.append(Box(f"Jetty deck {label}", (30.5, east + 2, -2.6), (11.5, 3.1, .22), 0, "deck"))
        # A fixed hanging chain loop secured to the two outer bents; each chord is a cable contact surface.
        nodes = [(21 + i, east - .15, -1.4 + .43 * i * (5 - i)) for i in range(6)]
        for i, (a, b) in enumerate(zip(nodes, nodes[1:])):
            obs.append(Cylinder(f"Mooring chain {label}{i}", a, b, .09, "mooring_chain"))
    obs += dressing.dress_quay(quay, sea, keep_clear=(0.0,))
    obs += dressing.discarded_tyre(38.8, 6.5, sea)
    # Parted hawser trailing from the mooring block; the cut end lies on the mud.
    tail = [(24, -6, sea - .7), (24.8, -6.2, sea - .18), (25.6, -6, sea - .035), (26.2, -6.4, sea)]
    for i, (a, b) in enumerate(zip(tail, tail[1:])):
        obs.append(Cylinder(f"Hawser tail {i}", a, b, .035, "hawser"))
    # snaggable debris off the quay (mooring block, rope, rubble), placed on main with the tether snag model
    obs += [SnagFeature("Harbor mooring block", (24, -6, sea), .5, .6, item="debris"),
            SnagFeature("Harbor rope tangle", (30, 4, sea), .25, .3, item="rope"),
            SnagFeature("Harbor rubble", (36, -2, sea), .4, .5, item="rock")]
    return obs


def harbor_inspection() -> Scenario:
    sea = 18.
    # Launch faces A1 from the south-west, outside the piles. The inspection lane stays on that
    # outer face, crosses between bays (not through a pile), and comes back on the inboard face of B.
    posts = [route_post("Lane post south", 24, -17.2, 6),
             route_post("Lane post cross", 30.2, -2.0, 8),
             route_post("Lane post north", 36, 4.0, 8)]
    return Scenario("harbor_inspection", "港灣協作巡檢", "沿 A 列外側北上，從樁間空隙橫渡到 B 列，再南下回收。",
                    seabed_depth=sea, biome="harbor", visibility_m=7, seabed_type="mud",
                    # Provisional near-bed turbid layer: about half the mid-water visibility at 0.5 m altitude.
                    bnl_height_m=2.0, bnl_mg_l=2.0,
                    obstacles=harbor_obstacles(sea) + posts,
                    fish_schools=[{"home": home, "count": count} for home, count in
                                  [((24, -17, 5), 12), ((30, -2, 6), 14), ((36, 4, 6), 12), ((21, 8, 6), 10)]],
                    current=CurrentProfile(.8, 90, .55, 95, .15, 110, TI_SHELTERED, tide=Tide()),
                    start_pos=(14, -18, 5), start_heading_deg=42, spool_pos=(10, -21, 0), tether_length=90,
                    start_pitch_deg=-5, habitat_origin=(0, 0, 3),
                    objectives=[Objective("inspect", "港樁 A1", (19, -14, 6), 1.6, hold_s=4, face_point=(21, -10, 6)),
                                Objective("inspect", "港樁 A3", (31, -14.5, 6), 1.6, hold_s=4, face_point=(33, -10, 6)),
                                Objective("checkpoint", "外側轉彎", (33.5, -12, 6), radius=2.2),
                                Objective("checkpoint", "樁間橫渡", (33.5, -2, 6), radius=2.2),
                                Objective("inspect", "港樁 B3", (33.5, 7.4, 6), 1.6, hold_s=4, face_point=(33, 10, 6)),
                                Objective("surface", "在 B 列外側上浮", (20, 4, 1), 3.2)])


def sonar_search() -> Scenario:
    """Low visibility acoustic approach training; parameters are illustrative.

    The instrument stays inside the silt cloud (visibility 0.8 m). The launch is eight metres
    short of it, on the same heading, so the search is one straight creep instead of a blind 17 m run.
    """
    return Scenario("sonar_search", "聲納搜尋", "坐底掃描、讀方位、轉向，再沿同一條線接近回波並以攝影機確認。",
                    seabed_depth=15, visibility_m=0.8, start_pos=(9, 2.5, 12.5), start_heading_deg=20,
                    spool_pos=(5, 1, 0), tether_length=40,
                    obstacles=[Box("搜尋目標", (18, 5, 13), (1, 1, 2))],
                    objectives=[Objective("checkpoint", "接近並確認目標", (16, 5, 13), radius=2.2)])


def tutorial_pool() -> Scenario:
    """Calm indoor commissioning pool, using the unchanged vehicle dynamics."""
    return Scenario("tutorial_pool", STRINGS["pool_name"], STRINGS["pool_brief"],
                    seabed_depth=8, visibility_m=20, start_pos=(2, -1.7, 4.4), start_heading_deg=-28, start_pitch_deg=-9,
                    habitat_origin=(0, 0, 3), tether_length=35, seabed_type="rock",
                    water="fresh", enclosed=True, biome="pool",
                    current=CurrentProfile(0, 0, 0, 0, 0, 0, 0),
                    obstacles=[Wall(STRINGS["pool_walls"][0], (12, 0, 0), 180, 24, 0),
                               Wall(STRINGS["pool_walls"][1], (-12, 0, 0), 0, 24, 0),
                               Wall(STRINGS["pool_walls"][2], (0, 12, 0), 270, 24, 0),
                               Wall(STRINGS["pool_walls"][3], (0, -12, 0), 90, 24, 0)])


# Incident exercises use existing contacts, cable wrapping and scoring only.
INCIDENT_STRINGS = {
    "incident_jacket": ("事故演練｜導管架內受困", "強潮流中止巡檢，沿西側出口撤離；人手與信標壓力見講評腳本。"),
    "incident_wreck": ("事故演練｜沉船勾纏", "不要硬拉；沿纜線回卡點，反向解纏再回收。繞樁代替殘骸細線。"),
    "incident_silt": ("險情演練｜揚沙迷航",
                      "貼近鬆軟泥底懸停；起飛的推進水流會揚起泥沙，畫面可能全黑。沿纜線回出發點，考慮先調暗燈光。"),
    "incident_compass": ("險情演練｜鋼構羅盤失準", "演練通報：航向讀數不可信，退出定向，依目視與纜線撤離。未改寫羅盤讀數。"),
    "incident_current": ("險情演練｜流速超限", "無法維持站位時中止，沿回收路線撤離；流速為演練設定，非機型能力值。"),
    "exit": "沿纜線離開危險區",
    "return": "回投放點回收",
    "untangle": "反向繞卡點解纏",
}


def _dressed_jacket(cx: float, cy: float, sea: float, prefix: str) -> list:
    obs = jacket(cx, cy, sea, prefix=prefix)
    legs = [o for o in obs if o.kind == "jacket_leg"]
    return obs + dressing.dress_jacket(obs, cx, cy, sea, {l.name: (10.0, 24.0) for l in legs})


def incident_jacket() -> Scenario:
    name, brief = INCIDENT_STRINGS["incident_jacket"]
    return Scenario(
        "incident_jacket", name, brief, seabed_depth=32,
        obstacles=_dressed_jacket(0, 0, 32, "Training"),
        current=CurrentProfile(2, 90, 1.8, 90, 1, 90, TI_TIDAL, tide=Tide()),
        start_pos=(0, 0, 12), spool_pos=(-12, 0, 0), tether_length=40,
        objectives=[Objective("checkpoint", INCIDENT_STRINGS["exit"], (-8, 0, 12)),
                    Objective("surface", INCIDENT_STRINGS["return"], (-12, 0, .5), radius=3)],
        time_limit_s=240)


def incident_wreck() -> Scenario:
    name, brief = INCIDENT_STRINGS["incident_wreck"]
    snag = Cylinder("Training snag", (8, 0, 118), (8, 0, 135), .6, "pile")
    return Scenario(
        "incident_wreck", name, brief, seabed_depth=138, visibility_m=4,
        current=CurrentProfile(0.5, 200, 0.4, 210, 0.3, 220, TI_SHELTERED),     # weak deep-water current
        obstacles=[Box("Training wreck", (20, 0, 134), (6, 3, 3), 0, "wreck"), snag]
                  + wreck_debris(20.0, 0.0, 138.0, "Training"),
        start_pos=(8, 2.8, 128), spool_pos=(0, 0, 0), tether_length=160, seabed_type="silt",
        prewrap={"pile": "Training snag", "turns": 1.25, "depth": 128},
        objectives=[Objective("untangle", INCIDENT_STRINGS["untangle"], target="Training snag"),
                    Objective("surface", INCIDENT_STRINGS["return"], (0, 0, .5), radius=3)],
        time_limit_s=600)


def incident_silt() -> Scenario:
    name, brief = INCIDENT_STRINGS["incident_silt"]
    return Scenario(
        # The vehicle hovers 0.45 m over a soft fluff bed: the silt-out comes from the pilot's own thrust.
        "incident_silt", name, brief, seabed_depth=12, visibility_m=3,
        seabed_type="fluff", bnl_height_m=1.0, bnl_mg_l=2.0,
        start_pos=(8, 0, 11.55), spool_pos=(0, 0, 0), tether_length=20,
        objectives=[Objective("checkpoint", INCIDENT_STRINGS["exit"], (4, 0, 6)),
                    Objective("surface", INCIDENT_STRINGS["return"], (0, 0, .5), radius=2)],
        time_limit_s=240)


def incident_compass() -> Scenario:
    name, brief = INCIDENT_STRINGS["incident_compass"]
    return Scenario(
        "incident_compass", name, brief, seabed_depth=20, visibility_m=6,
        obstacles=[Box("Training steel", (12, 0, 10), (2, 6, 8), 0, "hull")],
        start_pos=(7, 0, 10), spool_pos=(0, 0, 0), tether_length=25,
        objectives=[Objective("checkpoint", INCIDENT_STRINGS["exit"], (3, 0, 10)),
                    Objective("surface", INCIDENT_STRINGS["return"], (0, 0, .5), radius=2)],
        time_limit_s=240)


def incident_current() -> Scenario:
    name, brief = INCIDENT_STRINGS["incident_current"]
    return Scenario(
        "incident_current", name, brief, seabed_depth=20, visibility_m=8,
        current=CurrentProfile(3, 90, 3, 90, 2, 90, TI_TIDAL),
        start_pos=(6, 0, 8), spool_pos=(0, 0, 0), tether_length=25,
        objectives=[Objective("checkpoint", INCIDENT_STRINGS["exit"], (2, 0, 8)),
                    Objective("surface", INCIDENT_STRINGS["return"], (0, 0, .5), radius=3)],
        time_limit_s=180)


def aquaculture_pen() -> Scenario:
    from .aquaculture import layout, STRINGS as pen_strings
    obstacles, _ = layout()
    return Scenario(
        "aquaculture_pen", pen_strings["name"], pen_strings["brief"],
        seabed_depth=25., obstacles=obstacles, visibility_m=8., biome="aquaculture",
        seabed_type="mud", water_type="shelf", start_pos=(4.4, 0., 4.4), start_heading_deg=46, start_pitch_deg=12,
        habitat_origin=(3., 0., 7.),
        spool_pos=(-2., 0., 0.), tether_length=150., time_limit_s=2400.,
        current=CurrentProfile(.8, 90, .5, 95, .3, 100, TI_SHELTERED, bypass_flow=True),
        objectives=[Objective("pen_lap", pen_strings["lap"], (3., 0., 7.)),
                    Objective("pen_photo", pen_strings["photo"], (3., 0., 7.), target="hole-0"),
                    Objective("pen_recover", pen_strings["recover"], (9., 1., 15.), target="mort-0")])


PEN_VARIANT_STRINGS = {
    "slack_name": "離岸養殖箱網（平潮）",
    "slack_brief": "同一座箱網，平潮時段下水：表層流較弱。繞網檢查與繫泊檢查用。",
    "inside_name": "離岸養殖箱網（網內下水）",
    "inside_brief": "從箱網走道把載具直接放進網內，平潮時段。網底死魚回收用；需要機械臂。",
    "escape_name": "離岸養殖箱網（破網逃魚）",
    "escape_brief": "監測密度異常下降：優先破洞向外逃魚。先定位主破洞並回報，再監看至場方到位。",
}
# Slack-water current of the pen site variants (assumed, like every scenario current; not a vehicle limit).
PEN_SLACK_CURRENT = (.3, 90, .2, 95, .1, 100)
# C2-3 launch point in front of the breach; the work order recovers here (viewer/career/contracts.json c2_escape_event).
ESCAPE_START = (1.5, -3., 5.)
# C2-1 tether paid out: enough for the downstream half-lap (about 70 m round the net) with a little slack. The full
# 120 m drifts downstream on the current and drapes over the south-east corner's anchor leg (assumed, not measured).
NET_TETHER_M = 85.
# C2-1 tender inside the mooring grid (its south rope runs along north = 0 at 3 m), so the tether never crosses it.
NET_SPOOL = (1.5, -1.5, 0.)

# Chapter-1 site variants (qysim/chapter1.py): same geometry and physics as the Y5 launches they extend.
HARBOR_VARIANT_STRINGS = {
    "turbid_name": "港灣協作巡檢（低能見度抽樣）",
    "turbid_brief": "同一碼頭與港樁，濁水：中層約 4 m，12 m 測點只剩約 1.5 m。Level II 海生物厚度抽樣用。",
    "signoff_name": "港灣協作巡檢（交班前複查）",
    "signoff_brief": "同一碼頭與港樁，午後風起、能見度約 5 m。交班前異常複查用。",
}
HULL_VARIANT_STRINGS = {
    "berth_name": "船殼底部檢查（靠泊附著評級）",
    "berth_brief": "同一貨輪船尾，靠泊場址能見度約 5 m，往船尾的流把載具帶向螺槳。附著評級用。",
}


def is_pen_site(key: str) -> bool:
    """The aquaculture pen and its variants share one site (layout, dead fish, hole photos)."""
    return str(key).startswith("aquaculture_pen")


def _aquaculture_summary(key: str) -> dict:
    """Site metadata for the viewer; Chapter 2 variants add turning-point blocks (qysim/chapter2.py)."""
    from .aquaculture import layout, hole_truth
    from .chapter2 import ESCAPE_WINDOW_S, chapter2_summary
    data = dict(layout()[1])
    data["holes"] = [dict(hole, **{"truth": hole_truth(hole)}) for hole in data["holes"]]
    chapter2 = chapter2_summary(key)
    if chapter2:
        data["chapter2"] = chapter2
    if str(key) == "aquaculture_pen_escape":
        primary = data["holes"][0]
        data["escape"] = {
            "hole_id": primary["id"],
            "priority": True,
            "window_s": ESCAPE_WINDOW_S,
            "truth": primary["truth"],
        }
    return data


def is_harbor_site(key: str) -> bool:
    """Harbor inspection and its visibility variants share one quay / pile layout."""
    return str(key).startswith("harbor_inspection")


def aquaculture_pen_slack() -> Scenario:
    """Same pen and physics at slack water: a weaker current for the career's first pen work orders.

    Current still sets east (90°), so the lee face is the east arc — the C2-1 billow / snag band
    (qysim/chapter2.py)."""
    sc = aquaculture_pen()
    sc.key = "aquaculture_pen_slack"
    sc.start_pos = (3., 0., 7.)
    sc.habitat_origin = None
    sc.start_heading_deg = 0.
    sc.start_pitch_deg = 0.
    sc.name, sc.brief = PEN_VARIANT_STRINGS["slack_name"], PEN_VARIANT_STRINGS["slack_brief"]
    sc.current = CurrentProfile(*PEN_SLACK_CURRENT, TI_SHELTERED, bypass_flow=True)
    return sc


def aquaculture_pen_inside() -> Scenario:
    """Mortality retrieval as done on real farms: the vehicle is launched from the pen walkway into the net.

    The seabed is the net floor with a fluff bed, and the polygonal floor panels are removed so thruster
    jets reach the silt model when the pilot stirs near the morts (C2-2; qysim/chapter2.py)."""
    from . import chapter2 as c2
    sc = aquaculture_pen_slack()
    sc.key = "aquaculture_pen_inside"
    sc.name, sc.brief = PEN_VARIANT_STRINGS["inside_name"], PEN_VARIANT_STRINGS["inside_brief"]
    # Just above the nearest dead fish, looking down at it, still inside the net.
    sc.start_pos = (11., 0.4, 10.)
    sc.start_heading_deg = 300.     # facing the nearest mort (13, -3) on the net floor
    # The tender stands on the walkway above the collection basket.
    sc.spool_pos = (16., 0., 0.)
    sc.tether_length = 60.
    sc.seabed_depth = c2.INSIDE_SEABED
    sc.seabed_type = c2.INSIDE_SEABED_TYPE
    sc.bnl_height_m = c2.INSIDE_BNL_HEIGHT_M
    sc.bnl_mg_l = c2.INSIDE_BNL_MG_L
    sc.obstacles = [o for o in sc.obstacles if not str(getattr(o, "name", "")).startswith("pen-floor-")]
    sc.objectives = [o for o in sc.objectives if o.kind == "pen_recover"]
    return sc


def aquaculture_pen_escape() -> Scenario:
    """Emergency variant: same pen at rising current; world.aquaculture.escape marks the priority hole."""
    sc = aquaculture_pen_slack()
    sc.key = "aquaculture_pen_escape"
    sc.name = PEN_VARIANT_STRINGS["escape_name"]
    sc.brief = PEN_VARIANT_STRINGS["escape_brief"]
    sc.current = CurrentProfile(.7, 90, .5, 95, .35, 100, TI_SHELTERED)
    sc.time_limit_s = 900.
    # The tender lies inside the mooring grid, in front of the breached south face and upstream of the breach: the
    # current (east) streams the tether along the face, not onto the net. The breach is about 6 m ahead.
    sc.start_pos = ESCAPE_START
    sc.start_heading_deg = 42.
    sc.spool_pos = (1.5, -4.5, 0.)
    sc.tether_length = 60.
    sc.objectives = [o for o in sc.objectives if o.kind in ("pen_photo", "pen_lap")]
    sc.weather = story_weather("day", 0.8, 4)
    return sc


def _variant(base: Scenario, key: str, name: str, brief: str, start, heading, spool, tether,
             visibility=None) -> Scenario:
    """Same site and physics, a different launch so each work order starts facing its own first target."""
    base.key = key
    base.name = name
    base.brief = brief
    base.start_pos = start
    base.start_heading_deg = heading
    base.spool_pos = spool
    base.tether_length = tether
    if visibility is not None:
        base.visibility_m = visibility
    return base


def harbor_growth() -> Scenario:
    """Level II launch: already on A3, the first thickness station, spool still outside the south-west corner."""
    sc = harbor_inspection()
    return _variant(sc, "harbor_growth", "碼頭海生物量測",
                    "人在 A3 外側，先量這一根，再換樁，纜盤留在西南角。",
                    (30, -17, 4), 67, (10, -21, 0), 90, visibility=9)


def harbor_quay() -> Scenario:
    """CP and sign-off launches: already on the quay face, heading along it, spool astern of the run."""
    sc = harbor_inspection()
    sc.weather = story_weather("day", 0.6, 1)
    return _variant(sc, "harbor_quay", "碼頭壁抽測",
                    "人已經在碼頭壁南端，沿壁面往北，纜盤在身後。",
                    (38, -20, 6), 81, (34, -23, 0), 70, visibility=14)


def harbor_signoff() -> Scenario:
    """Sign-off launch: already outside A2, so the crack is the first thing ahead."""
    sc = harbor_inspection()
    return _variant(sc, "harbor_signoff", "碼頭複查",
                    "人在 A2 外側。先拍裂痕，橫渡到 B3，再沿碼頭壁往南，在壁端上浮。",
                    (22, -16, 9), 50, (18, -20, 0), 80, visibility=14)


def hull_quarter() -> Scenario:
    """Stern-quarter fouling run. The vehicle never crosses under the hull; the side change is astern of the rudder."""
    sc = hull_inspection()
    sc.water_type = "harbour"
    sc.obstacles = list(sc.obstacles) + [route_post("Stern post", 8, 10.5, 6)]
    return _variant(sc, "hull_quarter", "船尾附著評級",
                    "從船尾開始，右舷、繞過舵後方到左舷，再看螺槳與舵。",
                    (12, 16, 6), -51, (8, 18, 0), 80, visibility=16)


def hull_sides() -> Scenario:
    """UT spots along the starboard side, around the stern in open water, then the port side. No path under the keel."""
    sc = hull_inspection()
    sc.water_type = "harbour"
    sc.obstacles = list(sc.obstacles) + [route_post("Stern quarter post", 16, 14, 5)]
    sc.weather = story_weather("day", 0.6, 1)
    return _variant(sc, "hull_sides", "舷側測厚",
                    "右舷兩點、船尾開放水域繞到左舷兩點。不要從船底橫穿。",
                    (52, 15, 4), 215, (56, 18, 0), 90, visibility=16)


def aquaculture_pen_net() -> Scenario:
    """Slack-water net round, launched just outside the damaged panels so the holes are the first thing in view.

    The lee (east, downstream) wall bellies out in the current (qysim/chapter2.py): the C2-1 turning point."""
    from .chapter2 import billowed
    sc = aquaculture_pen_slack()
    sc.obstacles = billowed(sc.obstacles)
    sc.weather = story_weather("day", 0.55, 3)
    return _variant(sc, "aquaculture_pen_net", "箱網外側巡檢",
                    "從破洞那一側下水，先拍洞，再順時針繞網，回到同一側回收。",
                    (1.2, 0, 6), 12, NET_SPOOL, NET_TETHER_M, visibility=20)


def aquaculture_pen_mooring() -> Scenario:
    """Slack-water mooring run. The tender sits on the south-east buoy; the south lane joins the two ropes."""
    sc = aquaculture_pen_slack()
    sc.obstacles = list(sc.obstacles) + [route_post("South lane post", -2, 0, 6),
                                         route_post("South-west post", -2, -16, 6)]
    sc.weather = story_weather("morning", 0.45, 3)
    return _variant(sc, "aquaculture_pen_mooring", "錨繩巡檢",
                    "先沿東南錨繩看到錨，再經南側導標換到西南錨繩，不要橫穿網箱。",
                    (2, 18, 4), 100, (-2, 16, 0), 140, visibility=20)


def cold_open_jacket() -> Scenario:
    """The cold open's offshore jacket (qysim/cold_open.py), imported lazily to keep one scenario table."""
    from .cold_open import cold_open_jacket as build_site
    return build_site()


def harbor_shallows() -> Scenario:
    """In-port shallows for the directed prologue (qysim/harbor_shallows.py); pool training stays on tutorial_pool."""
    from .harbor_shallows import harbor_shallows as build_site
    return build_site()


def harbor_inspection_turbid() -> Scenario:
    """Chapter-1 turbid harbour turn (qysim/chapter1.py): 1.5 m vis and pile-A standoff spawn."""
    from .chapter1 import harbor_inspection_turbid as build_site
    return build_site()


def harbor_inspection_signoff() -> Scenario:
    """Chapter-1 sign-off rush (qysim/chapter1.py): 4 m vis and a snaggable pile for the wrap."""
    from .chapter1 import harbor_inspection_signoff as build_site
    return build_site()


def hull_inspection_berth() -> Scenario:
    """Chapter-1 berth hull turn (qysim/chapter1.py): 3 m vis and provisional prop-suction current."""
    from .chapter1 import hull_inspection_berth as build_site
    return build_site()


def sonar_search_echoes() -> Scenario:
    """Chapter-1 sonar search with three echoes (qysim/chapter1.py); only the instrument is the goal."""
    from .chapter1 import sonar_search_echoes as build_site
    return build_site()


LIBRARY = {
    "wind_set": wind_set,
    "wind_shadow": wind_shadow,
    "wind_return": wind_return,
    "incident_jacket": incident_jacket,
    "incident_wreck": incident_wreck,
    "incident_silt": incident_silt,
    "incident_compass": incident_compass,
    "incident_current": incident_current,

    "tutorial_pool": tutorial_pool,
    "sonar_search": sonar_search,
    "sonar_search_echoes": sonar_search_echoes,
    "open_water": open_water,
    "jacket_inspection": jacket_inspection,
    "monopile_current": monopile_current,
    "tether_untangle": tether_untangle,
    "hull_inspection": hull_inspection,
    "hull_inspection_berth": hull_inspection_berth,
    "wreck_survey": wreck_survey,
    "korean_castle": korean_castle,
    "coral_reef": coral_reef,
    "seagrass_meadow": seagrass_meadow,
    "harbor_inspection": harbor_inspection,
    "harbor_shallows": harbor_shallows,
    "harbor_quay": harbor_quay,
    "harbor_growth": harbor_growth,
    "harbor_signoff": harbor_signoff,
    "hull_quarter": hull_quarter,
    "hull_sides": hull_sides,
    "harbor_inspection_turbid": harbor_inspection_turbid,
    "harbor_inspection_signoff": harbor_inspection_signoff,
    "aquaculture_pen": aquaculture_pen,
    "aquaculture_pen_slack": aquaculture_pen_slack,
    "aquaculture_pen_inside": aquaculture_pen_inside,
    "aquaculture_pen_escape": aquaculture_pen_escape,
    "aquaculture_pen_net": aquaculture_pen_net,
    "aquaculture_pen_mooring": aquaculture_pen_mooring,
    "cold_open_jacket": cold_open_jacket,
    "cable_survey": crossing,
    "cable_recheck": repaired_crossing,
}


def build(key: str, seed: int | None = None) -> Scenario:
    if key == "random":
        return random_scenario(seed)
    if key == "free_dive_wreck":
        from .free_dive import wreck_visit
        scenario = wreck_visit()
        scenario.seed = int(seed or 0)
        return scenario
    if key not in LIBRARY:
        raise KeyError(f"unknown scenario {key!r}; choose from {sorted(LIBRARY)} or 'random'")
    scenario = LIBRARY[key]()
    scenario.seed = int(seed) if seed is not None else 0
    return scenario


def catalogue() -> list[dict]:
    out = [{"key": k, "name": f().name, "brief": f().brief} for k, f in LIBRARY.items()]
    out.append({"key": "random", "name": "隨機模式", "brief": "隨機結構物、洋流、能見度與纜長；可指定種子重現同一題。"})
    return out


# ── scoring ────────────────────────────────────────────────────────────────
PENALTY = {"touch": 5, "hard": 15, "severe": 30}


class Scorer:
    def __init__(self, sc: Scenario):
        self.sc = sc
        self.penalties: list[dict] = []
        self.seen_events = 0
        self.seen_tether_events = 0
        self._over_tension = False
        self.failed = ""
        self.finished = False
        self.elapsed = 0.0
        self.current_index = 0
        self.pen_sectors = set()

    def update(self, dt: float, sim) -> None:
        if self.finished or self.failed:
            return
        self.elapsed += dt
        # impacts
        for ev in sim.world.events[self.seen_events:]:
            if ev.vehicle_id not in (getattr(sim, "vehicle_id", "default"), "default"):
                continue
            self.penalties.append({"t": ev.t, "reason": f"碰撞 {ev.obstacle}（{ev.severity} {ev.speed} m/s）",
                                   "points": PENALTY[ev.severity]})
        self.seen_events = len(sim.world.events)
        if sum(1 for e in sim.world.events if e.severity == "severe" and
               e.vehicle_id in (getattr(sim, "vehicle_id", "default"), "default")) >= 3:
            self.failed = "嚴重碰撞 3 次"
        # tether
        tt = sim.tether
        # Rated working load (cable or termination), formerly a fixed 250 N; same penalty per episode.
        over = tt.over_working_load
        if over and not self._over_tension:
            self.penalties.append({"t": round(sim.t, 2), "reason": f"纜線張力過高 {tt.tension_max:.0f} N", "points": 10})
        self._over_tension = over
        if tt.broken:
            self.failed = "臍帶纜斷裂"
        if self.elapsed > self.sc.time_limit_s:
            self.failed = "超過時間限制"
        # objectives (in order)
        objs = self.sc.objectives
        while self.current_index < len(objs) and objs[self.current_index].done:
            self.current_index += 1
        if self.current_index >= len(objs):
            self.finished = True
            return
        ob = objs[self.current_index]
        pos = sim.vehicle.s.pos
        if ob.kind.startswith("pen_"):
            from .aquaculture import update_objective
            update_objective(self, ob, sim)
        elif ob.kind in ("checkpoint", "surface"):
            if np.linalg.norm(pos - np.asarray(ob.point)) < ob.radius:
                ob.done, ob.progress = True, 1.0
        elif ob.kind in ("inspect", "station_keep"):
            ok = np.linalg.norm(pos - np.asarray(ob.point)) < ob.radius
            if ok and ob.face_point is not None:
                to = np.asarray(ob.face_point) - pos
                heading_to = math.atan2(to[1], to[0])
                ok = abs((heading_to - sim.yaw + math.pi) % (2 * math.pi) - math.pi) < math.radians(35)
            ob.progress = min(1.0, ob.progress + dt / ob.hold_s) if ok else max(0.0, ob.progress - dt / ob.hold_s * 0.5)
            if ob.progress >= 1.0:
                ob.done = True
        elif ob.kind == "untangle":
            if abs(sim.tether.wraps.get(ob.target, 0.0)) < 0.25:
                ob.progress += dt / 3.0
                if ob.progress >= 1.0:
                    ob.done = True
            else:
                ob.progress = 0.0

    @property
    def score(self) -> int:
        done = sum(1 for o in self.sc.objectives if o.done)
        total = max(1, len(self.sc.objectives))
        base = 100 * done / total
        return int(max(0, round(base - sum(p["points"] for p in self.penalties))))

    def as_dict(self) -> dict:
        return {"score": self.score, "elapsed": round(self.elapsed, 1), "failed": self.failed,
                "finished": self.finished, "current_index": self.current_index,
                "objectives": [o.as_dict() for o in self.sc.objectives],
                "penalties": self.penalties[-20:], "penalty_total": sum(p["points"] for p in self.penalties)}
