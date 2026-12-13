"""Continuity of the supply, branch power accounting, motor cooling and the water column."""
import math
from types import SimpleNamespace
import unittest

import numpy as np

from qysim.engine import Simulator
from qysim.power import PowerSystem
from qysim.rc import RCState
from qysim.thermal import ThermalModel, water_temperature


def rig(model_id="x1"):
    return SimpleNamespace(
        battery=100, tether=SimpleNamespace(length=350, broken=False),
        camera=SimpleNamespace(recording_since=0.0), depth=0.0, power=PowerSystem(model_id),
        vehicle=SimpleNamespace(s=SimpleNamespace(thrust=np.zeros(6)), p=SimpleNamespace(thruster_max=148.0)),
    )


class SupplyContinuity(unittest.TestCase):
    def test_same_tick_open_circuit_stops_recording_only_on_tether_power(self):
        for model in ("x1", "bluerov2_heavy"):
            with self.subTest(model=model):
                sim = Simulator(seed=7, model_id=model)
                sim.rc_physical.rc_lock = 0
                sim.rc_physical.right_ud = 2000
                sim.rc_physical.right_switch = 2
                camera = "QYCameraActionManage"
                self.assertEqual(sim.sdk_call(camera, "start_record", [], {})["status"], "ok")
                # Preload the line past its rated strain to force a real solver failure
                # between the first supply calculation and the first propeller update.
                sim.tether.length *= 0.96
                sim.rc_physical.photo = 1
                sim.step()
                self.assertTrue(sim.tether.broken)
                self.assertEqual(sim.power.lights_on, not sim.power.tether)
                self.assertEqual(sim.camera.recording_since is None, sim.power.tether)
                if sim.power.tether:
                    self.assertFalse(sim.vehicle.s.thrust.any())
                    self.assertEqual(sim.power.current_a, 0)
                    self.assertEqual(sim.sdk_call(camera, "take_photo_normal", [], {})["status"], "error")
                    self.assertFalse(sim.camera.files)
                else:
                    self.assertGreater(sim.power.current_a, 0)
                    self.assertEqual(sim.sdk_call(camera, "get_record_status", [], {})["status"], "ok")

    def test_parted_conductor_disconnects_all_loads_independently_of_trip(self):
        sim = rig()
        power = sim.power
        rc = RCState(right_switch=2)
        demand = np.ones(6)
        power.apply(sim, demand, rc)
        self.assertGreater(power.thruster_w, 0)
        sim.tether.broken = True
        for trip in (power.trip, power.reset):
            trip()
            self.assertFalse(power.apply(sim, demand, rc).any())
            self.assertTrue(power.cutoff)
            self.assertFalse(power.lights_on)
            self.assertFalse(power.motor_load.any())
            self.assertEqual(sum(power.aux_w.values()), 0)
            state = power.state(sim)
            for key in ("available_w", "demand_w", "lights_w", "thruster_w", "bus_v", "current_a", "scale"):
                self.assertEqual(state[key], 0, key)
        sim.tether.broken = False
        self.assertTrue(power.apply(sim, demand, rc).any())
        self.assertTrue(power.lights_on)
        self.assertFalse(power.cutoff)

    def test_battery_vehicle_does_not_lose_electrical_supply_with_its_link(self):
        sim = rig("bluerov2_heavy")
        rc = RCState(right_switch=2)
        demand = np.full(8, 0.3)
        sim.power.apply(sim, demand, rc)
        previous = sim.power.state(sim)
        sim.tether.broken = True
        sim.power.apply(sim, demand, rc)
        self.assertEqual(sim.power.state(sim), previous)
        self.assertGreater(sim.power.current_a, 0)
        self.assertGreater(sim.power.lights_w, 0)

    def test_base_load_cannot_overdraw_current_limit(self):
        sim = rig()
        power = sim.power
        power.values["total_limit_a"] = 0.2
        # 172 W with lights would exceed the ~80 W deliverable, even with motors stopped.
        power.apply(sim, np.zeros(6), RCState(right_switch=2))
        self.assertTrue(power.cutoff)
        self.assertEqual(power.current_a, 0)
        self.assertEqual(power.demand_w, 0)
        power.apply(sim, np.zeros(6), RCState(right_switch=0))
        self.assertFalse(power.cutoff)
        self.assertGreater(power.current_a, 0)
        self.assertLessEqual(power.current_a, 0.2)
        self.assertAlmostEqual(power.loaded_v * power.current_a, power.demand_w)


class BranchHeating(unittest.TestCase):
    def test_heat_tracks_electrical_allocation_even_at_zero_delivered_force(self):
        sim = rig()
        thermal = ThermalModel(6)
        commands = np.array([1., -1., .7, -.9, 0., 1.])
        actual = sim.power.apply(sim, commands, RCState(right_switch=2))
        self.assertTrue(sim.power.limited)
        fractions = np.abs(actual) ** 1.5
        self.assertAlmostEqual(sim.power.thruster_w, fractions.sum() * sim.power.values["thruster_full_w"])
        thermal.step(sim, thermal.p["motor_tau_water_s"])
        rise = thermal.p["motor_rise_water_c"] * (1 - math.exp(-1)) * fractions
        np.testing.assert_allclose(thermal.motor_c, water_temperature(0) + rise)
        self.assertGreater(thermal.mos_c, 38.0)
        # Residual shaft motion with no current cannot continue heating the motors.
        sim.vehicle.s.thrust.fill(sim.vehicle.p.thruster_max)
        sim.power.trip()
        sim.power.apply(sim, commands, RCState())
        thermal.step(sim, thermal.p["motor_tau_water_s"])
        np.testing.assert_allclose(thermal.motor_c, water_temperature(0) + rise * math.exp(-1))

    def test_dry_motor_draw_counts_without_a_water_jet(self):
        sim = rig()
        thermal = ThermalModel(6)
        sim.on_deck = True
        sim.power.apply(sim, np.array([.3, 0, 0, 0, 0, 0]), RCState())
        thermal.step(sim, thermal.p["dry_run_warn_s"])
        self.assertIn("dry_run", thermal.warnings())
        self.assertGreater(thermal.motor_c[0], thermal.motor_c[1])
        sim.on_deck = False
        thermal.step(sim, .01)
        self.assertNotIn("dry_run", thermal.warnings())


class WaterColumn(unittest.TestCase):
    def test_sdk_uses_the_same_ambient_water_temperature_at_depth(self):
        sim = Simulator(seed=7)
        sim.vehicle.s.pos[2] = 350
        rov = sim.sdk_call("QYRovNavigationManage", "get_rov_data", [["rov"]], {})["data"]["rov"]
        self.assertEqual(rov["temperature"], round(water_temperature(350), 1))
        self.assertEqual(sim.sdk_status()["Temp"], round(water_temperature(350)))

    def test_shallow_calibration_and_offshore_interpolation(self):
        self.assertEqual(water_temperature(-1), water_temperature(0))
        self.assertEqual(water_temperature(20), 23.)
        self.assertAlmostEqual(water_temperature(125), (22.12 + 18.66) / 2)
        self.assertAlmostEqual(water_temperature(350), 10.96)
        self.assertEqual(ThermalModel(1, depth=350).motor_max_c, water_temperature(350))
        samples = np.array([water_temperature(depth) for depth in range(2001)])
        self.assertTrue((np.diff(samples) <= 0).all())
        self.assertGreater(samples.min(), 0)
        self.assertEqual(samples[-1], samples[1700])
