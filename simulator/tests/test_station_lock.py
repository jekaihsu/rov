"""Local inspection mode. Braking must use navigation feedback and must not alter stick or SDK commands."""
import unittest

import numpy as np

from qysim.controller import FlightController
from qysim.engine import Simulator
from qysim.physics import Vehicle, q_from_euler
from qysim.rc import RCState
from qysim.sensors import SensorConfig
from qysim.room import Room
from qysim.server import SimHost
from tools.physics_bench.at_controls import benchmark_simulator, still_water


class LocalStationTests(unittest.TestCase):
    def setUp(self):
        self.vehicle = Vehicle()
        self.vehicle.s.pos[2] = 12
        self.control = FlightController(self.vehicle)

    def tick(self, cmd=None, **options):
        return self.control.update(.01, cmd or {}, 'A', False, True, station_lock=True, **options)

    def test_release_anchors_while_moving_then_steers_back(self):
        vehicle = self.vehicle
        vehicle.s.vel[0] = 1.2
        demand = self.tick()
        self.assertGreater(np.linalg.norm(demand), 0)
        self.assertLess(self.control.last_wrench[0], 0)
        target = self.control.station.target.copy()
        vehicle.s.pos[0] += .3
        vehicle.s.vel[:] = 0
        self.tick({'yaw': .25, 'heave': .4})
        np.testing.assert_equal(target, self.control.station.target)
        self.assertLess(self.control.last_wrench[0], 0)
        self.assertLess(self.control.depth_hold, 12)
        vehicle.s.q = q_from_euler(0, 0, np.pi / 2)
        self.tick()
        self.assertGreater(self.control.last_wrench[1], 0)
        self.tick({'sway': .001})
        self.assertIsNone(self.control.station.target)
        self.assertEqual(self.control.station.status, 'pilot')
        np.testing.assert_allclose(self.control.last_wrench[:2], [0, .001])

    def test_saturation_does_not_wind_up_and_locked_motors_clear_memory(self):
        self.tick()
        self.vehicle.s.pos[1] += 20
        motors = self.tick()
        self.assertEqual(self.control.station.status, 'limited')
        self.assertLessEqual(np.abs(motors).max(), 1.00000001)
        np.testing.assert_array_equal(self.control.station.bias, 0)
        np.testing.assert_array_equal(self.control.update(.01, {}, 'A', True, True, station_lock=True), 0)
        self.assertIsNone(self.control.station.target)
        self.assertEqual(self.control.station.status, 'off')

    def test_assist_modes_have_priority_and_no_station_override(self):
        for assist in (1, 2):
            expected = FlightController(self.vehicle).update(.01, {}, 'A', False, True, assist=assist)
            self.control = FlightController(self.vehicle)
            np.testing.assert_array_equal(self.tick(assist=assist), expected)
            self.assertEqual(self.control.station.status, 'off')

    def test_never_use_truth_to_correct_sensor_error_or_latch_a_stale_position(self):
        sim = benchmark_simulator(still_water)
        measured = sim.sensors.frame
        measured.pos[:2] = [12, -7]
        measured.vel_world[:2] = 0
        self.tick(measured=measured)
        np.testing.assert_equal(self.control.station.target, [12, -7])
        self.vehicle.s.pos[0] = 15
        self.tick(measured=measured)
        np.testing.assert_allclose(self.control.last_wrench[:2], 0, atol=.001)
        measured.dvl_status = 'coasting'
        self.tick(measured=measured)
        self.assertIsNone(self.control.station.target)
        self.assertEqual(self.control.station.status, 'waiting')
        measured.dvl_status = 'locked'
        measured.pos[0] += 1
        self.tick(measured=measured)
        np.testing.assert_equal(self.control.station.target, [13, -7])


class StationPacketTests(unittest.TestCase):
    def setUp(self):
        self.sim = benchmark_simulator(still_water)
        self.host = SimHost(self.sim)

    def request(self, **rc):
        self.host.handle_viewer({'type': 'rc', 'rc': {'rc_lock': 0, 'keep_depth': 1, **rc}})
        self.sim.step()
        return self.sim.viewer_state()['assist']['station_lock']

    def test_packet_scoping_partial_controller_and_release_on_disconnect(self):
        self.assertTrue(self.sim.viewer_state()['assist']['station_lock_supported'])
        self.assertEqual(self.request(station_lock=True), 'holding')
        bridge = RCState(rc_lock=0, right_ud=1600).as_dict()
        self.assertNotIn('station_lock', bridge)
        self.sim.apply_viewer_rc(bridge, partial=True)
        self.sim.step()
        self.assertEqual(self.sim.controller.station.status, 'pilot')
        self.assertEqual(self.request(), 'off')
        for invalid in ('ON', 1, [], None, {}):
            self.assertEqual(self.request(station_lock=invalid), 'off')
        self.assertEqual(self.request(right_ud=1500, station_lock=True), 'holding')
        Room.lock(self.sim)
        self.assertFalse(self.sim.rc_physical.station_lock)
        self.assertIsNone(self.sim.controller.station.target)

    def test_ideal_sensors_never_offer_or_use_truth_based_station_lock(self):
        sim = Simulator('open_water', 7, sensor_config=SensorConfig(ideal=True))
        sim.apply_viewer_rc({'station_lock': True, 'rc_lock': 0})
        sim.step()
        state = sim.viewer_state()
        self.assertNotIn('station_lock_supported', state['assist'])
        self.assertNotIn('station_lock', state['rc'])
        self.assertFalse(sim.rc_physical.station_lock)
        self.assertEqual(sim.controller.station.status, 'off')

    def test_loss_goes_manual_and_reacquisition_does_not_chase_old_target(self):
        self.assertEqual(self.request(station_lock=True), 'holding')
        self.sim.sensors.set_fault('dvl', 1.0)
        self.assertEqual(self.request(station_lock=True, right_ud=1700), 'lost')
        self.assertGreater(self.sim.controller.last_wrench[0], 0)
        self.assertIsNone(self.sim.controller.station.target)
        self.sim.sensors.clear_fault('dvl')
        self.sim.apply_viewer_rc({'station_lock': True, 'right_ud': 1500})
        self.sim.sensors.frame.pos[0] += 4
        for _ in range(200):
            self.sim.step()
            if self.sim.controller.station.target is not None:
                break
        self.assertEqual(self.sim.controller.station.status, 'holding')
        np.testing.assert_equal(self.sim.controller.station.target, self.sim.sensors.frame.pos[:2])

    def test_sdk_takeover_suppresses_a_viewer_request(self):
        self.assertEqual(self.request(station_lock=True), 'holding')
        self.sim.sdk_call('QYRovControllerManage', 'set_remote_control_status', ['ON'], {})
        self.assertEqual(self.request(station_lock=True), 'off')
        self.assertIsNone(self.sim.controller.station.target)
