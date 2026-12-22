"""Attitude and depth loops of a vehicle that flies on its sensors.

Two cascades: angle -> turn rate -> torque, and depth -> climb rate -> vertical force. The delay T between a
demand and its effect sets how fast a loop can be. The rate loops use the magnitude optimum, gain = 1 / (2 T),
and the loops around them are three times slower.

  turning  A gyro is quick and quiet, so a lead on the measured rate (the D term of an ordinary autopilot) makes
           up for the lag of the motors. T is the command delay and the filter that keeps the lead quiet.
  depth    The climb rate comes from slower sensors and has no lead. T includes the thrust rise time.

Each rate loop has an integral, so a steady cable pull, trim error or thrust-line moment leaves no steady angle.

Sticks command rates that build up and fade like those of a recorded vehicle, with a limited acceleration. After
a release the vehicle first brakes, then holds the heading, pitch or depth where it stopped. That order is our
choice; the real control law of X1 is not public.
Sources and the comparison with recorded pilots: docs/reference/real-flight.md.
"""
from __future__ import annotations

import math
from itertools import repeat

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


def per_motor(limit):
    """One value for every motor, from a limit given per motor or once for all."""
    return limit.tolist() if isinstance(limit, np.ndarray) else repeat(limit)


def headroom(base, extra, low=repeat(-1.0), high=repeat(1.0)):
    """Largest fraction of ``extra`` that keeps every motor of ``base + fraction * extra`` within its limits."""
    room = math.inf
    for start, step, lowest, highest in zip(base, extra, low, high):
        size = abs(step)
        if size > 1e-12:
            room = min(room, (start - lowest if step < 0.0 else highest - start) / size)
    return room


def share_motors(vehicle, steady, pilot):
    """Motor commands for a stabilising wrench and the pilot's own thrust, both normalised.

    Attitude and depth come first; the pilot's thrust gets what is left, in its own direction. Below
    ``thrust_floor`` of that thrust both give way, so a hard turn never stops the vehicle's travel.
    The mixer knows how far each motor goes in either direction. A correction placed beyond the end of a motor
    that is weaker astern would vanish there, and the vehicle would lose its heading when backing up.
    Returns the commands and whether the stabilising part got everything it asked for.
    """
    scale = vehicle.authority / vehicle.p.thruster_max
    # Six or eight plain numbers from here on: NumPy would spend more time on each call than on its sum.
    base = (vehicle.B_pinv @ (steady * scale)).tolist()
    push = (vehicle.B_pinv @ (pilot * scale)).tolist()
    low, high = map(per_motor, vehicle.motor_limits())
    peak = max(max(x / lowest, x / highest) for x, lowest, highest in zip(base, low, high))
    met = peak <= 1.0
    if not met:
        base = [x / peak for x in base]
    top = max(map(abs, push))
    if top > 1.0:
        push = [x / top for x in push]
    push = [min(max(x, lowest), highest) for x, lowest, highest in zip(push, low, high)]
    share = headroom(base, push, low, high)
    if share >= 1.0:
        return np.array([x + y for x, y in zip(base, push)]), met
    least = CONTROL_LOOPS["thrust_floor"]["value"]
    if share >= least:
        return np.array([x + share * y for x, y in zip(base, push)]), met
    push = [least * y for y in push]
    part = headroom(push, base, low, high)
    return np.array([part * x + y for x, y in zip(base, push)]), False


class RateLoop:
    """PID with drag and acceleration fed forward, for one axis in N or N m.

    The D term adds ``lead`` seconds of the measured rate's own slope, taken after a first-order filter of
    ``smooth`` seconds. While the pilot flies, the reference gets the same lead, so the term does not oppose the turn.
    """

    __slots__ = ("inertia", "gain", "reset_rate", "linear", "quadratic", "limit", "lead", "smooth",
                 "reference", "carried", "smoothed")

    def __init__(self, inertia, gain, reset_rate, linear, quadratic, limit, lead=0.0, smooth=0.0):
        self.inertia, self.gain, self.reset_rate = float(inertia), gain, reset_rate
        self.linear, self.quadratic, self.limit = float(linear), float(quadratic), float(limit)
        self.lead, self.smooth = float(lead), float(smooth)
        self.reset()

    def reset(self):
        self.reference = 0.0
        self.carried = 0.0
        self.smoothed = None

    def felt(self, dt, measured):
        """The measured rate, filtered and led. The first sample has no slope."""
        if not self.lead:
            return measured
        last = measured if self.smoothed is None else self.smoothed
        self.smoothed = last + (measured - last) * dt / (self.smooth + dt)
        return self.smoothed + self.lead * (self.smoothed - last) / dt

    def act(self, dt, target, measured, slew, feed_forward, starved, known=0.0):
        """Load for a target rate. ``slew`` limits how fast the reference may change, ``known`` is a static
        load to offer in advance.

        ``starved`` says that the motors fell short of the last demand. More integral would not help then:
        it may unwind but not grow.
        """
        previous = self.reference
        self.reference = towards(previous, target, slew * dt)
        error = self.reference - measured
        load = self.gain * self.inertia * (self.reference - self.felt(dt, measured)) + self.carried + known
        if feed_forward:
            load += self.inertia * (1.0 + self.gain * self.lead) * (self.reference - previous) / dt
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
        outer, reset = loops["outer_ratio"]["value"], loops["reset_ratio"]["value"]
        delay = UNSTEADY_FITS[vehicle.model_id].delay_s
        smooth, lead = loops["gyro_filter_s"]["value"], float(np.max(vehicle.motor_lag))
        self.rate_gain = 1.0 / (2.0 * (delay + smooth))
        self.hold_gain = self.rate_gain / outer
        self.climb_gain = 1.0 / (2.0 * (delay + thrust_rise_time(vehicle.p.motor_tau)))
        self.depth_gain = self.climb_gain / outer
        self.turn_slew = math.radians(loops["turn_accel_deg"]["value"])
        self.turn_ease = loops["turn_ease_s"]["value"]
        self.climb_slew = loops["climb_accel"]["value"]
        self.turn_still = math.radians(loops["turn_still_deg"]["value"])
        self.climb_still = loops["climb_still"]["value"]
        # Tuned once on the bare vehicle; a payload or a trim kit does not retune the autopilot.
        inertia = (vehicle._bare_rigid + vehicle._bare_added).diagonal()
        linear = vehicle.p.linear_drag
        self.turn = [RateLoop(inertia[k + 3], self.rate_gain, self.hold_gain / reset, linear[k + 3],
                              vehicle.quad_rdrag[k], vehicle.authority[k + 3], lead, smooth) for k in range(3)]
        self.climb = RateLoop(inertia[2], self.climb_gain, self.depth_gain / reset, linear[2], vehicle.quad_drag[2],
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
        omega = omega.tolist()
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
        error = q_mul(q_conj(q_now), hold).tolist()
        side = -2.0 if error[0] < 0 else 2.0
        ahead, starboard, _ = q_rot(q_conj(hold), UP).tolist()
        lean = (-self.righting * starboard, self.righting * ahead, 0.0)
        torque = [0.0, 0.0, 0.0]
        for k, loop in enumerate(self.turn):
            if loop.limit < 1e-9:
                continue
            top, slew = self.rate_max[k], self.turn_slew
            if self.flown[k]:
                target = sticks[k] if active[k] else 0.0
            else:
                target = braking_rate(side * error[k + 1], self.hold_gain, self.turn_slew)
            if k == 2 and yaw_limits is not None:
                top = yaw_limits[0]
                slew = yaw_limits[1] if active[2] else slew
            target = min(max(target, -top), top)
            if self.flown[k]:
                slew = min(slew, abs(target - loop.reference) / self.turn_ease)
            load = loop.act(dt, target, omega[k], slew, self.flown[k], self.starved, lean[k])
            torque[k] = load / loop.limit
        return np.array(torque), hold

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
            target = min(max(-heave, -self.depth_gain * depth), self.depth_gain * max(floor - depth, 0.0))
        hold = min(max(hold, 0.0), floor)
        if not self.climbing:
            top = float(self.v.p.vmax[2])
            target = min(max(braking_rate(hold - depth, self.depth_gain, self.climb_slew), -top), top)
        self.held_depth = hold
        # While holding, the reference carries the noise of the depth sensor. Its derivative is not fed forward.
        load = self.climb.act(dt, target, vertical_speed, self.climb_slew, self.climbing, self.starved)
        return load / self.climb.limit, hold
