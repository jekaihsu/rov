"""X1 against the maker's data sheet: bollard pull and top speed per direction, two thruster sizes, 1.8 kW cap.

The sheet holds claims, not measurements. These tests only check that the model says what the sheet says.
"""
import math
import unittest
from types import SimpleNamespace

import numpy as np

from qysim.engine import Simulator, vehicle_world_source
from qysim.physics import G, KNOT, Vehicle
from qysim.power import PowerSystem
from qysim.rc import RCState
from qysim.vehicles import HYDRO_FITS, X1_SHEET

SHEET = {key: item["value"] for key, item in X1_SHEET.items()}
DIRECTIONS = {"ahead": (0, 1), "astern": (0, -1), "lateral": (1, 1), "vertical": (2, 1)}


def held_over(axis, sign, *, moored):
    """Full stick on one axis, level and far from the surface; moored for bollard pull, free for top speed."""
    vehicle = Vehicle()
    vehicle.p.net_buoyancy = 0.
    vehicle.s.pos[2] = 50.
    vehicle.seabed_depth = 200.
    command = vehicle.deliverable(vehicle.allocate(sign * np.eye(6)[axis]))
    for _ in range(100 if moored else 1500):
        vehicle.step(.01, command)
        vehicle.s.omega[:] = 0.
        vehicle.s.q[:] = (1., 0., 0., 0.)
        if moored:
            vehicle.s.vel[:] = 0.
    return vehicle


def supplied(command, *, lamps, length=0.):
    """Command after the shared electrical limits for a vehicle on ``length`` metres of cable."""
    sim = SimpleNamespace(battery=100., tether=SimpleNamespace(length=length, broken=False), vehicle=Vehicle())
    power = PowerSystem("x1")
    return power, power.apply(sim, np.asarray(command, float), RCState(right_switch=2 if lamps else 0))


class SheetTests(unittest.TestCase):
    def test_bollard_pull_matches_each_published_direction(self):
        for name, (axis, sign) in DIRECTIONS.items():
            with self.subTest(direction=name):
                vehicle = held_over(axis, sign, moored=True)
                pull = sign * float((vehicle.B @ vehicle.s.thrust)[axis]) / G
                self.assertAlmostEqual(pull / SHEET[f"thrust_{name}_kgf"], 1., delta=.03)

    def test_top_speed_matches_each_published_direction(self):
        for name, (axis, sign) in DIRECTIONS.items():
            with self.subTest(direction=name):
                speed = sign * held_over(axis, sign, moored=False).s.vel[axis] / KNOT
                self.assertAlmostEqual(speed / SHEET[f"speed_{name}_kn"], 1., delta=.01)

    def test_four_knot_hold_leaves_thrust_for_the_cable(self):
        vehicle = held_over(0, 1, moored=True)
        vehicle.current_ned = np.array([-SHEET["current_hold_kn"] * KNOT, 0., 0.])
        for _ in range(300):
            vehicle.step(.01, vehicle.allocate(np.eye(6)[0]))
            vehicle.s.vel[:] = 0.
            vehicle.s.omega[:] = 0.
            vehicle.s.q[:] = (1., 0., 0., 0.)
        relative = SHEET["current_hold_kn"] * KNOT
        drag = vehicle.p.linear_drag[0] * relative + vehicle.quad_drag[0] * relative ** 2
        spare = float((vehicle.B @ vehicle.s.thrust)[0]) - drag
        self.assertGreater(spare, 40.)
        self.assertLess(spare, 80.)

    def test_the_stern_resists_more_than_the_bow_and_never_pushes(self):
        vehicle = Vehicle()
        self.assertGreater(vehicle.astern_drag / vehicle.quad_drag[0], 1.2)
        self.assertLess(vehicle.astern_drag / vehicle.quad_drag[0], 1.5)
        rng = np.random.default_rng(3)
        for velocity in rng.uniform(-2., 2., (50, 3)):
            coefficients = vehicle.drag_coefficients(velocity)
            np.testing.assert_array_equal(coefficients[1:], vehicle.quad_drag[1:])
            self.assertEqual(coefficients[0], vehicle.astern_drag if velocity[0] < 0. else vehicle.quad_drag[0])
        falcon = Vehicle(model_id="falcon")
        self.assertIsNone(falcon.astern_drag)
        self.assertIs(falcon.drag_coefficients(np.array([-1., 0., 0.])), falcon.quad_drag)

    def test_uniform_flow_adds_no_shear_load_when_going_astern(self):
        from qysim.engine import hull_flow_points
        vehicle = Vehicle()
        points = hull_flow_points(vehicle.definition)
        vehicle.current_points = points, np.zeros_like(points)
        lin = np.asarray(vehicle.p.linear_drag)
        force, moment = vehicle._uneven_flow_wrench(np.array([-1.2, .3, .1]), lin, np.eye(3))
        np.testing.assert_allclose(np.r_[force, moment], 0., atol=1e-12)


class ThrusterSizeTests(unittest.TestCase):
    def test_smaller_thrusters_keep_the_propeller_family(self):
        vehicle = Vehicle()
        # Same thrust coefficient: T = Kt rho n^2 D^4 with one Kt for both sizes.
        coefficient = vehicle.rating / (vehicle.rated_rps ** 2 * vehicle.bore ** 4)
        np.testing.assert_allclose(coefficient, coefficient[-1])
        self.assertTrue((vehicle.motor_lag[:4] < vehicle.motor_lag[4]).all())
        self.assertEqual(vehicle.motor_lag[4], vehicle.p.motor_tau)
        self.assertEqual(vehicle.p.thruster_max * vehicle.rating.max(), vehicle.p.thruster_max)

    def test_vehicles_with_one_size_keep_one_size(self):
        for model in ("falcon", "bluerov2_heavy"):
            vehicle = Vehicle(model_id=model)
            fit = HYDRO_FITS[model]
            np.testing.assert_array_equal(vehicle.rating, 1.)
            np.testing.assert_array_equal(vehicle.bore, fit.diameter)
            np.testing.assert_array_equal(vehicle.motor_lag, vehicle.p.motor_tau)
            command = np.linspace(-1., 1., len(vehicle.thrusters))
            self.assertIs(vehicle.deliverable(command), command)

    def test_wash_of_a_half_size_thruster_is_half(self):
        sim = Simulator("open_water", seed=2)
        sim.vehicle.s.thrust[:] = sim.vehicle.p.thruster_max
        sim.vehicle.efflux_ratio[:] = 1.
        source = vehicle_world_source(sim)
        carried = [magnitude for _, _, magnitude in source["jets"]]
        np.testing.assert_allclose(carried, sim.vehicle.p.thruster_max * sim.vehicle.rating)


class SupplyCapTests(unittest.TestCase):
    def test_each_single_axis_fits_under_the_cap_with_lamps_off(self):
        vehicle = Vehicle()
        for axis in (0, 1, 2, 5):
            for sign in (-1., 1.):
                for length in (0., 350.):
                    power, out = supplied(vehicle.allocate(sign * np.eye(6)[axis]), lamps=False, length=length)
                    self.assertGreater(power.scale, .995)
                    self.assertLessEqual(power.demand_w, SHEET["subsea_power_w"] + 1e-6)
                    self.assertTrue(np.isfinite(out).all())

    def test_lamps_and_combined_sticks_share_the_cap(self):
        vehicle = Vehicle()
        ahead = vehicle.allocate(np.eye(6)[0])
        power, _ = supplied(ahead, lamps=True)
        self.assertLess(power.scale, 1.)
        self.assertGreater(power.scale, .93)              # two 60 W lamps cost about 5 % of the pull
        everything = vehicle.deliverable(np.ones(6))
        power, out = supplied(everything, lamps=True)
        self.assertAlmostEqual(power.demand_w, SHEET["subsea_power_w"], places=3)
        self.assertLess(power.scale, .75)
        np.testing.assert_allclose(out, everything * power.scale)       # one factor: the force keeps its direction

    def test_branch_power_follows_thruster_size(self):
        size = PowerSystem._branch_size(SimpleNamespace(vehicle=Vehicle()))
        np.testing.assert_allclose(size[4:], 1.)
        np.testing.assert_allclose(size[:4], .5 ** 1.5 / .775)
        self.assertIsNone(PowerSystem._branch_size(SimpleNamespace()))

    def test_full_astern_thrust_costs_rated_power(self):
        vehicle = Vehicle()
        astern = vehicle.allocate(-np.eye(6)[0])
        power, out = supplied(astern, lamps=False)
        self.assertAlmostEqual(float(out[4:].max()), .8, places=6)
        self.assertTrue(math.isclose(power.motor_load[4], 1., rel_tol=1e-9))


if __name__ == "__main__":
    unittest.main()
