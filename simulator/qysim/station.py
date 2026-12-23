"""Optional local horizontal station keeping for a thrust-commanded inspection vehicle."""
import numpy as np

from .physics import q_conj, q_rot

# Provisional feedback gains, not measured firmware constants. Work in relative horizontal NED
# coordinates so a heading change or a vertical inspection pass never moves the release point.
POSITION_GAIN = 3.6  # 1/s²
DAMPING = 3.8       # 1/s
INTEGRAL_GAIN = 1.1  # 1/s³
MAX_BIAS = 1.5      # m/s² of disturbance compensation per axis
# Missed echoes are not a lost fix. While the sensor calls the gap "coasting" (at most dvl_coast_s), the release point and
# the learned push against a steady stream are kept, and feedback waits for the next echo. If the estimate moved further
# than this in the meantime, the old point is stale and a new one is taken. [assumption] No maker publishes the rule.
RESUME_DISTANCE = 0.5  # m


def allocate_limited_station(vehicle, force, torque, demand, low=-1.0, high=1.0):
    """Fit horizontal braking into the motor headroom left by the pilot and stabilisers.

    ``low`` and ``high`` are the force fractions at which the motors run out.
    """
    primary = np.clip(np.concatenate([force, torque]), -1.5, 1.5)
    motors = vehicle.allocate(primary)
    correction = (demand - force) * vehicle.authority[:3]
    delta = vehicle.B_pinv[:, :3] @ correction / vehicle.p.thruster_max
    # Each motor bounds the common fraction f by low <= motors[i] + f * delta[i] <= high.
    # A motor driven towards zero may reverse and use the full opposite range.
    headroom = np.maximum(np.where(delta < 0.0, motors - low, high - motors), 0.0)
    # Ignore pseudoinverse round-off on motors perpendicular to the requested force.
    magnitude = np.abs(delta)
    ratios = np.divide(headroom, magnitude, out=np.ones_like(delta), where=magnitude > 1e-12)
    return np.clip(motors + min(1.0, float(np.min(ratios))) * delta, low, high)


def body_demand(vehicle, q, acceleration):
    """Normalised body force for a horizontal acceleration in world axes."""
    mass = float(np.mean(vehicle.M[:2]))
    body = q_rot(q_conj(q), np.array([mass * acceleration[0], mass * acceleration[1], 0.0]))
    authority = vehicle.authority[:3]
    return np.divide(body, authority, out=np.zeros(3), where=authority > 1e-9)


class StationLock:
    def __init__(self):
        self.bias = np.zeros(2)
        self.reset()

    def reset(self, status="off"):
        self.status = status
        self.target = None
        self.kept = None        # release point carried through a gap of the bottom lock
        self.last_fix = None    # estimated position at the last echo
        self.bias.fill(0)

    def ride_gap(self):
        """No echo right now. A coasting velocity is a stale sample, so there is nothing to steer on."""
        if self.target is not None:
            self.kept = self.target
        self.target = None
        self.status = "waiting"

    def take_target(self, position):
        """The kept release point if the gap was short, else the place where the vehicle is now."""
        moved = np.inf if self.kept is None else float(np.linalg.norm(position - self.last_fix))
        if moved <= RESUME_DISTANCE:
            self.target = self.kept
        else:
            self.target = position.copy()
            self.bias.fill(0)
        self.kept = None

    def act(self, dt, vehicle, measured, valid, command, force, torque):
        """Return the requested body force. Actual motion still depends on allocation and available power."""
        fresh = measured is None or measured.dvl_status == "locked"
        piloted = bool(command["surge"] or command["sway"])
        if not valid or (piloted and not fresh):
            self.reset("waiting" if valid else "lost")
            return force
        if piloted:
            self.reset("pilot")
            return force
        q = vehicle.s.q if measured is None else measured.q
        if not fresh:
            self.ride_gap()
            return force + body_demand(vehicle, q, self.bias)
        position = vehicle.s.pos if measured is None else measured.pos
        velocity = vehicle.world_velocity() if measured is None else measured.vel_world
        if not (np.isfinite(position[:2]).all() and np.isfinite(velocity[:2]).all()):
            self.reset("lost")
            return force
        if self.target is None:
            self.take_target(position[:2])
        self.last_fix = position[:2].copy()
        error = self.target - position[:2]
        acceleration = POSITION_GAIN * error - DAMPING * velocity[:2] + self.bias
        demand = force + body_demand(vehicle, q, acceleration)
        motors = vehicle.B_pinv @ (np.concatenate([demand, torque]) * vehicle.authority)
        limited = np.max(np.abs(motors)) > vehicle.p.thruster_max
        self.status = "limited" if limited else "holding"
        if not limited:
            self.bias = np.clip(self.bias + INTEGRAL_GAIN * error * dt, -MAX_BIAS, MAX_BIAS)
        return demand
