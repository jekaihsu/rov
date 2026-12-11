"""Vehicle contact regressions in NED metres, seconds and body-frame impulses."""
import json
import unittest

import numpy as np

from qysim import scenarios
from qysim import hull_contact
from qysim.hull_contact import HullContact, NET_TRAVEL, inverse_mass_matrix
from qysim.physics import Vehicle, q_from_axis_angle, q_from_euler, q_matrix, q_mul
from qysim.world import Box, Cylinder, FieldMesh, ShipHull, Wall, World


class HullContactTests(unittest.TestCase):
    def setUp(self):
        self.vehicle = Vehicle()
        self.vehicle.s.pos[:] = (0., 0., 4.)
        self.hull = HullContact(self.vehicle)
        self.world = World(10.)
        self.t = 0.

    def move(self, dt=.01):
        s = self.vehicle.s
        start, q0 = s.pos.copy(), s.q.copy()
        s.q = q_mul(q0, q_from_axis_angle(s.omega, np.linalg.norm(s.omega) * dt))
        s.pos += self.vehicle.world_velocity() * dt
        self.hull.resolve(self.world, self.vehicle, start, q0, dt, self.t, "pilot")
        self.t += dt

    def clearance(self):
        s = self.vehicle.s
        points = s.pos + self.hull.points @ q_matrix(s.q).T
        return np.min(self.world.sdf_many(points)[0] - self.hull.radii)

    def test_material_restitution_and_energy(self):
        for mat, e in (("steel", .22), ("concrete", .12), ("sand", .04), ("mud", 0.),
                       ("biofouling", .08), ("net", 0.)):
            with self.subTest(mat=mat):
                s = self.vehicle.s
                s.vel[:] = (-1., 0., 0.)
                s.omega[:] = 0.
                normal = np.array([1., 0., 0.])
                self.hull.respond(self.vehicle, np.zeros(3), normal, mat, NET_TRAVEL, .01, True)
                self.assertAlmostEqual(float(s.vel[0]), e)
                s.vel[:] = (-1., .8, .1)
                arm = np.array([-.3, .14, .05])
                before = self.vehicle.M @ s.vel**2
                self.hull.respond(self.vehicle, arm, normal, mat, .005, .01, True)
                after = self.vehicle.M @ s.vel**2 + self.vehicle.I @ s.omega**2
                self.assertLess(after, before)
                self.assertGreater(np.linalg.norm(s.omega), .01)

    def test_sweep_thin_steel_pile_hull_and_wall(self):
        for ob in (Box("plate", (1., 0., 4.), (.002, 5., 3.)),
                   Cylinder("pile", (1., 0., 1.), (1., 0., 8.), .08),
                   Wall("face", (1., 0., 0.), 180.),
                   ShipHull("ship", (2., 0., 0.), 90., 9., 1., 5.)):
            with self.subTest(ob=ob.name):
                self.setUp()
                self.world.obstacles.append(ob)
                self.vehicle.s.vel[0] = 180.
                self.move()
                self.assertLess(self.vehicle.s.pos[0], 1.5)
                self.assertGreaterEqual(self.clearance(), -1e-9)
                event, = self.world.events
                self.assertTrue(event.possible_damage)
                self.assertGreater(event.impulse_ns, 3.)
                json.dumps(event.__dict__)

    def test_sustained_slide(self):
        self.world.obstacles.append(Wall("face", (0., 0., 0.), 0.))
        s = self.vehicle.s
        s.pos[0] = np.max(self.hull.points[:, 0] + self.hull.radii)
        s.vel[1] = 1.
        clearances = []
        for _ in range(60):
            s.vel[0] -= .001
            self.move()
            clearances.append(self.clearance())
        self.assertGreater(s.pos[1], .5)
        self.assertLess(s.vel[1], 1.)
        self.assertGreaterEqual(min(clearances), -1e-9)
        self.assertLess(max(clearances), 5e-5)
        self.assertEqual(len(self.world.events), 1)

    def test_net_load_and_release(self):
        self.world.obstacles.append(Box("panel", (.5, 0., 4.), (.025, 2., 3.), kind="pen_net"))
        self.vehicle.s.vel[0] = 1.5
        deepest = 0.
        reversed_motion = False
        for _ in range(100):
            self.move()
            deepest = max(deepest, -self.clearance())
            reversed_motion |= self.vehicle.s.vel[0] < -.05
        self.assertGreater(deepest, .01)
        self.assertLessEqual(deepest, NET_TRAVEL + 1e-9)
        self.assertTrue(reversed_motion)
        self.assertIsNone(self.hull.net_load)
        self.assertEqual(len(self.world.events), 1)

    def test_terrain_touch_emits_local_silt(self):
        self.world.configure_habitat("harbor", 7)
        self.world.configure_silt("mud")
        self.vehicle.s.pos[:] = (0., 0., 9.)
        self.vehicle.s.vel[2] = 150.
        self.move()
        self.assertGreaterEqual(self.clearance(), -1e-9)
        self.assertEqual(self.world.events[0].obstacle, "seabed")
        self.assertLess(self.world.visibility_at(self.vehicle.s.pos), self.world.visibility_m)

    def test_spin_cannot_sweep_through_a_pile(self):
        self.world.obstacles.append(Cylinder("post", (0., .43, 3.), (0., .43, 5.), .02))
        s = self.vehicle.s
        q0 = s.q.copy()
        s.omega[2] = 2 * np.pi / .01
        s.q = q_from_axis_angle(s.omega, 2 * np.pi)
        self.hull.resolve(self.world, self.vehicle, s.pos, q0, .01, 0., "pilot")
        self.assertEqual(self.world.events[0].obstacle, "post")
        self.assertGreaterEqual(self.clearance(), -1e-9)

    def test_wreck_sweep_is_repeatable(self):
        sc = scenarios.build("korean_castle", 7)
        wreck = sc.obstacles[0]
        start = wreck.world_point((75., -11., 6.))
        end = wreck.world_point((75., -8., 6.))
        results = []
        for _ in range(2):
            self.setUp()
            self.world = World(sc.seabed_depth)
            self.world.obstacles = sc.obstacles
            s = self.vehicle.s
            s.pos = start.copy()
            s.vel = (end - start) / .01
            self.move()
            self.assertEqual(self.world.events[0].obstacle, wreck.name)
            self.assertLess(wreck.to_local(s.pos)[1], -9.3)
            self.assertGreaterEqual(self.clearance(), -1e-9)
            results.append((s.pos.tobytes(), s.vel.tobytes(), s.omega.tobytes(), vars(self.world.events[0])))
        self.assertEqual(*results)

    def test_net_cannot_hide_rigid_backing(self):
        net = Box("net", (.5, 0., 4.), (.02, 2., 2.), kind="pen_net")
        plate = Box("plate", (.53, 0., 4.), (.02, 2., 2.))
        self.world.obstacles.extend([net, plate])
        self.vehicle.s.vel[0] = 4.
        for _ in range(12):
            self.move()
            points = self.vehicle.s.pos + self.hull.points @ q_matrix(self.vehicle.s.q).T
            self.assertTrue(np.all(plate.sdf_many(points)[0] >= self.hull.radii - 1e-9))

    def test_engine_delivers_feedback_damage_and_vehicle_score(self):
        from qysim.engine import Simulator
        sim = Simulator("tutorial_pool", seed=7)
        s = sim.vehicle.s
        s.pos[:] = (11.5, 0., 4.)
        s.q = q_from_euler(0., 0., 0.)
        s.vel[0] = 14.
        sim.tether.layout([sim.scenario.spool_pos, s.pos.copy()])
        sim.step(.01)
        state = sim.viewer_state()
        self.assertEqual(state["score"]["collisions"], 1)
        self.assertTrue(state["events"][0]["possible_damage"])
        self.assertEqual(len(state["damage"]), 1)
        self.assertLess(state["damage"][0]["health"], 1.)

    def test_embedded_pose_recovers_from_pile_footing(self):
        sc = scenarios.build("jacket_inspection", 7)
        self.world = World(sc.seabed_depth)
        self.world.obstacles = sc.obstacles
        self.vehicle.s.pos = np.array(sc.obstacles[0].p1)
        self.move()
        self.assertGreaterEqual(self.clearance(), -1e-9)

    def test_scenario_starts_and_impacts(self):
        for key in scenarios.LIBRARY:
            with self.subTest(key=key):
                self.setUp()
                sc = scenarios.build(key, 7)
                world = self.world = World(sc.seabed_depth)
                world.obstacles = list(sc.obstacles)
                clear = [sc.start_pos, sc.spool_pos] + [o.point for o in sc.objectives if o.point is not None]
                world.configure_habitat(sc.biome, 7, keep_clear=clear)
                s = self.vehicle.s
                s.pos = np.array(sc.start_pos, float)
                s.q = q_from_euler(0., 0., np.deg2rad(sc.start_heading_deg))
                self.move()
                self.assertFalse(world.events)
                target = np.array([*s.pos[:2], sc.seabed_depth])
                if sc.obstacles:
                    ob = sc.obstacles[0]
                    if isinstance(ob, Wall):
                        target = np.array([*ob.point[:2], s.pos[2]])
                    elif isinstance(ob, Cylinder):
                        target = .5 * (np.array(ob.p0) + ob.p1)
                    elif isinstance(ob, FieldMesh):
                        grid = np.array(np.unravel_index(ob.F.argmin(), ob.F.shape))
                        target = ob.world_point(ob.lo + grid * ob.h)
                    else:
                        target = np.array(ob.center, float)
                        if isinstance(ob, ShipHull):
                            target[2] += ob.hp["draft"] / 2
                path = target - s.pos
                s.vel = (path / np.linalg.norm(path)) @ q_matrix(s.q) * 50.
                for _ in range(2 + int(np.ceil(np.linalg.norm(path) / .5))):
                    self.move()
                    if world.events:
                        break
                self.assertTrue(world.events, key)
                allowed = NET_TRAVEL if self.hull.net_load else 0.
                self.assertGreaterEqual(self.clearance(), -allowed - 1e-9)


class HullContactReviewTests(unittest.TestCase):
    """Review regressions: coupled mass, simultaneous points, nets, jams and query paths."""

    def setUp(self):
        self.vehicle = Vehicle()
        self.vehicle.s.pos[:] = (0., 0., 4.)
        self.hull = HullContact(self.vehicle)
        self.world = World(10.)
        self.t = 0.

    def move(self, dt=.01):
        s = self.vehicle.s
        start, q0 = s.pos.copy(), s.q.copy()
        s.q = q_mul(q0, q_from_axis_angle(s.omega, np.linalg.norm(s.omega) * dt))
        s.pos += self.vehicle.world_velocity() * dt
        self.hull.resolve(self.world, self.vehicle, start, q0, dt, self.t, "pilot")
        self.t += dt

    def clearance(self):
        s = self.vehicle.s
        points = s.pos + self.hull.points @ q_matrix(s.q).T
        return np.min(self.world.sdf_many(points)[0] - self.hull.radii)

    def test_no_tunnelling_at_full_speed_and_turn_rate(self):
        # Published top speed is 2.3 m/s and the bench yaw rate 1.5 rad/s; use 2.5 m/s and
        # 4 rad/s about random axes against a 2 mm plate and a fence of 2 cm rods spaced
        # closer than the hull is tall (no legitimate way through), fixed seed.
        rng = np.random.default_rng(1947)
        fence = [Cylinder(f"rod{k}", (.75, -3., 2. + .2 * k), (.75, 3., 2. + .2 * k), .01) for k in range(21)]
        for trial in range(30):
            with self.subTest(trial=trial):
                self.setUp()
                plate = Box("plate", (.75, 0., 4.), (.001, 3., 3.))
                self.world.obstacles.extend(fence if trial % 2 else [plate])
                s = self.vehicle.s
                for _ in range(60):
                    direction = rng.normal(size=3) * (1., .3, .3) + (1., 0., 0.)
                    s.vel = 2.5 * direction / np.linalg.norm(direction) @ q_matrix(s.q)
                    s.omega = rng.uniform(-4., 4., 3)
                    self.move()
                    self.assertGreaterEqual(self.clearance(), -1e-9)
                    self.assertLess(s.pos[0], .75)

    def test_impulse_uses_coupled_added_mass(self):
        # The added-mass centre sits off the CG, so a push at the CG also pitches the hull,
        # exactly as Vehicle.step would integrate the same impulse.
        s = self.vehicle.s
        s.vel[:] = (-1., 0., 0.)
        normal = np.array([1., 0., 0.])
        impulse, _ = HullContact.respond(self.vehicle, np.zeros(3), normal, "mud", 0., .01, True)
        expected = impulse * np.linalg.solve(self.vehicle.mass_matrix, np.r_[normal, 0., 0., 0.])
        np.testing.assert_allclose(np.r_[s.vel - (-1., 0., 0.), s.omega], expected, atol=1e-12)
        self.assertNotEqual(s.omega[1], 0.)
        self.assertAlmostEqual(float(s.vel[0]), 0.)

    def test_trim_load_changes_the_effective_mass(self):
        from qysim.trim import TrimLoad
        plain = inverse_mass_matrix(self.vehicle)
        self.vehicle.trim_load = TrimLoad(1025., self.vehicle.p.mass + 2., .03, (0., 0., 0.), (0., 0., -.02), "test")
        loaded = inverse_mass_matrix(self.vehicle)
        self.assertLess(loaded[0, 0], plain[0, 0])
        np.testing.assert_allclose(np.linalg.inv(loaded)[0, 0] - np.linalg.inv(plain)[0, 0], 2.)

    def test_symmetric_pile_hit_loads_both_pontoons(self):
        self.world.obstacles.append(Cylinder("pile", (1., 0., 0.), (1., 0., 10.), .4))
        s = self.vehicle.s
        s.vel[0] = 1.
        for _ in range(60):
            self.move()
            if self.world.events:
                break
        event, = self.world.events
        self.assertEqual(event.where, "front")
        self.assertAlmostEqual(float(s.vel[0]), -.22, delta=.01)
        self.assertLess(abs(float(s.omega[2])), 1e-6)
        self.assertLess(abs(float(s.vel[1])), 1e-6)
        self.assertGreaterEqual(self.clearance(), -1e-9)

    def test_eccentric_hit_turns_the_hull_and_dissipates(self):
        self.world.obstacles.append(Cylinder("pile", (1., .25, 0.), (1., .25, 10.), .1))
        s = self.vehicle.s
        s.vel[0] = 1.
        before = .5 * (self.vehicle.mass_matrix @ np.r_[s.vel, s.omega]) @ np.r_[s.vel, s.omega]
        for _ in range(60):
            self.move()
            if self.world.events:
                break
        after = .5 * (self.vehicle.mass_matrix @ np.r_[s.vel, s.omega]) @ np.r_[s.vel, s.omega]
        self.assertEqual(self.world.events[0].where, "front-stbd")
        self.assertGreater(float(s.omega[2]), .05)     # starboard bow pushed aft: nose swings to starboard
        self.assertLess(after, before)

    def test_net_never_returns_more_energy_than_it_received(self):
        for speed in (.1, .3, .8, 1.5, 3.):
            with self.subTest(speed=speed):
                self.setUp()
                self.world.obstacles.append(Box("panel", (.6, 0., 4.), (.025, 2., 3.), kind="pen_net"))
                s = self.vehicle.s
                s.vel[0] = speed
                energy = []
                for _ in range(200):
                    self.move()
                    energy.append(float(.5 * (self.vehicle.mass_matrix @ np.r_[s.vel, s.omega])
                                        @ np.r_[s.vel, s.omega]))
                self.assertLessEqual(max(energy), energy[0] + 1e-9)
                self.assertLess(float(s.vel[0]), 0.)
                self.assertLessEqual(-float(s.vel[0]), speed)
                self.assertGreaterEqual(self.clearance(), -NET_TRAVEL - 1e-9)

    def test_wedge_is_cleared_without_reverting_or_teleporting(self):
        self.world.obstacles.extend([Wall("a", (1., 0., 0.), 255.), Wall("b", (1., 0., 0.), 105.)])
        s = self.vehicle.s
        s.pos[0] = -1.
        reverted = []
        original = self.hull.recover
        self.hull.recover = lambda *args: reverted.append(args) or original(*args)
        for _ in range(150):
            s.vel[:] = (1., 0., 0.)
            before = s.pos.copy()
            self.move()
            self.assertLess(np.linalg.norm(s.pos - before), .02)
            self.assertGreaterEqual(self.clearance(), -1e-9)
        self.assertFalse(reverted)

    def test_slow_retouch_of_the_same_obstacle_is_one_event(self):
        self.world.obstacles.append(Wall("face", (0., 0., 0.), 0.))
        s = self.vehicle.s
        s.pos[0] = np.max(self.hull.points[:, 0] + self.hull.radii) + .001
        for _ in range(30):
            s.vel[:] = (-.12, .3, 0.)
            self.move()
            s.vel[0] = .15           # bounce clear for one step, then press again
            self.move()
        self.assertEqual(len(self.world.events), 1)
        self.t += hull_contact.TOUCH_DEBOUNCE_S
        s.vel[:] = (-.12, 0., 0.)
        for _ in range(3):
            self.move()
        self.assertEqual(len(self.world.events), 2)

    def test_numpy_query_path_and_finite_wall_end(self):
        # Without the compiled geometry the contact query must still run (no stale names), and
        # a finite wall stops the hull at its end cap, not only on its face.
        self.world.use_accelerated_geom = False
        self.world.obstacles.append(Wall("end", (0., 2., 0.), 0., width=2.))
        s = self.vehicle.s
        s.pos[:] = (-1., 1.2 + .4537, 4.)
        s.vel[:] = (0., -1., 0.)
        for _ in range(30):
            self.move()
        self.assertEqual(self.world.events[0].obstacle, "end")
        points = s.pos + self.hull.points @ q_matrix(s.q).T
        cap = self.world.sdf_many(points, hull_contact=True)[0] - self.hull.radii
        self.assertGreaterEqual(float(cap.min()), -1e-9)

    def test_score_counts_older_contacts_than_the_event_window(self):
        from qysim.engine import Simulator
        sim = Simulator("tutorial_pool", seed=7)
        for i in range(14):
            sim.world.events.append(hull_contact.ContactEvent(i, "池北壁", .5, "hard", "front", sim.vehicle_id,
                                                              "concrete", 5., False))
        state = sim.viewer_state()
        self.assertEqual(len(state["events"]), 12)
        self.assertEqual(state["score"]["collisions"], 14)
