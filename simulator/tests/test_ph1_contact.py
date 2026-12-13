"""Rigid impacts must honour normal separation and the friction cone at the same time."""
import unittest

import numpy as np

from qysim.hull_contact import HullContact, MATERIALS
from qysim.physics import Vehicle, q_from_euler, q_matrix
from qysim.trim import Part, assemble
from qysim.vehicles import VEHICLE_DEFINITIONS
from qysim.world import World


def velocity(vehicle):
    return np.concatenate((vehicle.s.vel, vehicle.s.omega))


def contact_speed(vehicle, arm):
    return vehicle.s.vel + np.cross(vehicle.s.omega, arm)


class WetContactTests(unittest.TestCase):
    def test_pitched_skid_cannot_keep_cutting_into_mud_or_rebound_from_it(self):
        for pitch in (-30, -15, -5, 5, 15, 30):
            with self.subTest(pitch=pitch):
                vehicle = Vehicle()
                hull = HullContact(vehicle)
                world = World(10.)
                world.configure_silt("mud")
                state = vehicle.s
                state.q = q_from_euler(0., np.deg2rad(pitch), 0.)
                rotation = q_matrix(state.q)
                bottom = hull.points @ rotation[2] + hull.radii
                low = np.isclose(bottom, bottom.max())
                arm = (hull.points[low] + hull.radii[low, None] * rotation[2]).mean(axis=0)
                state.pos[2] = world.seabed_depth - bottom.max()
                state.vel[:] = np.array([1., 0., .4]) @ rotation
                before = velocity(vehicle)
                start = state.pos - vehicle.world_velocity() * .01
                hull.resolve(world, vehicle, start, state.q, .01, 0., "pilot")
                point = rotation @ contact_speed(vehicle, arm)
                self.assertAlmostEqual(point[2], 0., places=10)
                self.assertGreater(point[0], 0.)
                after = velocity(vehicle)
                impulse = vehicle.mass_matrix @ (after - before)
                world_impulse = rotation @ impulse[:3]
                self.assertAlmostEqual(-world_impulse[2], hull.impulse_ns)
                self.assertAlmostEqual(-world_impulse[0], MATERIALS["mud"][1] * hull.impulse_ns)
                np.testing.assert_allclose(impulse[3:], np.cross(arm, impulse[:3]), atol=1e-10)
                self.assertLess(after @ vehicle.mass_matrix @ after, before @ vehicle.mass_matrix @ before)

    def test_static_friction_can_arrest_both_tangent_axes(self):
        # Construct the pre-impact state by undoing a known admissible impulse.
        vehicle = Vehicle()
        arm = np.array([.25, -.1144, .18])
        normal = np.array([0., 0., -1.])
        impulse = np.array([1.1, -.7, -10.])
        before = -np.linalg.solve(vehicle.mass_matrix, np.r_[impulse, np.cross(arm, impulse)])
        vehicle.s.vel[:] = before[:3]
        vehicle.s.omega[:] = before[3:]
        load, speed = HullContact.respond(vehicle, arm, normal, 'mud', 0., .01, True)
        self.assertGreater(speed, 0.)
        self.assertAlmostEqual(load, 10.)
        np.testing.assert_allclose(velocity(vehicle), 0., atol=1e-12)

    def test_unequal_normal_loads_brake_each_skid_independently(self):
        normal = np.array([0., 0., -1.])
        contacts = [(i, np.array([x, 0., .18]), normal, 0.) for i, x in enumerate((-.2, .2))]
        results = []
        for pair in (contacts, contacts[::-1]):
            vehicle = Vehicle()
            vehicle.s.vel[:] = (0., 1., .2)
            vehicle.s.omega[:] = (0., 1., 0.)
            before = velocity(vehicle)
            hull = HullContact(vehicle)
            loads, _ = hull.respond_rigid(vehicle, pair, hull.inverse_mass(vehicle), ['mud'] * 2, [True] * 2)
            self.assertGreater(max(loads), 10. * min(loads))
            impulse = vehicle.mass_matrix @ (velocity(vehicle) - before)
            self.assertAlmostEqual(-impulse[2], sum(loads))
            # Both points still slide primarily sideways, so almost the whole cap is mobilised.
            self.assertGreater(-impulse[1], .99 * MATERIALS['mud'][1] * sum(loads))
            self.assertLessEqual(np.linalg.norm(impulse[:2]), MATERIALS['mud'][1] * sum(loads) + 1e-10)
            for _, arm, _, _ in pair:
                point = contact_speed(vehicle, arm)
                self.assertAlmostEqual(point[2], 0., places=10)
                self.assertGreater(point[1], 0.)
            results.append(velocity(vehicle))
        np.testing.assert_allclose(*results, atol=1e-12)

    def test_reload_uses_the_installed_mass_once(self):
        vehicle = Vehicle()
        hull = HullContact(vehicle)
        bare = hull.inverse_mass(vehicle)
        block = Part('ballast', 2., .0002, (.26, .13, .1))
        vehicle.trim_load = assemble(vehicle.p, 1000., [block], 'manual')
        loaded = hull.inverse_mass(vehicle)
        self.assertFalse(np.allclose(loaded, bare))
        np.testing.assert_allclose(loaded @ vehicle.mass_matrix, np.eye(6), atol=1e-12)
        vehicle.trim_load = None
        np.testing.assert_allclose(hull.inverse_mass(vehicle), bare, atol=1e-12)

    def test_opposed_plates_cannot_power_a_spin_or_reclose(self):
        for offset in (0., .001, .01):
            with self.subTest(offset=offset):
                vehicle = Vehicle()
                hull = HullContact(vehicle)
                vehicle.s.vel[0] = 1.
                before = velocity(vehicle)
                faces = [
                    (0, np.array([-.43, offset, 0.]), np.array([1., 0., 0.]), 0.),
                    (1, np.array([.43, 0., 0.]), np.array([-1., 0., 0.]), 0.),
                ]
                hull.respond_rigid(vehicle, faces, hull.inverse_mass(vehicle), ['steel'] * 2, [True] * 2)
                after = velocity(vehicle)
                self.assertLess(after @ vehicle.mass_matrix @ after, before @ vehicle.mass_matrix @ before)
                for _, arm, normal, _ in faces:
                    self.assertGreaterEqual(normal @ contact_speed(vehicle, arm), -1e-9)

    def test_oblique_steel_contacts_separate_without_generating_energy(self):
        for model in VEHICLE_DEFINITIONS:
            with self.subTest(model=model):
                self.check_contacts(Vehicle(model_id=model))

    def check_contacts(self, vehicle):
        rng = np.random.default_rng(887766)
        hull = HullContact(vehicle)
        mass = vehicle.mass_matrix
        for count in range(1, 5):
            for _ in range(30):
                vehicle.s.vel[:] = rng.normal(size=3)
                vehicle.s.omega[:] = rng.normal(size=3)
                before = velocity(vehicle)
                contacts = []
                for i in range(count):
                    normal = rng.normal(size=3)
                    normal /= np.linalg.norm(normal)
                    j = np.argmin(hull.points @ normal - hull.radii)
                    arm = hull.points[j] - hull.radii[j] * normal
                    contacts.append((i, arm, normal, 0.))
                loads, speeds = hull.respond_rigid(vehicle, contacts, hull.inverse_mass(vehicle),
                                                   ['steel'] * count, [True] * count)
                after = velocity(vehicle)
                self.assertLessEqual(after @ mass @ after, before @ mass @ before + 1e-10)
                for i, arm, normal, _ in contacts:
                    target = MATERIALS['steel'][0] * speeds[i] if speeds[i] > .08 else 0.
                    self.assertGreaterEqual(loads[i], -1e-10)
                    self.assertGreaterEqual(normal @ contact_speed(vehicle, arm), target - 1e-9)
