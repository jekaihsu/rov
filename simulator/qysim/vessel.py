"""Moored support vessel and moving stern fairlead. Model assumptions in docs/reference/ph2-vessel.md."""
import math

import numpy as np

from .physics import G, RHO, q_from_euler

# The GLB in cad/build_support_vessel.py is 11.6 m long, at most 3.9 m wide, with a 0.62 m draft.
# Use an equivalent rectangular waterplane inside that outline. The guide clears the stern by 0.15 m.
FAIRLEAD_ARM = 11.6 / 2 + 0.15
LENGTH = 9.4
BEAM = 3.3
HEAVE_STIFFNESS = RHO * G * LENGTH * BEAM
PITCH_STIFFNESS = HEAVE_STIFFNESS * LENGTH ** 2 / 12
ROLL_STIFFNESS = 13000.0 * G * 1.0  # displacement mass times g times assumed metacentric height

# Horizontal inertia includes added water mass. Drag areas include the directional drag coefficients.
HORIZONTAL_MASS = 18000.0
DRAG_FORWARD = 0.5 * RHO * 0.65
DRAG_STARBOARD = 0.5 * RHO * 5.2
MOORING_STIFFNESS = 6000.0
MOORING_DAMPING = 15000.0
MAX_EXCURSION = 2.0
YAW_STIFFNESS = MOORING_STIFFNESS * 4.5 ** 2  # symmetric horizontal restraints, 4.5 m each side of centre


def _footprint(phase_span):
    """Mean cos(u s) and best-fit slope of sin(u s) over -1 <= s <= 1, u = phase_span (array)."""
    small = np.abs(phase_span) < 1e-4
    u = np.where(small, 1.0, phase_span)
    mean = np.sin(u) / u
    square = phase_span * phase_span
    return (np.where(small, 1.0 - square / 6, mean),
            np.where(small, phase_span * (1.0 - square / 10), 3 * (mean - np.cos(u)) / u))


def _wave_plane(profile, depth, pos, heading):
    """Integrate Airy surface samples over the waterplane, returning down, roll and pitch targets.

    Works for a regular wave and for a sea of many: waves shorter than the boat average out over its waterplane.
    """
    wave = profile.wave
    if wave is None or wave.height_m == 0:
        return 0.0, 0.0, 0.0
    amplitude, omega, k, north, east, start = wave.components(depth).T
    phase = k * (pos[0] * north + pos[1] * east) - omega * profile._clock + start
    c, s = math.cos(heading), math.sin(heading)
    along, along_slope = _footprint(k * (north * c + east * s) * LENGTH / 2)
    across, across_slope = _footprint(k * (east * c - north * s) * BEAM / 2)
    # Surface down = -amplitude cos(phase), whose time derivative matches the orbital velocity at depth zero.
    # Small-angle waterplane down = heave + y*roll - x*pitch in forward/right coordinates.
    heave = -float(np.sum(amplitude * np.cos(phase) * along * across))
    slope = 2.0 * amplitude * np.sin(phase)
    return (heave, float(np.sum(slope * along * across_slope)) / BEAM,
            -float(np.sum(slope * across * along_slope)) / LENGTH)


class _Mode:
    """One damped hydrostatic mode, integrated with semi-implicit Euler at the host step."""

    def __init__(self, inertia, stiffness, damping_ratio):
        self.inertia = inertia
        self.stiffness = stiffness
        self.damping = 2 * damping_ratio * math.sqrt(inertia * stiffness)
        self.value = 0.0
        self.rate = 0.0

    def advance(self, dt, target, load=0.0):
        force = self.stiffness * (target - self.value) + load - self.damping * self.rate
        self.rate += dt * force / self.inertia
        self.value += dt * self.rate


class SupportVessel:
    """Moored six-DOF response. A lateral pull at the stern swings the bow the other way."""

    def __init__(self, spool_ned, start_ned):
        self._home = np.array(spool_ned, float)
        north, east = self._home[:2] - np.asarray(start_ned, float)[:2]
        self._heading = math.atan2(east, north) if math.hypot(north, east) >= 1e-3 else 0.0
        self._rest_heading = self._heading
        self._yaw = _Mode(220000.0, YAW_STIFFNESS, 0.75)
        self._forward = np.array([math.cos(self._heading), math.sin(self._heading)])
        self._home_forward = self._forward.copy()
        self._right = np.array([-self._forward[1], self._forward[0]])
        self._offset = np.zeros(2)
        self._velocity = np.zeros(2)
        self._heave = _Mode(24000.0, HEAVE_STIFFNESS, 0.55)
        self._roll = _Mode(30000.0, ROLL_STIFFNESS, 0.38)
        self._pitch = _Mode(240000.0, PITCH_STIFFNESS, 0.55)
        self.pos = self._home.copy()
        self.pos[:2] += FAIRLEAD_ARM * self._forward
        self.spool = self._home.copy()
        self.spool_velocity = np.zeros(3)

    def _moor(self, dt, current, line):
        relative = current[:2] - self._velocity
        u = relative @ self._forward
        v = relative @ self._right
        drag = DRAG_FORWARD * abs(u) * u * self._forward + DRAG_STARBOARD * abs(v) * v * self._right
        restoring = MOORING_STIFFNESS * self._offset + MOORING_DAMPING * self._velocity
        self._velocity += dt / HORIZONTAL_MASS * (drag + line[:2] - restoring)
        self._offset += dt * self._velocity
        # Finite travel of a taut bridle. Remove only outward motion at the stop.
        radius = math.hypot(*self._offset)
        if radius > MAX_EXCURSION:
            normal = self._offset / radius
            self._offset[:] = MAX_EXCURSION * normal
            self._velocity -= max(0.0, self._velocity @ normal) * normal

    def step(self, dt, world, line_force_ned=(0.0, 0.0, 0.0)):
        """Read the already-advanced current clock and the previous cable step's force on the vessel (N)."""
        if dt <= 0.0:
            return
        profile = world.current
        depth = world.seabed_depth
        line = np.asarray(line_force_ned, float)
        self._moor(dt, profile.mean_at(0.3, depth), line)
        # Integrate about midships. Changing heading must rotate the stern, not the mooring centre.
        yaw_moment = -FAIRLEAD_ARM * math.cos(self._pitch.value) * (line[:2] @ self._right)
        self._yaw.advance(dt, 0., yaw_moment)
        self._heading = self._rest_heading + self._yaw.value
        self._forward[:] = math.cos(self._heading), math.sin(self._heading)
        self._right[:] = -self._forward[1], self._forward[0]
        self.pos[:2] = self._home[:2] + self._offset + FAIRLEAD_ARM * self._home_forward
        heave, roll, pitch = _wave_plane(profile, depth, self.pos, self._heading)
        # Applied at (-arm,0,0) in body axes. A downward stern pull raises the bow.
        angle = self._pitch.value
        moment = FAIRLEAD_ARM * (math.sin(angle) * (line[:2] @ self._forward) + math.cos(angle) * line[2])
        self._heave.advance(dt, heave, line[2])
        self._roll.advance(dt, roll)
        self._pitch.advance(dt, pitch, moment)
        self.pos[2] = self._home[2] + self._heave.value
        previous = self.spool.copy()
        # The fairlead lies on the roll axis. Keep its exact rigid arm even with a pitched hull.
        angle = self._pitch.value
        self.spool[:2] = self._home[:2] + self._offset + FAIRLEAD_ARM * (
            self._home_forward - math.cos(angle) * self._forward)
        self.spool[2] = self.pos[2] + FAIRLEAD_ARM * math.sin(angle)
        self.spool_velocity[:] = (self.spool - previous) / dt

    @property
    def velocity(self):
        """Midships velocity in world NED, m/s."""
        return np.array((*self._velocity, self._heave.rate))

    @property
    def omega(self):
        """World angular velocity for the yaw-pitch-roll orientation, rad/s."""
        pitch = self._pitch.value
        horizontal = self._roll.rate * math.cos(pitch) * self._forward + self._pitch.rate * self._right
        return np.array((*horizontal, self._yaw.rate - self._roll.rate * math.sin(pitch)))

    @property
    def q(self):
        """Body forward-right-down to NED, shared by the deck and the viewer."""
        return q_from_euler(self._roll.value, self._pitch.value, self._heading)

    def as_dict(self):
        """Midships waterline pose, stern endpoint and step-average velocity in SI, FRD to NED."""
        roll = self._roll.value
        pitch = self._pitch.value
        return {
            "pos": self.pos.tolist(),
            "q": self.q.tolist(),
            "spool": self.spool.tolist(),
            "spool_velocity": self.spool_velocity.tolist(),
            "heading_deg": math.degrees(self._heading) % 360,
            "roll_deg": math.degrees(roll),
            "pitch_deg": math.degrees(pitch),
        }
