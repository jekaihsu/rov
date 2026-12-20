"""Convert timestamped SDK controller logs or calibrated side-view annotations to analysis CSV."""
import argparse
import json
from pathlib import Path

import numpy as np

from .core import AXES, numeric, read_csv, time_check
from .passive import switch_state
from .synthetic import write_csv

STRINGS = {
    'targets': 'Passive capture requires a synchronized setpoint log with no manual input.',
    'sdk': 'Invalid telemetry, targets or hold state. Cannot compare controller response.',
    'scale': 'Scale must be positive and constant within each fixed-camera run.',
    'axis': 'Unsupported axis.',
}


def _measured_targets(record, lookup, previous):
    if lookup is None:
        raise ValueError(STRINGS['targets'])
    timing = record['timing']
    status = timing['status']
    data = timing['get_rov_data']
    origin = timing['origin_s']
    start = status['request_s']
    end = data['response_s']
    if not origin <= start <= status['response_s'] <= data['request_s'] <= end:
        raise ValueError(STRINGS['sdk'])
    if previous and (origin != previous['origin_s'] or start < previous['get_rov_data']['response_s']):
        raise ValueError(STRINGS['sdk'])
    if status['error'] or data['error'] or switch_state(record['status']) != record['state']:
        raise ValueError(STRINGS['sdk'])
    if not np.isclose(record['time_s'], end-origin, rtol=0, atol=1e-8):
        raise ValueError(STRINGS['sdk'])
    return _command_window(lookup, start, end)


def _command_window(lookup, start, end):
    target = lookup(start, end)
    if not isinstance(target, dict) or target.get('manual_input') is not False:
        raise ValueError(STRINGS['targets'])
    if not isinstance(target.get('source'), str) or not target['source'].strip():
        raise ValueError(STRINGS['targets'])
    if any(target.get(key) is None or isinstance(target[key], bool) for key in ('depth_m', 'yaw_deg')):
        raise ValueError(STRINGS['targets'])
    return target


def telemetry_control(path, *, target_lookup=None):
    """For passive logs, verify independent commands during reads and throughout replay."""
    rows = []
    responses = []
    previous = None
    for line in Path(path).read_text(encoding='utf-8').splitlines():
        record = json.loads(line)
        try:
            response = record['get_rov_data']
            state = record['state']
            if response['status'] != 'ok' or state['mode'] != 'A':
                raise ValueError(STRINGS['sdk'])
            if state['locked'] is not False or state['keep_depth'] is not True:
                raise ValueError(STRINGS['sdk'])
            rov = response['data']['rov']
            if rows and ('timing' in record) != (previous is not None):
                raise ValueError(STRINGS['sdk'])
            if 'timing' in record:
                targets = _measured_targets(record, target_lookup, previous)
                previous = record['timing']
                responses.append(previous['get_rov_data']['response_s'])
            else:
                targets = record['targets']
            row = {'time_s': record['time_s'], 'depth_m': rov['depth'], 'yaw_deg': rov['yaw'],
                   'depth_target_m': targets['depth_m'], 'yaw_target_deg': targets['yaw_deg']}
            if any(value is None or isinstance(value, bool) for value in row.values()):
                raise ValueError(STRINGS['sdk'])
            rows.append(row)
        except (KeyError, TypeError) as exc:
            raise ValueError(STRINGS['sdk']) from exc
    time, *_ = numeric(rows, ('time_s', 'depth_m', 'yaw_deg', 'depth_target_m', 'yaw_target_deg'))
    time_check(time)
    # controller_replay holds each sample's command until the next navigation reply.
    for row, start, end in zip(rows, responses, responses[1:]):
        held = _command_window(target_lookup, start, end)
        if held['depth_m'] != row['depth_target_m'] or held['yaw_deg'] != row['yaw_target_deg']:
            raise ValueError(STRINGS['targets'])
    return rows


def video_motion(path):
    rows = read_csv(path)
    output = []
    if any(row['axis'] not in AXES for row in rows):
        raise ValueError(STRINGS['axis'])
    for axis in AXES:
        group = [r for r in rows if r['axis'] == axis]
        if not group:
            continue
        time, position, scale_px, scale_m, command = numeric(
            group, ('time_s', 'position_px', 'scale_px', 'scale_m', 'command'))
        time_check(time)
        scale = scale_m/scale_px
        if np.any(scale_px <= 0) or np.any(scale_m <= 0) or not np.allclose(scale, scale[0]):
            raise ValueError(STRINGS['scale'])
        velocity = np.gradient(position*scale, time, edge_order=2)
        for t, v, u in zip(time, velocity, command):
            output.append({'axis': axis, 'time_s': t, 'velocity_m_s': v, 'command': u})
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('kind', choices=('telemetry', 'video'))
    parser.add_argument('source')
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    rows = telemetry_control(args.source) if args.kind == 'telemetry' else video_motion(args.source)
    write_csv(args.output, rows)


if __name__ == '__main__':
    main()
