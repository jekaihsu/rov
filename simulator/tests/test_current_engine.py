"""Current engine against published measurements and conservation laws (docs/reference/current-engine.md).

The measured numbers are short derived values read from the cited papers, not copied data sets.
"""
import math
import unittest

import numpy as np

from qysim import flow_members as members
from qysim.engine import Simulator
from qysim.flow import AiryWave, CurrentProfile, EddyBand, SMALL_WAVES_M, StructureFlow, WAKE_WAVES_M
from qysim.physics import KNOT
from qysim.world import Cylinder, World

# Mean streamwise velocity / U on the wake centreline at x / D behind a circular cylinder.
# Up to 1.5 D: Cantwell & Coles 1983 (J. Fluid Mech. 136, Re 1.4e5). From 2 D on the target is moved 0.04-0.07 U
# toward the field value at 8.7 D behind a 4.7 m monopile (0.65; Austin et al. 2025, CC BY 4.0).
CENTRELINE = {1.1: 0.10, 1.5: 0.36, 2.0: 0.48, 5.0: 0.69, 8.0: 0.75}
# rms cross-stream velocity / U of the vortex street on the centreline (Cantwell & Coles, periodic part).
STREET_RMS = {2.0: 0.45, 4.0: 0.35, 8.0: 0.20}
# rms of one component of the random part / U (Cantwell & Coles, mean of the two measured components).
RANDOM_RMS = {2.0: 0.32, 4.2: 0.26, 8.0: 0.21}


def pile_world(radius=3.0, speed=1.0, obstacles=None, turbulence=0.0, **profile):
    """A vertical pile at the origin in 28 m of water, uniform current toward north."""
    world = World(28.0)
    knots = speed / KNOT
    world.current = CurrentProfile(knots, 0.0, knots, 0.0, knots, 0.0, turbulence, seed=5, **profile)
    world.obstacles = obstacles or [Cylinder("pile", (0.0, 0.0, -3.0), (0.0, 0.0, 29.0), radius)]
    return world


def record(world, points, seconds, dt):
    """(steps, points, 3) velocities while the clock runs."""
    points = np.atleast_2d(np.asarray(points, float))
    out = np.empty((int(round(seconds / dt)), len(points), 3))
    for row in out:
        world.current.step_gust(dt)
        row[:] = world.current_at_many(points)
    return out


class MemberWakeTests(unittest.TestCase):
    """Flow around one pile."""

    @classmethod
    def setUpClass(cls):
        cls.stations = (1.1, 1.5, 2.0, 4.0, 4.2, 5.0, 8.0)
        world = pile_world()
        # 1500 s = 50 shedding cycles of a 6 m pile in 1 m/s.
        cls.dt = 1.5
        cls.wake = record(world, [(6.0 * x, 0.0, 12.0) for x in cls.stations], 6000.0, cls.dt)

    def column(self, station):
        return self.wake[:, self.stations.index(station)]

    def test_centreline_follows_the_measured_wake(self):
        for station, measured in CENTRELINE.items():
            with self.subTest(x_over_d=station):
                self.assertAlmostEqual(float(self.column(station)[:, 0].mean()), measured, delta=0.06)

    def test_sway_behind_the_pile_has_the_measured_strength(self):
        for station, measured in STREET_RMS.items():
            u, v, energy = members.vortex_street(station, 0.0, members.SIGNAL, members.SIGNAL_SLOPE)
            with self.subTest(x_over_d=station):
                self.assertAlmostEqual(float(np.std(v)), measured, delta=0.2 * measured)
                self.assertEqual(float(np.max(np.abs(u))), 0.0)              # symmetric about the centreline
        for station, measured in RANDOM_RMS.items():
            energy = members.vortex_street(station, 0.0, 0.0, 0.0)[2]
            with self.subTest(random_at=station):
                self.assertAlmostEqual(math.sqrt(float(energy)), measured, delta=0.2 * measured)

    def test_shedding_frequency_is_strouhal(self):
        sway = self.column(4.0)[:, 1]
        power = np.abs(np.fft.rfft(sway - sway.mean())) ** 2
        freqs = np.fft.rfftfreq(len(sway), self.dt)
        band = (freqs > 0.1 / 6.0) & (freqs < 0.4 / 6.0)
        centre = float(np.sum(power[band] * freqs[band]) / np.sum(power[band]))
        self.assertAlmostEqual(centre * 6.0, 0.2, delta=0.02)

    def test_vortices_are_carried_downstream(self):
        """The sway 1 D further on is the same signal D / (0.8 U) later."""
        world = pile_world()
        points = [(18.0, 0.0, 12.0), (24.0, 0.0, 12.0)]
        dt = 0.5
        flow = record(world, points, 900.0, dt)[:, :, 1]
        lags = np.arange(0, 40)
        match = [np.corrcoef(flow[:len(flow) - lag, 0], flow[lag:, 1])[0, 1] for lag in lags]
        self.assertAlmostEqual(lags[int(np.argmax(match))] * dt, 6.0 / members.CELERITY, delta=1.5)
        self.assertGreater(max(match), 0.6)

    def test_a_leg_sheds_in_step_over_its_cell_after_half_an_hour(self):
        """The phase used to wind up along the leg with time, so that neighbouring depths shed out of step."""
        leg = Cylinder("leg", (0.0, 0.0, -3.0), (0.0, 0.0, 29.0), 0.6, "jacket_leg")
        world = pile_world(obstacles=[leg])
        world.current.bottom_kn = 0.5 / KNOT                             # sheared current
        world.current.step_gust(1800.0)
        sway = record(world, [(4.0, 0.0, 12.0), (4.0, 0.0, 12.5)], 60.0, 0.5)[:, :, 1]
        self.assertGreater(np.corrcoef(sway[:, 0], sway[:, 1])[0, 1], 0.6)

    def test_no_water_crosses_the_surface(self):
        world = pile_world(turbulence=0.1, wave=AiryWave(0.8, 5.0, 40.0))
        angle = np.linspace(0.0, math.tau, 72, endpoint=False)
        normal = np.stack([np.cos(angle), np.sin(angle), np.zeros_like(angle)], axis=1)
        for depth in (4.0, 12.0, 20.0):
            points = normal * 3.0003 + np.array([0.0, 0.0, depth])
            for _ in range(5):
                world.current.step_gust(11.0)
                flow = world.current_at_many(points)
                self.assertLess(float(np.abs(np.einsum("ij,ij->i", flow, normal)).max()), 0.02)
                self.assertGreater(float(np.linalg.norm(flow, axis=1).max()), 0.5)

    def test_mean_flow_conserves_mass(self):
        """Net outflow of closed circles around, across and behind the member, relative to U times the diameter."""
        angle = np.linspace(0.0, math.tau, 4000, endpoint=False)
        for centre, radius in ((0.0, 0.6), (0.0, 1.0), (0.0, 2.5), (0.0, 8.0), (3.0, 1.5), (6.0, 4.0)):
            x, y = centre + radius * np.cos(angle), radius * np.sin(angle)
            u, v = members.mean_flow_around(x, y)
            out = float(np.mean(u * np.cos(angle) + v * np.sin(angle))) * math.tau * radius
            with self.subTest(centre=centre, radius=radius):
                self.assertLess(abs(out) / (2.0 * radius), 0.01)

    def test_street_has_no_divergence(self):
        rng = np.random.default_rng(3)
        x, y = rng.uniform(0.6, 20.0, 4000), rng.uniform(-3.0, 3.0, 4000)

        def street(px, py):
            value, slope = members.read_signal(7.3 - members.STROUHAL / members.CELERITY * px)
            return members.vortex_street(px, py, value, slope)

        h = 1e-4
        divergence = (street(x + h, y)[0] - street(x - h, y)[0] + street(x, y + h)[1] - street(x, y - h)[1]) / (2 * h)
        self.assertLess(float(np.sqrt(np.mean(divergence ** 2))), 0.002)

    def test_wake_eddies_exceed_the_ambient_ones(self):
        """8 D downstream the random motion is 1.5-3 times the undisturbed turbulence (both sources)."""
        world = pile_world(turbulence=0.1)
        points = [(48.0, 0.0, 12.0), (48.0, 60.0, 12.0)]
        vertical = record(world, points, 3000.0, 2.0)[:, :, 2].std(axis=0)     # the street has no vertical part
        self.assertGreater(vertical[0] / vertical[1], 1.5)
        self.assertLess(vertical[0] / vertical[1], 4.5)                         # field: 3-4 for this component

    def test_fine_grid_carried_on_shows_the_water_of_the_moment(self):
        """state.flow_near is up to a second old when it is drawn; shifted by its drift it still fits the water."""
        sim = Simulator("monopile_current", seed=7)
        sim.vehicle.s.pos = np.array([3.0, -1.0, 12.0])        # two diameters behind the pile
        rows = []
        for _ in range(20):
            for _ in range(20):
                sim.world.current.step_gust(0.1)
            sim.t = sim.world.current._clock
            grid = sim.flow_near_state()
            axes = [origin + grid["step"][k] * np.arange(grid["size"][k]) for k, origin in enumerate(grid["origin"])]
            nodes = np.stack(np.meshgrid(*axes, indexing="ij"), axis=-1).reshape(-1, 3)
            taken = np.reshape(grid["cm_s"], (-1, 3)) / 100
            np.testing.assert_allclose(taken, sim.world.current_at_many(nodes), atol=0.0051)
            for _ in range(5):
                sim.world.current.step_gust(0.1)
            now = sim.world.current_at_many(nodes + 0.5 * np.array([*grid["drift"], 0.0]))
            rows.append([np.mean((now - taken) ** 2), np.mean((sim.world.current_at_many(nodes) - taken) ** 2),
                         np.mean(now ** 2)])
        carried, left, water = np.sqrt(np.mean(rows, axis=0))
        self.assertGreater(left, 0.15 * water)
        self.assertLess(carried, 0.3 * left)

    def test_member_in_a_wake_sheds_less(self):
        pair = [Cylinder("a", (0.0, 0.0, -3.0), (0.0, 0.0, 29.0), 0.5),
                Cylinder("b", (5.0, 0.0, -3.0), (5.0, 0.0, 29.0), 0.5)]
        in_line = members.MemberSet(pair).shelter(np.array([1.0, 0.0, 0.0]))[0]
        self.assertAlmostEqual(in_line[0], 1.0, delta=0.05)
        self.assertAlmostEqual(in_line[1], CENTRELINE[5.0], delta=0.08)
        abreast = members.MemberSet(pair).shelter(np.array([0.0, 1.0, 0.0]))[0]
        np.testing.assert_allclose(abreast, 1.0, atol=0.05)

    def test_a_sleeve_does_not_add_a_second_wake(self):
        pile = Cylinder("pile", (0.0, 0.0, -3.0), (0.0, 0.0, 29.0), 3.0)
        sleeve = Cylinder("sleeve", (0.0, 0.0, -3.0), (0.0, 0.0, 14.0), 3.2)
        behind = [(24.0, 0.0, 8.0), (24.0, 0.0, 14.0), (24.0, 0.0, 22.0)]
        flow = record(pile_world(obstacles=[pile, sleeve]), behind, 1500.0, 1.5).mean(axis=0)
        plain = record(pile_world(), behind, 1500.0, 1.5).mean(axis=0)
        np.testing.assert_allclose(flow[:, 0], plain[:, 0], atol=0.12)
        found = members.exposed_parts([pile, sleeve])
        self.assertEqual([round(float(np.linalg.norm(end - start)), 3) for start, end, *_ in found], [15.0, 17.0])

    def test_jacket_wakes_stay_physical(self):
        """Overlapping wakes used to add up to flow running backwards at 1.3 U through the jacket."""
        from qysim.engine import Simulator
        world = Simulator("jacket_inspection", seed=1).world
        world.current.turbulence = 0.0
        world.current.wave = None
        grid = np.stack(np.meshgrid(np.arange(-5, 45, 1.0), np.arange(-15, 15.1, 1.0), np.arange(2, 30, 4.0)), -1)
        points = grid.reshape(-1, 3)
        free = world.current.mean_many(points[:, 2], world.seabed_depth)
        speed = np.linalg.norm(free, axis=1)
        for _ in range(6):
            world.current.step_gust(9.0)
            flow = world.current_at_many(points)
            along = np.einsum("ij,ij->i", flow, free) / speed ** 2
            self.assertLess(float(np.mean(along < -0.2)), 0.002)
            self.assertLess(float((np.linalg.norm(flow, axis=1) / speed).max()), members.SPEED_LIMIT + 1e-9)


class TurbulenceProfileTests(unittest.TestCase):
    """Ambient eddies: strength over height, small scales, conservation, reproducibility."""

    @staticmethod
    def profile(intensity=0.10, knots=1.6, seed=3):
        return CurrentProfile(knots, 0.0, knots, 0.0, knots, 0.0, intensity, seed=seed)

    def test_strength_falls_from_the_bed_to_the_surface(self):
        profile = self.profile()
        speed = 1.6 * KNOT
        heights = np.array([1.5, 0.5 * 28.0, 26.0])
        _, strength, _ = profile.ambient_many(28.0 - heights, 28.0)
        self.assertAlmostEqual(strength[1] / speed, 0.10, delta=0.01)             # the scenario's value at mid-depth
        self.assertAlmostEqual(strength[0] / strength[2], math.exp((26.0 - 1.5) / 28.0), delta=0.05)   # 2.4 : 1
        self.assertEqual(profile.ambient_many(np.array([28.0, 28.4]), 28.0)[1].max(), 0.0)

    def test_small_eddies_carry_the_inertial_range(self):
        """f S / U^2 between f h / U = 2 and 4 stays within a factor 3 of its plateau, as in the tidal ADCP record."""
        speed, dt, steps, seeds = 1.6 * KNOT, 1.0, 2048, 16
        series = np.empty((steps, seeds))
        for column in range(seeds):
            profile = self.profile(seed=column)
            for row in range(steps):
                profile.step_gust(dt)
                series[row, column] = profile.sample_many(np.array([[0.0, 0.0, 12.0]]), 28.0)[0, 0]
        series -= series.mean(axis=0)
        power = (np.abs(np.fft.rfft(series, axis=0)) ** 2).mean(axis=1) * 2.0 * dt / steps
        freqs = np.fft.rfftfreq(steps, dt)
        scaled = freqs * 28.0 / speed

        def level(low, high):
            band = (scaled > low) & (scaled < high)
            return float(np.mean(freqs[band] * power[band]))

        plateau = level(0.3, 1.5)
        self.assertGreater(level(2.0, 4.0), plateau / 3.0)

    def test_eddy_bands_are_isotropic_and_divergence_free(self):
        for waves in (SMALL_WAVES_M, WAKE_WAVES_M):
            band = EddyBand(4, waves)
            np.testing.assert_allclose(np.einsum("ij,ij->j", band.k, band.gain), 0.0, atol=1e-12)
            points = np.random.default_rng(1).uniform(-500, 500, (20000, 3))
            np.testing.assert_allclose(band.unit(points).std(axis=0), 1.0, atol=0.1)
            lengths = 1.0 / np.linalg.norm(band.k, axis=0)
            self.assertGreaterEqual(float(lengths.min()), waves[0] - 1e-9)
            self.assertLessEqual(float(lengths.max()), waves[1] + 1e-9)

    def test_same_seed_same_water_whatever_the_step(self):
        points = np.random.default_rng(2).uniform([-20, -20, 1], [20, 20, 27], (50, 3))
        fields = []
        for seed, dt in ((3, 0.01), (3, 0.01), (3, 0.05), (4, 0.01)):
            world = pile_world(turbulence=0.1)
            world.current.reseed(seed)
            for _ in range(int(round(20.0 / dt))):
                world.current.step_gust(dt)
            fields.append(world.current_at_many(points))
        np.testing.assert_array_equal(fields[0], fields[1])
        np.testing.assert_allclose(fields[0], fields[2], atol=1e-9)
        self.assertGreater(float(np.abs(fields[0] - fields[3]).max()), 0.05)

    def test_still_water_stays_still(self):
        world = pile_world(speed=0.0, turbulence=0.1)
        world.current.step_gust(5.0)
        points = np.array([[5.0, 1.0, 3.0], [0.0, 9.0, 20.0]])
        np.testing.assert_array_equal(world.current_at_many(points), 0.0)


class DensityInterfaceTests(unittest.TestCase):
    """Optional pycnocline: the current changes across a thin layer instead of over the whole depth."""

    def test_current_changes_across_the_interface(self):
        profile = CurrentProfile(1.0, 0.0, 0.6, 180.0, 0.4, 180.0, 0.0, pycnocline_m=10.0, pycnocline_thickness_m=2.0)
        north = profile.mean_many(np.array([2.0, 7.0, 10.0, 13.0, 20.0]), 30.0)[:, 0] / KNOT
        np.testing.assert_allclose(north[:2], 1.0, atol=0.01)
        self.assertAlmostEqual(north[2], 0.2, delta=0.01)                         # half-way between the two layers
        np.testing.assert_allclose(north[3:], [-0.57, -0.5], atol=0.03)
        try:
            CurrentProfile.use_compiled = False
            reference = profile.mean_many(np.linspace(0.0, 30.0, 40), 30.0)
        finally:
            CurrentProfile.use_compiled = True
        np.testing.assert_allclose(profile.mean_many(np.linspace(0.0, 30.0, 40), 30.0), reference, atol=1e-12)

    def test_profile_without_interface_is_unchanged(self):
        profile = CurrentProfile(1.0, 0.0, 0.6, 180.0, 0.4, 180.0, 0.0)
        np.testing.assert_allclose(profile.mean_at(7.5, 30.0), [0.2 * KNOT, 0.0, 0.0], atol=1e-12)
        self.assertNotIn("pycnocline_m", profile.as_dict())


class CompiledMemberTests(unittest.TestCase):
    """The compiled member loop equals the NumPy reference on overlapping, slanted and joined members."""

    def test_member_loop_matches_numpy(self):
        if members.member_loop is None:
            self.skipTest("optional Numba is not installed")
        from qysim import scenarios
        rng = np.random.default_rng(8)
        for key in ("jacket_inspection", "monopile_current", "harbor_inspection"):
            site = scenarios.build(key, 0)
            world = World(site.seabed_depth)
            world.obstacles = site.obstacles
            world.current = site.current
            world.current.step_gust(77.0)
            anchor = np.asarray(site.start_pos, float)
            points = anchor + rng.uniform([-20, -12, -5], [20, 12, 20], (300, 3))
            fast = world.current_at_many(points)
            try:
                StructureFlow.use_compiled = False
                reference = world.current_at_many(points)
            finally:
                StructureFlow.use_compiled = True
            with self.subTest(scenario=key):
                np.testing.assert_allclose(fast, reference, atol=1e-12)
                np.testing.assert_array_equal((fast == 0.0).all(axis=1), (reference == 0.0).all(axis=1))


if __name__ == "__main__":
    unittest.main()
