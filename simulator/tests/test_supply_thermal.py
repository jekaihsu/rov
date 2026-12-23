"""Electrical operating points, accessory loads and thermal feedback regression tests."""
import math
import unittest
from types import SimpleNamespace

import numpy as np

from qysim.engine import Simulator
from qysim.power import PowerSystem
from qysim.rc import RCState
from qysim.thermal import ThermalModel, water_temperature


class SupplyTests(unittest.TestCase):
    def test_conductor_drop_and_power_balance(self):
        power = PowerSystem("x1")
        sim = SimpleNamespace(battery=100, tether=SimpleNamespace(length=10))
        previous = math.inf
        for length, fraction in ((10, .3), (100, .3), (100, .6)):
            sim.tether.length = length
            power.apply(sim, np.full(6, fraction), RCState())
            resistance = length * power.values["loop_ohm_m"]
            self.assertAlmostEqual(power.loaded_v, power.values["source_v"] - resistance * power.current_a)
            self.assertAlmostEqual(power.demand_w, power.loaded_v * power.current_a)
            self.assertLess(power.loaded_v, previous)
            previous = power.loaded_v

    def test_rated_tether_keeps_full_budget(self):
        # Published X1 range: 350 m of tether. Full demand there is power-limited, not voltage-derated.
        power = PowerSystem("x1")
        sim = SimpleNamespace(battery=100, tether=SimpleNamespace(length=350))
        rc = RCState(right_switch=2)
        commands = np.array([1, -1, 1, -1, 1, -1])
        out = power.apply(sim, commands, rc)
        self.assertFalse(power.voltage_limited)
        self.assertGreater(power.loaded_v, power.values["derate_v"])
        self.assertAlmostEqual(power.demand_w, power.values["available_w"], places=3)
        state = power.state(sim)
        self.assertEqual(state["available_w"], 1800)     # maker's sheet: subsea unit 1.8 kW at most
        self.assertLessEqual(state["demand_w"], state["available_w"])
        np.testing.assert_allclose(out, commands * power.scale)
        # One thruster at full is within its branch limit along the whole rated tether.
        self.assertEqual(power.apply(sim, np.array([1., 0, 0, 0, 0, 0]), rc)[0], 1.0)

    def test_available_reading_follows_deliverable_budget(self):
        power = PowerSystem("x1")
        sim = SimpleNamespace(battery=60, tether=SimpleNamespace(length=350))
        power.apply(sim, np.ones(6), RCState())
        state = power.state(sim)
        self.assertTrue(state["limited"])
        self.assertLess(state["available_w"], power.available_w(sim))
        self.assertLessEqual(state["demand_w"], state["available_w"] + 1)

    def test_shared_and_single_motor_current(self):
        power = PowerSystem("x1")
        sim = SimpleNamespace(battery=100, tether=SimpleNamespace(length=200))
        rc = RCState(right_switch=2)
        power.values["total_limit_a"] = 1.5              # about 1.1 kW at 750 V, under the 1.8 kW budget
        commands = np.array([1, -.7, .5, -1, .3, .8])
        out = power.apply(sim, commands, rc)
        np.testing.assert_allclose(out / commands, power.scale)
        self.assertGreater(power.scale, 0)
        self.assertLess(power.scale, 1)
        self.assertAlmostEqual(power.current_a, 1.5)
        self.assertFalse(power.voltage_limited)
        power.values["branch_limit_a"] = 0.5             # half of one full longitudinal motor
        out = power.apply(sim, commands[:1], rc)
        self.assertAlmostEqual(power.values["thruster_full_w"] * out[0] ** 1.5 / power.loaded_v, 0.5)

    def test_battery_has_no_pack_current_limit_or_derate(self):
        # Model O: the published map owns the voltage effect; full forward is never scaled here.
        power = PowerSystem("bluerov2_heavy")
        sim = SimpleNamespace(battery=40)
        forward = np.array([1, 1, -1, -1, 0, 0, 0, 0])
        out = power.apply(sim, forward, RCState(right_switch=2))
        self.assertEqual(power.scale, 1.0)
        np.testing.assert_array_equal(out, forward)
        self.assertIsNone(power.bus_v)
        # All eight at full would pull the loaded pack under cutoff: that, not a pack current limit, binds.
        power.apply(sim, np.ones(8), RCState(right_switch=2))
        self.assertTrue(power.voltage_limited)
        self.assertAlmostEqual(power.loaded_v, power.values["cutoff_v"], places=4)

    def test_loaded_cutoff_and_recovery(self):
        power = PowerSystem("bluerov2_heavy")
        sim = SimpleNamespace(battery=.5)
        full = np.ones(8)
        self.assertGreater(power.apply(sim, full, RCState())[0], 0)
        self.assertTrue(power.voltage_limited)
        self.assertGreater(power.loaded_v, power.values["cutoff_v"])
        self.assertFalse(power.apply(sim, full, RCState(right_switch=2)).any())
        self.assertTrue(power.cutoff)
        self.assertFalse(power.apply(sim, full, RCState()).any())
        sim.battery = 5
        self.assertGreater(power.apply(sim, full, RCState())[0], 0)

    def test_allocation_is_deterministic(self):
        sim = SimpleNamespace(battery=80, tether=SimpleNamespace(length=300))
        commands = np.array([.9, -.4, .2, -1, .6, .1])
        first = PowerSystem("x1").apply(sim, commands, RCState(right_switch=1))
        second = PowerSystem("x1").apply(sim, commands, RCState(right_switch=1))
        np.testing.assert_array_equal(first, second)

    def test_limits_keep_direction_with_sensor_feedback_holds(self):
        # PE hold controllers act on sensor estimates; the supply must still only scale their output.
        sim = Simulator()
        sim.rc_physical.rc_lock = 0
        sim.rc_physical.keep_depth = 1
        sim.rc_physical.assist = 2
        sim.rc_physical.right_ud = 2000
        sim.rc_physical.right_wave = 1900
        sim.rc_physical.left_lr = 1800
        sim.battery = 55     # instructor supply sag: low-voltage derate and a smaller budget
        original = sim.power.apply
        pairs = []

        def recorded(owner, thr, rc):
            out = original(owner, thr, rc)
            pairs.append((np.array(thr, float), np.array(out, float), owner.power.scale))
            return out

        sim.power.apply = recorded
        for _ in range(300):
            sim.step()
        limited = [pair for pair in pairs if pair[2] < 1.0]
        self.assertTrue(limited)
        for command, delivered, scale in pairs:
            self.assertGreaterEqual(scale, 0.0)
            np.testing.assert_allclose(delivered, command * scale, atol=1e-12)

    def test_accessory_demand(self):
        sim = Simulator(model_id="bluerov2_heavy")
        sim.step()
        idle = sim.power.demand_w
        sim.camera.recording_since = 0
        sim.rc_physical.right_switch = 2
        sim.step()
        self.assertAlmostEqual(sim.power.demand_w, idle + sim.power.values["record_w"] + sim.power.lights_w)
        self.assertGreater(min(sim.power.aux_w.values()), 0)


class ThermalTests(unittest.TestCase):
    def test_one_time_constant_heating_and_cooling(self):
        model = ThermalModel(1)
        sim = SimpleNamespace(depth=0, vehicle=SimpleNamespace(s=SimpleNamespace(thrust=np.ones(1)),
                                                               p=SimpleNamespace(thruster_max=1)))
        tau = model.p["motor_tau_water_s"]
        model.step(sim, tau)
        ambient = water_temperature(0)
        rise = model.p["motor_rise_water_c"] * (1 - math.exp(-1))
        self.assertAlmostEqual(model.motor_c[0], ambient + rise)
        sim.vehicle.s.thrust[:] = 0
        model.step(sim, tau)
        self.assertAlmostEqual(model.motor_c[0], ambient + rise * math.exp(-1))

    def test_overheat_reduces_physical_thrust(self):
        sim = Simulator()
        sim.rc_physical.rc_lock = 0
        sim.rc_physical.right_ud = 1900
        for _ in range(10):         # the command takes 30 ms to reach the motors
            sim.step()
        self.assertGreater(sim.power.thruster_w, 0)
        sim.thermal.injected_c = 90
        before = np.linalg.norm(sim.vehicle.s.thrust)
        sim.step()
        self.assertLess(np.linalg.norm(sim.vehicle.s.thrust), before)
        self.assertTrue(sim.viewer_state()["thermal"]["derated"])
        self.assertEqual(sim.power.thruster_w, 0)

    def test_trip_latches_until_below_warning(self):
        model = ThermalModel(1)
        sim = SimpleNamespace(depth=0, vehicle=SimpleNamespace(s=SimpleNamespace(thrust=np.zeros(1)),
                                                               p=SimpleNamespace(thruster_max=1)))
        warn = model.p["motor_warn_c"]
        band = model.p["derate_band_c"]
        model.motor_c[:] = warn + band / 2
        model.step(sim, 1e-3)
        self.assertFalse(model.tripped)
        self.assertAlmostEqual(model.thrust_scale, 0.5, places=2)
        model.motor_c[:] = warn + band + 1
        model.step(sim, 1e-3)
        self.assertTrue(model.tripped)
        self.assertEqual(model.thrust_scale, 0.0)
        # Cooling back into the derate band does not restart the motors.
        model.motor_c[:] = warn + band / 2
        model.step(sim, 1e-3)
        self.assertTrue(model.tripped)
        self.assertEqual(model.thrust_scale, 0.0)
        model.motor_c[:] = warn - 1
        model.step(sim, 1e-3)
        self.assertFalse(model.tripped)
        self.assertEqual(model.thrust_scale, 1.0)
        self.assertTrue(model.state()["derated"] is False and model.state()["tripped"] is False)

    def test_sustained_full_thrust_in_water_settles_without_trip(self):
        # Thermal feedback: derating lowers heat, so continuous full thrust settles near the warning
        # temperature instead of cycling through trips.
        model = ThermalModel(6)
        thrust = np.ones(6)
        sim = SimpleNamespace(depth=5, vehicle=SimpleNamespace(s=SimpleNamespace(thrust=thrust),
                                                               p=SimpleNamespace(thruster_max=1)))
        for _ in range(1800):
            sim.vehicle.s.thrust = np.ones(6) * model.thrust_scale
            model.step(sim, 1.0)
        self.assertFalse(model.tripped)
        self.assertGreater(model.thrust_scale, 0.85)
        self.assertLess(model.motor_max_c, model.p["motor_warn_c"] + 3)
