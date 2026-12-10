"""Scripted pilot for the Chapter 2 work orders: stick commands from the vehicle state, like a pilot on a pad.

Pure Python (no browser). browser_chapter2_smoke.py feeds it window.__viewer.S and turns its stick commands
into a virtual standard gamepad, so every command takes the player's own input path (input layer, RC worker,
server RC packet). Frames: pos = [north, east, depth] m, euler[2] = heading in degrees (0 = north, 90 = east),
vel = body [surge, sway, heave] m/s. Stick axes are in [-1, 1]: surge forward, sway right, heave up, yaw right.
"""
import math

PEN_CENTER = (24.0, 0.0)
# The arm's resting pose (qysim.operations): the tip sits about 1 m ahead and 0.4 m below the vehicle, so a pilot
# taking a fish off the net floor hovers about 0.6 m above it, close enough for take-off thrust to lift the fluff.
STOW_JOINTS = (0, -15, 30, -15)
ARM_BASE = (0.30, -0.12, 0.40)
ARM_LENGTHS = (0.32, 0.30, 0.12)
# Integral "trim" on the hold loops: gain per metre-second and the most stick it may hold.
TRIM_GAIN = 0.12
TRIM_LIMIT = 0.3


def wrap(degrees):
    return (degrees + 540.0) % 360.0 - 180.0


def clamp(value, limit):
    return max(-limit, min(limit, value))


def bearing(source, target):
    return math.degrees(math.atan2(target[1] - source[1], target[0] - source[0])) % 360.0


def horizontal(source, target):
    return math.hypot(target[0] - source[0], target[1] - source[1])


def arm_tip(joints):
    """Body-frame tip of the arm for joint angles in degrees (mirror of qysim.operations.arm_points)."""
    yaw, shoulder, elbow, wrist = (math.radians(value) for value in joints)
    point = list(ARM_BASE)
    angle = shoulder
    for length, bend in zip(ARM_LENGTHS, (0.0, elbow, wrist)):
        angle += bend
        point[0] += length * math.cos(angle) * math.cos(yaw)
        point[1] += length * math.cos(angle) * math.sin(yaw)
        point[2] += length * math.sin(angle)
    return point


def hover_for_tip(target, heading, joints=STOW_JOINTS):
    """Vehicle position that puts the arm tip on target while facing heading."""
    tip = arm_tip(joints)
    h = math.radians(heading)
    north = tip[0] * math.cos(h) - tip[1] * math.sin(h)
    east = tip[0] * math.sin(h) + tip[1] * math.cos(h)
    return [target[0] - north, target[1] - east, target[2] - tip[2]]


def ring_point(angle_deg, radius, depth, center=PEN_CENTER):
    a = math.radians(angle_deg)
    return [center[0] + radius * math.cos(a), center[1] + radius * math.sin(a), depth]


def steer(state, goal):
    """Stick command toward goal = {point, heading?, speed?, near?}. Returns {surge, sway, heave, yaw}.

    Far away the pilot faces the target and flies forward while sway cancels drift; close in it turns to the
    goal heading and holds position with surge and sway (a PD loop on the position error in the body frame).
    """
    pos = state['pos']
    heading = float(state['euler'][2])
    vel = state.get('vel') or [0.0, 0.0, 0.0]
    point = goal['point']
    speed = goal.get('speed', 0.45)
    near = goal.get('near', 3.0)
    gap = horizontal(pos, point)
    face = goal.get('heading')
    if gap > near or face is None:
        face = bearing(pos, point) if gap > 0.6 else (face if face is not None else heading)
    yaw_error = wrap(face - heading)
    yaw = clamp(yaw_error / 35.0, 0.55)
    h = math.radians(heading)
    dn = point[0] - pos[0]
    de = point[1] - pos[1]
    forward = dn * math.cos(h) + de * math.sin(h)
    right = -dn * math.sin(h) + de * math.cos(h)
    dt = settle_clock(state, goal)
    up = pos[2] - point[2]
    if abs(up) < 1.0:
        goal['_iz'] = clamp(goal.get('_iz', 0.0) + TRIM_GAIN * up * dt, TRIM_LIMIT)
    if gap > near:
        align = max(0.0, math.cos(math.radians(min(90.0, abs(yaw_error)))))
        surge = speed * align ** 3 - 0.5 * min(0.0, vel[0])
        sway = clamp(0.35 * right - 0.9 * vel[1], 0.45)
    else:
        # The trim terms learn the steady push (current, buoyancy) a pilot holds against without thinking.
        if gap < 1.5:
            goal['_in'] = clamp(goal.get('_in', 0.0) + TRIM_GAIN * dn * dt, TRIM_LIMIT)
            goal['_ie'] = clamp(goal.get('_ie', 0.0) + TRIM_GAIN * de * dt, TRIM_LIMIT)
        trim_n = goal.get('_in', 0.0)
        trim_e = goal.get('_ie', 0.0)
        trim_forward = trim_n * math.cos(h) + trim_e * math.sin(h)
        trim_right = -trim_n * math.sin(h) + trim_e * math.cos(h)
        surge = clamp(0.32 * forward - 1.0 * vel[0] + trim_forward, speed)
        sway = clamp(0.32 * right - 1.0 * vel[1] + trim_right, speed)
    heave = clamp(0.45 * up + 0.9 * vel[2] + goal.get('_iz', 0.0), 0.6)
    return {'surge': clamp(surge, 1.0), 'sway': sway, 'heave': heave, 'yaw': yaw}


def settle_clock(state, goal):
    """Seconds since the goal last saw a state (0 on the first one); kept on the goal like the trim terms."""
    now = state.get('t')
    if now is None:
        return 0.0
    last = goal.get('_t')
    goal['_t'] = now
    if last is None:
        return 0.0
    return max(0.0, min(0.5, now - last))


def arrived(state, goal, tolerance=None, depth_tolerance=0.6, heading_tolerance=12.0, still=None):
    pos = state['pos']
    tolerance = goal.get('tol', 1.0) if tolerance is None else tolerance
    if horizontal(pos, goal['point']) > tolerance or abs(pos[2] - goal['point'][2]) > depth_tolerance:
        return False
    if goal.get('heading') is not None and abs(wrap(goal['heading'] - state['euler'][2])) > heading_tolerance:
        return False
    if still is not None and math.hypot(*state.get('vel', [0, 0, 0])) > still:
        return False
    return True


def lap_angles(start, end, step=10):
    """Angles from start to end (degrees, either direction) in steps."""
    direction = 1 if end >= start else -1
    values = list(range(int(start), int(end), direction * step))
    values.append(int(end))
    return values


def deck_trim_plan(trim):
    """Ballast a pilot fits from the deck trim card (state.procedure.trim): the published keel trim in sea water
    with nothing extra bolted on, otherwise the foam-and-lead block. The gear list always names the gripper, so a
    row only counts when it is fitted or extra; a block in sea water on a bare vehicle is fresh-water foam."""
    trim = trim or {}
    added = any(row.get('state') in ('fitted', 'extra') for row in trim.get('gear') or ())
    if trim.get('water', 'salt') != 'salt' or added:
        return 'block'
    return 'keel'
