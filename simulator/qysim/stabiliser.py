"""Attitude and depth loops of a vehicle that flies on its sensors.

Two cascades: angle -> turn rate -> torque, and depth -> climb rate -> vertical force. A motor needs time to
follow, and that delay sets how fast any loop around it can be. The rate loops use the magnitude optimum,
gain = 1 / (2 T), with T the thrust rise time plus the sensing and command delay; the loops around them are
three times slower. A tighter loop would only be possible with motors that answer at once.
Each rate loop has an integral, so a steady cable pull, trim error or thrust-line moment leaves no steady angle.

Sticks command rates with a limited acceleration. After a release the vehicle first brakes, then holds the
heading, pitch or depth where it stopped. That order is our choice; the real control law of X1 is not public.
Sources and the comparison with recorded pilots: docs/reference/real-flight.md.
"""
from __future__ import annotations

import math

import numpy as np

from .motion_fits import CONTROL_LOOPS, STICK_YAW_RATE, UNSTEADY_FITS
from .physics import G, q_conj, q_from_euler, q_mul, q_rot, q_to_euler
from .vehicles import thrust_rise_time

UP = np.array([0.0, 0.0, -1.0])


def braking_rate(error, gain, acceleration):
    """Closing rate for an error: proportional near the target, limited by the braking distance far away."""
    linear = gain * error
    knee = acceleration / gain ** 2
    if abs(error) <= knee:
        return linear
    return math.copysign(math.sqrt(acceleration * (2.0 * abs(error) - knee)), error)


def towards(value, target, step):
    """Move ``value`` to ``target`` by at most ``step``."""
    return min(max(target, value - step), value + step)


def headroom(base, extra, low=-1.0, high=1.0):
    """Largest fraction of ``extra`` that keeps every motor of ``base + fraction * extra`` within its limits."""
    size = np.abs(extra)
    room = np.where(extra < 0.0, base - low, high - base)
    return float(np.min(np.divide(room, size, out=np.full_like(size, np.inf), where=size > 1e-12)))


def share_motors(vehicle, steady, pilot):
    """Motor commands for a stabilising wrench and the pilot's own thrust, both normalised.

    Attitude and depth come first; the pilot's thrust gets what is left, in its own direction. Below
    ``thrust_floor`` of that thrust both give way, so a hard turn never stops the vehicle's travel.
    The mixer knows how far each motor goes in either direction. A correction placed beyond the end of a motor
    that is weaker astern would vanish there, and the vehicle would lose its heading when backing up.
    Returns the commands and whether the stabilising part got everything it asked for.
    """
    low, high = vehicle.motor_limits()
    scale = vehicle.authority / vehicle.p.thruster_max
    base = vehicle.B_pinv @ (steady * scale)
    push = vehicle.B_pinv @ (pilot * scale)
    peak = float(np.maximum(base / low, base / high).max())
    met = peak <= 1.0
    if not met:
        base = base / peak
    top = float(np.abs(push).max())
    if top > 1.0:
        push = push / top
    push = np.clip(push, low, high)
    share = headroom(base, push, low, high)
    if share >= 1.0:
        return base + push, met
    least = CONTROL_LOOPS["thrust_floor"]["value"]
    if share >= least:
        return base + share * push, met
    return headroom(least * push, base, low, high) * base + least * push, False


class RateLoop:
    """PI with drag and acceleration fed forward, for one axis in N or N m."""

    __slots__ = ("inertia", "gain", "reset_rate", "linear", "quadratic", "limit", "reference", "carried")

    def __init__(self, inertia, gain, reset_rate, linear, quadratic, limit):
        self.inertia, self.gain, self.reset_rate = float(inertia), gain, reset_rate
        self.linear, self.quadratic, self.limit = float(linear), float(quadratic), float(limit)
        self.reset()

    def reset(self):
        self.reference = 0.0
        self.carried = 0.0

    def act(self, dt, target, measured, slew, feed_forward, starved, known=0.0):
        """Load for a target rate. ``slew`` limits how fast the reference may change, ``known`` is a static
        load to offer in advance.

        ``starved`` says that the motors fell short of the last demand. More integral would not help then:
        it may unwind but not grow.
        """
        previous = self.reference
        self.reference = towards(previous, target, slew * dt)
        error = self.reference - measured
        load = self.gain * self.inertia * error + self.carried + known
        if feed_forward:
            load += self.inertia * (self.reference - previous) / dt
            load += (self.linear + self.quadratic * abs(self.reference)) * self.reference
        if not (starved or abs(load) >= self.limit) or error * self.carried < 0.0:
            grown = self.carried + self.gain * self.inertia * self.reset_rate * error * dt
            self.carried = min(max(grown, -self.limit), self.limit)
        return min(max(load, -self.limit), self.limit)


class Stabiliser:
    def __init__(self, vehicle, gains):
        self.v = vehicle
        self.rate_max = (*gains.rate_max[:2], math.radians(STICK_YAW_RATE[vehicle.model_id]["value"]))
        # Buoyancy above gravity rights the hull. The moment that belongs to the held attitude is offered in advance,
        # so a commanded pitch or roll does not wait for the integral. Around that attitude the hull keeps its own
        # righting stiffness: cancelling it too would leave the vehicle to wander inside the dead band of the motors.
        self.righting = (vehicle.p.mass * G + vehicle.p.net_buoyancy) * vehicle.p.gm
        loops = CONTROL_LOOPS
        lag = thrust_rise_time(vehicle.p.motor_tau) + UNSTEADY_FITS[vehicle.model_id].delay_s
        self.rate_gain = 1.0 / (2.0 * lag)
        self.hold_gain = self.rate_gain / loops["outer_ratio"]["value"]
        reset_rate = self.hold_gain / loops["reset_ratio"]["value"]
        self.turn_slew = math.radians(loops["turn_accel_deg"]["value"])
        self.climb_slew = loops["climb_accel"]["value"]
        self.turn_still = math.radians(loops["turn_still_deg"]["value"])
        self.climb_still = loops["climb_still"]["value"]
        # Tuned once on the bare vehicle; a payload or a trim kit does not retune the autopilot.
        inertia = (vehicle._bare_rigid + vehicle._bare_added).diagonal()
        linear = vehicle.p.linear_drag
        self.turn = [RateLoop(inertia[k + 3], self.rate_gain, reset_rate, linear[k + 3], vehicle.quad_rdrag[k],
                              vehicle.authority[k + 3]) for k in range(3)]
        self.climb = RateLoop(inertia[2], self.rate_gain, reset_rate, linear[2], vehicle.quad_drag[2],
                              vehicle.authority[2])
        self.reset()

    def reset(self):
        self.starved = False
        for loop in (*self.turn, self.climb):
            loop.reset()
        self.flown = [False] * 3      # axes the pilot is turning, or that still turn after a release
        self.climbing = False         # the same for depth
        self.held_depth = None

    def mix(self, steady, pilot):
        motors, met = share_motors(self.v, steady, pilot)
        self.starved = not met
        return motors

    # ── attitude ──────────────────────────────────────────────────────────
    def attitude(self, dt, q_now, omega, hold, sticks, active, level, heading=None, yaw_limits=None):
        """Normalised torque and the attitude being held.

        ``sticks`` are rates in rad/s, ``active`` the axes the pilot moves. ``level`` keeps roll at zero.
        ``yaw_limits`` is the (rate, acceleration) cap of a flight-assist profile.
        """
        for k in range(3):
            moving = abs(omega[k]) > self.turn_still or abs(self.turn[k].reference) > self.turn_still
            self.flown[k] = bool(active[k]) or (self.flown[k] and moving)
        if heading is not None and not active[2]:
            self.flown[2] = False
        if level:
            _, pitch, yaw = q_to_euler(hold)
            if self.flown[1] or self.flown[2]:
                _, pitch_now, yaw_now = q_to_euler(q_now)
                pitch = pitch_now if self.flown[1] else pitch
                yaw = yaw_now if self.flown[2] else yaw
            if heading is not None and not self.flown[2]:
                yaw = heading
            hold = q_from_euler(0.0, pitch, yaw)
        elif any(self.flown):
            hold = q_now.copy()
        error = q_mul(q_conj(q_now), hold)
        side = -2.0 if error[0] < 0 else 2.0
        up = q_rot(q_conj(hold), UP)
        lean = (-self.righting * float(up[1]), self.righting * float(up[0]), 0.0)
        torque = np.zeros(3)
        for k, loop in enumerate(self.turn):
            if loop.limit < 1e-9:
                continue
            top, slew = self.rate_max[k], self.turn_slew
            if self.flown[k]:
                target = sticks[k] if active[k] else 0.0
            else:
                target = braking_rate(side * float(error[k + 1]), self.hold_gain, self.turn_slew)
            if k == 2 and yaw_limits is not None:
                top = yaw_limits[0]
                slew = yaw_limits[1] if active[2] else slew
            target = min(max(target, -top), top)
            load = loop.act(dt, target, float(omega[k]), slew, self.flown[k], self.starved, lean[k])
            torque[k] = load / loop.limit
        return torque, hold

    # ── depth ─────────────────────────────────────────────────────────────
    def depth(self, dt, heave, depth, vertical_speed, hold, floor):
        """Normalised vertical force (down positive) and the depth being held.

        ``heave`` is the commanded climb rate in m/s, up positive, or zero. A ``hold`` that differs from
        the last one returned was set by an autopilot and ends the pilot's manoeuvre.
        """
        if hold is None:
            hold = depth
            self.climbing = abs(vertical_speed) > self.climb_still
        elif hold != self.held_depth:
            self.climbing = False
        moving = abs(vertical_speed) > self.climb_still or abs(self.climb.reference) > self.climb_still
        self.climbing = bool(heave) or (self.climbing and moving)
        if self.climbing:
            hold = depth
            # The set-point has always stopped short of the seabed and at the surface.
            target = min(max(-heave, -self.hold_gain * depth), self.hold_gain * max(floor - depth, 0.0))
        hold = min(max(hold, 0.0), floor)
        if not self.climbing:
            top = float(self.v.p.vmax[2])
            target = min(max(braking_rate(hold - depth, self.hold_gain, self.climb_slew), -top), top)
        self.held_depth = hold
        # While holding, the reference carries the noise of the depth sensor. Its derivative is not fed forward.
        load = self.climb.act(dt, target, vertical_speed, self.climb_slew, self.climbing, self.starved)
        return load / self.climb.limit, hold
