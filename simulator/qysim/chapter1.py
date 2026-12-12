"""Chapter-1 physics turns: scene data only, built on the Y5 career launches (harbor_growth, hull_quarter,
sonar_search, harbor_signoff).

Each C1 mission keeps its base site and launch and only changes visibility, the near-bed turbid layer, the
current, the tether layout, snag marks and two echo props, so that one existing physics effect happens reliably.
Nothing in the vehicle, tether solver, snag model or SDK changes:

* C1-1 ``harbor_inspection_turbid``: a strong near-bed turbid layer. Mid-water is murky (about 4.5 m at 4 m
  depth); at the 12 m stations it is about 1.5 m, so the pile only appears inside the laser standoff.
* C1-2 ``hull_inspection_berth``: a northward flow along the stern stands in for the wake of the berth and the
  pull towards the propeller; on the station astern of the rudder the vehicle is drawn towards the prop.
* C1-3 ``sonar_search_echoes``: two decoy rocks beside the straight approach, so the sonar shows three echoes and
  only one is the instrument.
* C1-4 ``harbor_inspection_signoff``: A3 is snaggable. Rushing round A3 into the bay hooks the tether on it; backing
  out along the way in releases it; crossing between A2 and A3 does not hook again.

Every launch uses a short tether (the reel pays out freely) so nothing is wrapped round a pile at the start. Values
are provisional presentation choices for training, like every other scenario value (AGENTS.md).
"""
from __future__ import annotations

import math

from . import site_dressing as dressing
from .scenarios import (
    HARBOR_VARIANT_STRINGS,
    HULL_VARIANT_STRINGS,
    Objective,
    Scenario,
    TI_SHELTERED,
    harbor_growth,
    harbor_signoff,
    hull_quarter,
    sonar_search,
)
from .weather import story_weather
from .world import Box, CurrentProfile

STRINGS = {
    "echoes_name": "聲納搜尋（三回波）",
    "echoes_brief": "濁水港池：聲納上有三個回波，只有一個是測量儀。先辨位，再以攝影機確認。",
    "instrument": "搜尋目標",
    "rock_west": "誘餌礁石西",
    "rock_east": "誘餌礁石東",
}

# ── C1-1 turbid harbour (Level II thickness stations) ─────────────────────
TURBID_BASE_VIS_M = 6.0
# Near-bed turbid layer: c = 4.8/vis + 0.5·C(alt), C = bnl·exp(−alt/H) (qysim/turbidity). With an 18 m seabed this
# gives about 1.5 m at 12 m depth (6 m altitude) and about 4.5 m at 4 m depth. Provisional, not measured.
TURBID_BNL_HEIGHT_M = 3.64
TURBID_BNL_MG_L = 25.0
TURBID_TETHER_M = 27.0
TURBID_LOWER_VIS_M = 1.5
TURBID_UPPER_VIS_M = 4.5
PILE_A3_NAME = "Harbor pile A3"
PILE_A3_CENTER = (31.0, -10.0)
PILE_RADIUS = 0.6
# A small school round A3 so the first pile reads as alive in the murk (presentation only).
TURBID_FISH = ((31.5, -13.0, 5.0), 10)

# ── C1-2 berth hull (drawn towards the propeller) ─────────────────────────
BERTH_VIS_M = 5.0
BERTH_TETHER_M = 12.0
PROP_HUB = (14.4, 0.0, 5.56)
PROP_HUB_NAME = "Hull 貨輪船殼 propeller hub"
# Northward flow (towards the stern and the prop), strongest near the surface: a provisional stand-in for the berth
# wake and the pull towards the propeller. Not a measured wake or thruster wash.
SUCTION_CURRENT_KN = (1.0, 0.8, 0.2)           # surface, mid, bottom
SUCTION_CURRENT_DIR = (0.0, 0.0, 10.0)
PROP_GATE = (8.0, 2.0, 5.2)                    # contract c1_hull_fouling prop_gate (waits there for LOTO)

# ── C1-3 sonar echoes ─────────────────────────────────────────────────────
INSTRUMENT_NAME = STRINGS["instrument"]
# Boulders standing up into the scan plane (the fan is horizontal at the vehicle depth, 12.5 m; seabed 15 m).
ROCK_WEST_POS = (12.5, 5.8, 13.4)
ROCK_EAST_POS = (13.5, 1.2, 13.4)
ECHO_HALF = (0.6, 0.6, 1.6)

# ── C1-4 sign-off rush (tether snag on A3) ────────────────────────────────
SIGNOFF_VIS_M = 5.0
SIGNOFF_TETHER_M = 20.0
SNAG_PILE = PILE_A3_NAME
SNAG_HOLD = (150.0, 260.0)                     # N, like cold_open / SnagFeature training default
# Contract c1_signoff_exam stations used by the twist (lane_north, cross_bay) and the way round (between A2 and A3).
SIGNOFF_LANE_NORTH = (33.0, -15.4, 10.0)
SIGNOFF_CROSS = (33.5, -2.0, 10.0)
SIGNOFF_WEST = (28.5, -15.0, 10.0)
SIGNOFF_BETWEEN = (28.5, -3.0, 10.0)


# Chapter weather (presentation only; qysim/weather.py). The location cards name tide and visibility, not sky:
# low tide under grey cloud with drizzle at the murky piles, a grey berth, a brighter morning for the sonar
# search and a breezy shift change for the sign-off.
TURBID_WEATHER = story_weather("day", 0.85, 1, 0.35)
BERTH_WEATHER = story_weather("day", 0.7, 1)
ECHOES_WEATHER = story_weather("morning", 0.4, 1)
SIGNOFF_WEATHER = story_weather("day", 0.75, 2)


def harbor_inspection_turbid() -> Scenario:
    """harbor_growth in murky water: the 12 m stations sit in a 1.5 m near-bed layer; short tether, no start wrap."""
    sc = harbor_growth()
    sc.key = "harbor_inspection_turbid"
    sc.name = HARBOR_VARIANT_STRINGS["turbid_name"]
    sc.brief = HARBOR_VARIANT_STRINGS["turbid_brief"]
    sc.visibility_m = TURBID_BASE_VIS_M
    sc.bnl_height_m = TURBID_BNL_HEIGHT_M
    sc.bnl_mg_l = TURBID_BNL_MG_L
    sc.tether_length = TURBID_TETHER_M
    home, count = TURBID_FISH
    sc.fish_schools = list(sc.fish_schools or []) + [{"home": home, "count": count}]
    sc.weather = TURBID_WEATHER
    return sc


def hull_inspection_berth() -> Scenario:
    """hull_quarter at the berth: 5 m visibility and a northward flow that draws the vehicle towards the prop."""
    sc = hull_quarter()
    sc.key = "hull_inspection_berth"
    sc.name = HULL_VARIANT_STRINGS["berth_name"]
    sc.brief = HULL_VARIANT_STRINGS["berth_brief"]
    sc.visibility_m = BERTH_VIS_M
    sc.tether_length = BERTH_TETHER_M
    s_kn, m_kn, b_kn = SUCTION_CURRENT_KN
    s_dir, m_dir, b_dir = SUCTION_CURRENT_DIR
    sc.current = CurrentProfile(s_kn, s_dir, m_kn, m_dir, b_kn, b_dir, TI_SHELTERED)
    sc.weather = BERTH_WEATHER
    return sc


def sonar_search_echoes() -> Scenario:
    """sonar_search with two decoy rocks beside the approach: three echoes, one instrument."""
    sc = sonar_search()
    sc.key = "sonar_search_echoes"
    sc.water_type = "harbour"
    sc.name = STRINGS["echoes_name"]
    sc.brief = STRINGS["echoes_brief"]
    sc.obstacles = list(sc.obstacles) + [
        Box(STRINGS["rock_west"], ROCK_WEST_POS, ECHO_HALF),
        Box(STRINGS["rock_east"], ROCK_EAST_POS, ECHO_HALF),
    ]
    goal = sc.objectives[0]
    sc.objectives = [Objective(goal.kind, goal.label, goal.point, radius=goal.radius, target=INSTRUMENT_NAME)]
    sc.weather = ECHOES_WEATHER
    return sc


def harbor_inspection_signoff() -> Scenario:
    """harbor_signoff at 5 m visibility; A3 snaggable and a short tether so nothing is wrapped at the start."""
    sc = harbor_signoff()
    sc.key = "harbor_inspection_signoff"
    sc.name = HARBOR_VARIANT_STRINGS["signoff_name"]
    sc.brief = HARBOR_VARIANT_STRINGS["signoff_brief"]
    sc.visibility_m = SIGNOFF_VIS_M
    sc.tether_length = SIGNOFF_TETHER_M
    dressing.snaggable([o for o in sc.obstacles if o.name == SNAG_PILE], SNAG_HOLD)
    sc.weather = SIGNOFF_WEATHER
    return sc


def pile_a3_surface_distance(pos) -> float:
    """Horizontal clearance from ``pos`` to the face of harbour pile A3."""
    dx = float(pos[0]) - PILE_A3_CENTER[0]
    dy = float(pos[1]) - PILE_A3_CENTER[1]
    return math.hypot(dx, dy) - PILE_RADIUS
