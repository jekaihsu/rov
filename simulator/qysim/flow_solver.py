"""Water flow past ship hulls, wrecks, large blocks and an uneven seabed: solved once, then looked up.

Method of the diagnostic wind models used for buildings and mountains (Roeckle type; Bernard et al. 2023, URock,
https://doi.org/10.5194/egusphere-2023-354, CC BY 4.0). A first guess (the ambient profile with a sheltered wake
marched downstream from the body) is corrected as little as possible until no water is created, lost or sent
through a surface. The correction gives the slow-down in front, the speed-up beside, above and under the body and
the vertical motion. It is linear in the current, so one solution per flow direction is scaled with the speed;
directions are solved every ``DIRECTION_STEP`` degrees when first needed and combined in between. While the current
turns, the next directions are solved ahead, one short piece per tick, so that the simulation does not stop for them.

    MassSolver     the correction, on a grid of boxes with partly closed faces
    BodyFlow       hulls, wrecks and blocks that stand close together
    TerrainFlow    the seabed, without a wake: the slopes in this simulator are far too gentle for one
    quay_flow      a single straight quay, closed formula

The wake constants are fitted to one published wind-tunnel experiment and the cylinder wake of ``flow_members``;
values marked "assumed" have no measurement. Only the look-ups run per tick.
"""
from __future__ import annotations

import cmath
import math
import zlib
from collections import OrderedDict

import numpy as np

try:
    from numba import njit
except ImportError:
    njit = None

DIRECTION_STEP = 15.0            # degrees between solved flow directions
# A current this close to a solved direction (share of the step) uses it alone, and one slower than this (m/s) passes
# undisturbed. Both changes are below 1 % of the current, and they leave time to solve what a turning or starting
# current needs next.
SAME_DIRECTION = 0.02
STARTING_SPEED = 0.005
# Wake of a blunt body, fitted to the velocities measured 0.6-12.9 heights behind a block of 0.75 x 2.44 x 1 heights
# (Hansen, Peterka & Cermak 1975, NASA CR-2540): rms difference 0.024 of the free stream on the centreline.
FAR_WAKE = 0.45                  # deficit flux of the far wake over the frontal area, half the drag coefficient
BASE_WAKE = 1.5                  # deficit of the first guess right behind the body; above 1 the water flows back
NEAR_WAKE = 2.2                  # what exceeds the far wake fills in over this many body widths
MIXING, AMBIENT_MIXING = 0.054, 0.05     # growth of the wake width, as in flow_members
# Share of the blunt wake for a body lying along the flow and across it. A hull end-on has a drag coefficient of about
# 0.2 on its frontal area; wrecks are broken up and blunter. Assumed.
BLUNTNESS = {"hull": (0.25, 1.0), "wreck": (0.6, 1.0), "block": (1.0, 1.0)}
# Thickness of the separated layer round the body / body width: fitted for the block, assumed for the others.
SEPARATION = {"hull": 0.03, "wreck": 0.05, "block": 0.05}
WAKE_ENERGY = 0.07               # variance per axis of the wake eddies / (deficit U)^2; same source, within a factor 2
SMALL_EDDY_M = 1.2               # bodies narrower than this put most of it into the small eddies, as in flow_members

CORE_CELLS = (48, 30, 18)        # most cells across the bodies along, across and vertically
FINEST_CELL = 0.08               # smallest cell / smallest side of the box round the bodies
GROWTH = 1.3                     # cell growth outward
REACH, WAKE_REACH = 1.6, 6.0     # margin round the bodies: so many lengths plus so many wake widths
SMALLEST_OPENING = 0.15          # faces less open than this are closed, which halves the solver's iterations
WEAK_CELL = 0.5                  # cells with less than this share of their coupling are also corrected one by one
BLAS_ALONE = 2 ** 18             # BLAS multiplies in the calling thread up to this many multiplications
SLENDER_M = 0.75                 # a block thinner than this in two directions is a slender member instead
SMALLEST_RELIEF_M = 0.3          # a flatter seabed changes the current by less than 1-2 %
SAME_SHAPE = 0.1                 # a table serves every current profile that differs from its own by less than this
CACHE_SIZE = 32

BODY_LAYER_M = 0.5               # boundary layer on hulls and blocks: 1/7-power profile (assumed)
QUAY_LAYER_M = 2.0               # the same on a quay wall (assumed)
BLOCKING_M = 0.6                 # the flow through a surface vanishes over this distance
QUAY_END_SPEED = 1.6             # most the water speeds up round the end of a quay (assumed)
FAR = 1e3

_CACHE = OrderedDict()
_AHEAD = OrderedDict()           # solutions in progress that a turning current will need, by key


def remember(key: tuple, make):
    """The value for ``key``, made by ``make`` when missing. Shared by all rooms; the oldest entries are dropped."""
    value = _CACHE.pop(key, None)
    if value is None:
        value = make()
    _CACHE[key] = value
    while len(_CACHE) > CACHE_SIZE:
        _CACHE.popitem(last=False)
    return value


def finish(pieces):
    """Run a calculation that is written as a generator, one ``yield`` per piece, to its end; returns its result."""
    while True:
        try:
            next(pieces)
        except StopIteration as end:
            return end.value


def solve_ahead(wanted) -> None:
    """Do one piece of the first unfinished solution among ``wanted``: (key, function that starts the generator)."""
    for key, start in wanted:
        if key not in _CACHE:
            if key not in _AHEAD:
                _AHEAD[key] = start()
            try:
                next(_AHEAD[key])
            except StopIteration as end:
                del _AHEAD[key]
                remember(key, lambda: end.value)
            break
    while len(_AHEAD) > CACHE_SIZE // 4:
        _AHEAD.popitem(last=False)


def smoothstep(x):
    """0 to 1 with flat ends, clipped."""
    x = np.clip(x, 0.0, 1.0)
    return x * x * (3.0 - 2.0 * x)


# ── pressure solver ──────────────────────────────────────────────────────────
def axis_edges(lo: float, hi: float, cell: float, start: float, stop: float) -> np.ndarray:
    """Cell edges from ``start`` to ``stop``: even between ``lo`` and ``hi``, growing by ``GROWTH`` outside."""
    lo, hi = max(lo, start), min(hi, stop)
    core = np.linspace(lo, hi, max(2, int(math.ceil((hi - lo) / cell))) + 1)
    step = core[1] - core[0]

    def tail(room):
        if room < 0.5 * step:
            return np.zeros(0)
        sizes = []
        while sum(sizes) < room:
            sizes.append(step * GROWTH ** (len(sizes) + 1))
        return np.cumsum(sizes) * (room / sum(sizes))

    below, above = tail(lo - start), tail(stop - hi)
    if not len(below):
        core[0] = start
    if not len(above):
        core[-1] = stop
    return np.concatenate([lo - below[::-1], core, hi + above])


def _line_modes(edges, fixed: bool):
    """Eigenvalues and scaled eigenvectors of the 1-D pressure operator; ``fixed`` = zero pressure at the ends."""
    size = np.diff(edges)
    gain = 1.0 / np.diff(0.5 * (edges[1:] + edges[:-1]))
    matrix = np.diag(np.concatenate([gain, [0.0]]) + np.concatenate([[0.0], gain]))
    matrix -= np.diag(gain, 1) + np.diag(gain, -1)
    if fixed:
        matrix[0, 0] += 2.0 / size[0]
        matrix[-1, -1] += 2.0 / size[-1]
    scale = 1.0 / np.sqrt(size)
    values, vectors = np.linalg.eigh(scale[:, None] * matrix * scale[None, :])
    return np.maximum(values, 0.0), scale[:, None] * vectors


def products(matrix, stack, out) -> None:
    """``matrix`` times every matrix of ``stack``, in portions too small for BLAS to start its threads.

    Those threads wait for each other actively: on a busy computer they made one solution last seconds.
    """
    width = max(BLAS_ALONE // matrix.size, 1)
    for start in range(0, stack.shape[2], width):
        np.matmul(matrix, stack[:, :, start:start + width], out=out[:, :, start:start + width])


class MassSolver:
    """Smallest correction (a pressure gradient) that makes a face-velocity field divergence-free.

    ``open_x/y/z`` are the open fractions of the cell faces. The sides of the domain let water in and out; the top
    and bottom are closed. Conjugate gradients, preconditioned with the exact solution for an empty domain plus, in
    cells that are almost closed, their own diagonal; without that a hull takes three times the iterations.
    """

    def __init__(self, edges, open_x, open_y, open_z):
        self.size = [np.diff(e) for e in edges]
        dx, dy, dz = self.size
        self.centre = [0.5 * (e[1:] + e[:-1]) for e in edges]
        modes = [_line_modes(edges[0], True), _line_modes(edges[1], True), _line_modes(edges[2], False)]
        # Single precision is enough for a preconditioner and takes half the time.
        self.modes = [vectors.astype(np.float32) for _, vectors in modes]
        self.inverse = (1.0 / (modes[0][0][:, None, None] + modes[1][0][None, :, None]
                               + modes[2][0][None, None, :])).astype(np.float32)
        self.slope = [self._slopes(0, True), self._slopes(1, True), self._slopes(2, False)]
        whole = [np.broadcast_to(dy[None, :, None] * dz, open_x.shape),
                 np.broadcast_to(dx[:, None, None] * dz, open_y.shape),
                 np.broadcast_to(dx[:, None, None] * dy[None, :, None], open_z.shape)]
        self.area = [part * area for part, area in zip((open_x, open_y, open_z), whole)]
        self.gain = [area * slope for area, slope in zip(self.area, self.slope)]
        coupling = self._coupling(self.gain)
        self.wet = coupling > 1e-9
        weak = self.wet & (coupling < WEAK_CELL * self._coupling([a * slope for a, slope in zip(whole, self.slope)]))
        self.weak = np.where(weak, 1.0 / np.maximum(coupling, 1e-9), 0.0)
        self.solid = solid_layers(self.wet)
        self.advance = advance_loop or advance
        self.iterations = 0
        # A trial step, so that the loop is compiled now and not when a current first starts in mid-flight.
        scratch = [np.zeros(self.wet.shape) for _ in range(2)]
        self.advance(scratch[0], self.wet.astype(float), scratch[1], self.wet.astype(np.float32), self.weak, self.wet,
                     *self.gain, np.inf)

    def _slopes(self, axis, fixed):
        """1 / distance between the cell centres on both sides of every face, shaped for broadcasting."""
        end = 2.0 / self.size[axis] if fixed else np.zeros(len(self.size[axis]))
        slopes = np.concatenate([end[:1], 1.0 / np.diff(self.centre[axis]), end[-1:]])
        return slopes.reshape([-1 if k == axis else 1 for k in range(3)])

    @staticmethod
    def _coupling(gain):
        """Sum of the gains of the six faces of every cell."""
        gx, gy, gz = gain
        return gx[1:] + gx[:-1] + gy[:, 1:] + gy[:, :-1] + gz[:, :, 1:] + gz[:, :, :-1]

    def outflow(self, flow) -> np.ndarray:
        """Net volume flux out of every cell for face velocities ``flow``."""
        return sum(np.diff(area * u, axis=k) for k, (area, u) in enumerate(zip(self.area, flow)))

    def _solve_empty(self, source) -> np.ndarray:
        """Pressure in an empty domain for the volume ``source`` in every cell."""
        vx, vy, vz = self.modes
        r = source.astype(np.float32)
        turned = np.empty([r.shape[1], r.shape[0], r.shape[2]], np.float32)
        products(vx.T, r.transpose(1, 0, 2), turned)
        products(vy.T, turned.transpose(1, 0, 2), r)
        r = np.matmul(np.matmul(r, vz) * self.inverse, vz.T)
        products(vy, r, turned.transpose(1, 0, 2))
        products(vx, turned, r.transpose(1, 0, 2))
        return r

    def project(self, flow, tolerance: float = 1e-4, most: int = 80) -> list:
        """Corrected face velocities; zero on closed faces."""
        return finish(self.pieces(flow, tolerance, most))

    def pieces(self, flow, tolerance: float = 1e-4, most: int = 80):
        """``project`` as a generator for ``finish`` or ``solve_ahead``."""
        yield
        residual = self.outflow(flow) * self.wet
        target = tolerance ** 2 * float(np.sum(residual * residual))
        p, direction = np.zeros_like(residual), np.zeros_like(residual)
        self.iterations = 0
        left, power = np.inf, np.inf
        while target > 0.0 and left >= target and self.iterations < most:
            yield
            guess = self._solve_empty(residual)
            yield
            power, left = self.advance(p, residual, direction, guess, self.weak, self.wet, *self.gain, power)
            self.iterations += 1
        corrected = []
        for k, (u, area) in enumerate(zip(flow, self.area)):
            yield
            corrected.append(np.where(area > 0.0, u + pressure_step(p, k) * self.slope[k], 0.0))
        return corrected

    def fill_solid(self, table):
        """Generator that copies the flow of the water beside it into solid cells, for the interpolation."""
        table[~self.wet] = 0.0
        values = table.reshape(-1, table.shape[-1])
        for cells, beside, weight in self.solid:
            yield
            values[cells] = np.sum(values[beside] * weight[..., None], axis=0)


def between(values, axis):
    """Mean of every two neighbours along an axis."""
    v = np.moveaxis(values, axis, 0)
    return np.moveaxis(0.5 * (v[1:] + v[:-1]), 0, axis)


def pressure_step(p, axis):
    """p(next cell) - p(this cell) at every face, with zero pressure outside the domain."""
    return np.diff(np.pad(p, [(1, 1) if k == axis else (0, 0) for k in range(3)]), axis=axis)


def advance(p, residual, direction, guess, weak, wet, gain_x, gain_y, gain_z, power) -> tuple:
    """One step of the conjugate gradients, in place (NumPy reference of ``advance_loop``).

    ``guess`` is the residual solved for an empty domain and ``power`` the value this function returned before.
    Returns (residual . correction, residual . residual).
    """
    correction = guess * wet + weak * residual
    now = float(np.sum(residual * correction))
    direction *= now / power
    direction += correction
    step = -sum(np.diff(gain * pressure_step(direction, k), axis=k) for k, gain in enumerate((gain_x, gain_y, gain_z)))
    length = now / float(np.sum(direction * step))
    p += length * direction
    residual -= length * step
    return now, float(np.sum(residual * residual))


def _advance_loop(p, residual, direction, guess, weak, wet, gain_x, gain_y, gain_z, power):
    """Compiled ``advance``."""
    nx, ny, nz = p.shape
    step = np.empty((nx, ny, nz))
    now = 0.0
    for i in range(nx):
        for j in range(ny):
            for k in range(nz):
                r = residual[i, j, k]
                value = weak[i, j, k] * r
                if wet[i, j, k]:
                    value += guess[i, j, k]
                step[i, j, k] = value
                now += r * value
    share = now / power
    for i in range(nx):
        for j in range(ny):
            for k in range(nz):
                direction[i, j, k] = step[i, j, k] + share * direction[i, j, k]
    still = np.zeros(nz)
    along = 0.0
    for i in range(nx):
        for j in range(ny):
            here = direction[i, j]
            before = direction[i - 1, j] if i > 0 else still
            after = direction[i + 1, j] if i + 1 < nx else still
            left = direction[i, j - 1] if j > 0 else still
            right = direction[i, j + 1] if j + 1 < ny else still
            for k in range(nz):
                value = (gain_x[i, j, k] * (here[k] - before[k]) + gain_x[i + 1, j, k] * (here[k] - after[k])
                         + gain_y[i, j, k] * (here[k] - left[k]) + gain_y[i, j + 1, k] * (here[k] - right[k]))
                if k > 0:
                    value += gain_z[i, j, k] * (here[k] - here[k - 1])
                if k + 1 < nz:
                    value += gain_z[i, j, k + 1] * (here[k] - here[k + 1])
                step[i, j, k] = value
                along += here[k] * value
    length = now / along
    rest = 0.0
    for i in range(nx):
        for j in range(ny):
            for k in range(nz):
                p[i, j, k] += length * direction[i, j, k]
                r = residual[i, j, k] - length * step[i, j, k]
                residual[i, j, k] = r
                rest += r * r
    return now, rest


advance_loop = njit(cache=True)(_advance_loop) if njit is not None else None


# ── tables ───────────────────────────────────────────────────────────────────
class SolvedFlow:
    """Change of the ambient flow by something large, tabulated on its own grid for each flow direction.

    ``edges`` are the cell edges in a frame turned by ``yaw`` about ``origin``; ``level`` is the depth whose current
    gives the reference speed and direction.
    """

    step = DIRECTION_STEP
    reversible = False               # True: turning the current round just reverses the change

    def __init__(self, edges, origin, yaw: float, level: float, seabed: float, key: tuple):
        self.edges = edges
        self.centres = [0.5 * (e[1:] + e[:-1]) for e in edges]
        # Two extra levels at the surface and at the bed, where the vertical motion ends.
        self.nodes = (self.centres[0], self.centres[1],
                      np.concatenate([edges[2][:1], self.centres[2], edges[2][-1:]]))
        self.cos, self.sin = math.cos(yaw), math.sin(yaw)
        self.yaw = yaw
        self.origin = np.array([origin[0], origin[1], 0.0])
        self.place = np.array([origin[0], origin[1], self.cos, self.sin])
        self.level = float(level)
        self.seabed = float(seabed)
        self.key = key
        self.geometry = np.zeros((0, 0, 0, 4), np.float32)
        self.blocks = []
        self.plates = []
        self.small_share = 0.0
        self.still = np.zeros([len(n) for n in self.nodes] + [4], np.float32)
        self._solver = None
        self._shapes = []
        self._now = (None, None, None)
        self._wanted = (None, ())

    def to_local(self, points: np.ndarray) -> np.ndarray:
        rel = points - self.origin
        return np.stack([self.cos * rel[:, 0] + self.sin * rel[:, 1], -self.sin * rel[:, 0] + self.cos * rel[:, 1],
                         rel[:, 2]], axis=1)

    def to_world(self, local: np.ndarray) -> np.ndarray:
        return np.stack([self.cos * local[:, 0] - self.sin * local[:, 1], self.sin * local[:, 0]
                         + self.cos * local[:, 1], local[:, 2]], axis=1) + self.origin

    def tables(self, profile):
        """(first table, second table, their gains in m/s) for the current now."""
        layers = profile._layers()
        kind = profile.weight_key()
        if self._now[0] is not layers or self._now[1] != kind:
            self._now = (layers, kind, self._combine(layers, profile))
        return self._now[2]

    def _combine(self, layers, profile):
        share = profile.layer_weights(np.array([self.level]), self.seabed)[0]
        now = share @ layers[:, :2]
        speed = math.hypot(now[0], now[1])
        still = self.still, self.still, np.zeros(2)
        if speed < 1e-4:
            self.solver()
            return still
        angle = math.atan2(now[1], now[0])
        along = np.array([now[0], now[1]]) / speed
        shape = np.stack([layers[:, :2] @ along, layers[:, 1] * along[0] - layers[:, 0] * along[1]], axis=1) / speed
        shape = self._known_shape(shape)
        # The directions are counted from the configured current, so that a steady one needs a single solution.
        start = share @ profile._base_layers()[:, :2]
        anchor = math.degrees(math.atan2(start[1], start[0])) if math.hypot(start[0], start[1]) > 1e-4 else 0.0
        turn = (math.degrees(angle) - anchor) % 360.0 / self.step
        low = math.floor(turn + 1e-6)
        part = max(turn - low, 0.0)
        turning = part > 1e-6
        if turning or speed < STARTING_SPEED:
            solve_ahead(self._next_solutions(anchor, low, turning, shape, profile))
            if speed < STARTING_SPEED:
                return still
        if min(part, 1.0 - part) < SAME_DIRECTION:
            low, part = low + round(part), 0.0
        width = math.radians(self.step)
        first, sign = self._table(anchor, low, shape, profile)
        gains = [sign * speed * math.sin((1.0 - part) * width) / math.sin(width), 0.0]
        second = first
        if part:
            second, sign = self._table(anchor, low + 1, shape, profile)
            gains[1] = sign * speed * math.sin(part * width) / math.sin(width)
        return first, second, np.array(gains)

    def _next_solutions(self, anchor, low, turning, shape, profile) -> tuple:
        """What ``solve_ahead`` needs for the directions round ``low``, the most urgent first."""
        case = (anchor, low, turning, id(shape), profile.weight_key())
        if self._wanted[0] != case:
            steps = (low, low + 1, low + 2, low - 1) if turning else (low,)
            self._wanted = (case, tuple(self._solution(anchor, step, shape, profile)[:2] for step in steps))
        return self._wanted[1]

    def _known_shape(self, shape):
        """The profile shape itself, or one close to it that is already in use (injected currents change it slowly)."""
        for known in self._shapes:
            if np.max(np.abs(known - shape)) < SAME_SHAPE:
                return known
        self._shapes.append(np.round(shape, 2))
        return self._shapes[-1]

    def _solution(self, anchor, steps, shape, profile):
        """(cache key, function that starts solving it, sign) for ``steps`` direction steps from ``anchor``."""
        turns = int(round(360.0 / self.step))
        steps %= turns
        sign = 1.0
        if self.reversible and 2 * steps >= turns:
            steps -= turns // 2
            sign = -1.0
        angle = round((anchor + steps * self.step - math.degrees(self.yaw)) % 360.0, 1)
        c, s = math.cos(math.radians(angle)), math.sin(math.radians(angle))
        inflow = profile.layer_weights(self.centres[2], self.seabed) @ shape @ np.array([[c, s], [-s, c]])
        key = (self.key, angle, shape.tobytes(), profile.weight_key())
        return key, lambda: self.pieces(math.radians(angle), inflow), sign

    def _table(self, anchor, steps, shape, profile):
        key, start, sign = self._solution(anchor, steps, shape, profile)
        return remember(key, lambda: finish(_AHEAD.pop(key, None) or start())), sign

    def solve(self, angle: float, inflow: np.ndarray) -> np.ndarray:
        """Table (nx, ny, nz + 2, 4) of the velocity change and the wake deficit for flow toward ``angle``.

        ``inflow`` is the undisturbed horizontal velocity (nz, 2) at the cell depths, 1 at the reference level. Angle
        and velocities are in the frame of the grid.
        """
        return finish(self.pieces(angle, inflow))

    def pieces(self, angle: float, inflow: np.ndarray):
        """``solve`` as a generator for ``finish`` or ``solve_ahead``."""
        solver = self.solver()
        yield
        deficit = yield from self.shelter(angle)
        yield
        keep = np.pad(1.0 - deficit, 1, mode="edge")
        ambient = (inflow[None, None, :, 0], inflow[None, None, :, 1], 0.0)
        yield
        guess = [between(keep[:, 1:-1, 1:-1], 0) * ambient[0]]
        yield
        guess.append(between(keep[1:-1, :, 1:-1], 1) * ambient[1])
        guess.append(np.zeros_like(solver.area[2]))
        flow = yield from solver.pieces(guess)
        table = np.empty(deficit.shape + (4,))
        for axis in range(3):
            yield
            table[..., axis] = between(flow[axis], axis) - ambient[axis]
        table[..., 3] = deficit
        yield
        yield from solver.fill_solid(table)
        yield
        table *= self.edge_fade()[..., None]
        yield
        table = np.pad(table.astype(np.float32), ((0, 0), (0, 0), (1, 1), (0, 0)), mode="edge")
        table[:, :, [0, -1], 2] = 0.0
        return table

    def solver(self) -> MassSolver:
        """The pressure solver of this grid, made when first asked for."""
        if self._solver is None:
            self._solver = MassSolver(self.edges, *self.open_fractions())
        return self._solver

    def open_fractions(self) -> list:
        """Share of every cell face (x, y and z faces) that is open to the water."""
        raise NotImplementedError

    def shelter(self, angle: float):
        """Generator that returns the velocity deficit of the first guess at the cell centres."""
        yield
        return np.zeros([len(c) for c in self.centres])

    def core(self) -> tuple:
        """Horizontal box (low, high) outside which the change fades to nothing."""
        raise NotImplementedError

    def edge_fade(self) -> np.ndarray:
        """1 inside, 0 at the open sides of the domain, so that the table ends without a step."""
        low, high = self.core()
        fades = []
        for axis in range(3):
            place, edges = self.centres[axis], self.edges[axis]
            fade = np.ones(len(place))
            if axis < 2 or edges[0] > 0.0:
                fade *= smoothstep((place - place[0]) / max(0.35 * (low[axis] - edges[0]), 1e-6))
            if axis < 2 or edges[-1] < self.seabed:
                fade *= smoothstep((place[-1] - place) / max(0.35 * (edges[-1] - high[axis]), 1e-6))
            fades.append(fade)
        return fades[0][:, None, None] * fades[1][None, :, None] * fades[2][None, None, :]


def solid_layers(wet) -> list:
    """The first two layers of solid cells beside the water, as flat indices, and what each cell is filled with.

    [(cells, their neighbours (6, cells), weight of each neighbour), ...]; closed neighbours have no weight.
    """
    known = wet.copy()
    layers = []
    for _ in range(2):
        padded = np.pad(known, 1)
        near = padded[2:, 1:-1, 1:-1] | padded[:-2, 1:-1, 1:-1] | padded[1:-1, 2:, 1:-1] | padded[1:-1, :-2, 1:-1]
        near |= padded[1:-1, 1:-1, 2:] | padded[1:-1, 1:-1, :-2]
        cells = np.argwhere(near & ~known)
        beside = cells + np.concatenate([np.eye(3, dtype=int), -np.eye(3, dtype=int)])[:, None, :]
        inside = np.all((beside >= 0) & (beside < known.shape), axis=2)
        beside[~inside] = 0
        weight = (inside & known[tuple(np.moveaxis(beside, 2, 0))]).astype(float)
        layers.append((np.ravel_multi_index(cells.T, known.shape),
                       np.ravel_multi_index(np.moveaxis(beside, 2, 0), known.shape), weight / weight.sum(axis=0)))
        known[tuple(cells.T)] = True
    return layers


# ── hulls, wrecks and blocks ─────────────────────────────────────────────────
class Body:
    """One large obstacle: its box, orientation, distance function and how blunt it is."""

    def __init__(self, obstacle, centre, half, yaw_deg: float, shape: str):
        self.obstacle = obstacle
        self.centre = np.asarray(centre, float)
        self.half = np.asarray(half, float)
        self.yaw = math.radians(yaw_deg)
        self.shape = shape
        # A wreck is a set of thin plates with an unsigned distance; everything else is solid inside.
        self.plates = shape == "wreck"

    def distance(self, points: np.ndarray) -> np.ndarray:
        """Distance to the surface, negative inside."""
        if self.plates:
            return self.obstacle._lookup(self.obstacle.to_local(points)) - self.obstacle.thickness
        if self.shape == "hull":
            return hull_distance(self.obstacle.to_local(points), self.obstacle.hp)
        return self.obstacle.sdf_many(points)[0]

    def key(self) -> tuple:
        """Everything the solution depends on."""
        if self.plates:
            detail = (zlib.crc32(self.obstacle.F.tobytes()), self.obstacle.h, self.obstacle.thickness)
        else:
            detail = tuple(sorted(getattr(self.obstacle, "hp", {}).items()))
        return self.shape, tuple(self.centre), tuple(self.half), self.yaw, detail


def hull_distance(local: np.ndarray, hp: dict) -> np.ndarray:
    """Distance to a ``ShipHull`` for points in its frame, negative inside.

    ``ship_hull_local_sdf`` finds the steel, but off the steel it is no distance at the bilges and under the counter.
    Here every cross-section is a rectangle with round bilges, full length above the counter and up to the propeller
    aperture below it.
    """
    x, y, z = local.T
    half = 0.5 * hp["length"]
    fore, aft = half - hp["bow"], half - hp["stern"]                    # ends of the parallel midbody
    stem = half - hp["rake"] * np.clip(z / hp["draft"], 0.0, 1.0)
    bow = 1.0 - np.clip((x - fore) / (stem - fore), 0.0, 1.0) ** 2
    below = z - hp["draft"] + hp["bilge"]
    parts = []
    for end, floor in ((half, hp["counter"] + 0.5 * hp["fair"]), (half - hp["aperture"], np.inf)):
        stern = 1.0 - np.clip((-x - aft) / (end - aft), 0.0, 1.0) ** 2
        beside = np.abs(y) - 0.5 * hp["beam"] * bow * stern + hp["bilge"]
        section = (np.hypot(np.maximum(beside, 0.0), np.maximum(below, 0.0))
                   + np.minimum(np.maximum(beside, below), 0.0) - hp["bilge"])
        parts.append(np.maximum.reduce([section, -x - end, z - floor]))
    return np.maximum.reduce([np.minimum(*parts), x - stem, hp["top"] - z])


def large_bodies(obstacles, skip) -> tuple:
    """(bodies for the solver, slender blocks as (start, end, radius)) among the obstacles not of a kind in ``skip``."""
    from .world import Box, FieldMesh, ShipHull
    bodies = []
    slender = []
    for o in obstacles:
        if isinstance(o, Box) and o.kind not in skip:
            half = np.asarray(o.half, float)
            order = np.argsort(half)
            if half[order[1]] < SLENDER_M:
                axis = np.zeros(3)
                axis[order[2]] = half[order[2]]
                c, s = math.cos(math.radians(o.yaw_deg)), math.sin(math.radians(o.yaw_deg))
                axis = np.array([c * axis[0] - s * axis[1], s * axis[0] + c * axis[1], axis[2]])
                centre = np.asarray(o.center, float)
                slender.append((centre - axis, centre + axis, math.sqrt(half[order[0]] * half[order[1]])))
            else:
                bodies.append(Body(o, o.center, half, o.yaw_deg, "block"))
        elif isinstance(o, ShipHull):
            top = max(o.hp["top"], 0.0)
            centre = o.world_point((0.0, 0.0, (top + o.hp["draft"]) / 2))
            bodies.append(Body(o, centre, (o.hp["length"] / 2, o.hp["beam"] / 2, (o.hp["draft"] - top) / 2),
                               o.yaw_deg, "hull"))
        elif isinstance(o, FieldMesh):
            bodies.append(Body(o, o.world_point(0.5 * (o.lo + o.hi)), 0.5 * (o.hi - o.lo), o.heading_deg, "wreck"))
    return bodies, slender


def group_bodies(bodies) -> list:
    """Bodies close enough to change each other's flow, solved together. The largest one comes first."""
    left = sorted(bodies, key=lambda body: -float(np.prod(body.half)))
    groups = []
    while left:
        group = [left.pop(0)]
        for body in list(left):
            gap = np.abs(body.centre - group[0].centre)
            if np.all(gap < np.linalg.norm(group[0].half) + 3.0 * np.max(body.half) + 1.0):
                group.append(body)
                left.remove(body)
        groups.append(group)
    return groups


class BodyFlow(SolvedFlow):
    """Flow past one group of bodies on a grid aligned with the largest."""

    def __init__(self, bodies, seabed: float):
        self.bodies = bodies
        main = bodies[0]
        self.cos, self.sin = math.cos(main.yaw), math.sin(main.yaw)
        self.origin = np.array([main.centre[0], main.centre[1], 0.0])
        corners = []
        for body in bodies:
            turn = body.yaw - main.yaw
            c, s = abs(math.cos(turn)), abs(math.sin(turn))
            reach = np.array([c * body.half[0] + s * body.half[1], s * body.half[0] + c * body.half[1], body.half[2]])
            place = self.to_local(body.centre[None, :])[0]
            corners += [place - reach, place + reach]
        self.low, self.high = np.min(corners, axis=0), np.max(corners, axis=0)
        key = ("bodies", tuple(body.key() for body in bodies), float(seabed))
        super().__init__(self._edges(float(seabed)), main.centre, main.yaw, main.centre[2], seabed, key)
        extent = self.high - self.low
        width = min(extent[0], extent[1], 2.0 * extent[2])
        self.small_share = 1.0 / (1.0 + width / SMALL_EDDY_M)
        # The surface of a hull is read from a table on this grid. Blocks have an exact formula, and the thin plates of
        # a wreck are looked up in its own distance field, which is finer than this grid.
        self.hulls = [body for body in bodies if body.shape == "hull"]
        self.blocks = [body.obstacle for body in bodies if body.shape == "block"]
        self.plates = [body.obstacle for body in bodies if body.plates]
        if self.hulls:
            self.geometry = remember(("surface", key), self._geometry)

    def _edges(self, seabed) -> list:
        extent = self.high - self.low
        cells = [max(extent[k] / CORE_CELLS[k], FINEST_CELL * min(extent)) for k in range(3)]
        side = REACH * max(extent[0], extent[1]) + WAKE_REACH * min(extent[1], 2.0 * extent[2])
        rise = 8.0 * max(extent[1], extent[2])
        starts = (self.low[0] - side, self.low[1] - side, max(0.0, self.low[2] - rise))
        stops = (self.high[0] + side, self.high[1] + side, min(seabed, self.high[2] + rise))
        return [axis_edges(self.low[k] - 1.5 * cells[k], self.high[k] + 1.5 * cells[k], cells[k], starts[k], stops[k])
                for k in range(3)]

    def core(self) -> tuple:
        return self.low, self.high

    def distance(self, local: np.ndarray, reach: float, bodies=None) -> np.ndarray:
        """Distance to the nearest body; beyond ``reach`` from their common box only the distance to that box."""
        gap = np.linalg.norm(np.maximum(np.maximum(self.low - local, local - self.high), 0.0), axis=1)
        near = gap < reach
        if np.any(near):
            spots = self.to_world(local[near])
            gap[near] = np.min([body.distance(spots) for body in bodies or self.bodies], axis=0)
        return gap

    def _geometry(self) -> np.ndarray:
        """(nx, ny, nz + 2, 4) distance to the hulls and outward normal in the frame of the grid."""
        shape = [len(c) for c in self.centres]
        spots = np.stack(np.meshgrid(*self.centres, indexing="ij"), axis=-1).reshape(-1, 3)
        table = np.zeros((len(spots), 4))
        table[:, 0] = self.distance(spots, 2.0, self.hulls)
        close = np.flatnonzero(np.abs(table[:, 0]) < 2.0)
        for axis, step in enumerate(0.05 * np.eye(3)):
            table[close, axis + 1] = (self.distance(spots[close] + step, 2.0, self.hulls)
                                      - self.distance(spots[close] - step, 2.0, self.hulls)) / 0.1
        slope = np.maximum(np.linalg.norm(table[:, 1:], axis=1), 1.0)
        table = (table / slope[:, None]).reshape(*shape, 4)
        return np.pad(table, ((0, 0), (0, 0), (1, 1), (0, 0)), mode="edge").astype(np.float32)

    def open_fractions(self) -> list:
        size = [np.diff(e) for e in self.edges]
        plates = any(body.plates for body in self.bodies)
        faces = []
        for axis in range(3):
            place = [self.edges[k] if k == axis else self.centres[k] for k in range(3)]
            shape = [len(p) for p in place]
            spots = np.stack(np.meshgrid(*place, indexing="ij"), axis=-1).reshape(-1, 3)
            width = np.min([np.broadcast_to(size[k].reshape([-1 if j == k else 1 for j in range(3)]), shape)
                            for k in range(3) if k != axis], axis=0)
            distance = self.distance(spots, float(width.max())).reshape(shape)
            # A plate thinner than a cell must still close the face it crosses.
            part = distance / (0.5 * width) if plates else 0.5 + distance / width
            faces.append(np.where(part < SMALLEST_OPENING, 0.0, np.minimum(part, 1.0)))
        faces[2][:, :, [0, -1]] = 0.0
        return faces

    def _bluntness(self, angle: float) -> float:
        """Share of the blunt wake for flow toward ``angle``, from how the main body lies in it."""
        along, across = BLUNTNESS[self.bodies[0].shape]
        return along + (across - along) * math.sin(angle) ** 2

    def shelter(self, angle: float):
        """Wake marched downstream: the body's shadow, mixed sideways and vertically behind it."""
        c, s = math.cos(angle), math.sin(angle)
        box = np.array([[x, y] for x in (self.low[0], self.high[0]) for y in (self.low[1], self.high[1])])
        along, across = box @ [c, s], box @ [-s, c]
        scale = min(np.ptp(across), 2.0 * (self.high[2] - self.low[2]))
        blunt = self._bluntness(angle)
        layer = SEPARATION[self.bodies[0].shape] * scale * blunt
        end = 1.05 * max(float(np.abs(self.edges[0]).max()), float(np.abs(self.edges[1]).max()))
        stations = self._stations(along.min() - layer, along.max() + layer, end)
        spread = math.sqrt(MIXING * scale * (end - along.max()) + (AMBIENT_MIXING * (end - along.max())) ** 2)
        half = 0.5 * np.ptp(across) + layer + 2.5 * spread
        y = 0.5 * (across.max() + across.min()) + np.linspace(-half, half, 97)
        z = self.centres[2]
        cell = min(y[1] - y[0], float(np.min(np.diff(self.edges[2]))))
        behind = stations - along.max() - layer
        cross = np.stack(np.meshgrid(y, z, indexing="ij"), axis=-1).reshape(-1, 2)
        share = np.array([BASE_WAKE - FAR_WAKE, FAR_WAKE])[:, None, None]
        wake = np.zeros((2, len(y), len(z)))            # what exceeds the far wake, and the far wake
        planes = np.zeros((len(stations), len(y), len(z)))
        for i in range(1, len(stations)):
            if i % 3 == 0:
                yield
            x, run = stations[i], stations[i] - stations[i - 1]
            if behind[i] > 0.0:
                # Beside the body the flow is attached; the wake only starts to mix behind it.
                wake = Blur(y, self.edges[2], (MIXING * scale + 2.0 * AMBIENT_MIXING ** 2 * behind[i]) * run)(wake)
            wake[0] *= math.exp(-run / (NEAR_WAKE * scale))
            if behind[i] <= 0.0:
                spots = np.stack([c * x - s * cross[:, 0], s * x + c * cross[:, 0], cross[:, 1]], axis=1)
                gap = self.distance(spots, layer + cell).reshape(len(y), len(z)) - layer
                np.maximum(wake, share * (np.clip(0.5 - gap / cell, 0.0, 1.0) * blunt), out=wake)
            planes[i] = wake.sum(axis=0)
        yield
        return (yield from self._read_planes(planes, stations, y, c, s))

    @staticmethod
    def _stations(start, stop, end) -> np.ndarray:
        """Distances along the flow: even past the body, then growing steps."""
        inside = np.linspace(start, stop, 42)
        step = inside[1] - inside[0]
        tail = [stop]
        while tail[-1] < end:
            step *= 1.1
            tail.append(tail[-1] + step)
        return np.concatenate([[start - 1e-3], inside, tail[1:]])

    def _read_planes(self, planes, stations, y, c, s):
        """Bilinear read-out of the marched planes at the cell centres (their depths are the planes' own)."""
        px, py = np.meshgrid(self.centres[0], self.centres[1], indexing="ij")
        along, across = (c * px + s * py).ravel(), (-s * px + c * py).ravel()
        i, fx = cell_of(stations, along)
        j, fy = cell_of(y, across)
        inside = (along > stations[0]) & (across > y[0]) & (across < y[-1])
        value = np.zeros([len(along), len(self.centres[2])])
        for a in (0, 1):
            for b in (0, 1):
                yield
                weight = np.abs(1 - a - fx) * np.abs(1 - b - fy) * inside
                value += planes[i + a, j + b] * weight[:, None]
        return value.reshape([len(centre) for centre in self.centres])


class Blur:
    """Gaussian spreading of planes across the flow; the surface and the bed reflect."""

    def __init__(self, y, z_edges, variance: float):
        reach = math.sqrt(2.0 * variance)
        step = y[1] - y[0]
        offset = np.arange(1 - len(y), len(y)) * step
        weight = 0.5 * (_erf((offset + 0.5 * step) / reach) - _erf((offset - 0.5 * step) / reach))
        place = np.arange(len(y))
        self.sideways = weight[place[:, None] - place + len(y) - 1]
        z = 0.5 * (z_edges[1:] + z_edges[:-1])
        top, bottom = z_edges[0], z_edges[-1]
        self.down = np.zeros((len(z), len(z)))
        for lower, upper in ((z_edges[:-1], z_edges[1:]), (2 * top - z_edges[1:], 2 * top - z_edges[:-1]),
                             (2 * bottom - z_edges[1:], 2 * bottom - z_edges[:-1])):
            self.down += 0.5 * (_erf((z[:, None] - lower) / reach) - _erf((z[:, None] - upper) / reach))

    def __call__(self, planes):
        out = np.empty_like(planes)
        products(self.sideways, planes @ self.down.T, out)
        return out


def _erf(x):
    """Error function, Abramowitz & Stegun 7.1.26."""
    a = np.abs(x)
    t = 1.0 / (1.0 + 0.3275911 * a)
    poly = ((((1.061405429 * t - 1.453152027) * t + 1.421413741) * t - 0.284496736) * t + 0.254829592) * t
    return np.sign(x) * (1.0 - poly * np.exp(-np.minimum(a * a, 700.0)))


# ── seabed ───────────────────────────────────────────────────────────────────
class TerrainFlow(SolvedFlow):
    """Flow over an uneven seabed: faster and rising over the mounds, slower in the hollows."""

    step = 90.0
    reversible = True

    def __init__(self, terrain, seabed: float):
        self.terrain = terrain
        low = np.asarray(terrain.origin, float)
        high = low + terrain.spacing * (np.array(terrain.depths.shape) - 1)
        self.low = np.array([low[0], low[1], 0.0])
        self.high = np.array([high[0], high[1], float(seabed)])
        side = 0.35 * float(max(high - low))
        cell = min(max(terrain.relief / 5.0, 0.15), 0.5)
        crest = float(terrain.depths.min())
        edges = [axis_edges(low[k], high[k], terrain.spacing, low[k] - side, high[k] + side) for k in range(2)]
        edges.append(axis_edges(crest - cell, seabed, cell, 0.0, seabed))
        key = ("seabed", zlib.crc32(np.ascontiguousarray(terrain.depths).tobytes()), tuple(low), terrain.spacing,
               float(seabed))
        super().__init__(edges, (0.0, 0.0), 0.0, 0.75 * seabed, seabed, key)

    def core(self) -> tuple:
        return self.low, self.high

    def _bed(self, x, y) -> np.ndarray:
        spots = np.stack(np.meshgrid(x, y, [0.0], indexing="ij"), axis=-1).reshape(-1, 3)
        return self.terrain.sample_many(spots)[0].reshape(len(x), len(y))

    def open_fractions(self) -> list:
        ex, ey, ez = self.edges
        cx, cy, _ = self.centres
        thick = np.diff(ez)
        faces = [np.clip((self._bed(x, y)[..., None] - ez[:-1]) / thick, 0.0, 1.0) for x, y in ((ex, cy), (cx, ey))]
        corners = self._bed(ex, ey)
        around = np.stack([corners[1:, 1:], corners[1:, :-1], corners[:-1, 1:], corners[:-1, :-1]])
        shallow, deep = around.min(axis=0)[..., None], around.max(axis=0)[..., None]
        faces.append(np.clip((deep - ez) / np.maximum(deep - shallow, 1e-6), 0.0, 1.0))
        faces = [np.where(face < SMALLEST_OPENING, 0.0, face) for face in faces]
        faces[2][:, :, [0, -1]] = 0.0
        return faces


# ── per tick: look-up ────────────────────────────────────────────────────────
def cell_of(axis, value):
    """(index of the cell of a sorted axis that holds each value, position in it from 0 to 1)."""
    i = np.clip(np.searchsorted(axis, value) - 1, 0, len(axis) - 2)
    return i, np.clip((value - axis[i]) / (axis[i + 1] - axis[i]), 0.0, 1.0)


def bed_layer(height, roughness: float, top: float):
    """ln(h / z0) / ln(top / z0): the log-law factor of ``flow.bed_factor``."""
    return np.clip(np.log(np.maximum(height, roughness) / roughness) / math.log(max(top, 2 * roughness) / roughness),
                   0.0, 1.0)


def read_tables(points, heights, mean, energy, place, x, y, z, first, second, gains, geometry, roughness, layer_top,
                small_share, distance, normal) -> None:
    """Add the tabulated change to ``mean`` and the wake eddies to ``energy``; note the distance to the surface.

    NumPy reference of ``read_loop``. ``distance`` and ``normal`` are only written when there is a ``geometry``.
    """
    north, east = points[:, 0] - place[0], points[:, 1] - place[1]
    c, s = place[2], place[3]
    px, py = c * north + s * east, -s * north + c * east
    rows = np.flatnonzero((px > x[0]) & (px < x[-1]) & (py > y[0]) & (py < y[-1]))
    if not len(rows):
        return
    i, fx = cell_of(x, px[rows])
    j, fy = cell_of(y, py[rows])
    k, fz = cell_of(z, points[rows, 2])
    value = np.zeros((len(rows), 4))
    surface = np.zeros((len(rows), 4))
    for a in (0, 1):
        for b in (0, 1):
            for d in (0, 1):
                weight = np.abs(1 - a - fx) * np.abs(1 - b - fy) * np.abs(1 - d - fz)
                corner = gains[0] * first[i + a, j + b, k + d].astype(float)
                if gains[1] != 0.0:
                    corner += gains[1] * second[i + a, j + b, k + d].astype(float)
                value += weight[:, None] * corner
                if len(geometry):
                    surface += weight[:, None] * geometry[i + a, j + b, k + d]
    value[:, :3] *= bed_layer(heights[rows], roughness, layer_top)[:, None]
    mean[rows, 0] += c * value[:, 0] - s * value[:, 1]
    mean[rows, 1] += s * value[:, 0] + c * value[:, 1]
    mean[rows, 2] += value[:, 2]
    added = WAKE_ENERGY * value[:, 3] ** 2
    energy[rows, 0] += (1.0 - small_share) * added
    energy[rows, 1] += small_share * added
    if len(geometry):
        distance[rows] = surface[:, 0]
        normal[rows, 0] = c * surface[:, 1] - s * surface[:, 2]
        normal[rows, 1] = s * surface[:, 1] + c * surface[:, 2]
        normal[rows, 2] = surface[:, 3]


def _cell(axis, value):
    low, high = 0, len(axis) - 1
    while high - low > 1:
        middle = (low + high) // 2
        if axis[middle] < value:
            low = middle
        else:
            high = middle
    return low, min(1.0, max(0.0, (value - axis[low]) / (axis[low + 1] - axis[low])))


def _read_loop(points, heights, mean, energy, place, x, y, z, first, second, gains, geometry, roughness, layer_top,
               small_share, distance, normal):
    """Compiled ``read_tables``."""
    c, s = place[2], place[3]
    bottom = math.log(max(layer_top, 2 * roughness) / roughness)
    solid = geometry.shape[0] > 0
    value = np.empty(4)
    surface = np.empty(4)
    for p in range(points.shape[0]):
        north, east = points[p, 0] - place[0], points[p, 1] - place[1]
        px, py = c * north + s * east, -s * north + c * east
        if not (x[0] < px < x[-1] and y[0] < py < y[-1]):
            continue
        i, fx = _cell(x, px)
        j, fy = _cell(y, py)
        k, fz = _cell(z, points[p, 2])
        for m in range(4):
            value[m] = 0.0
            surface[m] = 0.0
        for a in range(2):
            for b in range(2):
                for d in range(2):
                    weight = abs(1 - a - fx) * abs(1 - b - fy) * abs(1 - d - fz)
                    for m in range(4):
                        corner = gains[0] * first[i + a, j + b, k + d, m]
                        if gains[1] != 0.0:
                            corner += gains[1] * second[i + a, j + b, k + d, m]
                        value[m] += weight * corner
                        if solid:
                            surface[m] += weight * geometry[i + a, j + b, k + d, m]
        factor = 1.0
        if heights[p] < layer_top:
            factor = min(1.0, max(0.0, math.log(max(heights[p], roughness) / roughness) / bottom))
        u, v = factor * value[0], factor * value[1]
        mean[p, 0] += c * u - s * v
        mean[p, 1] += s * u + c * v
        mean[p, 2] += factor * value[2]
        added = WAKE_ENERGY * value[3] ** 2
        energy[p, 0] += (1.0 - small_share) * added
        energy[p, 1] += small_share * added
        if solid:
            distance[p] = surface[0]
            normal[p, 0] = c * surface[1] - s * surface[2]
            normal[p, 1] = s * surface[1] + c * surface[2]
            normal[p, 2] = surface[3]


# ── per tick: quay wall and surfaces ─────────────────────────────────────────
def quay_flow(points, mean, face, half: float):
    """Turn a current that runs onto a straight quay along it (NumPy reference of ``quay_loop``).

    Potential flow normal to a plate of half length ``half`` at every depth; the part along the quay is unchanged.
    ``face`` is a point on the quay and the direction it looks to: (north, east, cos, sin). Returns the distance to
    the land behind the quay face, which reaches back without end, and the direction away from it.
    """
    c, s = face[2], face[3]
    north, east = points[:, 0] - face[0], points[:, 1] - face[1]
    out, side = c * north + s * east, -s * north + c * east
    spot = side + 1j * out
    root = np.sqrt(spot - half) * np.sqrt(spot + half)
    share = np.where(np.abs(root) > 1e-9, spot / np.where(np.abs(root) > 1e-9, root, 1.0), 0.0)
    size = np.abs(share)
    limit = QUAY_END_SPEED - 1.0
    share = share * np.where(size > 1.0, (1.0 + limit * np.tanh((size - 1.0) / limit)) / np.maximum(size, 1e-9), 1.0)
    onto = c * mean[:, 0] + s * mean[:, 1]
    outward, sideward = onto * (share.real - 1.0), onto * share.imag
    mean[:, 0] += c * outward - s * sideward
    mean[:, 1] += s * outward + c * sideward
    over = np.abs(side) - half
    a, b = np.maximum(over, 0.0), np.maximum(out, 0.0)
    gap = np.hypot(a, b)
    distance = np.where(gap > 0.0, gap, np.maximum(over, out))
    sign = np.where(side < 0.0, -1.0, 1.0)
    ends = np.where(gap > 0.0, a / np.where(gap > 0.0, gap, 1.0), 0.0) * sign
    front = np.where(gap > 0.0, b / np.where(gap > 0.0, gap, 1.0), 1.0)
    normal = np.stack([c * front - s * ends, s * front + c * ends, np.zeros(len(points))], axis=1)
    return distance, normal


def _quay_loop(points, mean, face, half):
    """Compiled ``quay_flow``."""
    n = points.shape[0]
    c, s = face[2], face[3]
    limit = QUAY_END_SPEED - 1.0
    distance = np.empty(n)
    normal = np.zeros((n, 3))
    for p in range(n):
        north, east = points[p, 0] - face[0], points[p, 1] - face[1]
        out, side = c * north + s * east, -s * north + c * east
        spot = complex(side, out)
        root = cmath.sqrt(spot - half) * cmath.sqrt(spot + half)
        share = spot / root if abs(root) > 1e-9 else 0j
        size = abs(share)
        if size > 1.0:
            share = share * ((1.0 + limit * math.tanh((size - 1.0) / limit)) / size)
        onto = c * mean[p, 0] + s * mean[p, 1]
        outward, sideward = onto * (share.real - 1.0), onto * share.imag
        mean[p, 0] += c * outward - s * sideward
        mean[p, 1] += s * outward + c * sideward
        over = abs(side) - half
        a, b = max(over, 0.0), max(out, 0.0)
        gap = math.hypot(a, b)
        ends, front = 0.0, 1.0
        distance[p] = max(over, out)
        if gap > 0.0:
            distance[p] = gap
            ends = a / gap * (-1.0 if side < 0.0 else 1.0)
            front = b / gap
        normal[p, 0] = c * front - s * ends
        normal[p, 1] = s * front + c * ends
    return distance, normal


def plate_surface(points, wreck):
    """(distance, normal) to the thin plates of a wreck (NumPy reference of ``plate_loop``)."""
    return wreck.contact_sdf_many(points)


def _plate_loop(points, field, low, spacing, origin, turn, skin):
    """Compiled ``plate_surface``; points farther from the wreck's box than the plates act are left at ``FAR``."""
    n = points.shape[0]
    distance = np.full(n, FAR)
    normal = np.zeros((n, 3))
    index = np.empty(3, np.int64)
    part = np.empty(3)
    beyond = np.empty(3)
    slope = np.empty(3)
    for p in range(n):
        gap = 0.0
        for k in range(3):
            place = 0.0
            for m in range(3):
                place += (points[p, m] - origin[m]) * turn[m, k]
            place = (place - low[k]) / spacing
            last = field.shape[k] - 1.000001
            inside = min(max(place, 0.0), last)
            beyond[k] = (place - min(max(place, 0.0), field.shape[k] - 1.0)) * spacing
            gap += beyond[k] * beyond[k]
            index[k] = int(inside)
            part[k] = inside - index[k]
        gap = math.sqrt(gap)
        if gap > BLOCKING_M + skin:
            continue
        i, j, k = index[0], index[1], index[2]
        fx, fy, fz = part[0], part[1], part[2]
        v000, v001 = field[i, j, k], field[i, j, k + 1]
        v010, v011 = field[i, j + 1, k], field[i, j + 1, k + 1]
        v100, v101 = field[i + 1, j, k], field[i + 1, j, k + 1]
        v110, v111 = field[i + 1, j + 1, k], field[i + 1, j + 1, k + 1]
        c00, c10 = v000 * (1 - fx) + v100 * fx, v010 * (1 - fx) + v110 * fx
        c01, c11 = v001 * (1 - fx) + v101 * fx, v011 * (1 - fx) + v111 * fx
        distance[p] = (c00 * (1 - fy) + c10 * fy) * (1 - fz) + (c01 * (1 - fy) + c11 * fy) * fz + gap - skin
        slope[0] = (((v100 - v000) * (1 - fy) + (v110 - v010) * fy) * (1 - fz)
                    + ((v101 - v001) * (1 - fy) + (v111 - v011) * fy) * fz) / spacing
        slope[1] = ((c10 - c00) * (1 - fz) + (c11 - c01) * fz) / spacing
        slope[2] = ((c01 - c00) * (1 - fy) + (c11 - c10) * fy) / spacing
        for m in range(3):
            if beyond[m] != 0.0:
                slope[m] = beyond[m] / gap
        for m in range(3):
            normal[p, m] = turn[m, 0] * slope[0] + turn[m, 1] * slope[1] + turn[m, 2] * slope[2]
    return distance, normal


def _block_loop(points, centre, half, c, s):
    """Compiled ``Box.sdf_many`` for one upright block; points out of reach are left at ``FAR``."""
    n = points.shape[0]
    distance = np.full(n, FAR)
    normal = np.zeros((n, 3))
    place = np.empty(3)
    for p in range(n):
        north, east = points[p, 0] - centre[0], points[p, 1] - centre[1]
        place[0], place[1], place[2] = c * north + s * east, c * east - s * north, points[p, 2] - centre[2]
        nearest = -FAR
        gap = 0.0
        for k in range(3):
            beyond = abs(place[k]) - half[k]
            nearest = max(nearest, beyond)
            beyond = max(beyond, 0.0)
            gap += beyond * beyond
            place[k] = math.copysign(beyond, place[k])
        if nearest > BLOCKING_M:
            continue
        if nearest <= 0.0:
            distance[p] = nearest                                       # inside: no flow, no direction needed
            continue
        gap = math.sqrt(gap)
        distance[p] = gap
        normal[p, 0] = (c * place[0] - s * place[1]) / gap
        normal[p, 1] = (s * place[0] + c * place[1]) / gap
        normal[p, 2] = place[2] / gap
    return distance, normal


def meet_surface(velocity, distance, normal, layer: float) -> np.ndarray:
    """Water at a wall: nothing crosses it, the flow along it slows in the boundary layer, solids hold no flow."""
    depth = np.maximum(distance, 0.0)
    crossing = np.einsum("ij,ij->i", velocity, normal) * (1.0 - smoothstep(depth / BLOCKING_M))
    out = velocity - normal * crossing[:, None]
    return out * (np.minimum(depth / layer, 1.0) ** (1.0 / 7.0))[:, None]


def _surface_loop(velocity, distance, normal, layer):
    """Compiled ``meet_surface``."""
    out = velocity.copy()
    for p in range(velocity.shape[0]):
        d = distance[p]
        if d <= 0.0:
            out[p, 0] = out[p, 1] = out[p, 2] = 0.0
            continue
        if d < BLOCKING_M:
            x = d / BLOCKING_M
            crossing = (velocity[p, 0] * normal[p, 0] + velocity[p, 1] * normal[p, 1]
                        + velocity[p, 2] * normal[p, 2]) * (1.0 - x * x * (3.0 - 2.0 * x))
            for m in range(3):
                out[p, m] -= normal[p, m] * crossing
        if d < layer:
            factor = (d / layer) ** (1.0 / 7.0)
            for m in range(3):
                out[p, m] *= factor
    return out


if njit is not None:
    _cell = njit(inline="always")(_cell)
read_loop = njit(cache=True)(_read_loop) if njit is not None else None
quay_loop = njit(cache=True)(_quay_loop) if njit is not None else None
plate_loop = njit(cache=True)(_plate_loop) if njit is not None else None
block_loop = njit(cache=True)(_block_loop) if njit is not None else None
surface_loop = njit(cache=True)(_surface_loop) if njit is not None else None
