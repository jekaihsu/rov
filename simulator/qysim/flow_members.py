"""Flow around slender members (piles, jacket legs, braces, risers): mean wake, vortex street, wake turbulence.

Every formula works in member diameters D and in speeds relative to the flow normal to the member. For one member
in an incident flow V the result is ``V + image(V)``, where ``V`` already holds the member's own wake:

    mean wake      a Gaussian velocity deficit of constant volume flux behind the member, and the source flow that
                   the deficit displaces. Together they have no divergence.
    vortex street  a stream function carried downstream at ``CELERITY``, so its velocity has no divergence either.
    image          Milne-Thomson circle theorem: the same flow evaluated at the inverse point inside the circle and
                   reflected. No water crosses the surface, whatever the incident flow is.

Calibration (docs/reference/current-engine.md): Cantwell & Coles 1983 (J. Fluid Mech. 136, 321-374) for the near
wake, moved up to 0.07 U toward the slower wake measured 8.7 D behind a full-size monopile (Austin et al. 2025,
Ocean Sci. 21, 81-91). Values marked "assumed" have no direct measurement.
"""
from __future__ import annotations

import math

import numpy as np

try:
    from numba import njit
except ImportError:
    njit = None

# The compiled loop is in this file as well: numba's cache only notices changes of the file a function is in, so the
# constants below must not move elsewhere.

# Mean wake, least-squares fit to the measured centreline (1-8 D) and the profile across the wake at 1 D.
SOURCE_1, SOURCE_1_X, SOURCE_1_WIDTH = 1.80, -0.393, 0.321       # flux / (U D), centre / D, Gaussian width / D
SOURCE_2, SOURCE_2_X, SOURCE_2_WIDTH = 1.274, 1.124, 0.385       # flux drawn back in where the bubble closes
SPREAD, SPREAD_X, SPREAD_ROUND = 0.054, 0.2, 0.2                 # width^2 grows as SPREAD * (x - SPREAD_X)
AMBIENT_SPREAD = 0.05            # extra width per diameter travelled, mixing by ambient turbulence (assumed)
WAKE_END, WAKE_GONE = 45.0, 60.0  # the wake is faded out between these distances / D (assumed)

# Vortex street. SHED_RMS / (1 + x / SHED_FADE) is the rms sway on the centreline over U (measured 0.48 at 1.8 D,
# 0.37 at 4 D, 0.23 at 8 D in the laboratory, 0.18 at 8.7 D in the field).
STROUHAL = 0.2
CELERITY = 0.8                   # vortices travel at 0.72-0.85 U (Cantwell & Coles)
SHED_RMS, SHED_FADE = 0.62, 4.5
SHED_WIDTH, SHED_GROWTH = 0.75, 0.05
SHED_START, SHED_RISE = 0.2, 1.4
CELL_D = 5.0                     # length along the member that sheds in step (assumed; reports 3-6 D)
BED_CALM = 0.15                  # street strength at the bed; full from BED_CALM_TOP D up (after the field record)
BED_CALM_FROM, BED_CALM_TOP = 0.2, 1.5
WAKE_TURBULENCE, WAKE_TURBULENCE_FADE = 0.38, 10.0  # rms of one component of the random part, same form
SMALL_EDDY_D = 1.2               # m; members thinner than this put most wake turbulence into the small eddies

SIGNAL_CYCLES, SIGNAL_STEPS = 64, 16
SIGNAL_BANDWIDTH = 0.055         # relative spread of the shedding frequency (assumed)
IMAGE_NEAR, IMAGE_FAR = 4.0, 6.0  # radii between which the reflected wake turns into that at the axis (``CORE``)
REACH_NEAR, REACH_FAR = 25.0, 40.0  # diameters between which a member's displacement of the flow is faded out
NEGLIGIBLE = 12.0                # Gaussian exponents beyond this count as zero (6e-6)
WAKE_SLOPE, WAKE_FOOT = 0.40, 4.0  # |y| / D < sqrt(2) (foot + slope x) encloses every wake term
JOINT_REACH = 1.6                # radii of the thicker member over which a part joined to it starts to shed
SHELTER_STEP_DEG = 2.0
SHELTER_RANGE = (0.2, 1.5)
MERGE_X = 2.5                    # diameters behind a member where its street is compared with its neighbours'
SPEED_FREE, SPEED_LIMIT = 1.5, 2.0  # speeds are squeezed from 1.5 toward 2 times the undisturbed speed (assumed)

GOLDEN = 0.6180339887498949
PLASTIC = 0.7548776662466927


def shedding_signal(seed: int = 1983):
    """(value, slope per cycle) of a unit-variance narrow-band record, periodic over ``SIGNAL_CYCLES`` cycles."""
    rng = np.random.default_rng(seed)
    centre = SIGNAL_CYCLES
    reach = int(math.ceil(3 * SIGNAL_BANDWIDTH * centre))
    modes = np.arange(centre - reach, centre + reach + 1)
    weight = np.exp(-0.5 * ((modes - centre) / (SIGNAL_BANDWIDTH * centre)) ** 2)
    weight *= math.sqrt(2.0 / float(np.sum(weight ** 2)))
    phase = rng.uniform(0.0, math.tau, len(modes))
    cycles = np.arange(SIGNAL_CYCLES * SIGNAL_STEPS) / SIGNAL_STEPS
    rate = math.tau * modes / SIGNAL_CYCLES
    angle = np.outer(cycles, rate) + phase
    return np.cos(angle) @ weight, -np.sin(angle) @ (weight * rate)


SIGNAL, SIGNAL_SLOPE = shedding_signal()


def normal_cdf(z):
    """Gaussian cumulative distribution (Abramowitz & Stegun 7.1.26, error below 1e-7)."""
    a = np.abs(z) / math.sqrt(2.0)
    t = 1.0 / (1.0 + 0.3275911 * a)
    poly = ((((1.061405429 * t - 1.453152027) * t + 1.421413741) * t - 0.284496736) * t + 0.254829592) * t
    erf = 1.0 - poly * np.exp(-a * a)
    return np.where(z > 6.0, 1.0, np.where(z < -6.0, 0.0, 0.5 * (1.0 + np.where(z >= 0, erf, -erf))))


def _bell(exponent):
    """exp(-exponent), zero beyond ``NEGLIGIBLE``."""
    return np.where(exponent < NEGLIGIBLE, np.exp(-np.minimum(exponent, NEGLIGIBLE)), 0.0)


def _source(dx, y, width):
    """Radial flow of a unit two-dimensional source smeared over a Gaussian of the given width."""
    square = dx * dx + y * y
    scaled = square / (2.0 * width * width)
    safe = np.maximum(square, 1e-12)
    gain = np.where(scaled < 1e-6, 1.0 / (2.0 * width * width), -np.expm1(-np.minimum(scaled, 700.0)) / safe) / math.tau
    return dx * gain, y * gain


def wake_fade(x):
    """1 near the member, falling smoothly to 0 between WAKE_END and WAKE_GONE."""
    s = np.clip((x - WAKE_END) / (WAKE_GONE - WAKE_END), 0.0, 1.0)
    return 1.0 - s * s * (3.0 - 2.0 * s)


def reach_fade(distance):
    """1 within REACH_NEAR diameters of the axis, 0 beyond REACH_FAR."""
    s = np.clip((distance - REACH_NEAR) / (REACH_FAR - REACH_NEAR), 0.0, 1.0)
    return 1.0 - s * s * (3.0 - 2.0 * s)


def mean_wake(x, y):
    """Mean wake velocity (u, v) / U at (x downstream, y across) / D: deficit, inflow and displaced flow."""
    x = np.asarray(x, float)
    y = np.asarray(y, float)
    u1, v1 = _source(x - SOURCE_1_X, y, SOURCE_1_WIDTH)
    u2, v2 = _source(x - SOURCE_2_X, y, SOURCE_2_WIDTH)
    near = reach_fade(np.hypot(x, y))
    level = (x - SPREAD_X) / SPREAD_ROUND
    capped = np.clip(level, -20.0, 20.0)
    ramp = np.where(level > 20.0, level, np.log1p(np.exp(capped)))
    ahead = np.maximum(x, 0.0)
    width2 = SOURCE_1_WIDTH ** 2 + SPREAD * SPREAD_ROUND * ramp + (AMBIENT_SPREAD * ahead) ** 2
    growth = SPREAD * np.where(level > 20.0, 1.0, 1.0 / (1.0 + np.exp(-capped))) + 2.0 * AMBIENT_SPREAD ** 2 * ahead
    flux = (SOURCE_1 * normal_cdf((x - SOURCE_1_X) / SOURCE_1_WIDTH)
            - SOURCE_2 * normal_cdf((x - SOURCE_2_X) / SOURCE_2_WIDTH)) * wake_fade(x)
    deficit = flux / np.sqrt(math.tau * width2) * _bell(y * y / (2.0 * width2))
    return (near * (SOURCE_1 * u1 - SOURCE_2 * u2) - deficit,
            near * (SOURCE_1 * v1 - SOURCE_2 * v2) - y * growth / (2.0 * width2) * deficit)


# Mean wake velocity on the axis of the member: far away, all that its reflection needs.
CORE = float(mean_wake(0.0, 0.0)[0])


def mean_flow_around(x, y):
    """Complete mean flow (u, v) / U past one member: free stream, wake and their reflection at its surface."""
    square = np.maximum(np.asarray(x, float) ** 2 + np.asarray(y, float) ** 2, 0.25)
    wu, wv = mean_wake(x, y)
    squeeze = 0.25 / square
    iu, iv = mean_wake(np.asarray(x) * squeeze, np.asarray(y) * squeeze)
    keep = image_fade(2.0 * np.sqrt(square))
    iu, iv = 1.0 + CORE + keep * (iu - CORE), keep * iv
    normal = 2.0 * (x * iu + y * iv) / square
    gain = squeeze * reach_fade(np.sqrt(square))
    return 1.0 + wu + gain * (iu - normal * x), wv + gain * (iv - normal * y)


def image_fade(ratio):
    """1 up to IMAGE_NEAR radii from the axis, 0 beyond IMAGE_FAR: detail in which a member reflects its own wake."""
    s = np.clip((ratio - IMAGE_NEAR) / (IMAGE_FAR - IMAGE_NEAR), 0.0, 1.0)
    return 1.0 - s * s * (3.0 - 2.0 * s)


def read_signal(cycles):
    """Cubic Hermite value and slope (per cycle) of the shedding record at ``cycles``."""
    place = np.asarray(cycles, float) * SIGNAL_STEPS
    lower = np.floor(place)
    f = place - lower
    i = lower.astype(np.int64) & (len(SIGNAL) - 1)
    j = (i + 1) & (len(SIGNAL) - 1)
    a, b = SIGNAL[i], SIGNAL[j]
    da, db = SIGNAL_SLOPE[i] / SIGNAL_STEPS, SIGNAL_SLOPE[j] / SIGNAL_STEPS
    c2 = 3.0 * (b - a) - 2.0 * da - db
    c3 = 2.0 * (a - b) + da + db
    return a + f * (da + f * (c2 + f * c3)), (da + f * (2.0 * c2 + 3.0 * f * c3)) * SIGNAL_STEPS


def vortex_street(x, y, value, slope):
    """Street velocity (u, v) / U and the energy of the random part / U^2, given the signal at the local phase."""
    s = np.clip((x - SHED_START) / SHED_RISE, 0.0, 1.0)
    onset = s * s * (3.0 - 2.0 * s)
    rise = 6.0 * s * (1.0 - s) / SHED_RISE
    fade = wake_fade(x)
    decay = 1.0 / (1.0 + np.maximum(x, 0.0) / SHED_FADE)
    wave = math.tau * STROUHAL / CELERITY
    amplitude = SHED_RMS / wave * onset * decay * fade
    change = SHED_RMS / wave * (rise * decay - onset * decay * decay / SHED_FADE) * fade
    width = SHED_WIDTH + SHED_GROWTH * np.maximum(x, 0.0)
    inverse = 1.0 / (width * width)
    shape = _bell(0.5 * y * y * inverse)
    u = -amplitude * shape * y * inverse * value
    v = -shape * ((change + amplitude * y * y * inverse * SHED_GROWTH / width) * value
                  - amplitude * slope * STROUHAL / CELERITY)
    return u, v, (WAKE_TURBULENCE * onset * fade / (1.0 + np.maximum(x, 0.0) / WAKE_TURBULENCE_FADE)) ** 2 * shape


def bed_calm(height_d):
    """Street strength against the height above the bed / D (the field record shows none near the bed)."""
    s = np.clip((height_d - BED_CALM_FROM) / (BED_CALM_TOP - BED_CALM_FROM), 0.0, 1.0)
    return BED_CALM + (1.0 - BED_CALM) * s * s * (3.0 - 2.0 * s)


FREE_END = (0.0, False)


def exposed_parts(cylinders) -> list:
    """Member parts that stand in the water, as (start, end, radius, start joint, end joint).

    What lies inside a thicker member is cut away: a pile sleeve would otherwise shed a second wake on top of its
    pile's, and a brace would shed inside its leg. A joint is (radius of the thicker member, True if it is a sleeve
    along the same axis), or ``FREE_END``.
    """
    solid = [(np.asarray(o.p0, float), np.asarray(o.p1, float), float(o.radius)) for o in cylinders]
    parts = []
    for i, (start, end, radius) in enumerate(solid):
        length = float(np.linalg.norm(end - start))
        if length < 1e-6:
            continue
        axis = (end - start) / length
        pieces = [(0.0, length, FREE_END, FREE_END)]
        for j, (other, tip, size) in enumerate(solid):
            if i == j or size < radius or (size == radius and j > i):
                continue
            hidden = _covered(start, axis, length, radius, other, tip, size)
            if hidden is None:
                continue
            lo, hi, joint = hidden
            pieces = [cut for a, b, left, right in pieces
                      for cut in ((a, min(b, lo), left, right if b <= lo else joint),
                                  (max(a, hi), b, left if a >= hi else joint, right)) if cut[1] > cut[0]]
        parts += [(start + a * axis, start + b * axis, radius, left, right)
                  for a, b, left, right in pieces if b - a > max(radius, 0.1)]
    return parts


def _covered(start, axis, length, radius, other, tip, size):
    """(from, to, joint) of the stretch of a member that a thicker one swallows whole, or None."""
    reach = float(np.linalg.norm(tip - other))
    if reach < 1e-6:
        return None
    along = (tip - other) / reach
    offset = start - other
    lean, place = float(axis @ along), float(offset @ along)
    across, side = axis - lean * along, offset - place * along
    lo, hi = 0.0, length
    if abs(lean) > 1e-9:
        ends = sorted((-place / lean, (reach - place) / lean))
        lo, hi = max(lo, ends[0]), min(hi, ends[1])
    elif not 0.0 <= place <= reach:
        return None
    square, half = float(across @ across), float(across @ side)
    rest = float(side @ side) - (size * size - radius * radius)
    if square < 1e-12:
        if rest > 0.0:
            return None
    else:
        inner = half * half - square * rest
        if inner <= 0.0:
            return None
        lo = max(lo, (-half - math.sqrt(inner)) / square)
        hi = min(hi, (-half + math.sqrt(inner)) / square)
    return (lo, hi, (size, abs(lean) > 0.95)) if hi > lo else None


class MemberSet:
    """Geometry, shedding cells and mutual shelter of a scene's slender members, ready for the kernels."""

    def __init__(self, cylinders):
        parts = exposed_parts(cylinders)
        self.count = len(parts)
        self.start = np.array([part[0] for part in parts], float).reshape(-1, 3)
        end = np.array([part[1] for part in parts], float).reshape(-1, 3)
        axis = end - self.start
        self.length = np.linalg.norm(axis, axis=1)
        self.axis = axis / np.maximum(self.length, 1e-9)[:, None]
        self.radius = np.array([part[2] for part in parts], float)
        # Length over which a part takes over from the thicker member it comes out of, start and end; a sleeve also
        # hands over its reflection, a leg does not.
        self.joint = np.array([[JOINT_REACH * end[0] for end in part[3:]] for part in parts], float).reshape(-1, 2)
        self.sleeve = np.array([[end[1] for end in part[3:]] for part in parts], bool).reshape(-1, 2)
        diameter = 2.0 * np.maximum(self.radius, 1e-3)
        self.cells = np.maximum(1, np.rint(self.length / (CELL_D * diameter))).astype(np.int64)
        self.first = np.concatenate([[0], np.cumsum(self.cells)[:-1]]).astype(np.int64) if self.count else \
            np.zeros(0, np.int64)
        owner = np.repeat(np.arange(self.count), self.cells)
        order = np.arange(len(owner)) - self.first[owner] if self.count else np.zeros(0)
        middle = (order + 0.5) / self.cells[owner] * self.length[owner] if self.count else np.zeros(0)
        self.cell_depth = self.start[owner, 2] + middle * self.axis[owner, 2]
        self.cell_owner = owner
        self.cell_rate = STROUHAL / diameter[owner]
        self.cell_offset = np.modf(GOLDEN * (owner + 1) + PLASTIC * order)[0] * SIGNAL_CYCLES
        self.small_share = 1.0 / (1.0 + diameter / SMALL_EDDY_D)
        self._weights = None
        self._shelter = {}

    def cell_phase(self, profile, seabed: float) -> np.ndarray:
        """Shedding cycles completed by each cell: Strouhal number times the water that has run past / D."""
        key = (float(seabed), profile.surface_dir, profile.weight_key())
        if self._weights is None or self._weights[0] != key:
            weights = profile.layer_weights(self.cell_depth, seabed)
            reference = profile.reference_direction()
            along = self.axis @ reference
            normal = np.sqrt(np.maximum(1.0 - along * along, 0.0))
            rate = self.cell_rate * np.maximum(normal, 0.05)[self.cell_owner]
            self._weights = (key, weights * rate[:, None])
        return self.phase_after(self._weights[1] @ profile.layer_travel(), profile.seed)

    def phase_after(self, cycles, seed: int) -> np.ndarray:
        """Place of every cell in the shedding record after ``cycles`` shedding cycles."""
        return np.mod(cycles + self.cell_offset + seed * GOLDEN, SIGNAL_CYCLES)

    def shelter(self, direction) -> np.ndarray:
        """(2, members): speed each member meets over the free stream, and the strength of its vortex street.

        The speed is less in the wake or in front of another member and more beside it. Streets that overlap merge
        instead of adding up, so each is weakened until together they are as strong as one. Worked out every
        ``SHELTER_STEP_DEG`` of flow direction when first needed and interpolated between.
        """
        if self.count < 2:
            return np.ones((2, self.count))
        turn = math.degrees(math.atan2(direction[1], direction[0])) % 360.0 / SHELTER_STEP_DEG
        low = int(turn)
        weight = turn - low
        steps = int(360 / SHELTER_STEP_DEG)
        a, b = self._shelter_at(low % steps), self._shelter_at((low + 1) % steps)
        return a + weight * (b - a)

    def _shelter_at(self, step: int) -> np.ndarray:
        found = self._shelter.get(step)
        if found is not None:
            return found
        angle = math.radians(step * SHELTER_STEP_DEG)
        flow = np.array([math.cos(angle), math.sin(angle), 0.0])
        share = np.ones(self.count)
        normal = flow - (self.axis @ flow)[:, None] * self.axis
        speed = np.linalg.norm(normal, axis=1)
        first = normal / np.maximum(speed, 1e-9)[:, None]
        second = np.cross(self.axis, first)
        spots = self.start[:, None, :] + self.axis[:, None, :] * (self.length[:, None] * [0.25, 0.5, 0.75])[..., None]
        order = np.argsort(spots[:, 1] @ flow, kind="stable")
        for target in order:
            rel = spots[target][:, None, :] - self.start[None, :, :]
            t = np.einsum("nmi,mi->nm", rel, self.axis)
            inside = (t > 0.0) & (t < self.length[None, :])
            perp = rel - t[..., None] * self.axis[None, :, :]
            diameter = 2.0 * self.radius[None, :]
            x = np.einsum("nmi,mi->nm", perp, first) / diameter
            y = np.einsum("nmi,mi->nm", perp, second) / diameter
            # A member that touches this one (a brace at its leg) is a joint and does not count.
            apart = (np.hypot(x, y) > 0.5) & inside
            apart[:, target] = False
            u, _ = mean_flow_around(x, y)
            change = np.where(apart, (u - 1.0) * speed[None, :] ** 2 * share[None, :], 0.0)
            share[target] = min(SHELTER_RANGE[1], max(SHELTER_RANGE[0], 1.0 + float(change.sum(axis=1).mean())))
        self._shelter[step] = np.stack([share, self._merged(share * speed, first, second, spots[:, 1])])
        return self._shelter[step]

    def _merged(self, speed, first, second, middle) -> np.ndarray:
        """Street strength of every member: 1 alone, 1 / sqrt(n) when n equal streets run into each other."""
        diameter = 2.0 * self.radius
        rel = (middle + (MERGE_X * diameter)[:, None] * first)[:, None, :] - self.start[None, :, :]
        t = np.einsum("nmi,mi->nm", rel, self.axis)
        x = np.einsum("nmi,mi->nm", rel, first) / diameter
        y = np.einsum("nmi,mi->nm", rel, second) / diameter
        width = SHED_WIDTH + SHED_GROWTH * np.maximum(x, 0.0)
        reach = speed / (1.0 + np.maximum(x, 0.0) / SHED_FADE) * _bell(0.5 * (y / width) ** 2)
        reach = np.where((x > SHED_START) & (t > 0.0) & (t < self.length), reach, 0.0)
        own = np.maximum(speed / (1.0 + MERGE_X / SHED_FADE), 1e-9)
        others = np.minimum((reach / own[:, None]) ** 2, 1.0)
        np.fill_diagonal(others, 0.0)
        return 1.0 / np.sqrt(1.0 + others.sum(axis=1))


def member_flow(points, mean, seabed, members, share, sway, phase):
    """NumPy reference of ``member_loop``.

    Returns the wake velocity to add to the incident flow, the reflection matrix of all members (6 terms) with the
    reflected part of the wakes, the same two for the closest member, the energy of the large and small wake
    eddies (m^2/s^2), and which points lie inside a member. ``share`` and ``sway`` come from ``MemberSet.shelter``.
    """
    n = len(points)
    ax, radius = members.axis, members.radius[None, :]
    rel = points[:, None, :] - members.start[None, :, :]
    t = np.einsum("nmi,mi->nm", rel, ax)
    t_in = np.clip(t, 0.0, members.length[None, :])
    along = t - t_in
    perp = rel - t[..., None] * ax[None, :, :]
    square = np.einsum("nmi,nmi->nm", perp, perp)
    inside = ((square < radius * radius) & (along == 0.0)).any(axis=1)
    fade = np.exp(-(along / np.maximum(radius, 0.3)) ** 2)
    shed = np.ones_like(fade)
    solid = np.ones_like(fade)
    for side, distance in enumerate((t_in, members.length[None, :] - t_in)):
        s = np.clip(distance / np.maximum(members.joint[None, :, side], 1e-9), 0.0, 1.0)
        taken = np.where(members.joint[None, :, side] > 0.0, s * s * (3.0 - 2.0 * s), 1.0)
        shed *= taken
        solid *= np.where(members.sleeve[None, :, side], taken, 1.0)
    gain = fade * solid * radius * radius / np.maximum(square, radius * radius)
    gain *= reach_fade(np.sqrt(square) / (2.0 * radius))
    unit = perp / np.sqrt(np.maximum(square, 1e-18))[..., None]
    eye = np.eye(3)
    reflect = gain[..., None, None] * (eye - ax[None, :, :, None] * ax[None, :, None, :]
                                       - 2.0 * unit[..., :, None] * unit[..., None, :])
    ua = np.einsum("ni,mi->nm", mean, ax)
    normal = mean[:, None, :] - ua[..., None] * ax[None, :, :]
    speed = np.sqrt(np.einsum("nmi,nmi->nm", normal, normal))
    active = speed > 1e-4
    first = normal / np.maximum(speed, 1e-9)[..., None]
    second = np.cross(np.broadcast_to(ax[None, :, :], first.shape), first)
    diameter = 2.0 * radius
    x = np.einsum("nmi,nmi->nm", perp, first) / diameter
    y = np.einsum("nmi,nmi->nm", perp, second) / diameter
    calm = bed_calm((seabed - points[:, 2])[:, None] / diameter) * sway[None, :]
    cell = t_in / np.maximum(members.length, 1e-9)[None, :] * members.cells[None, :]
    index = np.minimum(cell.astype(np.int64), members.cells[None, :] - 1)
    offset = cell - index
    # Neighbouring cells are blended over a fifth of a cell on either side of their border.
    toward = np.where(offset < 0.5, -1, 1)
    other = np.clip(index + toward, 0, members.cells[None, :] - 1)
    border = np.where(offset < 0.5, offset, 1.0 - offset)
    s = np.clip(0.5 + border / 0.4, 0.0, 1.0)
    own = s * s * (3.0 - 2.0 * s)

    def wake(px, py):
        u, v = mean_wake(px, py)
        carried = STROUHAL / CELERITY * px
        value, slope = read_signal(phase[members.first[None, :] + index] - carried)
        value2, slope2 = read_signal(phase[members.first[None, :] + other] - carried)
        value = (own * value + (1.0 - own) * value2) * calm
        slope = (own * slope + (1.0 - own) * slope2) * calm
        su, sv, energy = vortex_street(px, py, value, slope)
        return u + su, v + sv, energy

    scale = speed * share[None, :] * active * fade * shed
    wu, wv, energy = wake(x, y)
    squeeze = radius * radius / np.maximum(square, radius * radius)
    iu, iv, _ = wake(x * squeeze, y * squeeze)
    keep = image_fade(np.sqrt(square) / radius)
    added = scale[..., None] * (wu[..., None] * first + wv[..., None] * second)
    change = scale[..., None] * ((CORE + keep * (iu - CORE) - wu)[..., None] * first
                                 + (keep * iv - wv)[..., None] * second)
    mirrored = np.einsum("nmij,nmj->nmi", reflect, change)
    pick = np.argmax(gain, axis=1)
    rows = np.arange(n)
    strength = np.where(inside[:, None], 0.0, energy * (scale * sway[None, :]) ** 2)
    small = members.small_share[None, :]
    terms = ((0, 0), (0, 1), (0, 2), (1, 1), (1, 2), (2, 2))
    packed = np.stack([reflect[..., i, j] for i, j in terms], axis=-1)
    return (added.sum(axis=1), packed.sum(axis=1), mirrored.sum(axis=1), packed[rows, pick], mirrored[rows, pick],
            np.stack([(strength * (1.0 - small)).sum(axis=1), (strength * small).sum(axis=1)], axis=1), inside)


def _times(packed, v):
    """Symmetric 3x3 matrices, packed as xx xy xz yy yz zz, times vectors."""
    return np.stack([packed[:, 0] * v[:, 0] + packed[:, 1] * v[:, 1] + packed[:, 2] * v[:, 2],
                     packed[:, 1] * v[:, 0] + packed[:, 3] * v[:, 1] + packed[:, 4] * v[:, 2],
                     packed[:, 2] * v[:, 0] + packed[:, 4] * v[:, 1] + packed[:, 5] * v[:, 2]], axis=1)


def reflect_members(incident, undisturbed, matrix, mirrored, near_matrix, near_mirrored, inside):
    """Total flow from the incident flow (wakes, eddies and waves included). The closest member is applied last.

    The order makes the flow exactly tangent to the closest member even where others stand next to it. Where members
    touch, their speed-ups would multiply: ``undisturbed`` is the speed without members that bounds the result.
    """
    others = incident + _times(matrix - near_matrix, incident) + mirrored - near_mirrored
    total = others + _times(near_matrix, others) + near_mirrored
    speed = np.linalg.norm(total, axis=1)
    room = (SPEED_LIMIT - SPEED_FREE) * np.maximum(undisturbed, 1e-9)
    excess = np.maximum(speed - SPEED_FREE * undisturbed, 0.0)
    total *= ((speed - excess + room * np.tanh(excess / room)) / np.maximum(speed, 1e-12))[:, None]
    total[inside] = 0.0
    return total


# ── compiled loop ────────────────────────────────────────────────────────────
def _signal_at(cycles, signal, slope):
    """Scalar ``read_signal``."""
    place = cycles * SIGNAL_STEPS
    lower = math.floor(place)
    f = place - lower
    size = signal.shape[0] - 1
    i = int(lower) & size
    j = (i + 1) & size
    a = signal[i]
    b = signal[j]
    da = slope[i] / SIGNAL_STEPS
    db = slope[j] / SIGNAL_STEPS
    c2 = 3.0 * (b - a) - 2.0 * da - db
    c3 = 2.0 * (a - b) + da + db
    return a + f * (da + f * (c2 + f * c3)), (da + f * (2.0 * c2 + 3.0 * f * c3)) * SIGNAL_STEPS


def _cdf(z):
    """Scalar ``normal_cdf``."""
    if z > 6.0:
        return 1.0
    if z < -6.0:
        return 0.0
    a = abs(z) / math.sqrt(2.0)
    t = 1.0 / (1.0 + 0.3275911 * a)
    poly = ((((1.061405429 * t - 1.453152027) * t + 1.421413741) * t - 0.284496736) * t + 0.254829592) * t
    erf = 1.0 - poly * math.exp(-a * a)
    return 0.5 * (1.0 + erf) if z >= 0.0 else 0.5 * (1.0 - erf)


def _source_gain(dx, y, width):
    """Scalar gain of ``_source``."""
    square = dx * dx + y * y
    scaled = square / (2.0 * width * width)
    if scaled < 1e-6:
        return 1.0 / (2.0 * width * width) / math.tau
    if scaled > 40.0:
        return 1.0 / square / math.tau
    return -math.expm1(-scaled) / square / math.tau


def _wake_at(x, y, distance, value, slope):
    """Scalar ``mean_wake`` plus ``vortex_street``; ``distance`` = hypot(x, y)."""
    dx1 = x - SOURCE_1_X
    dx2 = x - SOURCE_2_X
    u = 0.0
    v = 0.0
    energy = 0.0
    if distance < REACH_FAR:
        gain1 = SOURCE_1 * _source_gain(dx1, y, SOURCE_1_WIDTH)
        gain2 = SOURCE_2 * _source_gain(dx2, y, SOURCE_2_WIDTH)
        if distance > REACH_NEAR:
            s = (distance - REACH_NEAR) / (REACH_FAR - REACH_NEAR)
            near = 1.0 - s * s * (3.0 - 2.0 * s)
            gain1 *= near
            gain2 *= near
        u = dx1 * gain1 - dx2 * gain2
        v = y * gain1 - y * gain2
    if x < -3.0 or x > WAKE_GONE:
        return u, v, energy
    ahead = x if x > 0.0 else 0.0
    fade = 1.0
    if x > WAKE_END:
        s = (x - WAKE_END) / (WAKE_GONE - WAKE_END)
        fade = 1.0 - s * s * (3.0 - 2.0 * s)
    level = (x - SPREAD_X) / SPREAD_ROUND
    if level > 20.0:
        ramp = level
        logistic = 1.0
    else:
        grown = math.exp(max(level, -20.0))
        ramp = math.log1p(grown)
        logistic = grown / (1.0 + grown)
    mixed = AMBIENT_SPREAD * ahead
    width2 = SOURCE_1_WIDTH * SOURCE_1_WIDTH + SPREAD * SPREAD_ROUND * ramp + mixed * mixed
    reach = y * y / (2.0 * width2)
    if reach < NEGLIGIBLE:
        growth = SPREAD * logistic + 2.0 * AMBIENT_SPREAD * mixed
        flux = (SOURCE_1 * _cdf(dx1 / SOURCE_1_WIDTH) - SOURCE_2 * _cdf(dx2 / SOURCE_2_WIDTH)) * fade
        deficit = flux / math.sqrt(math.tau * width2) * math.exp(-reach)
        u -= deficit
        v -= y * growth / (2.0 * width2) * deficit
    if x > SHED_START:
        width = SHED_WIDTH + SHED_GROWTH * x
        inverse = 1.0 / (width * width)
        reach = 0.5 * y * y * inverse
        if reach < NEGLIGIBLE:
            s = min((x - SHED_START) / SHED_RISE, 1.0)
            onset = s * s * (3.0 - 2.0 * s)
            rise = 6.0 * s * (1.0 - s) / SHED_RISE
            decay = 1.0 / (1.0 + x / SHED_FADE)
            wave = math.tau * STROUHAL / CELERITY
            amplitude = SHED_RMS / wave * onset * decay * fade
            change = SHED_RMS / wave * (rise * decay - onset * decay * decay / SHED_FADE) * fade
            shape = math.exp(-reach)
            u -= amplitude * shape * y * inverse * value
            v -= shape * ((change + amplitude * y * y * inverse * SHED_GROWTH / width) * value
                          - amplitude * slope * STROUHAL / CELERITY)
            strength = WAKE_TURBULENCE * onset * fade / (1.0 + x / WAKE_TURBULENCE_FADE)
            energy = strength * strength * shape
    return u, v, energy


def _street_signal(x, place, cells, first, height_d, phase, signal, slope):
    """Signal and slope ``x`` diameters downstream, ``place`` cells along the member, weakened near the bed."""
    index = min(int(place), cells - 1)
    offset = place - index
    border = offset if offset < 0.5 else 1.0 - offset
    s = min(0.5 + border / 0.4, 1.0)
    own = s * s * (3.0 - 2.0 * s)
    carried = STROUHAL / CELERITY * x
    value, slant = _signal_at(phase[first + index] - carried, signal, slope)
    if own < 1.0:
        other = index - 1 if offset < 0.5 else index + 1
        other = min(max(other, 0), cells - 1)
        value2, slant2 = _signal_at(phase[first + other] - carried, signal, slope)
        value = own * value + (1.0 - own) * value2
        slant = own * slant + (1.0 - own) * slant2
    s = min(max((height_d - BED_CALM_FROM) / (BED_CALM_TOP - BED_CALM_FROM), 0.0), 1.0)
    calm = BED_CALM + (1.0 - BED_CALM) * s * s * (3.0 - 2.0 * s)
    return value * calm, slant * calm


if njit is not None:
    _signal_at = njit(inline="always")(_signal_at)
    _cdf = njit(inline="always")(_cdf)
    _source_gain = njit(inline="always")(_source_gain)
    _wake_at = njit(_wake_at)
    _street_signal = njit(_street_signal)


def _member_loop(points, mean, seabed, start, axis, length, radius, joint, sleeve, cells, first_cell, small_share,
                 share, sway, phase, signal, slope):
    """Compiled ``member_flow``: members off whose wakes and surfaces a point lies cost no exponentials."""
    n, m = points.shape[0], start.shape[0]
    added = np.zeros((n, 3))
    matrix = np.zeros((n, 6))
    mirrored = np.zeros((n, 3))
    near_matrix = np.zeros((n, 6))
    near_mirrored = np.zeros((n, 3))
    energy = np.zeros((n, 2))
    inside = np.zeros(n, np.bool_)
    far2 = 4.0 * REACH_FAR * REACH_FAR
    foot2 = 8.0 * 2.0 * WAKE_FOOT * WAKE_FOOT
    slope2 = 2.0 * 2.0 * WAKE_SLOPE * WAKE_SLOPE
    for p in range(n):
        closest = -1.0
        depth = points[p, 2]
        mx, my, mz = mean[p, 0], mean[p, 1], mean[p, 2]
        flow2 = mx * mx + my * my + mz * mz
        for c in range(m):
            ax, ay, az = axis[c, 0], axis[c, 1], axis[c, 2]
            rx, ry, rz = points[p, 0] - start[c, 0], points[p, 1] - start[c, 1], depth - start[c, 2]
            t = rx * ax + ry * ay + rz * az
            t_in = min(max(t, 0.0), length[c])
            along = t - t_in
            px, py, pz = rx - t * ax, ry - t * ay, rz - t * az
            square = px * px + py * py + pz * pz
            size = radius[c]
            size2 = size * size
            if square < size2 and along == 0.0:
                inside[p] = True
                energy[p, 0] = 0.0
                energy[p, 1] = 0.0
                break
            ua = mx * ax + my * ay + mz * az
            speed2 = flow2 - ua * ua
            if square > far2 * size2:
                # Only the wake reaches this far. Skip the point unless it lies in the cone that holds the wake.
                run = mx * px + my * py + mz * pz
                run2 = run * run
                if run <= 0.0 or square * speed2 - run2 > foot2 * size2 * speed2 + slope2 * run2:
                    continue
            fade = 1.0
            if along != 0.0:
                scale = along / max(size, 0.3)
                fade = math.exp(-scale * scale)
                if fade < 1e-13:
                    continue
            shed = solid = 1.0
            for side in range(2):
                room = joint[c, side]
                left = t_in if side == 0 else length[c] - t_in
                if left < room:
                    s = left / room
                    s = s * s * (3.0 - 2.0 * s)
                    shed *= s
                    if sleeve[c, side]:
                        solid *= s
            distance = math.sqrt(square) / (2.0 * size)
            gain = fade * solid * size2 / max(square, size2)
            if distance > REACH_NEAR:
                s = min((distance - REACH_NEAR) / (REACH_FAR - REACH_NEAR), 1.0)
                gain *= 1.0 - s * s * (3.0 - 2.0 * s)
            twice = 2.0 * gain / max(square, 1e-18)
            m0 = gain * (1.0 - ax * ax) - twice * px * px
            m1 = -gain * ax * ay - twice * px * py
            m2 = -gain * ax * az - twice * px * pz
            m3 = gain * (1.0 - ay * ay) - twice * py * py
            m4 = -gain * ay * az - twice * py * pz
            m5 = gain * (1.0 - az * az) - twice * pz * pz
            matrix[p, 0] += m0
            matrix[p, 1] += m1
            matrix[p, 2] += m2
            matrix[p, 3] += m3
            matrix[p, 4] += m4
            matrix[p, 5] += m5
            jx = jy = jz = 0.0
            ux, uy, uz = mx - ua * ax, my - ua * ay, mz - ua * az
            speed = math.sqrt(ux * ux + uy * uy + uz * uz)
            if speed > 1e-4 and shed > 0.0:
                ex, ey, ez = ux / speed, uy / speed, uz / speed
                fx = ay * ez - az * ey
                fy = az * ex - ax * ez
                fz = ax * ey - ay * ex
                diameter = 2.0 * size
                x = (px * ex + py * ey + pz * ez) / diameter
                y = (px * fx + py * fy + pz * fz) / diameter
                place = t_in / max(length[c], 1e-9) * cells[c]
                height_d = (seabed - depth) / diameter
                value = slant = 0.0
                if SHED_START < x < WAKE_GONE and abs(y) < 5.0 * (SHED_WIDTH + SHED_GROWTH * x):
                    value, slant = _street_signal(x, place, cells[c], first_cell[c], height_d, phase, signal, slope)
                wu, wv, random = _wake_at(x, y, distance, value * sway[c], slant * sway[c])
                scale = speed * share[c] * fade * shed
                added[p, 0] += scale * (wu * ex + wv * fx)
                added[p, 1] += scale * (wu * ey + wv * fy)
                added[p, 2] += scale * (wu * ez + wv * fz)
                random *= (scale * sway[c]) ** 2
                energy[p, 0] += random * (1.0 - small_share[c])
                energy[p, 1] += random * small_share[c]
                iu, iv = CORE - wu, -wv
                if 2.0 * distance < IMAGE_FAR:
                    s = min(max((2.0 * distance - IMAGE_NEAR) / (IMAGE_FAR - IMAGE_NEAR), 0.0), 1.0)
                    keep = 1.0 - s * s * (3.0 - 2.0 * s)
                    squeeze = size2 / max(square, size2)          # to the inverse point inside the circle
                    x *= squeeze
                    y *= squeeze
                    value = slant = 0.0
                    if x > SHED_START:
                        value, slant = _street_signal(x, place, cells[c], first_cell[c], height_d, phase, signal,
                                                      slope)
                    ku, kv, _ = _wake_at(x, y, distance * squeeze, value * sway[c], slant * sway[c])
                    iu += keep * (ku - CORE)
                    iv += keep * kv
                dx = scale * (iu * ex + iv * fx)
                dy = scale * (iu * ey + iv * fy)
                dz = scale * (iu * ez + iv * fz)
                jx = m0 * dx + m1 * dy + m2 * dz
                jy = m1 * dx + m3 * dy + m4 * dz
                jz = m2 * dx + m4 * dy + m5 * dz
                mirrored[p, 0] += jx
                mirrored[p, 1] += jy
                mirrored[p, 2] += jz
            if gain > closest:
                closest = gain
                near_matrix[p, 0] = m0
                near_matrix[p, 1] = m1
                near_matrix[p, 2] = m2
                near_matrix[p, 3] = m3
                near_matrix[p, 4] = m4
                near_matrix[p, 5] = m5
                near_mirrored[p, 0] = jx
                near_mirrored[p, 1] = jy
                near_mirrored[p, 2] = jz
    return added, matrix, mirrored, near_matrix, near_mirrored, energy, inside


def _reflect_loop(incident, undisturbed, matrix, mirrored, near_matrix, near_mirrored, inside):
    """Compiled ``reflect_members``."""
    out = np.zeros_like(incident)
    for p in range(incident.shape[0]):
        if inside[p]:
            continue
        x, y, z = incident[p, 0], incident[p, 1], incident[p, 2]
        a = matrix[p] - near_matrix[p]
        u = x + a[0] * x + a[1] * y + a[2] * z + mirrored[p, 0] - near_mirrored[p, 0]
        v = y + a[1] * x + a[3] * y + a[4] * z + mirrored[p, 1] - near_mirrored[p, 1]
        w = z + a[2] * x + a[4] * y + a[5] * z + mirrored[p, 2] - near_mirrored[p, 2]
        b = near_matrix[p]
        x = u + b[0] * u + b[1] * v + b[2] * w + near_mirrored[p, 0]
        y = v + b[1] * u + b[3] * v + b[4] * w + near_mirrored[p, 1]
        z = w + b[2] * u + b[4] * v + b[5] * w + near_mirrored[p, 2]
        speed = math.sqrt(x * x + y * y + z * z)
        excess = speed - SPEED_FREE * undisturbed[p]
        keep = 1.0
        if excess > 0.0:
            room = (SPEED_LIMIT - SPEED_FREE) * max(undisturbed[p], 1e-9)
            keep = (speed - excess + room * math.tanh(excess / room)) / max(speed, 1e-12)
        out[p, 0] = keep * x
        out[p, 1] = keep * y
        out[p, 2] = keep * z
    return out


member_loop = njit(cache=True)(_member_loop) if njit is not None else None
reflect_loop = njit(cache=True)(_reflect_loop) if njit is not None else None
