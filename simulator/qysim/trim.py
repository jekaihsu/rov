"""Optional ballast and buoyancy trim.

The published vehicle is already trimmed at ``rho_ref`` with its camera and lamps inside
``mass`` / ``net_buoyancy`` / ``gm``. This module adds water density, extra tools, lead
weights and foam blocks on top of that. With no density override, no tools and the keel
plan, it returns None and the rigid-body step is unchanged.

X1 masses, volumes and stations are provisional (``X1_TRIM_PARAMETERS``). They are not
measurements. Body frame is FRD, metres from the published centre of gravity.
"""

from __future__ import annotations

import math

import numpy as np

from .physics import G, cross3, skew
from .vehicles import X1_TRIM_PARAMETERS as TRIM

RHO_REF = float(TRIM['rho_ref']['value'])
RHO_FRESH = float(TRIM['rho_fresh']['value'])
# Hands-off watch. On the published X1 these separate a slow rise (about 0.17 m, level)
# from a sink, a fast rise, or a list. Provisional training thresholds, not a measured SOP.
WATCH_S = 4.0
TEST_DEPTH_M = 2.5
SINK_M = 0.20
RISE_M = 0.30
LIST_DEG = 6.0
KNOWN_TOOLS = ('gripper', 'camera', 'lamp')
PLANS = ('keel', 'block')


def hull_volume(params) -> float:
    """Displaced volume (m³) implied by the published residual at ``RHO_REF``."""
    return (float(params.mass) + float(params.net_buoyancy) / G) / RHO_REF


class Part:
    """One added mass and the water it displaces, at a body station."""

    def __init__(self, kind, mass, volume, pos):
        self.kind = kind
        self.mass = float(mass)
        self.volume = float(volume)
        self.pos = (float(pos[0]), float(pos[1]), float(pos[2]))


class TrimLoad:
    """Net buoyancy and the centres used by one integration step."""

    def __init__(self, density, mass, volume, cg, cb, plan, parts=()):
        self.density = float(density)
        self.mass = float(mass)
        self.volume = float(volume)
        self.cg = np.asarray(cg, float)
        self.cb = np.asarray(cb, float)
        self.plan = plan
        self.parts = tuple(parts)

    def rigid_matrix(self, bare):
        """Spatial inertia at the fixed frame origin, including every fitted point mass.

        A station r translates at v + omega x r. Its contribution to kinetic
        energy is m/2 times that speed squared, even if its buoyancy cancels its weight.
        """
        matrix = bare.copy()
        matrix[:3, :3] = self.mass * np.eye(3)
        coupling = skew(self.mass * self.cg)
        matrix[3:, :3] += coupling
        matrix[:3, 3:] -= coupling
        for part in self.parts:
            arm = skew(part.pos)
            matrix[3:, 3:] += part.mass * (arm.T @ arm)
        return matrix

    @property
    def net(self) -> float:
        return self.density * self.volume * G - self.mass * G

    def dynamics(self, up_body):
        """Force and moment about the unmodified vehicle origin, displaced mass and total mass.

        The frame, thruster stations, collision geometry and tether gland do not
        move when a tool shifts the centre of gravity. Apply both forces at their centres.
        """
        buoyancy = self.density * self.volume * G
        up = np.asarray(up_body, float)
        force = up * (buoyancy - self.mass * G)
        moment = cross3(buoyancy * self.cb - self.mass * G * self.cg, up)
        return force, moment, buoyancy / G, self.mass

    def public(self) -> dict:
        return {
            'density': round(self.density, 1),
            'plan': self.plan,
            'mass': round(self.mass, 3),
            'net_buoyancy': round(float(self.net), 3),
            'cg': [round(float(v), 4) for v in self.cg],
            'cb': [round(float(v), 4) for v in self.cb],
            'level': 'estimated',
        }


def _tool(kind) -> Part:
    return Part(kind, TRIM[f'{kind}_mass']['value'], TRIM[f'{kind}_volume']['value'],
                TRIM[f'{kind}_pos']['value'])


def equipment_parts(ids) -> tuple:
    return tuple(_tool(item) for item in ids)


def assemble(params, density, parts, plan) -> TrimLoad:
    """Centres from the published hull plus ``parts``. Hull volume sits at the published CB."""
    parts = tuple(parts)
    mass = float(params.mass) + sum(part.mass for part in parts)
    base = hull_volume(params)
    volume = base + sum(part.volume for part in parts)
    cg_moment = np.zeros(3)
    cb_moment = base * np.array([0.0, 0.0, -float(params.gm)])
    for part in parts:
        pos = np.asarray(part.pos, float)
        cg_moment += part.mass * pos
        cb_moment += part.volume * pos
    return TrimLoad(density, mass, volume, cg_moment / mass, cb_moment / volume, plan, parts)


def _blocks(volume, lead, lateral) -> list:
    """Foam at the top station and, if needed, lead on the keel. Empty pieces are omitted."""
    out = []
    if volume > 1e-6:
        spec = TRIM['foam_pos']['value']
        rho = float(TRIM['foam_density']['value'])
        out.append(Part('foam', rho * volume, volume, spec))
    if lead > 1e-4:
        spec = TRIM['lead_pos']['value']
        rho = float(TRIM['lead_density']['value'])
        out.append(Part('lead', lead, lead / rho, (spec[0], lateral, spec[2])))
    return out


def _clamp_guess(values):
    volume = min(0.008, max(0.0, float(values[0])))
    lead = min(4.0, max(0.0, float(values[1])))
    lateral = min(0.2, max(-0.2, float(values[2])))
    return np.array([volume, lead, lateral])


def solve_added(params, density, extras) -> tuple:
    """Foam on the centreline and keel lead that restore the published residual and a level arm.

    Foam does the heave. Lead, aft and slid to the light side, puts the CG back under the CB.
    """
    target = float(params.net_buoyancy)
    foam_rho = float(TRIM['foam_density']['value'])
    lead_x = float(TRIM['lead_pos']['value'][0])

    def residual(values):
        volume, lead, lateral = values
        parts = tuple(extras) + tuple(_blocks(volume, lead, lateral))
        load = assemble(params, density, parts, 'block')
        arm = load.cb - load.cg
        return np.array([load.net - target, float(arm[0]), float(arm[1])])

    bare = assemble(params, density, extras, 'keel')
    lead = 0.0
    if abs(lead_x) > 1e-6:
        lead = max(0.0, -float(bare.mass) * float(bare.cg[0]) / lead_x)
    lateral = 0.0
    if lead > 1e-4:
        lateral = -float(bare.mass) * float(bare.cg[1]) / lead
    need = (target - float(bare.net)) / G + lead
    volume = need / max(density - foam_rho, 50.0)
    guess = _clamp_guess((volume, lead, lateral))
    starts = (guess, np.zeros(3), _clamp_guess(guess + np.array([0.001, 0.2, 0.0])))
    best = None
    for start in starts:
        values = np.array(start, float)
        for _ in range(16):
            current = residual(values)
            if float(current @ current) < 1e-12:
                break
            jacobian = np.zeros((3, 3))
            for index in range(3):
                step = np.zeros(3)
                step[index] = 1e-6
                jacobian[:, index] = (residual(values + step) - current) / 1e-6
            try:
                delta = np.linalg.solve(jacobian, -current)
            except np.linalg.LinAlgError:
                break
            values = _clamp_guess(values + delta)
        error = float(residual(values) @ residual(values))
        if best is None or error < best[0]:
            best = (error, values)
    volume, lead, lateral = best[1]
    return tuple(_blocks(volume, lead, lateral))


def _totals(parts) -> dict:
    foam = sum(part.volume for part in parts if part.kind == 'foam')
    lead = sum(part.mass for part in parts if part.kind == 'lead')
    return {'foam_l': round(foam * 1000.0, 2), 'lead_kg': round(lead, 2)}


def _needs_work(load, params) -> bool:
    arm = load.cb - load.cg
    offset = math.hypot(float(arm[0]), float(arm[1]))
    return abs(float(load.net) - float(params.net_buoyancy)) > 0.4 or offset > 0.004


def water_name(density) -> str:
    if abs(density - RHO_FRESH) < 0.5:
        return 'fresh'
    if abs(density - RHO_REF) < 0.5:
        return 'salt'
    return 'custom'


def gear_rows(equipment) -> list:
    """What the deck shows. Baseline camera and lamps are already in the published mass."""
    rows = [{'id': 'camera', 'state': 'baseline'}, {'id': 'lamps', 'state': 'baseline'}]
    grip = TRIM['gripper_mass']['value']
    fitted = 'gripper' in equipment
    rows.append({'id': 'gripper', 'state': 'fitted' if fitted else 'off', 'kg': round(float(grip), 2)})
    for item in equipment:
        if item == 'gripper':
            continue
        rows.append({'id': item, 'state': 'extra', 'kg': round(float(TRIM[f'{item}_mass']['value']), 2)})
    return rows


def build_offer(vehicle, density, equipment) -> dict:
    """The two deck choices. ``match`` stays on the server; the client only sees the pieces."""
    params = vehicle.p
    extras = equipment_parts(equipment)
    bare = assemble(params, density, extras, 'keel')
    if _needs_work(bare, params):
        added = solve_added(params, density, extras)
        match = 'block'
    else:
        # Seawater and no extra tools: the other choice is the fresh-water foam, which is wrong here.
        added = solve_added(params, RHO_FRESH, ())
        match = 'keel'
    return {
        'water': water_name(density),
        'gear': gear_rows(equipment),
        'choices': [{'id': 'keel', **_totals(())}, {'id': 'block', **_totals(added)}],
        'added': {'keel': (), 'block': added},
        'match': match,
    }


def realize(vehicle, density, equipment, plan, offer):
    """The load for ``plan``, or None when it is exactly the published residual."""
    parts = equipment_parts(equipment) + tuple(offer['added'][plan])
    if abs(float(density) - RHO_REF) < 1e-9 and not parts:
        return None
    return assemble(vehicle.p, density, parts, plan)


def scenario_trim(vehicle, scenario):
    """Apply a scenario's optional density and tools as the untrimmed keel. Absent: None."""
    density = getattr(scenario, 'water_density', None)
    equipment = tuple(getattr(scenario, 'equipment', ()) or ())
    if density is None and not equipment:
        return None
    for item in equipment:
        if item not in KNOWN_TOOLS:
            raise ValueError('未知的裝備')
    if density is None:
        density = RHO_REF
    density = float(density)
    offer = build_offer(vehicle, density, equipment)
    return realize(vehicle, density, equipment, 'keel', offer)


def parse_request(scenario, msg) -> tuple:
    """Density (kg/m³) and tool ids for a trim-enabled begin. Raises on a bad field."""
    raw = msg.get('equipment', None)
    if raw is None:
        raw = getattr(scenario, 'equipment', ()) or ()
    if isinstance(raw, str) or not isinstance(raw, (list, tuple)):
        raise ValueError('equipment 必須是清單')
    if len(raw) > 8:
        raise ValueError('裝備太多')
    ids = []
    for item in raw:
        if item not in KNOWN_TOOLS:
            raise ValueError('未知的裝備')
        if item not in ids:
            ids.append(item)
    density = msg.get('water_density', None)
    if density is None:
        density = getattr(scenario, 'water_density', None)
    if density is None:
        fresh = getattr(scenario, 'water', 'salt') == 'fresh'
        density = RHO_FRESH if fresh else RHO_REF
    else:
        density = float(density)
        if not math.isfinite(density) or not 900.0 <= density <= 1100.0:
            raise ValueError('水密度超出範圍')
    return float(density), tuple(ids)


def classify(dz, roll_deg, pitch_deg) -> str:
    """What a hands-off watch showed. ``dz`` is down-positive metres."""
    listing = max(abs(roll_deg), abs(pitch_deg)) >= LIST_DEG
    sinking = dz >= SINK_M
    if sinking and listing:
        return 'heavy'
    if listing:
        return 'list'
    if sinking:
        return 'sink'
    if dz <= -RISE_M:
        return 'rise'
    return 'ok'
