"""Integration checks for the moving launch, rig and pilot in the 100 Hz host."""
import math
import unittest
from unittest.mock import patch

import numpy as np

from qysim import scenarios
from qysim.engine import Simulator
from qysim.flow import AiryWave
from qysim.navigation import AutopilotOutput
from qysim.physics import q_matrix, q_rot
from qysim.room import Room
from qysim.sensors import SensorConfig
from qysim.vessel import FAIRLEAD_ARM, YAW_STIFFNESS, SupportVessel
from qysim.world import World


def sea(site="jacket_inspection"):
    return Simulator(site, seed=7, sensor_config=SensorConfig(ideal=False))


class LaunchTests(unittest.TestCase):
    def test_world_and_state_keep_the_nominal_and_moving_endpoints_distinct(self):
        sim = sea()
        rest = sim.world_description()["spool"]
        for _ in range(25):
            sim.step()
        self.assertEqual(sim.world_description()["spool"], rest)
        state = sim.viewer_state()
        ship = state["vessel"]
        self.assertGreater(np.linalg.norm(sim.vessel.spool - rest), .001)
        np.testing.assert_array_equal(ship["spool"], sim.tether.x[0])
        np.testing.assert_allclose(ship["spool"], state["tether"]["nodes"][0], atol=.00051)
        np.testing.assert_allclose(ship["spool_velocity"], sim.tether.v[0], atol=1e-11)
        np.testing.assert_array_equal(ship["line_force_n"], sim.tether.force_on_spool)
        sim.paused = True
        sim.step()
        self.assertEqual(ship, sim.viewer_state()["vessel"])

    def test_fixed_outlets_and_legacy_controls(self):
        for key in ("tutorial_pool", "aquaculture_pen_inside"):
            sim = sea(key)
            self.assertIsNone(sim.vessel)
            self.assertNotIn("vessel", sim.viewer_state())
            if key == "aquaculture_pen_inside":
                self.assertTrue(sim.world_description()["fixed_spool"])
        sc = scenarios.build("open_water", 7)
        sc.spool_pos = (0., 0., 1.)
        with patch.object(scenarios, "build", return_value=sc):
            self.assertIsNone(sea("open_water").vessel)
        self.assertIsNone(Simulator(sensor_config=SensorConfig(ideal=True)).vessel)
        self.assertIsNone(Simulator(support_vessel=False).vessel)
        self.assertIsNotNone(Simulator(sensor_config=SensorConfig(ideal=True), support_vessel=True).vessel)

    def test_deck_release_and_recovery_use_the_live_ship(self):
        sim = sea()
        ship = sim.vessel
        proc = sim.procedure
        proc.action({"action": "begin"})
        for _ in range(90):
            sim.step()
        np.testing.assert_allclose(sim.vehicle.s.pos, ship.spool + q_rot(ship.q, (2., 0., -.5)))
        np.testing.assert_array_equal(sim.tether.force_on_spool, 0.)
        params = sim.tether.p
        proc.action({"action": "skip"})
        proc.action({"action": "tender"})
        proc.action({"action": "lower", "point": "upstream"})
        self.assertIs(params, sim.tether.p)
        np.testing.assert_array_equal(sim.tether.spool, ship.spool)
        behind = q_matrix(ship.q).T @ (sim.vehicle.s.pos - ship.spool)
        np.testing.assert_allclose(behind, [-1., 0., .5], atol=1e-9)
        release_depth = sim.depth
        release_velocity = ship.velocity + np.cross(ship.omega, sim.vehicle.s.pos - ship.pos)
        np.testing.assert_allclose(sim.vehicle.world_velocity(), release_velocity)
        proc.action({"action": "water_confirm"})
        sim.step()
        self.assertAlmostEqual(sim.depth, release_depth, delta=.01)
        self.assertFalse(sim.world.events)
        proc.action({"action": "recover"})
        for _ in range(700):
            sim.step()
            if proc.phase == "post":
                break
            self.assertGreaterEqual(sim.depth, 0.)
            self.assertLess((q_matrix(ship.q).T @ (sim.vehicle.s.pos - ship.spool))[0], -.5)
        self.assertEqual(proc.phase, "post")
        sim.step()
        np.testing.assert_allclose(sim.vehicle.s.pos, ship.spool + q_rot(ship.q, (2., 0., -.5)))

    def test_unlock_and_subsequent_lock_do_not_teleport_the_vehicle(self):
        for keep in (0, 1):
            sim = sea()
            sim.step()
            start = sim.launch_position.copy()
            np.testing.assert_array_equal(sim.vehicle.s.pos, start)
            sim.rc_physical.rc_lock = 0
            sim.rc_physical.keep_depth = keep
            sim.rc_physical.right_ud = 1820
            for _ in range(50):
                sim.step()
            pos = sim.vehicle.s.pos.copy()
            self.assertGreater(np.linalg.norm(pos - start), .01)
            sim.rc_physical.rc_lock = 1
            sim.step()
            self.assertLess(np.linalg.norm(sim.vehicle.s.pos - pos), .02)
            self.assertTrue(sim._spawn_framing_released)

    def test_releasing_into_three_knot_flow_does_not_advance_the_gland_twice(self):
        sim = Simulator("incident_current", seed=0, support_vessel=True)
        proc = sim.procedure
        proc.action(dict(action="begin", flow="deck", checks="crew"))
        proc.action(dict(action="tender"))
        proc.action(dict(action="lower", point="upstream"))
        for _ in range(600):
            sim.step()
        tension = sim.tether.tension_rov
        self.assertGreater(tension, 1.)
        proc.action(dict(action="water_confirm"))
        sim.step()
        # The vehicle is still locked, and position and velocity are continuous on release.
        self.assertLess(abs(sim.tether.tension_rov - tension), .1 * tension)

    def test_no_preflight_impact_while_waiting_for_the_crew(self):
        sim = Simulator("wreck_survey", seed=0, support_vessel=True)
        proc = sim.procedure
        proc.action(dict(action="begin", flow="deck", checks="crew"))
        proc.action(dict(action="tender"))
        proc.action(dict(action="lower", point="upstream"))
        for _ in range(350):
            sim.step()
        self.assertFalse(sim.world.events)
        self.assertFalse(sim.tether.broken)
        self.assertFalse(proc.can_unlock)
        np.testing.assert_allclose(sim.vehicle.s.pos, sim.vessel.spool + q_rot(sim.vessel.q, (-1., 0., .5)))
        gland = sim.vehicle.s.pos + q_rot(sim.vehicle.s.q, sim.tether.gland_body)
        np.testing.assert_allclose(sim.tether.x[-1], gland, atol=1e-10)
        proc.action(dict(action="water_confirm"))
        self.assertTrue(proc.can_unlock)
        self.assertFalse(proc.supported)

    def test_depth_only_navigation_releases_launch_framing(self):
        sim = sea()
        sim.rc_physical.rc_lock = 0
        sim.nav.mode = "H_NAVI"
        out = AutopilotOutput(depth=7.)
        with patch.object(sim.nav, "dvl_lost", return_value=out), patch.object(sim.nav, "step", return_value=out):
            sim.step()
        self.assertEqual(sim.controller.depth_hold, 7.)
        self.assertTrue(sim._spawn_framing_released)

    def test_wave_phase_changes_inclined_disk_loading_only_near_the_surface(self):
        sim = sea("open_water")
        v = sim.vehicle
        flow = sim.world.current
        flow.wave = AiryWave(.8, 4., 0.)
        v.s.pos[:] = 0.
        sim._sample_flow(v.s)
        np.testing.assert_array_equal(v._immersion(), 1.)
        flow.step_gust(2.)
        sim._sample_flow(v.s)
        np.testing.assert_array_equal(v._immersion(), 0.)
        v.s.pos[2] = 2.
        sim._sample_flow(v.s)
        self.assertIsNone(v.disk_surface)
        np.testing.assert_array_equal(v._immersion(), 1.)

    def test_room_loads_sum_once_and_vehicles_keep_their_own_launch(self):
        room = Room(sea())
        room.join(now=0.)
        player = room.join(now=0.)
        primary, other = room.vehicles.values()
        ship = primary.vessel
        np.testing.assert_array_equal(other.sensors.position(other), other.launch_position)
        self.assertIs(other.vessel, ship)
        primary.tether.force_on_spool[:] = (10., -2., 1.)
        other.tether.force_on_spool[:] = (-1., 4., 2.)
        with patch.object(ship, "step", wraps=ship.step) as advance:
            room.step(.01)
            advance.assert_called_once()
            np.testing.assert_array_equal(advance.call_args.args[2], (9., 2., 3.))
        np.testing.assert_array_equal(other.vehicle.s.pos, other.launch_position)
        self.assertGreater(np.linalg.norm(other.launch_position - primary.launch_position), 1.5)
        state = room.state(player)
        for vehicle in state["vehicles"]:
            self.assertEqual(vehicle["vessel"]["spool"], state["vessel"]["spool"])
        room.select_model(player.vehicle_id, "falcon")
        self.assertIs(other.vessel, ship)
        np.testing.assert_array_equal(other.sensors.position(other), other.launch_position)
        np.testing.assert_array_equal(other.tether.spool, ship.spool)
        room.reset()
        self.assertIsNot(primary.vessel, ship)
        self.assertIs(primary.vessel, other.vessel)
        np.testing.assert_array_equal(other.sensors.position(other), other.launch_position)
        np.testing.assert_array_equal(other.tether.spool, primary.scenario.spool_pos)
        room.reset("tutorial_pool")
        self.assertIsNone(primary.vessel)
        self.assertIsNone(other.vessel)

    def test_simultaneous_launch_has_no_vehicle_collision_impulse(self):
        room = Room(sea("open_water"))
        for i in range(room.capacity):
            player = room.join(name=str(i), now=0.)
            proc = room.vehicles[player.vehicle_id].procedure
            proc.action(dict(action="begin", flow="deck", checks="crew"))
            proc.action(dict(action="tender"))
            proc.action(dict(action="lower", point="upstream"))
        for _ in range(10):
            room.step(.01)
            for sim in room.vehicles.values():
                np.testing.assert_array_equal(sim.tool_wrench, 0.)
                self.assertLess(np.linalg.norm(sim.vehicle.s.vel), .5)

    def test_freeze_follows_guide_without_paying_out_or_loading_the_ship(self):
        room = Room(sea())
        room.join(now=0.)
        room.join(now=0.)
        pilot, student = room.vehicles.values()
        student.paused = True
        student.tether.reel_command("pay_out")
        frozen = student.tether
        length = frozen.length
        nodes = frozen.x[1:].copy()
        frozen.force_on_spool[:] = 500.
        expected = pilot.tether.force_on_spool.copy()
        guide = pilot.vessel.spool.copy()
        with patch.object(pilot.vessel, "step", wraps=pilot.vessel.step) as advance:
            room.step(.01)
            np.testing.assert_array_equal(advance.call_args.args[2], expected)
        for _ in range(20):
            room.step(.01)
        self.assertEqual(student.t, 0.)
        self.assertEqual(frozen.length, length)
        np.testing.assert_array_equal(frozen.x[1:], nodes)
        np.testing.assert_array_equal(frozen.force_on_spool, 0.)
        np.testing.assert_array_equal(frozen.x[0], pilot.vessel.spool)
        self.assertGreater(np.linalg.norm(guide - frozen.x[0]), .001)

    def test_stern_yaw_and_rigid_velocity_follow_mooring_geometry(self):
        world = World(32.)
        ship = SupportVessel((0, 0, 0), (-1, 0, 0))
        for _ in range(3000):
            ship.step(.01, world, (0, 600, 0))
        yaw = math.atan2(q_matrix(ship.q)[1, 0], q_matrix(ship.q)[0, 0])
        self.assertLess(yaw, 0.)
        self.assertAlmostEqual(yaw * YAW_STIFFNESS, -FAIRLEAD_ARM * 600 * math.cos(yaw), delta=.01)
        self.assertGreater(ship.spool[1], ship.pos[1])
        world.current.wave = AiryWave(.45, 4., 75.)
        for _ in range(170):
            world.current.step_gust(.01)
            ship.step(.01, world)
        arm = np.array([-4., .75, -.1])
        before = ship.pos + q_rot(ship.q, arm)
        dt = 1e-6
        ship.step(dt, world)
        after = ship.pos + q_rot(ship.q, arm)
        expected = ship.velocity + np.cross(ship.omega, after - ship.pos)
        np.testing.assert_allclose((after - before) / dt, expected, atol=2e-7)
        world.current.wave = None
        for _ in range(3000):
            ship.step(.01, world)
        np.testing.assert_allclose(ship.spool, (0, 0, 0), atol=1e-5)


if __name__ == "__main__":
    unittest.main()
