"""Seeded, bounded marine habitats shared by physics and all viewers.

These are real-time approximations, not species population or CFD models.
Distances are metres in NED; terrain samples are *depths*, not elevations.
"""
from __future__ import annotations

import math
import numpy as np

from ._geom_accel import terrain_sample


class SeabedTerrain:
    def __init__(self, depth: float, seed: int, relief: float = 0.0):
        self.origin = np.array([-100.0, -100.0])
        self.spacing = 5.0
        axis = np.arange(41) * self.spacing - 100
        n, e = np.meshgrid(axis, axis, indexing="ij")
        phase = np.random.default_rng(seed).uniform(0, 2 * math.pi, 3)
        mound = (0.5 + 0.25 * np.sin(n * .065 + phase[0]) + .25 * np.cos(e * .071 + phase[1]))
        # Relief only rises above the old flat-floor safety clamp.
        self.depths = depth - relief * mound
        self.relief = relief

    def sample_many(self, positions):
        xy = np.asarray(positions, float)[:, :2]
        compiled = terrain_sample(
            np.ascontiguousarray(xy), float(self.origin[0]), float(self.origin[1]),
            float(self.spacing), np.ascontiguousarray(self.depths))
        if compiled is not None:
            return compiled
        grid = np.clip((xy - self.origin) / self.spacing, 0, self.depths.shape[0] - 1.000001)
        i = np.floor(grid).astype(int)
        a, b = (grid - i).T
        x, y = i.T
        d00, d10 = self.depths[x, y], self.depths[x + 1, y]
        d01, d11 = self.depths[x, y + 1], self.depths[x + 1, y + 1]
        depth = (1 - a) * (1 - b) * d00 + a * (1 - b) * d10 + (1 - a) * b * d01 + a * b * d11
        dn = ((1 - b) * (d10 - d00) + b * (d11 - d01)) / self.spacing
        de = ((1 - a) * (d01 - d00) + a * (d11 - d10)) / self.spacing
        normal = np.column_stack((dn, de, -np.ones(len(x))))
        normal /= np.linalg.norm(normal, axis=1)[:, None]
        return depth, normal

    def as_dict(self):
        return {"origin": self.origin.tolist(), "spacing": self.spacing,
                "size": [41, 41], "depths": self.depths.round(4).tolist()}


def create_habitat(world, biome: str, seed: int, keep_clear=(), placed=None, patches=None):
    """Generate once on the server; no cross-language PRNG agreement is needed.

    ``placed``: optional scenario-placed fish schools, a list of ``{"home": (n, e, d), "count": int}``. A site
    that sets them (a jacket that works as an artificial reef) gets those schools instead of the random ones.
    ``patches``: optional dense patches added after the site-wide layout (see ``add_patches``); None leaves the
    habitat exactly as before."""
    from .world import Cylinder
    rng = np.random.default_rng(np.random.SeedSequence([seed, 8271]))
    entities = []
    schools = []
    # An indoor tank has only its authored training fixtures. Skip marine colliders as well as visuals.
    if biome == "pool":
        return entities, schools
    if biome == "aquaculture":
        for k in range(8):
            phase = k * math.tau / 8
            home = np.array([24., 0., 6. + (k % 3) * 3.])
            pos = home + np.array([math.cos(phase) * 10, math.sin(phase) * 10, 0.])
            schools.append(dict(id=f"pen-school-{k}", pos=pos, home=home,
                                vel=np.zeros(3), count=48, phase=phase, variant=k % 3, pen=True))
        return entities, schools
    reef = biome == "reef"
    grass = biome == "seagrass"
    counts = {"rock": 18, "coral": 72 if reef else 0,
              "seastar": 28 if reef else 18, "kelp": 0 if reef or grass else 90,
              "seagrass": 260 if grass else 35 if reef else 0}
    if biome == "harbor":
        # Small benthic survey sites around the bents, in the lee of successive pile pairs.
        # Labels and poses travel through the same authoritative habitat as reef observations.
        counts.update(kelp=0, seastar=0, rock=7)
        for i in range(22):
            north = 5 + 2 * (i % 16)
            east = (-1 if i % 4 < 2 else 1) * (2.5 + i % 7)
            if i >= 16:
                east += 5
            for offset in (0, 2.5, -2.5, 5, -5, 8, -8):
                site = [north, east + offset, 0]
                depth = float(world.terrain.sample_many([site])[0][0])
                probe = np.array([north, east + offset, depth - .5])
                if all(ob.sdf(probe)[0] > 1.8 for ob in world.obstacles):
                    east += offset
                    break
            else:
                continue
            kind = "kelp" if i % 3 == 0 else "seastar"
            if i >= 16:
                kind = "harbor_tool"
            entities.append(dict(id=f"harbor-{kind}-{i}", kind=kind, pos=[north, east, depth],
                                 scale={"kelp": 1.15, "harbor_tool": 1., "seastar": .28}[kind],
                                 yaw=i * 47 % 360, variant=i % 3))
    exclusion = [np.asarray(p, float) for p in keep_clear]
    for kind, count in counts.items():
        for _ in range(count):
            for attempt in range(40):
                xy = rng.uniform([-12, -35], [62, 35])
                if any(np.linalg.norm(xy - p[:2]) < 4.0 for p in exclusion):
                    continue
                z = float(world.terrain.sample_many(np.array([[*xy, 0]]))[0][0])
                pos = np.array([*xy, z])
                if any(o.sdf(pos - [0, 0, .5])[0] < 2.0 for o in world.obstacles):
                    continue
                break
            else:
                continue
            scale = float(rng.uniform(.35, 1.0) if kind == "coral" else
                          rng.uniform(.65, 1.6) if kind == "rock" else
                          rng.uniform(.10, .23) if kind == "seastar" else rng.uniform(.5, 1.5))
            eid = f"{kind}-{len(entities)}"
            # Static life is clustered by a common habitat envelope, and rooted to the terrain.
            entities.append({"id": eid, "kind": kind, "pos": pos.round(4).tolist(),
                             "scale": round(scale, 4), "yaw": float(rng.uniform(0, 360)),
                             "variant": int(rng.integers(0, 3))})
            if kind in ("rock", "coral"):
                r = scale * (.6 if kind == "rock" else .45)
                # Capsule proxy kept entirely inside the visible procedural mound/colony envelope.
                world.obstacles.append(Cylinder(eid, tuple(pos - [0, 0, r]),
                                                tuple(pos - [0, 0, max(r, scale-r)]), r, "habitat"))
    if patches:
        add_patches(world, entities, patches, exclusion, np.random.default_rng(np.random.SeedSequence([seed, 8272])))
    if placed:
        return entities, placed_schools(placed, rng)
    for k in range(4):
        for _ in range(100):
            pos = np.array([rng.uniform(6, 48), rng.uniform(-20, 20), rng.uniform(3, max(4, world.seabed_depth - 4))])
            if world.sdf(pos)[0] > 3.0:
                break
        else:
            continue
        schools.append({"id": f"school-{k}", "pos": pos, "home": pos.copy(),
                        "vel": np.array([.3, 0, 0]), "count": 24 + int(rng.integers(0, 16)),
                        "phase": float(rng.uniform(0, 2*math.pi)), "variant": k % 3})
    return entities, schools


# Size range (scale) per kind, as in the site-wide layout.
PATCH_SCALE = {"coral": (.35, 1.0), "rock": (.65, 1.6), "seastar": (.10, .23), "seagrass": (.5, 1.5), "kelp": (.5, 1.5)}


def add_patches(world, entities, patches, exclusion, rng) -> None:
    """Dense patches: a reef bommie field or a seagrass bed a scenario places where the launch looks.

    ``patches``: ``[{"centre": (n, e), "radius": r, "counts": {"coral": 24, ...}}]``. Entities follow the same
    rules as the site-wide layout (terrain-rooted, 4 m from keep-clear points, 2 m from obstacles) and rocks and
    corals get the same capsule colliders. Their ids continue the site-wide numbering."""
    from .world import Cylinder
    for patch in patches:
        centre = np.asarray(patch["centre"], float)
        radius = float(patch["radius"])
        for kind, count in patch["counts"].items():
            for _ in range(int(count)):
                for attempt in range(40):
                    angle = rng.uniform(0, 2 * math.pi)
                    xy = centre + radius * math.sqrt(rng.uniform(0, 1)) * np.array([math.cos(angle), math.sin(angle)])
                    if any(np.linalg.norm(xy - p[:2]) < 4.0 for p in exclusion):
                        continue
                    z = float(world.terrain.sample_many(np.array([[*xy, 0]]))[0][0])
                    pos = np.array([*xy, z])
                    # Colonies may crowd each other in a patch, but not interpenetrate.
                    if any(o.sdf(pos - [0, 0, .5])[0] < (.25 if o.kind == "habitat" else 2.0) for o in world.obstacles):
                        continue
                    break
                else:
                    continue
                low, high = PATCH_SCALE[kind]
                scale = float(rng.uniform(low, high))
                eid = f"{kind}-{len(entities)}"
                entities.append({"id": eid, "kind": kind, "pos": pos.round(4).tolist(), "scale": round(scale, 4),
                                 "yaw": float(rng.uniform(0, 360)), "variant": int(rng.integers(0, 3))})
                if kind in ("rock", "coral"):
                    r = scale * (.6 if kind == "rock" else .45)
                    world.obstacles.append(Cylinder(eid, tuple(pos - [0, 0, r]),
                                                    tuple(pos - [0, 0, max(r, scale - r)]), r, "habitat"))


def placed_schools(specs, rng) -> list:
    """Schools at scenario-given homes, each starting on its orbit (see step_schools) at a seeded phase."""
    out = []
    for k, spec in enumerate(specs):
        home = np.asarray(spec["home"], float)
        phase = float(rng.uniform(0, 2 * math.pi))
        pos = home + np.array([math.cos(phase) * 5, math.sin(phase) * 5, 0.0])
        out.append({"id": f"school-{k}", "pos": pos, "home": home.copy(), "vel": np.array([.3, 0, 0]),
                    "count": int(spec.get("count", 32)), "phase": phase, "variant": k % 3})
    return out


def _escape_hole(world):
    """Optional priority hole while fish are escaping a torn pen (presentation + soft bounds)."""
    hole = getattr(world, "escape_hole", None)
    if hole is None:
        return None
    return np.asarray(hole, float)


def line_avoidance(centres, vehicles):
    """Local escape velocity from the nearest passing span, not from a chord across a broken line.

    A slow longitudinal feed is quiet. A transverse sweep displaces more water and is more salient.
    The 2.4 m perception radius and response are provisional visual behaviour, not fish telemetry.
    """
    dodge = np.zeros_like(centres, dtype=float)
    for vehicle in vehicles:
        for key in ("tether", "tail"):
            line = vehicle.get(key)
            if line is None or len(line[0]) < 2:
                continue
            x, v = np.asarray(line[0], float), np.asarray(line[1], float)
            # Most schools are far from the length of cable in the water.
            mask = np.all((centres > x.min(axis=0) - 2.4) & (centres < x.max(axis=0) + 2.4), axis=1)
            if not mask.any():
                continue
            span = np.diff(x, axis=0)
            lengths = np.maximum(1e-9, np.einsum("ij,ij->i", span, span))
            delta = centres[mask, None, :] - x[:-1]
            u = np.clip(np.einsum("ijk,jk->ij", delta, span) / lengths, 0., 1.)
            away = delta - u[:, :, None] * span
            distance = np.linalg.norm(away, axis=2)
            velocity = v[:-1] + u[:, :, None] * np.diff(v, axis=0)
            parallel = np.einsum("ijk,jk->ij", velocity, span) / lengths
            sweep = velocity - parallel[:, :, None] * span
            speed = np.linalg.norm(sweep, axis=2)
            response = np.clip((speed - .1) * 1.8, 0., 1.) * np.maximum(0., 1. - distance / 2.4)
            i = np.arange(len(away))
            j = response.argmax(axis=1)
            direction = away[i, j] + .15 * sweep[i, j]
            dodge[mask] += direction * (response[i, j] / np.maximum(.05, np.linalg.norm(direction, axis=1)))[:, None]
    return dodge


def step_schools(world, dt, vehicles):
    escape = _escape_hole(world)
    schools = world.fish_schools
    if not schools:
        return
    positions = [np.asarray(school["pos"], float) for school in schools]
    centres = np.stack(positions)
    opening = world.sdf_pairs(centres)
    avoidance = line_avoidance(centres, vehicles)
    draft = []
    for school, p, surface, dodge in zip(schools, positions, opening, avoidance):
        phase = school["phase"]
        angle = world.time * .06 + phase
        radius = 10 if school.get("pen") else 5
        target = school["home"] + np.array([math.cos(angle) * radius, math.sin(angle) * radius, math.sin(angle*.7)*.6])
        desired = (target - p) * .25
        desired += world.current_at(p, world.time) * .35
        desired += dodge
        for vehicle in vehicles:
            away = p - np.asarray(vehicle["pos"], float)
            distance = np.linalg.norm(away)
            if distance < 5:
                desired += away / max(distance, .1) * (5-distance) * .4
        if school.get("pen"):
            for vehicle in vehicles:
                away = p - np.asarray(vehicle["pos"], float)
                distance = np.linalg.norm(away)
                if vehicle.get("light", 0) and distance < 8:
                    desired += away / max(distance, .1) * (8 - distance) * .25
            if escape is not None:
                # Crowd toward the torn panel and slip a short way outside — not a full stock model.
                to_hole = escape - p
                desired += to_hole * .35
                desired += (escape - np.array([24., 0., escape[2]])) * .08
        d, normal = surface
        if d < 3:
            desired += normal * (3-d) * 1.5
        if p[2] < 2:
            desired[2] += 2-p[2]
        speed = np.linalg.norm(desired)
        desired *= min(1.0, 1.4 / max(speed, 1e-9))
        school["vel"] += (desired - school["vel"]) * min(1, dt * 2)
        draft.append(p + school["vel"] * dt)
    closing = world.sdf_pairs(np.stack(draft))
    for school, nxt, surface in zip(schools, draft, closing):
        nd, nn = surface
        if nd < 2.0:
            nxt = nxt + nn * (2.0 - nd)
        nxt[2] = max(1.5, nxt[2])
        if school.get("pen"):
            offset = nxt[:2] - [24., 0.]
            radius = np.linalg.norm(offset)
            limit = 18.5 if escape is not None else 14.
            if radius > limit:
                nxt[:2] = [24., 0.] + offset * limit / radius
            nxt[2] = np.clip(nxt[2], 3., 13.)
        school["pos"] = nxt
