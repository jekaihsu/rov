"""Small motions nobody asked for: wake shedding and uneven motors (qysim/unsteady.py)."""
import math
import unittest

import numpy as np

from qysim.engine import Simulator
from qysim.motion_fits import UNSTEADY_FITS, WOBBLE
from qysim.physics import RHO, Vehicle
from qysim.unsteady import Unsteadiness

DT = .01


def band(trace, low, high):
    """rms of a trace between two frequencies in Hz."""
    window = np.hanning(len(trace))
    power = np.abs(np.fft.rfft((trace - trace.mean()) * window)) ** 2
    frequency = np.fft.rfftfreq(len(trace), DT)
    return math.sqrt(2. * power[(frequency >= low) & (frequency < high)].sum() / (len(trace) * (window ** 2).sum()))


def source(model="x1", seed=4, vehicle_id="default"):
    return Unsteadiness(Vehicle(model_id=model), seed, vehicle_id, DT)


def loads(unsteady, speed, seconds):
    """Hull loads at a steady speed once the wake is established."""
    unsteady.wake_speed = speed
    return np.array([unsteady.step(DT, speed, RHO)[0] for _ in range(round(seconds / DT))])


class RandomnessTests(unittest.TestCase):
    def test_a_bare_vehicle_has_neither_wobble_nor_waterline(self):
        vehicle = Vehicle()
        self.assertIsNone(vehicle.unsteady)
        self.assertIsNone(vehicle.waterline)

    def test_the_same_seed_repeats_and_another_seed_differs(self):
        first, again, other = source(seed=4), source(seed=4), source(seed=5)
        a = loads(first, 1., 5.)
        np.testing.assert_array_equal(a, loads(again, 1., 5.))
        self.assertGreater(np.abs(a - loads(other, 1., 5.)).max(), .1)

    def test_no_other_random_stream_is_drawn_from(self):
        sim = Simulator("open_water", 4)
        generators = [sim.rng, *sim.sensors.streams.values()]
        before = [g.bit_generator.state for g in generators]
        for _ in range(300):
            sim.vehicle.unsteady.step(DT, 1., RHO)
            sim.vehicle.unsteady.received(np.ones(6))
        self.assertEqual(before, [g.bit_generator.state for g in generators])

    def test_a_vehicle_keeps_its_uneven_motors_on_every_site(self):
        np.testing.assert_array_equal(source(seed=1).strength, source(seed=9).strength)
        self.assertGreater(np.abs(source().strength - source(vehicle_id="rov-2").strength).max(), 0.)
        for model, fit in UNSTEADY_FITS.items():
            self.assertLessEqual(np.abs(source(model).strength - 1.).max(), 2. * fit.mismatch + 1e-12)


class HullLoadTests(unittest.TestCase):
    def test_loads_reach_the_catalogued_size_and_grow_with_speed_squared(self):
        for model, fit in UNSTEADY_FITS.items():
            with self.subTest(model=model):
                slow = loads(source(model), .5, 400.).std(axis=0)
                fast = loads(source(model), 1., 400.).std(axis=0)
                pressure = .5 * RHO * fit.frontal_area
                expected = pressure * np.array([*fit.force, *(m * fit.length for m in fit.moment)])
                np.testing.assert_allclose(fast / expected, 1., atol=.15)
                np.testing.assert_allclose(fast / slow, 4., atol=.8)

    def test_small_open_frame_carries_the_moments_measured_on_the_recorded_one(self):
        """16 recorded straight runs at 0.64 m/s: inertia and damping of the motion less the moment of the motors.

        Medians in N m for 0.25-1 and 1-2.5 Hz. The middle half of the runs spreads by a factor of about 1.5. No motor
        pitches that frame, so there the split between the bands hangs on an assumed inertia and only the sum counts.
        """
        trace = loads(source("bluerov2_heavy"), .64, 400.)
        for axis, recorded in ((3, (.059, .036)), (4, (.023, .035)), (5, (.057, .041))):
            with self.subTest(axis=axis):
                found = [band(trace[:, axis], *limits) for limits in ((.25, 1.), (1., 2.5))]
                self.assertTrue(.7 < math.hypot(*found) / math.hypot(*recorded) < 1.4)
                if axis != 4:
                    for size, measured in zip(found, recorded):
                        self.assertTrue(1. / 1.6 < size / measured < 1.6)

    def test_energy_sits_around_the_shedding_frequency(self):
        fit = UNSTEADY_FITS["bluerov2_heavy"]
        trace = loads(source("bluerov2_heavy"), .8, 400.)[:, 4]
        power = np.abs(np.fft.rfft(trace)) ** 2
        frequency = np.fft.rfftfreq(len(trace), DT)
        median = frequency[np.searchsorted(np.cumsum(power), .5 * power.sum())]
        # A broad spectrum leans to the high side: its median lies a little above the shedding frequency.
        self.assertTrue(.7 < median / (fit.strouhal * .8 / fit.length) < 1.6)

    def test_still_water_and_a_stopped_vehicle_carry_no_load(self):
        self.assertEqual(np.abs(loads(source(), 0., 1.)).max(), 0.)

    def test_the_wake_catches_up_after_a_stop_and_then_fades(self):
        unsteady = source("bluerov2_heavy")
        loads(unsteady, 1., 1.)
        reach = unsteady.fit.wake_lengths * unsteady.fit.length
        for seconds in (1., 2., 4.):
            unsteady.wake_speed = 1.
            for _ in range(round(seconds / DT)):
                unsteady.step(DT, 0., RHO)
            self.assertAlmostEqual(unsteady.wake_speed, 1. / (1. + seconds / reach), delta=.01)

    def test_denser_water_pushes_harder(self):
        light, heavy = source(), source()
        light.wake_speed = heavy.wake_speed = 1.
        a = light.step(DT, 1., 1000.)[0]
        b = heavy.step(DT, 1., 1030.)[0]
        np.testing.assert_allclose(b, 1.03 * a)


class MotorTests(unittest.TestCase):
    def test_a_demand_arrives_late_and_a_tiny_one_never(self):
        unsteady = source()
        late = round(unsteady.fit.delay_s / DT)
        demand = np.array([.5, -.5, 2., 0., .9 * unsteady.fit.stall, -1.1 * unsteady.fit.stall])
        seen = [unsteady.turned(unsteady.received(demand)) for _ in range(late + 1)]
        for early in seen[:late]:
            np.testing.assert_array_equal(early, 0.)
        np.testing.assert_array_equal(seen[late], [.5, -.5, 2., 0., 0., demand[5]])

    def test_thrust_flickers_by_the_catalogued_fraction(self):
        unsteady = source()
        factors = np.array([unsteady.step(DT, 0., RHO)[1] for _ in range(20000)])
        np.testing.assert_allclose((factors / unsteady.strength).std(axis=0) / unsteady.fit.flicker, 1., atol=.15)

    def test_nominal_thrust_is_published_without_the_flicker(self):
        plain, uneven = Vehicle(), Vehicle()
        uneven.unsteady = Unsteadiness(uneven, 4, "default", DT)
        for vehicle in (plain, uneven):
            vehicle.s.pos[2] = 5.
            vehicle.step(DT, np.full(6, .5))
        np.testing.assert_array_equal(plain.s.thrust, uneven.s.thrust)
        self.assertGreater(np.abs(plain.s.vel - uneven.s.vel).max(), 0.)


class PilotViewTests(unittest.TestCase):
    """The size a pilot sees. X1 has no measurement, so its band is the maker's claim and our own assumption."""

    @staticmethod
    def flown(model, sticks, seconds=40.):
        from tools.physics_bench.real_flight import fly, site
        packets = ((0, {"keep_depth": 1}), (1, {"keep_depth": 1, **sticks}))
        return fly(site, model, seconds, packets)

    @staticmethod
    def slow_band(trace):
        """rms between 0.25 and 1 Hz over the last 30 s."""
        return band(trace[-3000:], .25, 1.)

    def test_x1_hovers_inside_the_claimed_lock_but_never_freezes(self):
        flown = self.flown("x1", {})
        for name in ("roll_deg", "pitch_deg"):
            tail = flown[name][-3000:]
            self.assertLess(np.abs(tail - tail.mean()).max(), .1)
            self.assertGreater(tail.std(), .001)
        self.assertLess(np.abs(flown["depth_m"][-3000:] - 12.).max(), .01)

    def test_the_small_open_frame_wobbles_like_the_recorded_one(self):
        flown = self.flown("bluerov2_heavy", {"right_ud": 1840})
        # Recorded, straight ahead at 0.5-0.65 m/s: roll 0.28-0.46, yaw 0.22-0.35 deg rms in this band.
        self.assertAlmostEqual(flown["surge_m_s"][-3000:].mean(), .62, delta=.05)
        self.assertTrue(.12 < self.slow_band(flown["roll_deg"]) < .6)
        self.assertTrue(.1 < self.slow_band(flown["yaw_deg"]) < .5)

    def test_moving_shakes_more_than_hovering(self):
        still = self.flown("x1", {})
        moving = self.flown("x1", {"right_ud": 1800})
        for name in ("roll_deg", "pitch_deg", "yaw_deg"):
            self.assertGreater(self.slow_band(moving[name]), 2. * self.slow_band(still[name]))


class CatalogueTests(unittest.TestCase):
    def test_every_vehicle_has_a_full_set(self):
        from qysim.vehicles import VEHICLE_DEFINITIONS
        self.assertEqual(set(WOBBLE), set(VEHICLE_DEFINITIONS))


if __name__ == "__main__":
    unittest.main()
