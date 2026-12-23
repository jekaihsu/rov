"""Floating, bobbing and leaving the surface (qysim/waterline.py), and the pressure gauge under waves."""
import math
import unittest
from types import SimpleNamespace

import numpy as np

from qysim.engine import Simulator
from qysim.flow import AiryWave, CurrentProfile, wave_number
from qysim.motion_fits import WATERLINE_FITS
from qysim.physics import G, RHO, Vehicle, q_from_euler, q_matrix
from qysim.sea import IrregularSea
from qysim.sensors import wave_pressure_head
from qysim.unsteady import Unsteadiness
from qysim.vehicles import VEHICLE_DEFINITIONS
from qysim.waterline import Waterline

DT = .01
MODELS = tuple(VEHICLE_DEFINITIONS)


def floating(model, depth):
    vehicle = Vehicle(model_id=model)
    vehicle.waterline = Waterline(vehicle)
    vehicle.s.pos[2] = depth
    return vehicle


def drift(vehicle, seconds, wave=None, command=None):
    """Down coordinate of the vehicle and of the water surface above it, once per tick."""
    command = np.zeros(len(vehicle.thrusters)) if command is None else command
    depths, surfaces = [], []
    for tick in range(round(seconds / DT)):
        now = tick * DT
        surface = 0.
        if wave is not None:
            s = vehicle.s
            vehicle.waterline.surface = wave.surface_down(vehicle.waterline.places(s.pos, q_matrix(s.q)), now)
            vehicle.current_ned = wave.velocity(s.pos, now)[0]
            vehicle.current_accel_ned = (wave.velocity(s.pos, now + DT)[0] - vehicle.current_ned) / DT
            surface = wave.surface_down(s.pos, now)[0]
        vehicle.step(DT, command)
        depths.append(vehicle.s.pos[2])
        surfaces.append(surface)
    return np.array(depths), np.array(surfaces)


class CellTests(unittest.TestCase):
    def test_the_cells_add_up_to_the_submerged_vehicle(self):
        for model in MODELS:
            with self.subTest(model=model):
                vehicle = Vehicle(model_id=model)
                hull = Waterline(vehicle)
                self.assertAlmostEqual(hull.volume.sum(), 1.)
                self.assertAlmostEqual(hull.bulk.sum(), 1.)
                self.assertTrue((hull.volume > 0.).all())
                np.testing.assert_allclose(hull.volume @ hull.cells, (0., 0., -vehicle.p.gm), atol=1e-12)
                # Every cell really holds that much water: it is not denser than a solid block of the hull box.
                box = 8. * np.prod(hull.half, axis=1)
                displaced = (vehicle.p.mass + vehicle.p.net_buoyancy / G) / RHO
                self.assertTrue((hull.volume * displaced <= box).all())

    def test_a_submerged_hull_is_left_alone_to_the_bit(self):
        for model in MODELS:
            with self.subTest(model=model):
                bare, hull = Vehicle(model_id=model), floating(model, 0.)
                for vehicle in (bare, hull):
                    vehicle.s.pos[2] = 3.
                    vehicle.s.q = q_from_euler(.2, -.3, 1.)
                    vehicle.s.vel[:] = (.8, -.3, .2)
                    for tick in range(200):
                        vehicle.step(DT, .4 * np.sin(np.arange(len(vehicle.thrusters)) + tick * .05))
                for name in ("pos", "q", "vel", "omega", "thrust"):
                    np.testing.assert_array_equal(getattr(bare.s, name), getattr(hull.s, name))

    def test_a_dry_hull_has_no_buoyancy_and_a_wet_one_loses_nothing(self):
        hull = floating("x1", 0.).waterline
        up = np.array([0., 0., -1.])
        level = np.eye(3)
        self.assertIsNone(hull.exposed(np.array([0., 0., 5.]), level))
        dry = hull.exposed(np.array([0., 0., -5.]), level)
        force, moment, afloat, wet = hull.lost(dry, up, 300.)
        np.testing.assert_allclose(force, (0., 0., 300.))
        np.testing.assert_allclose(moment, 0., atol=1e-12)
        self.assertAlmostEqual(afloat, 0.)
        self.assertAlmostEqual(wet, 0.)

    def test_lost_buoyancy_grows_steadily_as_the_hull_rises(self):
        hull = floating("x1", 0.).waterline
        up = np.array([0., 0., -1.])
        rotation = q_matrix(q_from_euler(.15, -.1, .5))
        lift = []
        for depth in np.linspace(.5, -.5, 101):
            dry = hull.exposed(np.array([0., 0., depth]), rotation)
            lift.append(0. if dry is None else hull.lost(dry, rotation.T @ up, 300.)[0] @ rotation[2])
        self.assertTrue((np.diff(lift) >= -1e-12).all())
        self.assertAlmostEqual(lift[-1], 300.)


class FloatingTests(unittest.TestCase):
    def test_each_vehicle_floats_level_with_its_reserve_buoyancy_showing(self):
        for model in MODELS:
            with self.subTest(model=model):
                vehicle = floating(model, -WATERLINE_FITS[model].top)
                depths, _ = drift(vehicle, 30.)
                self.assertLess(np.ptp(depths[-300:]), 1e-3)
                np.testing.assert_allclose(np.degrees(vehicle.euler[:2]), 0., atol=.5)
                hull = vehicle.waterline
                dry = hull.exposed(vehicle.s.pos, q_matrix(vehicle.s.q))
                reserve = vehicle.p.net_buoyancy / (vehicle.p.mass * G + vehicle.p.net_buoyancy)
                self.assertAlmostEqual(float(hull.volume @ dry), reserve, delta=.1 * reserve)

    def test_bobbing_dies_out(self):
        for model in MODELS:
            with self.subTest(model=model):
                start = -WATERLINE_FITS[model].top - .08
                depths, _ = drift(floating(model, start), 40.)
                rest = depths[-100:].mean()
                # The reserve buoyancy is small, so the first plunge goes deep; it never comes back as high.
                self.assertGreater(depths.min(), start - 1e-6)
                self.assertGreater(depths[200:].min(), start + .04)
                self.assertLess(np.abs(depths[-300:] - rest).max(), .005)

    def test_a_vehicle_held_out_of_the_water_drops_in(self):
        vehicle = floating("x1", -.6)
        depths, _ = drift(vehicle, 15.)
        self.assertAlmostEqual(depths[9], -.6 + .5 * G * .1 ** 2, delta=.02)
        self.assertAlmostEqual(depths[-1], -WATERLINE_FITS["x1"].top, delta=.03)

    def test_a_long_swell_carries_the_hull_and_a_short_chop_does_not(self):
        for model in MODELS:
            with self.subTest(model=model):
                swell, chop = AiryWave(.6, 7., 0.), AiryWave(.2, 1.2, 0.)
                depths, surfaces = drift(floating(model, -WATERLINE_FITS[model].top), 40., swell)
                self.assertAlmostEqual(np.ptp(depths[-1400:]) / swell.height_m, 1., delta=.05)
                self.assertLess(np.ptp((depths - surfaces)[-1400:]), .03)
                depths, surfaces = drift(floating(model, -WATERLINE_FITS[model].top), 40., chop)
                self.assertLess(np.ptp(depths[-600:]) / chop.height_m, .5)
                self.assertGreater(np.ptp((depths - surfaces)[-600:]), .5 * chop.height_m)

    def test_thrusters_near_the_waterline_make_the_first_metre_slow(self):
        """The small frame carries its vertical thrusters on top. Afloat their hubs are just under the surface."""
        times = []
        for depth in (-WATERLINE_FITS["bluerov2_heavy"].top, 5.):
            vehicle = floating("bluerov2_heavy", depth)
            down = vehicle.allocate(np.array([0., 0., 1., 0., 0., 0.]))
            depths, _ = drift(vehicle, 4., command=down)
            times.append(np.argmax(depths - depth > .2) * DT)
        self.assertGreater(times[0], 1.2 * times[1])
        self.assertLess(times[0], 2. * times[1])

    def test_unsteady_loads_only_act_on_the_wet_hull(self):
        vehicle = floating("x1", -2.)
        vehicle.unsteady = Unsteadiness(vehicle, 1, "default", DT)
        vehicle.unsteady.wake_speed = 3.
        vehicle.step(DT, np.zeros(6))
        np.testing.assert_allclose(vehicle.s.omega, 0., atol=1e-12)
        self.assertGreater(vehicle.unsteady.wake_speed, 2.5)


class SurfaceReadingTests(unittest.TestCase):
    def test_a_vehicle_riding_a_swell_counts_as_at_the_surface(self):
        """Its depth below still water changes with every wave. The satellite fix must not come and go with it."""
        sim = Simulator("open_water", seed=1)
        sim.world.current.wave = AiryWave(.6, 7., 0.)
        sim.vehicle.s.pos[2] = -WATERLINE_FITS["x1"].top
        depths, online = [], set()
        for tick in range(1400):
            sim.step()
            if tick >= 600 and tick % 20 == 0:
                depths.append(sim.depth)
                online.add(sim._sdk_QYRovNavigationManage__get_rov_data(["gps"])["data"]["gps"]["online"])
        self.assertGreater(max(depths), .4)
        self.assertLess(min(depths), 0.)
        self.assertEqual(online, {True})


class PressureGaugeTests(unittest.TestCase):
    def test_head_follows_linear_wave_theory(self):
        wave = AiryWave(.6, 6., 40.)
        current = CurrentProfile(wave=wave)
        for bed in (8., 60.):
            world = SimpleNamespace(current=current, seabed_depth=bed)
            k = wave_number(math.tau / wave.period_s, bed)
            for down in (0., 1., 4.):
                for now in (0., 1.1, 2.7):
                    current._clock = now
                    point = np.array([3., -2., down])
                    crest = -wave.surface_down(point, now, bed)[0]
                    expected = crest * math.cosh(k * (bed - down)) / math.cosh(k * bed)
                    self.assertAlmostEqual(wave_pressure_head(world, point), expected, places=9)

    def test_head_in_an_irregular_sea_drives_the_orbital_motion(self):
        """The pressure slope of a linear sea is what accelerates its water: du/dt = -g d(head)/dn."""
        wave, bed, now, step = IrregularSea(.8, 5., 40., seed=3), 12., 7., 1e-3
        current = CurrentProfile(wave=wave)
        current._clock = now
        world = SimpleNamespace(current=current, seabed_depth=bed)
        for point in np.array([[3., -2., 0.], [-6., 9., 2.], [20., 4., 8.]]):
            rate = (wave.velocity(point, now + step, bed) - wave.velocity(point, now - step, bed))[0] / (2 * step)
            for axis in (0, 1):
                move = step * np.eye(3)[axis]
                slope = (wave_pressure_head(world, point + move) - wave_pressure_head(world, point - move)) / (2 * step)
                self.assertAlmostEqual(rate[axis], -G * slope, delta=.002)
            self.assertGreater(float(np.hypot(*rate[:2])), .02)

    def test_still_water_adds_nothing(self):
        world = SimpleNamespace(current=CurrentProfile(), seabed_depth=20.)
        self.assertEqual(wave_pressure_head(world, np.zeros(3)), 0.)


if __name__ == "__main__":
    unittest.main()
