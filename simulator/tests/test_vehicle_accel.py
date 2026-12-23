"""The compiled loops of the vehicle step against the NumPy formulas they stand in for."""
import unittest
from unittest import mock

import numpy as np

from qysim import _vehicle_accel
from qysim.engine import Simulator
from qysim.physics import Vehicle, q_from_euler, q_matrix
from qysim.vehicles import VEHICLE_DEFINITIONS

MODELS = tuple(VEHICLE_DEFINITIONS)
STICKS = {"rc_lock": 0, "keep_depth": 1, "right_ud": 1750, "right_wave": 1300, "left_wave": 1500, "left_lr": 1650,
          "left_ud": 1500, "right_lr": 1500}


def moving_vehicle(model, rng):
    """A vehicle somewhere in its working range, in water that differs from place to place."""
    vehicle = Vehicle(model_id=model)
    vehicle.s.q = q_from_euler(*rng.uniform(-.6, .6, 3))
    vehicle.s.omega = rng.uniform(-1., 1., 3)
    vehicle.current_ned = rng.uniform(-1., 1., 3)
    vehicle.current_points = (rng.uniform(-.4, .4, (6, 3)), vehicle.current_ned + rng.uniform(-.3, .3, (6, 3)))
    vehicle.disk_current_ned = vehicle.current_ned + rng.uniform(-.3, .3, (len(vehicle.thrusters), 3))
    return vehicle


@unittest.skipIf(_vehicle_accel.njit is None, "numba is optional")
class CompiledTwinTests(unittest.TestCase):
    def test_uneven_flow_matches_its_reference(self):
        rng = np.random.default_rng(1)
        for model in MODELS:
            for _ in range(200):
                vehicle = moving_vehicle(model, rng)
                rotation, speed = q_matrix(vehicle.s.q), rng.uniform(-2., 2., 3)
                case = speed, np.array(vehicle.p.linear_drag), rotation
                for ours, reference in zip(vehicle._uneven_flow_wrench(*case), vehicle.uneven_flow_reference(*case)):
                    np.testing.assert_allclose(ours, reference, rtol=0., atol=1e-11)

    def test_propeller_inflow_matches_its_reference(self):
        rng = np.random.default_rng(2)
        for model in MODELS:
            for _ in range(200):
                vehicle = moving_vehicle(model, rng)
                count = len(vehicle.thrusters)
                shaft = rng.uniform(-1., 1., count) * (rng.random(count) > .2)      # some propellers stand still
                wet = rng.uniform(0., 1., count) * (rng.random(count) > .2)         # and some disks are dry
                state = shaft, rng.uniform(-2., 2., 3), vehicle.s.omega
                for options in ((), (q_matrix(vehicle.s.q),), (None, wet), (q_matrix(vehicle.s.q), wet)):
                    np.testing.assert_allclose(vehicle._flow_factor(*state, *options),
                                               vehicle.flow_factor_reference(*state, *options), rtol=0., atol=1e-13)

    def test_the_first_tick_has_nothing_left_to_compile(self):
        def versions():
            return [len(loop.signatures) for loop in (_vehicle_accel.uneven_flow, _vehicle_accel.flow_factor)]
        for model in MODELS:
            sim = Simulator("open_water", seed=4, model_id=model)
            built = versions()
            for depth in (3., .1):
                sim.vehicle.s.pos[2] = depth
                sim.step()
            self.assertEqual(versions(), built, model)

    def test_a_flight_is_the_same_without_the_compiler(self):
        def fly(model):
            sim = Simulator("open_water", seed=4, model_id=model)
            for _ in range(300):
                sim.apply_viewer_rc(STICKS)
                sim.step()
            state = sim.vehicle.s
            return np.concatenate((state.pos, state.q, state.vel, state.omega))
        for model in MODELS:
            compiled = fly(model)
            with mock.patch.multiple(_vehicle_accel, uneven_flow=None, flow_factor=None):
                plain = fly(model)
            # Round-off only. A sensor that rounds its reading may turn it into one step of that instrument.
            np.testing.assert_allclose(compiled, plain, rtol=0., atol=2e-3, err_msg=model)


if __name__ == "__main__":
    unittest.main()
