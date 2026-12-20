"""Run paired 100 Hz pilot and tether trials. These are simulations, not measured vessel data."""
import argparse
import json
from dataclasses import replace
from functools import partial
from pathlib import Path

import numpy as np

from qysim.flow import AiryWave
from . import station
from .cases import DT, SEED, benchmark_simulator

PWM = 1750
CURRENT_KN = 0.7
WAVE = AiryWave(0.45, 4.0, 75)
LENGTH_M = 13.5
STRINGS = {
    'state': 'Expected a connected, piloted vehicle with depth hold, station lock and a braked drum.',
    'outlet': 'Vessel and actual tether endpoint disagree.',
    'setup': 'Unexpected fairlead configuration.',
    'launch': 'Expected a connected manual launch with free reel and no depth or station hold.',
    'turn': 'Expected a connected, depth-holding turn with station lock and free reel.',
    'samples': 'Expected a complete, finite set of wave observations at the simulator rate.',
    'output': 'Directory for 100 Hz traces and summary.json',
    'fixed': 'Only run the cases available on the pre-vessel simulator.',
}


def launch(depth):
    """Command a two-second manual surge followed by two seconds at neutral in still water."""
    def site():
        return replace(station.scenario(0.), start_pos=(0., 0., depth), tether_length=7.)

    sim = benchmark_simulator(site)
    release = round(2. / DT)
    rows = []
    for tick in range(1, 2 * release + 1):
        if tick in (1, release + 1):
            sim.apply_viewer_rc({'rc_lock': 0, 'keep_depth': 0, 'assist': 0, 'station_lock': False,
                                 'right_ud': PWM if tick == 1 else 1500})
        sim.step()
        if (sim.rc.rc_lock or sim.controller.assist_level or sim.controller.depth_hold is not None
                or sim.rc.station_lock or sim.tether.broken or sim.tether.reel.mode != 'free'):
            raise ValueError(STRINGS['launch'])
        vehicle = sim.vehicle
        # The inclined aft pair on the standard six-thruster vehicle. Sum magnitudes, not signed forces.
        rows.append(dict(time_s=tick * DT, pwm=sim.rc.right_ud, north_m=vehicle.s.pos[0],
                         vn_m_s=vehicle.world_velocity()[0], depth_m=sim.depth, pitch_deg=np.degrees(vehicle.euler[1]),
                         aft_pair_N=sum(abs(vehicle.s.thrust[2:4])), gland_N=sim.tether.tension_rov))
    stats = dict(start_depth_m=depth, aft_pair_100ms_N=rows[round(.1 / DT) - 1]['aft_pair_N'],
                 peak_vn_m_s=max(r['vn_m_s'] for r in rows[:release]), north_2s_m=rows[release - 1]['north_m'],
                 coast_2s_m=rows[-1]['north_m'] - rows[release - 1]['north_m'],
                 max_depth_m=max(r['depth_m'] for r in rows))
    return rows, stats


def braking_turn():
    """Demand a turn while the station controller is braking after full surge."""
    sim = benchmark_simulator(partial(station.scenario, CURRENT_KN))
    release = station.RELEASE
    centre = release + round(1 / DT)
    rows = []
    for tick in range(1, centre + round(3 / DT) + 1):
        if tick in (1, release + 1, centre + 1):
            sim.apply_viewer_rc({'rc_lock': 0, 'keep_depth': 1, 'assist': 0, 'station_lock': True,
                                 'right_ud': 2000 if tick == 1 else 1500,
                                 'left_lr': 2000 if tick == release + 1 else 1500})
        sim.step()
        if (sim.rc.rc_lock or sim.controller.assist_level or sim.controller.depth_hold is None
                or not sim.rc.station_lock or sim.tether.broken or sim.tether.reel.mode != 'free'):
            raise ValueError(STRINGS['turn'])
        north, east, depth = sim.vehicle.s.pos
        rows.append(dict(time_s=tick * DT, surge_pwm=sim.rc.right_ud, yaw_pwm=sim.rc.left_lr,
                         north_m=north, east_m=east, depth_m=depth, yaw_deg=np.degrees(sim.yaw),
                         station=sim.controller.station.status, dvl=sim.sensors.frame.dvl_status,
                         power_limited=int(sim.power.limited), gland_N=sim.tether.tension_rov))
    xy = np.array([(r['north_m'], r['east_m']) for r in rows])
    drift = np.linalg.norm(xy[release:] - xy[release - 1], axis=1)
    yaw = np.unwrap([r['yaw_deg'] for r in rows], period=360.)
    stats = dict(yaw_1s_deg=yaw[centre - 1] - yaw[release - 1], peak_drift_m=max(drift), drift_4s_m=drift[-1],
                 limited_s=sum(r['station'] == 'limited' for r in rows[release:]) * DT,
                 dvl_locked_s=sum(r['dvl'] == 'locked' for r in rows[release:]) * DT,
                 power_limited_s=sum(r['power_limited'] for r in rows[release:]) * DT)
    return rows, stats


def wave_scenario():
    """Same water and length in both runs. Only the upper boundary changes."""
    scenario = station.scenario(CURRENT_KN)
    scenario.current.wave = WAVE
    scenario.tether_length = LENGTH_M
    scenario.tether = {'reel_mode': 'hold'}
    return scenario


def wave_trial(moving):
    # A pinned scenario defaults to a fixed outlet, including on the pre-vessel engine.
    options = {'support_vessel': True} if moving else {}
    sim = benchmark_simulator(wave_scenario, **options)
    vessel = getattr(sim, 'vessel', None)
    if (vessel is not None) != moving:
        raise ValueError(STRINGS['setup'])
    rows = []
    for tick in range(1, station.RELEASE + station.AFTER + 1):
        if tick in (1, station.RELEASE + 1):
            sim.apply_viewer_rc({'rc_lock': 0, 'keep_depth': 1, 'assist': 0, 'station_lock': True,
                                 'right_ud': PWM if tick == 1 else 1500})
        # The boat uses the previous tick's mean cable force for this displacement.
        if moving:
            applied_force = sim.tether.force_on_spool.copy()
        sim.step()
        cable = sim.tether
        if (sim.rc.rc_lock or sim.controller.assist_level or sim.controller.depth_hold is None
                or not sim.rc.station_lock or cable.reel.mode != 'hold' or cable.broken):
            raise ValueError(STRINGS['state'])
        north, east, down = sim.vehicle.s.pos
        x, y, z = cable.x[0]
        row = dict(time_s=tick * DT, pwm=sim.rc.right_ud, north_m=north, east_m=east, down_m=down,
                   station=sim.controller.station.status, dvl=sim.sensors.frame.dvl_status,
                   length_m=cable.length, gland_N=cable.tension_rov, spool_N=cable.tension_spool,
                   outlet_north_m=x, outlet_east_m=y, outlet_down_m=z, line_to_boat_W=0.)
        if moving:
            if not np.allclose(cable.x[0], vessel.spool, rtol=0, atol=1e-8):
                raise ValueError(STRINGS['outlet'])
            pose = vessel.as_dict()
            row.update(hull_north_m=vessel.pos[0], hull_east_m=vessel.pos[1], hull_down_m=vessel.pos[2],
                       heading_deg=pose['heading_deg'], roll_deg=pose['roll_deg'], pitch_deg=pose['pitch_deg'],
                       line_to_boat_W=float(applied_force @ vessel.spool_velocity))
        rows.append(row)
    return rows


def wave_metrics(rows):
    """Separate whole-run loads from the last two wave periods after releasing the stick."""
    if len(rows) != station.RELEASE + station.AFTER:
        raise ValueError(STRINGS['samples'])
    data = {key: np.array([row[key] for row in rows]) for key in rows[0] if key not in ('station', 'dvl')}
    if (not all(np.isfinite(x).all() for x in data.values())
            or not np.array_equal(data['time_s'], np.arange(1, len(rows) + 1) * DT)):
        raise ValueError(STRINGS['samples'])
    tail = slice(-round(2 * WAVE.period_s / DT), None)
    xy = np.column_stack((data['north_m'], data['east_m']))
    delta = xy[tail] - xy[station.RELEASE - 1]
    metrics = dict(gland_peak_N=max(data['gland_N']), spool_peak_N=max(data['spool_N']),
                   outlet_down_pp_m=np.ptp(data['outlet_down_m'][tail]),
                   gland_pp_N=np.ptp(data['gland_N'][tail]), depth_pp_m=np.ptp(data['down_m'][tail]),
                   drift_rms_m=np.sqrt(np.mean(np.sum(delta ** 2, axis=1))),
                   line_to_boat_J=np.sum(data['line_to_boat_W'][tail]) * DT,
                   limited_s=sum(row['station'] == 'limited' for row in rows[tail]) * DT,
                   dvl_locked_s=sum(row['dvl'] == 'locked' for row in rows[tail]) * DT)
    if 'hull_down_m' in data:
        metrics.update(hull_down_pp_m=np.ptp(data['hull_down_m'][tail]),
                       yaw_pp_deg=np.ptp(np.unwrap(data['heading_deg'][tail], period=360.)),
                       roll_pp_deg=np.ptp(data['roll_deg'][tail]), pitch_pp_deg=np.ptp(data['pitch_deg'][tail]))
    return metrics


def run(out, fixed_only=False):
    out.mkdir(parents=True, exist_ok=True)
    summary = dict(seed=SEED, dt_s=DT, pwm=PWM, east_kn=CURRENT_KN, wave=vars(WAVE), braked_length_m=LENGTH_M)
    for name, depth in [('surface', 0.), ('submerged', 2.)]:
        rows, summary[name] = launch(depth)
        station.write_table(out / f'{name}.csv', rows)
    for name, current, locked in [('still', 0., False), ('cross', CURRENT_KN, False), ('hold', CURRENT_KN, True)]:
        rows = station.trial(current, PWM, locked)
        stats = station.summarize(rows)
        summary[name] = {k: stats[k] for k in ('release_m_s', 'drift_2s_m', 'drift_10s_m', 'depth_peak_m', 'holding_s')}
        station.write_table(out / f'{name}.csv', rows)
    rows, summary['turn'] = braking_turn()
    station.write_table(out / 'turn.csv', rows)
    for name, moving in [('fixed', False), ('vessel', True)]:
        if moving and fixed_only:
            continue
        rows = wave_trial(moving)
        summary[name] = wave_metrics(rows)
        station.write_table(out / f'{name}.csv', rows)
    report = json.dumps(summary, indent=2, allow_nan=False)
    (out / 'summary.json').write_text(report + '\n', encoding='utf-8')
    print(report)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, default=Path('output/sea_trials'), help=STRINGS['output'])
    parser.add_argument('--fixed-only', action='store_true', help=STRINGS['fixed'])
    args = parser.parse_args()
    run(args.out, args.fixed_only)


if __name__ == '__main__':
    main()
