"""Irregular sea (qysim/sea.py) against linear wave theory and the statistics of a Gaussian sea.

``python -m tests.test_sea --write`` renews the host description that the viewer's test_sea_waves.mjs draws from.
"""
import json
import math
from pathlib import Path
import sys
import unittest

import numpy as np

from qysim import sea, vessel
from qysim.flow import AiryWave, CurrentProfile
from qysim.sea import IrregularSea


DESCRIPTION = Path(__file__).with_name("fixtures") / "sea_waves.json"


def host_description():
    """What clients learn about a regular wave and a sea, and where the host has the surface (m, up)."""
    out = []
    for wave in (AiryWave(0.6, 5.0, 75.0), IrregularSea(0.45, 4.0, 75.0)):
        profile = CurrentProfile(wave=wave)
        profile.reseed(5)
        spots = [[3.0, -7.0], [40.0, 12.0], [-25.0, 60.0]]
        rows = [[t, np.round(-profile.wave.surface_down(spots, t, 32.0), 5).tolist()]
                for t in (0.0, 1.7, 900.0, 3600.0)]
        out.append({"world": {"seabed_depth": 32.0, "current": profile.as_dict(32.0)}, "spots": spots, "rows": rows})
    return out


def heights(wave, seconds, dt=0.25, depth=32.0, spot=(3.0, -2.0)):
    """Surface elevation (m, up) at one spot."""
    return np.array([-wave.surface_down([spot], t, depth)[0] for t in np.arange(0.0, seconds, dt)])


def drift(wave, start, seconds, depth, dt=0.05):
    """Mean velocity (m/s) of a particle that follows the water, by fourth-order Runge-Kutta steps."""
    p = np.array(start, float)

    def flow(x, t):
        return wave.velocity(x[None, :], t, depth)[0]

    for i in range(int(round(seconds / dt))):
        t = i * dt
        a = flow(p, t)
        b = flow(p + 0.5 * dt * a, t + 0.5 * dt)
        c = flow(p + 0.5 * dt * b, t + 0.5 * dt)
        d = flow(p + dt * c, t + dt)
        p = p + dt / 6.0 * (a + 2 * b + 2 * c + d)
    return (p - np.array(start, float)) / seconds


class StatisticsTests(unittest.TestCase):
    def test_height_period_and_direction(self):
        for seed in range(6):
            wave = IrregularSea(1.2, 6.0, 40.0, seed=seed)
            amplitude, omega, _, north, east, _ = wave.components(30.0).T
            with self.subTest(seed=seed):
                self.assertAlmostEqual(4.0 * math.sqrt(0.5 * float(np.sum(amplitude ** 2))), 1.2, places=9)
                # A JONSWAP sea with gamma 2.1 has a mean period of about 0.8 peak periods (m-1 / m0 near 0.88).
                self.assertAlmostEqual(float(np.mean(math.tau / omega)) / 6.0, 0.88, delta=0.04)
                self.assertAlmostEqual(math.degrees(math.atan2(east.sum(), north.sum())), 40.0, delta=12.0)
                spread = math.sqrt(2.0 * (1.0 - math.hypot(north.mean(), east.mean())))
                self.assertTrue(20.0 < math.degrees(spread) < 45.0, math.degrees(spread))

    def test_record_is_gaussian_with_groups_and_single_high_waves(self):
        wave = IrregularSea(1.2, 6.0, 40.0, seed=3)
        record = heights(wave, 3600.0)
        self.assertAlmostEqual(4.0 * record.std(), 1.2, delta=0.1)
        self.assertAlmostEqual(float(np.mean(record ** 4)) / record.var() ** 2, 3.0, delta=0.35)
        ups = np.flatnonzero((record[:-1] < 0.0) & (record[1:] >= 0.0))
        waves = np.array([np.ptp(record[a:b]) for a, b in zip(ups[:-1], ups[1:])])
        # Rayleigh distribution, about 700 waves: the highest is near 1.8 times the significant one.
        self.assertTrue(1.4 < waves.max() / 1.2 < 2.3, waves.max() / 1.2)
        self.assertLess(waves.max(), wave.height_m)
        # Groups: neighbouring waves are alike, which independent heights would not be.
        self.assertGreater(float(np.corrcoef(waves[:-1], waves[1:])[0, 1]), 0.15)

    def test_seed_chooses_the_sea(self):
        spots = np.random.default_rng(1).uniform([-20.0, -20.0, 0.0], [20.0, 20.0, 10.0], (40, 3))
        profile = CurrentProfile(wave=IrregularSea(0.5, 4.0, 75.0))
        other = CurrentProfile(wave=IrregularSea(0.5, 4.0, 75.0))
        profile.reseed(42)
        other.reseed(42)
        np.testing.assert_array_equal(profile.sample_many(spots, 30.0), other.sample_many(spots, 30.0))
        other.reseed(43)
        self.assertGreater(float(np.abs(profile.sample_many(spots, 30.0) - other.sample_many(spots, 30.0)).max()), 0.05)
        self.assertEqual(profile.as_dict()["wave"], {"height_m": 0.5, "period_s": 4.0, "direction_deg": 75.0,
                                                     "irregular": True, "peakedness": 2.1, "seed": 42})

    def test_clients_get_every_wave_of_the_sea(self):
        stored = json.loads(DESCRIPTION.read_text(encoding="utf-8"))
        for old, new in zip(stored, host_description(), strict=True):
            self.assertEqual(old["world"]["current"].keys(), new["world"]["current"].keys())
            for a, b in zip(old["rows"], new["rows"], strict=True):
                np.testing.assert_allclose(a[1], b[1], atol=2e-5)
            np.testing.assert_allclose(old["world"]["current"]["wave"].get("components", 0),
                                       new["world"]["current"]["wave"].get("components", 0), atol=1e-6)

    def test_bad_values_are_rejected(self):
        for bad in ((-0.1, 4.0, 0.0), (0.5, 0.0, 0.0), (0.5, 4.0, math.nan), (0.5, 4.0, 0.0, 0.5)):
            with self.subTest(values=bad), self.assertRaises(ValueError):
                IrregularSea(*bad)


class KinematicsTests(unittest.TestCase):
    def setUp(self):
        self.wave = IrregularSea(0.8, 5.0, 110.0, seed=9)
        self.spots = np.random.default_rng(2).uniform([-30.0, -30.0, 0.5], [30.0, 30.0, 11.0], (200, 3))

    def test_no_water_is_created_and_none_crosses_surface_or_bed(self):
        depth, step = 12.0, 1e-3

        def flow(points, t=20.0):
            return self.wave.velocity(points, t, depth)

        divergence = sum((flow(self.spots + step * axis)[:, k] - flow(self.spots - step * axis)[:, k]) / (2 * step)
                         for k, axis in enumerate(np.eye(3)))
        self.assertLess(float(np.abs(divergence).max()), 0.01)          # speed 0.5 m/s, scale 1 m
        level = self.spots * [1.0, 1.0, 0.0]
        rise = (self.wave.surface_down(level, 20.0 + step, depth) - self.wave.surface_down(level, 20.0 - step, depth))
        np.testing.assert_allclose(flow(level)[:, 2], rise / (2 * step), atol=1e-5)
        self.assertLess(float(np.abs(flow(level + [0.0, 0.0, depth])[:, 2]).max()), 1e-12)

    def test_table_matches_linear_theory_and_numpy(self):
        exact = np.zeros((200, 3))
        for amplitude, omega, k, north, east, start in self.wave.components(12.0):
            phase = k * (north * self.spots[:, 0] + east * self.spots[:, 1]) - omega * 7.0 + start
            above = k * (12.0 - self.spots[:, 2])
            along = amplitude * omega * np.cosh(above) / math.sinh(12.0 * k) * np.cos(phase)
            exact += np.stack([along * north, along * east,
                               -amplitude * omega * np.sinh(above) / math.sinh(12.0 * k) * np.sin(phase)], axis=1)
        reference = self.wave.velocity(self.spots, 7.0, 12.0, compiled=False)
        np.testing.assert_allclose(reference, exact, atol=1e-4)
        np.testing.assert_allclose(self.wave.velocity(self.spots, 7.0, 12.0), reference, atol=1e-12)
        self.assertEqual(float(np.abs(self.wave.velocity([[0.0, 0.0, 400.0]], 1.0)).max()), 0.0)

    def test_normals_are_those_of_the_surface(self):
        down, normals = self.wave.surface_down(self.spots, 3.0, 12.0, with_normals=True)
        np.testing.assert_array_equal(down, self.wave.surface_down(self.spots, 3.0, 12.0))
        step = 1e-4
        for axis in (0, 1):
            move = step * np.eye(3)[axis]
            slope = (self.wave.surface_down(self.spots + move, 3.0, 12.0)
                     - self.wave.surface_down(self.spots - move, 3.0, 12.0)) / (2 * step)
            np.testing.assert_allclose(-normals[:, axis] / normals[:, 2], slope, atol=1e-6)
        level, *slopes = sea.sea_surface_reference(self.spots, self.wave.components(12.0), 3.0)
        np.testing.assert_allclose(down, level, atol=1e-12)
        np.testing.assert_allclose(-normals[:, :2] / normals[:, 2:], np.stack(slopes, axis=1), atol=1e-12)
        np.testing.assert_array_equal(self.wave.surface_down(self.spots[:, :2], 3.0, 12.0), down)


class StokesDriftTests(unittest.TestCase):
    def test_a_float_drifts_at_the_theoretical_rate_in_regular_waves(self):
        wave, depth, z = AiryWave(0.6, 5.0, 0.0), 12.0, 2.0
        amplitude, omega, k = wave.components(depth)[0, :3]
        theory = amplitude ** 2 * omega * k * math.cosh(2 * k * (depth - z)) / (2 * math.sinh(k * depth) ** 2)
        # A quarter wave from the crest the particle is at its mean depth, which the theory refers to.
        measured = drift(wave, (0.5 * math.pi / k, 0.0, z), 40 * 5.0, depth)
        self.assertGreater(theory, 0.01)
        self.assertAlmostEqual(float(measured[0]) / theory, 1.0, delta=0.03)
        self.assertAlmostEqual(float(measured[1]), 0.0, delta=1e-9)

    def test_a_float_drifts_along_an_irregular_sea(self):
        wave, depth, z = IrregularSea(1.0, 5.0, 90.0, seed=1), 20.0, 1.5
        amplitude, omega, k, north, east, _ = wave.components(depth).T
        rate = amplitude ** 2 * omega * k * np.cosh(2 * k * (depth - z)) / (2 * np.sinh(k * depth) ** 2)
        theory = np.array([np.sum(rate * north), np.sum(rate * east)])
        found = np.mean([drift(wave, (x, 0.0, z), 600.0, depth, 0.1)[:2] for x in (0.0, 25.0, 50.0)], axis=0)
        self.assertGreater(float(np.hypot(*theory)), 0.01)
        self.assertLess(float(np.hypot(*(found - theory))), 0.35 * float(np.hypot(*theory)))


class BoatTests(unittest.TestCase):
    def test_boat_follows_long_waves_and_averages_short_ones(self):
        for period, low, high in ((12.0, 0.9, 1.1), (2.5, 0.0, 0.5)):
            profile = CurrentProfile(wave=IrregularSea(1.0, period, 30.0, seed=5))
            heave = []
            for step in range(2400):
                profile._clock = 0.5 * step
                heave.append(vessel._wave_plane(profile, 40.0, (0.0, 0.0), 0.3)[0])
            with self.subTest(period=period):
                self.assertTrue(low < 4.0 * float(np.std(heave)) < high, 4.0 * float(np.std(heave)))


class SpectrumTests(unittest.TestCase):
    def test_shape(self):
        ratio = np.linspace(0.6, 3.0, 2401)
        density = sea.jonswap(ratio)
        self.assertAlmostEqual(float(ratio[np.argmax(density)]), 1.0, delta=0.01)
        plain = sea.jonswap(ratio, 1.0)
        self.assertAlmostEqual(float(density.max() / plain.max()), sea.PEAKEDNESS, delta=0.02)
        self.assertEqual(float(sea.spreading(1.0)), 10.0)


if __name__ == "__main__":
    if "--write" in sys.argv:
        DESCRIPTION.write_text(json.dumps(host_description(), separators=(",", ":")) + "\n", encoding="utf-8")
    else:
        unittest.main()
