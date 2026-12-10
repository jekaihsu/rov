"""Three watches on the annual jacket work order. All values are fictional site conditions."""
from dataclasses import replace

from .weather import story_weather
from .world import Cylinder

# 28 August annual inspection (story.wind_copy "sub"): a breezy late-summer morning. Presentation only.
WIND_WEATHER = story_weather("morning", 0.35, 3)


def inspection_site(index, station):
    from .cold_open import cold_open_jacket
    site = cold_open_jacket()
    target = site.objectives[index]
    target.point = (*station, target.point[2])
    return site


def frame_anode(site):
    """Aim the first station at leg C's 12 m anode, so the bar is the subject on the bow."""
    from .cold_open import SNAG_ANODE
    anode = next(item for item in site.obstacles if item.name == SNAG_ANODE)
    centre = tuple((anode.p0[index] + anode.p1[index]) * 0.5 for index in range(3))
    target = site.objectives[0]
    target.point = (target.point[0], target.point[1], centre[2])
    target.face_point = centre
    return site


def wind_set():
    # Twelve seconds of this east-going stream (the exterior shot plus the deck call) carries
    # the vehicle from the start onto the south-west radial. Heading 45 then points the bow,
    # and the lamp, at the anode instead of the face brace.
    site = frame_anode(inspection_site(0, (-8.2, -8.2)))
    flow = replace(site.current, surface_kn=.9, mid_kn=.65, bottom_kn=.3, surface_dir=90, mid_dir=90)
    return replace(site, key='wind_set', name='東南放纜位', current=flow, weather=WIND_WEATHER,
                   start_pos=(-7.66, -12.61, 12.0), start_heading_deg=45)


def wind_shadow():
    site = inspection_site(1, (8.1, -4.85))
    # The outboard cable riser crosses the pilot's sightline before the leg emerges from the silt.
    riser = [
        Cylinder('B riser', (7.3, -7.4, -1), (7.3, -7.4, 28), .18, 'j_tube'),
        Cylinder('B riser bend', (7.3, -7.4, 28), (8.4, -8.5, 31), .18, 'j_tube'),
        Cylinder('B riser bellmouth', (8.4, -8.5, 31), (9.1, -9.2, 31.6), .22, 'j_tube'),
        Cylinder('B export cable sleeve', (9.1, -9.2, 31.6), (14, -14.1, 32), .15, 'cable_protection'),
    ]
    for depth in (6, 11.3, 17, 23):
        centre = 4.8 + (depth + 3) / 30
        riser.append(Cylinder(f'B riser bracket {depth}m', (centre, -centre, depth),
                              (7.3, -7.4, depth), .08, 'j_tube'))
    return replace(site, key='wind_shadow', name='北面 B 腿', visibility_m=5.2, weather=WIND_WEATHER,
                   start_pos=(10, -7.9, 11.7), start_heading_deg=147, spool_pos=(24, -18, 0),
                   objectives=[site.objectives[1]], obstacles=[*site.obstacles, *riser])


def wind_return():
    # Story assumption, not an X1 measurement: this season's termination is already worn.
    # The estimated ratio is 0.30 (about 883 N). On this route a full-stick pull plateaus
    # near 293 N and the transient peak stays near 617 N, so 0.30 never parts the line.
    # 0.09 (about 265 N) sits between the approach load and that sustained pull, so backing
    # out keeps the tether and holding full forward parts it. See docs/story/chapters/chapter3.md.
    site = inspection_site(0, (-9.35, -6.95))
    return replace(site, key='wind_return', name='季末 C 腿', tether={'termination_ratio': 0.09},
                   weather=WIND_WEATHER)
