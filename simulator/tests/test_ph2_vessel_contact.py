"""Relative impact, clearance and event regressions for the moving support vessel."""
from types import SimpleNamespace
import unittest

import numpy as np

from qysim.engine import Simulator
from qysim.hull_contact import HullContact, MATERIALS
from qysim.physics import Vehicle, q_from_euler, q_matrix
from qysim.vessel import FAIRLEAD_ARM, SupportVessel
from qysim.vessel_contact import _clearance, resolve_vessel_contact
from qysim.world import World


def rig():
    ship = SupportVessel((-FAIRLEAD_ARM, 0., 0.), (-20., 0., 2.))
    vehicle = Vehicle()
    return SimpleNamespace(vehicle=vehicle, vessel=ship, world=World(30.), hull_contact=HullContact(vehicle),
                           procedure=SimpleNamespace(supported=False), vehicle_id="pilot", t=0.)


def clearance(sim):
    state = sim.vehicle.s
    points = state.pos + sim.hull_contact.points @ q_matrix(state.q).T
    local = (points - sim.vessel.pos) @ q_matrix(sim.vessel.q)
    return _clearance(local, sim.hull_contact.radii)[0].min()


class VesselContactTests(unittest.TestCase):
    def test_procedure_launch_is_clear_and_free_flight_can_hit_the_same_stern(self):
        sim = Simulator("open_water", seed=7, support_vessel=True)
        for action in ("begin", "skip", "tender", "lower"):
            sim.procedure.action(dict(action=action, point="upstream"))
            sim.step()
        for _ in range(49):
            sim.step()
        self.assertEqual(sim.world.events, [])
        self.assertGreater(clearance(sim), .5)
        sim.procedure.action(dict(action="water_confirm"))
        state = sim.vehicle.s
        ship = sim.vessel
        state.q = ship.q
        rotation = q_matrix(ship.q)
        state.pos = ship.pos + rotation @ [-6.23, 0., .2]
        state.vel[:] = (1., 0., 0.)
        state.omega[:] = 0.
        sim.tether.layout([ship.spool, state.pos + rotation @ sim.vehicle.definition.gland_body])
        self.assertGreater(clearance(sim), 0.)
        sim.step()
        event, = sim.world.events
        self.assertTrue(event.possible_damage)
        self.assertLess(sim.health.min(), 1.)
        self.assertGreaterEqual(clearance(sim), 0.)

    def test_transom_uses_impact_speed_and_existing_metal_restitution(self):
        sim = rig()
        state = sim.vehicle.s
        state.pos[:] = (-6.22, 0., .2)
        state.vel[0] = 1.
        sim.hull_contact.impulse_ns = 2.
        resolve_vessel_contact(sim, .01)
        event, = sim.world.events
        self.assertEqual(event.speed, 1.)
        self.assertTrue(event.possible_damage)
        self.assertEqual(event.vehicle_id, "pilot")
        self.assertEqual(event.where, "front")
        self.assertAlmostEqual(sim.hull_contact.impulse_ns, 2. + event.impulse_ns, delta=.00051)
        self.assertAlmostEqual(state.vel[0], -MATERIALS["steel"][0])
        self.assertAlmostEqual(state.accel[0], (state.vel[0] - 1.) / .01)
        self.assertGreaterEqual(clearance(sim), 0.)
        self.assertEqual(sim.world.obstacles, [])

    def test_pitched_moving_stern_strikes_a_stationary_vehicle(self):
        sim = rig()
        state = sim.vehicle.s
        state.pos[:] = (-4.8, .62, 1.26)
        sim.vessel._heave.rate = .2
        sim.vessel._pitch.rate = .1
        # At the stopped propeller guard, downward surface speed = .2 + 4.8 * .1.
        resolve_vessel_contact(sim, .01)
        event, = sim.world.events
        self.assertEqual(event.speed, .68)
        self.assertEqual(event.severity, "hard")
        self.assertAlmostEqual(state.vel[2], .68 * (1. + MATERIALS["steel"][0]))
        self.assertGreaterEqual(clearance(sim), 0.)

    def test_matching_a_rotating_ship_gives_no_kick(self):
        sim = rig()
        ship = sim.vessel = SupportVessel((2., 4., 0.), (-5., -1., 1.))
        ship._pitch.value = .08
        ship._roll.value = -.04
        ship._yaw.rate = .12
        ship._pitch.rate = -.1
        ship._roll.rate = .24
        ship._velocity[:] = (-.3, .08)
        ship._heave.rate = .1
        state = sim.vehicle.s
        state.q = ship.q
        rotation = q_matrix(ship.q)
        state.pos = ship.pos + rotation @ (-6.22, 0., .2)
        velocity = rotation.T @ (ship.velocity + np.cross(ship.omega, state.pos - ship.pos))
        spin = rotation.T @ ship.omega
        state.vel[:] = velocity
        state.omega[:] = spin
        self.assertLess(clearance(sim), 0.)
        resolve_vessel_contact(sim, .01)
        np.testing.assert_allclose(state.vel, velocity, atol=1e-12)
        np.testing.assert_allclose(state.omega, spin, atol=1e-12)
        self.assertAlmostEqual(sim.hull_contact.impulse_ns, 0.)
        self.assertGreaterEqual(clearance(sim), 0.)

    def test_keel_skeg_and_rudder_separate_without_injecting_energy(self):
        for pose in ((.5, 0., .74), (-4.8, 0., 1.), (-5.47, .62, 1.225), (-5.47, -.62, 1.225)):
            with self.subTest(pose=pose):
                sim = rig()
                state = sim.vehicle.s
                state.pos[:] = pose
                state.vel[2] = -1.
                mass = sim.vehicle.mass_matrix
                resolve_vessel_contact(sim, .01)
                self.assertGreater(state.pos[2], pose[2])
                self.assertGreaterEqual(clearance(sim), 0.)
                velocity = np.r_[state.vel, state.omega]
                self.assertLess(velocity @ mass @ velocity, mass[2, 2])

    def test_persistent_contact_logs_once_then_rearms(self):
        sim = rig()
        for tick in range(60):
            sim.t = tick * .01
            sim.vehicle.s.pos[:] = (-6.22, 0., .2)
            sim.vehicle.s.vel[0] = .02
            resolve_vessel_contact(sim, .01)
        self.assertEqual(len(sim.world.events), 1)
        sim.t += .4
        resolve_vessel_contact(sim, .01)
        self.assertEqual(len(sim.world.events), 2)

    def test_far_bow_clearance_and_prescribed_launch_are_untouched(self):
        sim = rig()
        for x, z, supported in ((0., 12., False), (5., .2, False), (-6.95, .5, False), (-4., -.5, True)):
            sim.procedure.supported = supported
            sim.vehicle.s.pos[:] = (x, 0., z)
            resolve_vessel_contact(sim, .01)
            np.testing.assert_array_equal(sim.vehicle.s.pos, [x, 0., z])
        sim.vessel = None
        sim.procedure.supported = False
        resolve_vessel_contact(sim, .01)
        self.assertEqual(sim.world.events, [])

    def test_embedded_poses_remain_bounded_in_the_tight_stern_clearances(self):
        sim = rig()
        rng = np.random.default_rng(5)
        state = sim.vehicle.s
        for _ in range(50):
            state.pos[:] = rng.uniform([-6.1, -1.31, .08], [-2.4, 1.31, 1.38])
            state.q = q_from_euler(*rng.uniform(-.7, .7, 3))
            before = state.pos.copy()
            resolve_vessel_contact(sim, .01)
            self.assertGreaterEqual(state.pos[2], 0.)
            self.assertGreaterEqual(clearance(sim), -1e-9)
            self.assertLess(np.linalg.norm(state.pos - before), 1.6)
