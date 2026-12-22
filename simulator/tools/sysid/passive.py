"""Read-only SDK telemetry capture. Inject two bound reads from an already connected session."""

import json
import math
import time


def switch_state(status):
    """Unknown or unavailable switches stay unknown. Keep the original response separately."""
    switches = status.get('RC_Switch_Status') if isinstance(status, dict) and status.get('status') == 'ok' else None
    if not isinstance(switches, dict):
        switches = {}
    mode = switches.get('Rov_Ctrl_Mode')
    lock = switches.get('RC_Lock')
    depth = switches.get('Depth_Keeping')
    return {
        'mode': mode if mode in ('A', 'S', 'C') else None,
        'locked': lock == 'lock' if lock in ('lock', 'unlock') else None,
        'keep_depth': depth == 'ON' if depth in ('ON', 'OFF') else None,
    }


def _finite(value):
    """Copy a reply with NaN and infinity replaced by None, which strict JSON can store."""
    if isinstance(value, dict):
        return {key: _finite(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_finite(item) for item in value]
    if isinstance(value, float) and not math.isfinite(value):
        return None
    return value


def _observe(read, clock):
    sent = clock()
    error = None
    try:
        raw = read()
    except (OSError, ValueError) as exc:
        raw = None
        error = type(exc).__name__
    received = clock()
    timing = {'request_s': sent, 'response_s': received, 'error': error}
    clean = _finite(raw)
    if clean != raw:
        timing['nonfinite'] = True
    return clean, timing


def record(read_status, read_data, output, *, source, seconds, period_s=0.1, clock=time.monotonic, wait=time.sleep):
    """Write timestamped JSONL without claiming control, supplying commands, or inferring their targets.

    Both callables take no arguments. read_data should request only the rov and dvl groups.
    clock returns monotonic seconds. A slow call skips missed polls instead of replaying them in a burst.
    """
    if not isinstance(source, str) or not source.strip():
        raise ValueError('Identify the source of these readings.')
    if not all(math.isfinite(value) and value > 0 for value in (seconds, period_s)):
        raise ValueError('Duration and period must be finite and positive.')
    start = clock()
    due = start
    count = 0
    while due - start < seconds:
        now = clock()
        if now < due:
            wait(due - now)
        if clock() - start >= seconds:
            break
        status, status_times = _observe(read_status, clock)
        data, data_times = _observe(read_data, clock)
        row = {
            'source': source,
            'time_s': data_times['response_s'] - start,
            'timing': {'origin_s': start, 'status': status_times, 'get_rov_data': data_times},
            'status': status,
            'get_rov_data': data,
            'state': switch_state(status),
        }
        print(json.dumps(row, ensure_ascii=False, allow_nan=False), file=output, flush=True)
        count += 1
        due = max(due + period_s, clock())
    return count
