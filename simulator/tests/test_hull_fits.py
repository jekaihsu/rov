"""Published hull and shaft behaviour of the larger class, and the Munk moment that recorded flights rule out."""
import math
import unittest
from dataclasses import replace
from types import SimpleNamespace

import numpy as np

from qysim.engine import Simulator, hull_flow_points
from qysim.evidence import LEVELS
from qysim.motion_fits import UNSTEADY_FITS, WATERLINE_FITS
from qysim.physics import Vehicle, q_from_euler
from qysim.vehicles import FALCON_HYDRO_SOURCES, HYDRO_FITS, VEHICLE_DEFINITIONS

DT = .01


def deep(model, **fit):
    vehicle = Vehicle(model_id=model)
    vehicle.fit = replace(vehicle.fit, **fit)
    vehicle.trim_load = None        # re-reads the fit
    vehicle.s.pos[2] = 50.
    vehicle.seabed_depth = 500.
    return vehicle


def spun(vehicle, command, seconds):
    """Shaft speed of the first thruster on a test stand."""
    out = []
    for _ in range(round(seconds / DT)):
        vehicle.s.vel[:] = 0.
        vehicle.s.omega[:] = 0.
        vehicle.step(DT, np.full(len(vehicle.thrusters), float(command)))
        out.append(vehicle.shaft[0])
    return np.array(out)


class ShaftTests(unittest.TestCase):
    """Proctor 2014, fig. 3.3: 30-50 ms latency, about 350 ms from 0 to 100 %, about 1 s back to 0."""

    def test_the_larger_class_starts_and_runs_down_as_published(self):
        vehicle = deep("falcon")
        rising = spun(vehicle, 1., 1.)
        self.assertTrue(.30 <= np.argmax(rising > .95) * DT <= .40)
        falling = spun(vehicle, 0., 3.)
        self.assertLess(np.argmax(falling < .1) * DT, 1.)
        self.assertTrue(1. < np.argmax(falling <= 0.) * DT < 1.7)
        self.assertTrue(.030 <= UNSTEADY_FITS["falcon"].delay_s <= .050)

    def test_a_reversal_is_still_driven(self):
        vehicle = deep("falcon")
        spun(vehicle, 1., 1.)
        self.assertLess(np.argmax(spun(vehicle, -1., .5) < 0.) * DT, .15)

    def test_slowing_down_never_undershoots_the_demand(self):
        vehicle = deep("falcon")
        spun(vehicle, 1., 1.)
        slowing = spun(vehicle, .25, 2.)
        self.assertTrue((np.diff(slowing) <= 1e-12).all())
        self.assertAlmostEqual(slowing[-1], .5)

    def test_other_vehicles_keep_a_braked_shaft(self):
        for model in ("x1", "bluerov2_heavy"):
            self.assertIsNone(HYDRO_FITS[model].coast)


class ReactionTorqueTests(unittest.TestCase):
    def test_the_lone_vertical_propeller_turns_the_hull(self):
        vehicle = deep("falcon")
        up = vehicle.allocate(np.eye(6)[2])
        for _ in range(3):
            vehicle.step(DT, up)
        rate = vehicle.s.omega[2]
        self.assertNotEqual(rate, 0.)
        other = deep("falcon")
        for _ in range(3):
            other.step(DT, -up)
        self.assertAlmostEqual(other.s.omega[2], -rate)

    def test_the_heading_hold_catches_it(self):
        sim = Simulator("open_water", seed=1, model_id="falcon")
        sim.rc_physical.rc_lock = 0
        for _ in range(200):
            sim.step()
        start = sim.yaw
        sim.rc_physical.left_wave = 2000
        swing, countered = [], []
        for _ in range(600):
            sim.step()
            swing.append(math.degrees((sim.yaw - start + math.pi) % math.tau - math.pi))
            countered.append(sim.vehicle.B[5] @ sim.vehicle.s.thrust)
        self.assertLess(max(np.abs(swing)), 10.)
        self.assertLess(abs(np.mean(swing[-100:])), 2.)
        # The horizontal motors hold the moment of the vertical one: 0.12 of its bollard thrust times its diameter.
        reaction = .12 * sim.vehicle.bore[4] * sim.vehicle.p.thruster_max * abs(sim.vehicle.shaft[4]) ** 2
        self.assertGreater(reaction, 1.)
        self.assertAlmostEqual(abs(np.mean(countered[-200:])) / reaction, 1., delta=.35)


class DragLineTests(unittest.TestCase):
    def test_full_ahead_without_a_pitch_loop_settles_near_level(self):
        pitch = {}
        for height in (None, HYDRO_FITS["falcon"].drag_height):
            vehicle = deep("falcon", drag_height=height)
            ahead = vehicle.allocate(np.eye(6)[0])
            for _ in range(3000):
                vehicle.step(DT, ahead)
            pitch[height] = np.degrees(vehicle.euler[1])
        self.assertGreater(pitch[None], 15.)
        self.assertLess(abs(pitch[HYDRO_FITS["falcon"].drag_height]), 4.)

    def test_top_speed_is_unchanged_on_the_pure_axis(self):
        for axis in (0, 1):
            speeds = []
            for height in (None, (.069, .069)):
                vehicle = deep("falcon", drag_height=height)
                for _ in range(2000):
                    vehicle.step(DT, vehicle.allocate(np.eye(6)[axis]))
                    vehicle.s.omega[:] = 0.
                    vehicle.s.q[:] = (1., 0., 0., 0.)
                speeds.append(vehicle.s.vel[axis])
            self.assertAlmostEqual(speeds[0], speeds[1], delta=.02)

    def test_free_motion_loses_energy(self):
        """The force and its moment act at one point, so together they can only take energy out."""
        random = np.random.default_rng(2)
        for model in VEHICLE_DEFINITIONS:
            for _ in range(6):
                vehicle = deep(model)
                vehicle.p = SimpleNamespace(**{**vars(vehicle.p), "net_buoyancy": 0., "gm": 0.})
                vehicle.s.q = q_from_euler(*random.uniform(-.5, .5, 3))
                vehicle.s.vel[:] = random.uniform(-1., 1., 3)
                vehicle.s.omega[:] = random.uniform(-.6, .6, 3)
                energy = []
                for _ in range(600):
                    motion = np.r_[vehicle.s.vel, vehicle.s.omega]
                    energy.append(.5 * motion @ vehicle.mass_matrix @ motion)
                    vehicle.step(DT, np.zeros(len(vehicle.thrusters)))
                energy = np.array(energy)
                self.assertLess(energy.max(), 1.03 * energy[0], model)
                self.assertLess(energy[-1], .5 * energy[0], model)


class ObliqueDragTests(unittest.TestCase):
    """Recorded flights of a small open frame: quadratic drag follows the whole speed, not one axis at a time."""

    def test_a_pure_axis_keeps_its_published_coefficient_to_the_bit(self):
        for model in VEHICLE_DEFINITIONS:
            vehicle = deep(model)
            for axis in range(3):
                for speed in (.1, .73, 1.9):
                    velocity = np.zeros(3)
                    velocity[axis] = speed
                    expected = np.zeros(3)
                    expected[axis] = vehicle.quad_drag[axis] * speed * speed
                    self.assertEqual(vehicle.quadratic_drag(velocity).tobytes(), expected.tobytes())

    def test_moving_ahead_stiffens_the_hull_sideways(self):
        vehicle = deep("x1")
        drift = .1
        alone = vehicle.quadratic_drag(np.array([0., drift, 0.]))[1]
        ahead = vehicle.quadratic_drag(np.array([1., drift, 0.]))[1]
        self.assertAlmostEqual(ahead / alone, np.hypot(1., drift) / drift)

    def test_equal_coefficients_resist_alike_in_every_direction(self):
        vehicle = deep("falcon")
        vehicle.quad_drag = np.full(3, 80.)
        for bearing in np.radians((0., 30., 45., 80.)):
            velocity = 1.2 * np.array([np.cos(bearing), np.sin(bearing), 0.])
            np.testing.assert_allclose(vehicle.quadratic_drag(velocity), 80. * 1.2 * velocity, atol=1e-12)

    def test_uneven_flow_uses_the_same_law_as_the_hull(self):
        """Six stations in one uniform oblique stream add nothing to the uniform-flow drag."""
        vehicle = deep("x1")
        stream = np.array([.4, -.7, .1])
        points = np.vstack((np.eye(3), -np.eye(3))) * .3
        vehicle.current_ned = stream.copy()
        vehicle.current_points = (points, np.tile(stream, (6, 1)))
        force, moment = vehicle._uneven_flow_wrench(np.array([1.1, .3, 0.]) - stream,
                                                    np.array(vehicle.p.linear_drag), np.eye(3))
        np.testing.assert_allclose(np.r_[force, moment], 0., atol=1e-12)

    def test_uneven_flow_turns_the_hull_like_resistance_spread_over_its_outline(self):
        """A side stream that grows along the hull, against 400 strips of the published length."""
        gradient, stream = .5, .6
        for model in VEHICLE_DEFINITIONS:
            with self.subTest(model=model):
                vehicle = deep(model)
                points = hull_flow_points(vehicle.definition)
                hull = WATERLINE_FITS[model]
                np.testing.assert_allclose(np.ptp(points, axis=0), (hull.length, hull.beam, hull.bottom - hull.top))
                lin = np.array(vehicle.p.linear_drag)
                vehicle.current_ned = np.array([0., stream, 0.])
                along = points[:, 0]
                flows = np.column_stack((np.zeros(6), stream + gradient * along, np.zeros(6)))
                vehicle.current_points = (points, flows)
                _, moment = vehicle._uneven_flow_wrench(np.array([0., -stream, 0.]), lin, np.eye(3))
                x = (np.arange(400) + .5) / 400 * hull.length - hull.length / 2
                side = np.column_stack((np.zeros(400), stream + gradient * x, np.zeros(400)))
                push = lin[1] * side[:, 1] + vehicle.quadratic_drag(side)[:, 1]
                self.assertAlmostEqual(moment[2] / float(np.mean(x * push)), 1., delta=.01)


class MunkTests(unittest.TestCase):
    """Seven recorded runs of a small open frame: pitch acceleration per u w is -2.3 1/m^2, 11 at the very most.

    Potential flow with the published added mass asks for 34. See docs/reference/real-flight.md.
    """

    @staticmethod
    def pitch_acceleration(vehicle, ahead, down):
        """Difference between a diagonal drift and its two pure components, per u w."""
        def rate(u, w):
            vehicle.s.vel[:] = (u, 0., w)
            vehicle.s.omega[:] = 0.
            vehicle.s.q[:] = (1., 0., 0., 0.)
            vehicle.step(1e-5, np.zeros(len(vehicle.thrusters)))
            return vehicle.s.omega[1] / 1e-5
        return (rate(ahead, down) - rate(ahead, 0.) - rate(0., down)) / (ahead * down)

    def test_the_open_frame_stays_inside_the_recorded_bound(self):
        self.assertLess(abs(self.pitch_acceleration(deep("bluerov2_heavy"), .6, .25)), 11.)

    def test_the_term_that_is_left_out_is_the_potential_flow_one(self):
        vehicle = deep("bluerov2_heavy", munk=1.)
        mass = vehicle.p.added_mass
        expected = (mass[2] - mass[0]) / vehicle.mass_matrix[4, 4]
        self.assertAlmostEqual(self.pitch_acceleration(vehicle, .6, .25) / expected, 1., delta=.02)
        self.assertGreater(expected, 30.)

    def test_equal_added_mass_has_nothing_to_leave_out(self):
        without, full = (self.pitch_acceleration(deep("x1", munk=share), 1., .4) for share in (0., 1.))
        self.assertEqual(without, full)
        self.assertLess(abs(without), .1)


class SourceTests(unittest.TestCase):
    def test_every_class_value_names_its_source(self):
        fit = HYDRO_FITS["falcon"]
        for name, source in FALCON_HYDRO_SOURCES.items():
            self.assertIsNotNone(getattr(fit, name))
            self.assertIn("Proctor 2014", source)
        self.assertIn("published", LEVELS)


if __name__ == "__main__":
    unittest.main()
