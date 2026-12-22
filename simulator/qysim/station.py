"""Optional local horizontal station keeping for a thrust-commanded inspection vehicle."""
import numpy as np

from .physics import q_conj, q_rot

# Provisional feedback gains, not measured firmware constants. Work in relative horizontal NED
# coordinates so a heading change or a vertical inspection pass never moves the release point.
POSITION_GAIN = 3.6  # 1/s²
DAMPING = 3.8       # 1/s
INTEGRAL_GAIN = 1.1  # 1/s³
MAX_BIAS = 1.5      # m/s² of disturbance compensation per axis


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


class StationLock:
    def __init__(self):
        self.bias = np.zeros(2)
        self.reset()

    def reset(self, status="off"):
        self.status = status
        self.target = None
        self.bias.fill(0)

    def act(self, dt, vehicle, measured, valid, command, force, torque):
        """Return the requested body force. Actual motion still depends on allocation and available power."""
        fresh = measured is None or measured.dvl_status == "locked"
        if not valid or not fresh:
            # A coasting velocity is a stale sample. Do not fight the last known current or chase an old fix.
            self.reset("waiting" if valid else "lost")
            return force
        if command["surge"] or command["sway"]:
            self.reset("pilot")
            return force
        position = vehicle.s.pos if measured is None else measured.pos
        velocity = vehicle.world_velocity() if measured is None else measured.vel_world
        q = vehicle.s.q if measured is None else measured.q
        if not (np.isfinite(position[:2]).all() and np.isfinite(velocity[:2]).all()):
            self.reset("lost")
            return force
        if self.target is None:
            self.target = position[:2].copy()
        error = self.target - position[:2]
        acceleration = POSITION_GAIN * error - DAMPING * velocity[:2] + self.bias
        mass = float(np.mean(vehicle.M[:2]))
        world = np.array([mass * acceleration[0], mass * acceleration[1], 0.0])
        body = q_rot(q_conj(q), world)
        authority = vehicle.authority[:3]
        demand = force + np.divide(body, authority, out=np.zeros(3), where=authority > 1e-9)
        motors = vehicle.B_pinv @ (np.concatenate([demand, torque]) * vehicle.authority)
        limited = np.max(np.abs(motors)) > vehicle.p.thruster_max
        self.status = "limited" if limited else "holding"
        if not limited:
            self.bias = np.clip(self.bias + INTEGRAL_GAIN * error * dt, -MAX_BIAS, MAX_BIAS)
        return demand
