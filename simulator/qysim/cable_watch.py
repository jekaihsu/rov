"""Two visits to the same fictional cable crossing. All dimensions and water conditions are provisional."""
from .world import CurrentProfile, Cylinder


def crossing(repaired=False):
    from .scenarios import Objective, Scenario

    # Keep the same seabed, spool, reference boulder and shoulders of the furrow on both visits.
    shapes = [Cylinder("Survey outcrop", (10.8, 3., 24.85), (11.3, 3.3, 24.68), .43, "survey_outcrop")]
    for side in (-1, 1):
        shape = [(10.25, side * 13., 24.98), (10., side * 4., 24.96), (10., side * 1.4, 24.954)]
        shape.append((10., side * .61, 24.93) if repaired else (10.43, side * .43, 24.88))
        for i, (a, b) in enumerate(zip(shape, shape[1:])):
            tip = i == 2 and not repaired
            shapes.append(Cylinder(f"Span {side} {i}", a, b, .048, "frayed_end" if tip else "shore_cable"))
        e = side * .55
        shapes.extend([
            Cylinder(f"Spoil {side} A", (7.6, e - .49, 25.16), (10.7, e, 25.11), .19, "sand_ridge"),
            Cylinder(f"Spoil {side} B", (10.7, e, 25.11), (14.2, e + .7, 25.16), .19, "sand_ridge"),
        ])
    if repaired:
        shapes.append(Cylinder("Splice", (10., -.61, 24.93), (10., .61, 24.93), .106, "splice"))
    else:
        shapes.append(Cylinder("Unidentified case", (11., 2.22, 24.91), (11.43, 2.31, 24.92), .126, "debris_pipe"))
    return Scenario(
        "cable_recheck" if repaired else "cable_survey",
        "礫環海峽 · 接續後複查" if repaired else "礫環海峽 · 斷端勘查",
        "沿支承回拍，標記看不清的區段。岸測由值班台另做。" if repaired else "先拍斷端與拖痕，再記錄外皮。保持離底，物件留在原處。",
        seabed_depth=25., obstacles=shapes, water_type="oceanic", visibility_m=6. if repaired else 10.,
        seabed_type="silt", bnl_height_m=.6, bnl_mg_l=.7 if repaired else .18,
        current=CurrentProfile(.64, 73, .38, 62, .23, 37, .07),
        start_pos=(5., -.5, 23.5), spool_pos=(1., -2., 0.), tether_length=27.,
        start_heading_deg=6., start_pitch_deg=-10., start_depth_hold=True, start_lamps=1,
        objectives=[
            Objective("inspect", "回拍接續套" if repaired else "記錄斷口與拖痕",
                      (7.9, 0., 24.1), radius=1., hold_s=3., face_point=(10., 0., 24.93)),
            Objective("inspect", "東側支承" if repaired else "東側外皮",
                      (8.7, 1.5, 24.4), radius=.85, hold_s=3., face_point=(10., 1.5, 24.95)),
            Objective("surface", "回到小艇側上浮", (1., -2., .8), radius=3.5),
        ])


def repaired_crossing():
    return crossing(True)
