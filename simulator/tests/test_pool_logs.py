"""Loader and measuring tools for the public pool recording, checked on synthetic motion with a known answer."""
import csv
import tempfile
import unittest
from pathlib import Path

import numpy as np

from tools.pool_logs import cable, dataset, handling, replay

CLOCK_OFFSET_S = 0.42       # the autopilot's clock reads this much more than the capture clock
SURFACE_Z = 8.0
DURATION_S = 16.0
HALF_PLATE_M = 0.15


def write(path, header, rows):
    with path.open("w", newline="", encoding="utf-8") as sink:
        writer = csv.writer(sink)
        writer.writerow(header)
        writer.writerows(rows)


def heading(time):
    """Clockwise seen from above, radians."""
    return 0.5 * np.sin(1.3 * time) + 0.2 * np.sin(2.9 * time)


def capture_position(time):
    """Capture frame (z up): 0.4 m/s along capture x at constant height."""
    return np.stack([0.4 * time, np.full_like(time, 1.0), np.full_like(time, 6.0)], axis=1)


def synthetic_run(folder):
    """A level vehicle drives north and swings its nose; the files imitate the published layout."""
    folder.mkdir(parents=True)
    fast = np.arange(0.0, DURATION_S, 1 / 250)
    centre = capture_position(fast)
    yaw = heading(fast)
    # Capture y points to port of a vehicle that heads along x, so a clockwise turn is negative there.
    ahead = np.stack([np.cos(yaw), -np.sin(yaw), 0 * yaw], axis=1) * HALF_PLATE_M
    right = np.stack([-np.sin(yaw), -np.cos(yaw), 0 * yaw], axis=1) * HALF_PLATE_M
    corners = {"front_left": ahead - right, "front_right": ahead + right, "origin": -ahead - right,
               "back_right": right - ahead}
    table = [fast]
    header = ["time"]
    for name in dataset.CORNERS:
        table.append(centre + corners[name])
        header += [f"rov_{name}_{axis}" for axis in "xyz"]
    rows = np.column_stack(table).round(6).astype(object)
    rows[1000:1010, 1:] = ""                                   # a dropout short enough to bridge
    write(folder / "qtm_rov.csv", header, rows)
    write(folder / "pose.csv", ["time", "pos_x", "pos_y", "pos_z"], np.column_stack([fast, centre]).round(6))

    slow = np.arange(0.0, DURATION_S, 0.1)
    clock = slow + CLOCK_OFFSET_S
    still = np.zeros_like(slow)
    write(folder / "attitude.csv", ["time", "roll", "pitch", "yaw"],
          np.column_stack([clock, still, still, heading(slow)]))
    channels = [f"channel{k}" for k in range(1, 7)]
    stick = np.full((len(slow), 6), 1500.0)
    stick[slow >= 8.0, 4] = 1700.0
    write(folder / "rc-in.csv", ["time", *channels], np.column_stack([clock, stick]))
    write(folder / "rc-out.csv", ["time", *channels], np.column_stack([clock, stick]))
    write(folder / "battery.csv", ["time", "voltages_01"], np.column_stack([clock, still + 15.0]))
    pressure = dataset.SURFACE_PRESSURE + dataset.WATER_DENSITY * dataset.GRAVITY * (SURFACE_Z - 6.0)
    write(folder / "pressure2.csv", ["time", "press_abs"], np.column_stack([clock, still + pressure]))
    write(folder / "tension.csv", ["time", "horizontal", "vertical"],
          np.column_stack([fast, 0 * fast + 3, 0 * fast + 4]))
    write(folder / "qtm_tether.csv", ["time", "m05_x", "m05_y", "m05_z"], np.column_stack([fast, centre + [0, 0, 0.5]]))


class PoolLogTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        path = Path(cls.folder.name) / "unlimited cable" / "circle"
        synthetic_run(path)
        cls.run_folder = path
        cls.run_data = dataset.clean_run(path)

    @classmethod
    def tearDownClass(cls):
        cls.folder.cleanup()

    def test_clock_offset_is_recovered_from_the_yaw_rate(self):
        self.assertAlmostEqual(float(self.run_data["autopilot_lag"]), CLOCK_OFFSET_S, delta=0.03)
        self.assertGreater(float(self.run_data["autopilot_lag_score"]), 0.99)

    def test_stick_is_on_the_capture_clock(self):
        moved = self.run_data["time"][self.run_data["stick"][:, 4] > 1600][0]
        self.assertAlmostEqual(moved, 8.0, delta=0.05)

    def test_frames_are_ned_and_frd(self):
        run = self.run_data
        np.testing.assert_allclose(run["position"][100], [0.4 * run["time"][100], -1.0, SURFACE_Z - 6.0], atol=0.02)
        np.testing.assert_allclose(run["velocity"][100], [0.4, 0, 0], atol=0.01)
        yaw = heading(run["time"])
        np.testing.assert_allclose(run["euler"][100:-100, 2], yaw[100:-100], atol=0.03)
        np.testing.assert_allclose(run["body_velocity"][100:-100, 1], -0.4 * np.sin(yaw[100:-100]), atol=0.02)
        self.assertGreater(np.corrcoef(run["body_rate"][50:-50, 2], np.gradient(yaw)[50:-50])[0, 1], 0.99)

    def test_cable_is_reported_from_the_vehicle_end(self):
        self.assertEqual(self.run_data["tether_arclength"].tolist(), [0.5])
        self.assertAlmostEqual(self.run_data["tether_nodes"][100, 0, 2], SURFACE_Z - 6.5, delta=0.02)
        self.assertAlmostEqual(float(np.median(self.run_data["tension_vertical"])), 4.0)

    def test_a_slack_run_has_no_tension_clock(self):
        self.assertEqual((float(self.run_data["tension_lag"]), float(self.run_data["tension_lag_score"])), (0.0, 0.0))

    def test_tension_clock_is_found_from_the_jerks(self):
        time = np.arange(0.0, 60.0, 0.02)
        jerk_times = np.cumsum(np.random.default_rng(3).uniform(1.5, 3.5, 20))
        pulled_back = sum(np.exp(-((time - at) / 0.12) ** 2) for at in jerk_times)
        tension = 40 * sum(np.exp(-((time - at - 0.7) / 0.05) ** 2) for at in jerk_times)
        lag, score = dataset.tension_clock(time, pulled_back, time, tension)
        self.assertAlmostEqual(lag, 0.7, delta=0.03)
        self.assertGreater(score, 4.0)

    def test_runs_are_named_after_their_folder(self):
        runs = dataset.find_runs(self.folder.name)
        self.assertEqual([dataset.run_name(path) for path in runs], ["free_circle"])


def coasting_run(tau=0.8, speed=0.6):
    """Half stick for 5 s, then released: the speed fades exponentially while the depth and heading stay put."""
    time = np.arange(0.0, 12.0, 1 / handling.RATE)
    released = np.maximum(time - 5.0, 0.0)
    velocity = np.zeros((len(time), 3))
    velocity[:, 0] = np.where(time < 5.0, speed, speed * np.exp(-released / tau))
    stick = np.full((len(time), 6), 1500.0)
    stick[time < 5.0, handling.STICK["surge"]] = 1700.0
    nothing = np.zeros(len(time))
    return {"time": time, "stick": stick, "command": (stick - 1500) / 400, "pull": nothing, "tension_time": time,
            "tension_horizontal": nothing, "tension_vertical": nothing, "body_velocity": velocity,
            "body_rate": np.zeros((len(time), 3)), "euler": np.zeros((len(time), 3)),
            "position": np.zeros((len(time), 3))}


class HandlingTest(unittest.TestCase):
    def test_coast_reads_a_known_decay(self):
        result = handling.coast([coasting_run()], "surge", 0)
        self.assertEqual(result["speed_at_release_m_s"]["events"], 1)
        self.assertAlmostEqual(result["time_to_37pct_s"]["median"], 0.8, delta=0.04)
        self.assertAlmostEqual(result["distance_2s_m"]["median"], 0.6 * 0.8 * (1 - np.exp(-2 / 0.8)), delta=0.02)

    def test_band_rms_puts_a_sine_in_its_band(self):
        time = np.arange(0.0, 20.0, 1 / handling.RATE)
        slow, fast = handling.band_rms(2.0 * np.sin(2 * np.pi * 1.5 * time) + 0.3 * time)
        self.assertAlmostEqual(fast, np.sqrt(2.0), delta=0.05)
        self.assertLess(slow, 0.05)

    def test_replay_keeps_the_thumb_travel_and_its_direction(self):
        stick = np.zeros(6)
        stick[handling.STICK["surge"]] = 0.5
        stick[handling.STICK["heave"]] = -0.25
        values = replay.packet(stick)
        self.assertEqual((values["right_ud"], values["left_wave"], values["left_lr"]), (1750, 1375, 1500))
        self.assertEqual((values["keep_depth"], values["assist"]), (1, 0))


UNDER_WATER = (3.0, 8.0, 2.0)       # a pulley that keeps the whole cable in the water, where it floats


def taut_run(length=6.0, pull=20.0, seconds=8.0):
    """The vehicle keeps still on a straight cable that pulls with ``pull`` newtons; markers every metre."""
    time = np.arange(0.0, seconds, 1 / dataset.RATE)
    places = np.arange(0.5, 4.0, 1.0)
    pulley = np.array(UNDER_WATER)
    towards = np.array([-0.6, -0.8, 0.0])
    end = pulley + length * towards
    nodes = end - (places - places[0])[:, None] * towards
    count = len(time)
    # The meter's geometry backwards: a horizontal cable turns down over the pulley.
    half = 0.8
    reaction = 2.0 * pull * np.sin(half)
    angle = half - cable.SENSOR_ANGLE
    return {"time": time, "position": np.tile(end + [0.0, 0.0, 0.3], (count, 1)),
            "rotation": np.tile(np.eye(3), (count, 1, 1)), "tether_nodes": np.tile(nodes, (count, 1, 1)),
            "tether_arclength": places, "tension_time": time, "tension_lag": np.array(0.0),
            "tension_horizontal": np.full(count, reaction * np.cos(angle)),
            "tension_vertical": np.full(count, reaction * np.sin(angle))}


class CableOnTheRecordedPathTest(unittest.TestCase):
    def test_a_taut_cable_gets_its_length_shape_and_pull_back(self):
        run = taut_run()
        np.testing.assert_allclose(cable.measured_tension(run), 20.0, rtol=1e-6)
        length = cable.taut_length(run, UNDER_WATER)
        self.assertAlmostEqual(length * (1.0 + 20.0 / cable.pool_cable().ea), 6.0, delta=1e-3)
        clock, shape, tension = cable.drive(run, length, UNDER_WATER)
        self.assertEqual(len(clock), len(tension))
        self.assertLess(float(np.linalg.norm(shape[-1] - run["tether_nodes"][-1], axis=1).max()), 0.01)
        self.assertAlmostEqual(float(tension[-1]), 20.0, delta=2.0)

    def test_gaps_of_the_end_marker_are_bridged_but_not_counted(self):
        run = taut_run()
        run["tether_nodes"][100:150, 0] = np.nan
        path, counted = cable.cable_end(run)
        self.assertTrue(np.isfinite(path).all())
        self.assertTrue(counted[:100].all())
        self.assertFalse(counted[110:200].any())
        self.assertTrue(counted[230:].all())

    def test_swapped_markers_are_dropped(self):
        run = taut_run()
        nodes = run["tether_nodes"][:1].copy()
        nodes[0, 2] += [0.0, 0.0, 2.5]
        kept = np.isfinite(cable.plausible(nodes, run["tether_arclength"])[0, :, 0])
        self.assertEqual(kept.tolist(), [True, True, False, True])

    def test_stops_are_separate_peaks(self):
        time = np.arange(0.0, 10.0, 0.02)
        bumps = ((2.0, 30.0), (2.2, 20.0), (5.0, 25.0), (8.0, 5.0))         # a bounce and a weak one do not count
        tension = sum(size * np.exp(-((time - at) / 0.05) ** 2) for at, size in bumps)
        np.testing.assert_allclose(cable.taut_stops(time, tension), [2.0, 5.0], atol=0.02)


if __name__ == "__main__":
    unittest.main()
