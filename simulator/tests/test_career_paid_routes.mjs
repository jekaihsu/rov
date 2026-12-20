// Synthetic telemetry along clear routes in the shipped NED scenes. This checks the contract and camera
// geometry for every offered vehicle, not the skill or time needed to fly the route in a current.
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { Euler, Quaternion, Vector3 } from '../viewer/vendor/three/build/three.module.js';
import { obstacleDistance } from '../viewer/structure_sdf.js';
import { careerDataFrom } from '../viewer/career/data.js';
import { createTracker } from '../viewer/career/deliverables.js';
import { contractStatus } from '../viewer/career/rules.js';
import { defaultSave } from '../viewer/career/save.js';
import { payout } from '../viewer/career/scoring.js';
import { settleDive } from '../viewer/career/settle.js';

async function json(path) {
  return JSON.parse(await readFile(new URL(`../viewer/${path}.json`, import.meta.url), 'utf8'));
}

const data = careerDataFrom({
  contractsFile: await json('career/contracts'),
  licencesFile: await json('career/licences'),
  equipmentFile: await json('career/equipment'),
});
const shifts = data.contracts.filter(job => job.chapter === 'shifts');
const worlds = new Map((await json('scene_previews')).map(scene => [scene.key, scene.world]));

test('two shifts open immediately, two follow the licence ladder and none gate the career', () => {
  const save = defaultSave();
  const scenes = new Set(worlds.keys());
  const available = licence => shifts.filter(job => contractStatus(job, { ...save, licence }, data, scenes).available);
  assert.deepEqual(available('none').map(job => job.id), ['shift_pool_trim', 'shift_pile_plate']);
  assert.equal(available('trainee').length, 3);
  assert.equal(available('grade2').length, 4);
  for (const job of shifts) {
    assert.ok(job.optional && !job.exam);
    assert.ok(!data.contracts.some(other => other.requires?.includes(job.id)));
    assert.ok(job.radio.lines.every(line => job.deliverables.some(item => item.id === line.when)));
  }
});

test('waiting locked, surfacing early or arming and locking again earns nothing', () => {
  for (const job of shifts) {
    const tracker = createTracker(job);
    const { start_pos: start } = worlds.get(job.scenario);
    const recovery = job.deliverables.at(-1);
    assert.equal(recovery.kind, 'surface');
    assert.equal(recovery.after, job.deliverables.at(-2).id);
    tracker.observe({ pos: start, locked: true }, 60);
    assert.equal(tracker.snapshot().requiredDone, 0);
    for (const locked of [true, false, true]) {
      tracker.observe({ pos: recovery.point, locked }, 10);
      const snapshot = tracker.snapshot();
      assert.equal(snapshot.items.at(-1).done, false);
      assert.equal(payout(job, snapshot, { submitted: true }).net, 0);
    }
  }
});

function takePhoto(tracker, vehicle, world, pos, id, point) {
  const [n, e, d] = point.map((v, i) => v - pos[i]);
  const yaw = Math.atan2(e, n);
  const pitch = -Math.atan2(d, Math.hypot(n, e));
  const q = new Quaternion().setFromEuler(new Euler(0, pitch, yaw, 'ZYX'));
  const lens = new Vector3(...vehicle.camera_body).applyQuaternion(q).add(new Vector3(...pos));
  const shot = {
    visibility: world.scenario.visibility_m,
    obstacles: world.obstacles,
    camera: { pos: lens.toArray(), q: [q.w, q.x, q.y, q.z], fov: 70, aspect: 16 / 9 },
  };
  const state = { pos, euler: [0, pitch * 180 / Math.PI, yaw * 180 / Math.PI] };
  assert.equal(tracker.photo(state, { ...shot, view: 'chase' }).reason, 'offboard');
  const result = tracker.photo(state, shot);
  assert.equal(result.accepted, id, result.reason);
}

function fly(job, world, vehicle) {
  const tracker = createTracker(job);
  const hull = vehicle.hull_radius + Math.max(...vehicle.hull_centres.map(c => Math.hypot(...c)));
  let pos = world.start_pos;
  const observe = seconds => tracker.observe({ pos, locked: false, vel: [0, 0, 0] }, seconds);
  function move(to) {
    const start = new Vector3(...pos);
    const end = new Vector3(...to);
    const steps = Math.ceil(start.distanceTo(end) / 0.2);
    const velocity = end.clone().sub(start).normalize().multiplyScalar(0.5).toArray();
    for (let i = 1; i <= steps; i++) {
      const at = new Vector3().lerpVectors(start, end, i / steps);
      assert.ok(at.z + hull < world.seabed_depth);
      assert.ok(at.distanceTo(new Vector3(...world.spool)) < world.scenario.tether_length);
      pos = at.toArray();
      for (const obstacle of world.obstacles) {
        assert.ok(obstacleDistance(pos, obstacle) > hull + 0.1, obstacle.name + ' near ' + pos);
      }
      tracker.observe({ pos, locked: false, vel: velocity }, 0.4);
    }
  }
  function noPayYet() {
    assert.equal(payout(job, tracker.snapshot(), { submitted: true }).net, 0);
  }
  observe(60);
  assert.equal(tracker.photo({ pos }).accepted, null);
  noPayYet();
  if (job.id === 'shift_pool_trim') {
    move([6, -3.5, 4.4]);
    observe(4);
    tracker.observe({ pos, vel: [0.5, 0, 0] }, 0.1);
    observe(2);
    assert.equal(tracker.snapshot().requiredDone, 1, 'a break resets the five-second hold');
    observe(3);
  } else if (job.id === 'shift_pile_plate') {
    move([3, 0, 2.8]);
    takePhoto(tracker, vehicle, world, pos, 'plate', [5.3, 0, 2.8]);
  } else if (job.id === 'shift_chain') {
    move([23.5, -13.5, 2]);
    observe(3);
    const chain = world.obstacles.find(item => item.name === 'Mooring chain A2');
    const midpoint = chain.p0.map((value, i) => (value + chain.p1[i]) / 2);
    takePhoto(tracker, vehicle, world, pos, 'bend', midpoint);
  } else {
    assert.equal(job.id, 'shift_net_watch');
    move([4, 0.7, 7]);
    takePhoto(tracker, vehicle, world, pos, 'tear', world.scenario.aquaculture.holes[0].pos);
    move([3, 5, 7]);
    assert.equal(tracker.snapshot().requiredDone, 1, 'the first sectors do not cover the whole arc');
    move([5.8, 10.5, 7]);
    move([3, 5, 7]);
  }
  const returnPoint = job.deliverables.at(-1).point;
  move([returnPoint[0], returnPoint[1], 2]);
  assert.equal(tracker.snapshot().requiredDone, job.deliverables.length - 1);
  noPayYet();
  move(returnPoint);
  const result = tracker.snapshot();
  assert.ok(result.complete);
  assert.deepEqual(result.penalties, []);
  return result;
}

for (const job of shifts) {
  test(job.id + ' has a clear route, pays again on a second dive and never grants a licence', () => {
    const world = worlds.get(job.scenario);
    for (const id of job.vehicles) {
      const vehicle = world.vehicle_catalogue.find(model => model.id === id);
      const snapshot = fly(job, world, vehicle);
      const save = { ...defaultSave(), licence: job.licence };
      const initial = save.money;
      const dive = { snapshot, vehicle: id, duration_s: 120, real_s: 120 };
      const first = settleDive(save, data, job, { ...dive, id: 'first' }).summary.pay;
      const repeat = settleDive(save, data, job, { ...dive, id: 'repeat' }).summary.pay;
      assert.ok(repeat.net > 0 && repeat.net < first.net);
      assert.equal(save.money, initial + first.net + repeat.net);
      assert.equal(save.licence, job.licence);
    }
  });
}

test('practice records peak horizontal and depth errors only for the final local continuous hold', () => {
  const job = shifts.find(item => item.id === 'shift_pool_trim');
  const tracker = createTracker(job);
  const stable = {locked: false, pos: [6, -3.5, 4.4], vel: [0, 0, 0]};
  const result = () => tracker.snapshot().items.find(item => item.id === 'trim');
  for (const invalid of [{locked: true}, {remote_control: true}, {input_latched: true}, {vel: null}]) {
    tracker.observe({...stable, pos: [6, -2.3, 4.9]}, 4);
    tracker.observe({...stable, ...invalid}, 1);
    assert.equal(result().progress, 0);
    assert.equal(result().reading, '');
  }
  tracker.observe({...stable, paused: true}, 10);
  assert.equal(result().progress, 0);
  tracker.observe({...stable, pos: [6.3, -3.9, 4.4]}, 2);
  tracker.observe({...stable, pos: [6, -3.5, 4.15]}, 3);
  assert.equal(result().done, true);
  assert.match(result().reading, /0\.50 m.*0\.25 m/);
  tracker.observe({...stable, pos: [0, 0, 0.8]}, 1);
  const save = defaultSave();
  settleDive(save, data, job, {id: 'hold', snapshot: tracker.snapshot()});
  assert.equal(save.logbook[0].deliverables[1].reading, result().reading);
});
