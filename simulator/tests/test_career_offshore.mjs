// Exercise the offshore orders against the shipped NED scene data and both real camera mounts.
// This is a geometric clearance and progression test. It does not substitute for a pilot trial in current.
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import test from 'node:test';
import { Euler, Quaternion, Vector3 } from '../viewer/vendor/three/build/three.module.js';
import { installExpeditionClient } from '../viewer/expedition_client.js';
import { obstacleDistance } from '../viewer/structure_sdf.js';
import { registerTranslations, setLanguage } from '../viewer/i18n/core.js';
import { careerDataFrom } from '../viewer/career/data.js';
import { createTracker, photoCheck } from '../viewer/career/deliverables.js';
import { linesFor } from '../viewer/career/radio.js';
import { contractById, contractStatus, contractView } from '../viewer/career/rules.js';
import { defaultSave } from '../viewer/career/save.js';
import { settleDive } from '../viewer/career/settle.js';

async function json(path) {
  return JSON.parse(await readFile(new URL(`../viewer/${path}.json`, import.meta.url), 'utf8'));
}

const data = careerDataFrom({
  contractsFile: await json('career/contracts'),
  licencesFile: await json('career/licences'),
  equipmentFile: await json('career/equipment'),
});
const scenes = new Map((await json('scene_previews')).map(scene => [scene.key, scene.world]));
const routes = {
  c3_window: { anode: [-8.2, -8.2, 12] },
  c3_handoff: { pipe: [10, -7.9, 11.7], brace: [8.1, -4.85, 12] },
  c4_negative: { frame: [7.6, 0, 23.5], end: [9.4, 0.5, 24.05] },
  c4_perimeter: { rock: [8.1, 3, 23.5], case: [8.3, 2.1, 23.6] },
  c5_suspend: { lane: [7.5, -1, 23.6] },
  c5_callback: { west: [7.85, -1.4, 23.9], sleeve: [8.45, 0, 23.9], east: [7.85, 1.4, 23.9] },
};

function photoItem(contract, id) {
  return contractById(data, contract).deliverables.find(item => item.id === id);
}

function looking(pos, point) {
  const [north, east, down] = point.map((value, index) => value - pos[index]);
  const yaw = Math.atan2(east, north) * 180 / Math.PI;
  const pitch = -Math.atan2(down, Math.hypot(north, east)) * 180 / Math.PI;
  return { pos, euler: [0, pitch, yaw], t: 31.5 };
}

function capture(state, world, vehicle) {
  const [roll, pitch, yaw] = state.euler.map(angle => angle * Math.PI / 180);
  const q = new Quaternion().setFromEuler(new Euler(roll, pitch, yaw, 'ZYX'));
  const position = new Vector3(...vehicle.camera_body).applyQuaternion(q).add(new Vector3(...state.pos));
  return {
    camera: { pos: position.toArray(), q: [q.w, q.x, q.y, q.z], fov: 70, aspect: 16 / 9 },
    obstacles: world.obstacles,
    visibility: world.scenario.visibility_m,
    view: 'onboard',
  };
}

function clearLeg(world, vehicle, start, end) {
  const hull = vehicle.hull_radius + Math.max(...vehicle.hull_centres.map(c => Math.hypot(...c)));
  const from = new Vector3(...start);
  const to = new Vector3(...end);
  const count = Math.max(1, Math.ceil(from.distanceTo(to) / 0.2));
  for (let i = 0; i <= count; i++) {
    const point = new Vector3().lerpVectors(from, to, i / count);
    assert.ok(point.distanceTo(new Vector3(...world.spool)) < world.scenario.tether_length);
    assert.ok(point.z + hull < world.seabed_depth);
    const pos = point.toArray();
    for (const ob of world.obstacles) {
      assert.ok(obstacleDistance(pos, ob) > hull + 0.1, `${ob.name} at ${pos}`);
    }
  }
}

function runOrder(contract, vehicleId) {
  const tracker = createTracker(contract);
  const world = scenes.get(contract.scenario);
  const vehicle = world.vehicle_catalogue.find(model => model.id === vehicleId);
  let pos = world.start_pos;
  tracker.observe({ pos });
  for (const item of contract.deliverables) {
    const id = item.id;
    if (item.kind === 'confirm') {
      assert.equal(tracker.confirm(id), true);
      continue;
    }
    const next = item.kind === 'photo' ? routes[contract.id][id] : item.point;
    clearLeg(world, vehicle, pos, next);
    pos = next;
    if (item.kind === 'station_keep') {
      tracker.observe({ pos, vel: [0, 0, 0] }, 2.5);
      tracker.observe({ pos, vel: [0.4, 0, 0] }, 0.1);
      tracker.observe({ pos, vel: [0, 0, 0] }, 1);
      assert.equal(tracker.snapshot().items.find(row => row.id === id).done, false);
      tracker.observe({ pos, vel: [0, 0, 0] }, 2);
    } else if (item.kind === 'photo') {
      for (const landmark of item.frame) {
        assert.ok(world.obstacles.some(obstacle => obstacleDistance(landmark, obstacle) <= 0.005),
          `${id} requires a feature absent from ${contract.scenario} at ${landmark}`);
      }
      const state = looking(pos, item.face || item.point);
      tracker.observe(state);
      const shot = capture(state, world, vehicle);
      const result = tracker.photo(state, shot);
      assert.equal(result.accepted, id, `${contract.id}/${id} on ${vehicle.id}: ${result.reason}`);
      const record = tracker.snapshot().items.find(row => row.id === id);
      assert.match(record.reading, /m .*° .*31\.5 s/);
    } else if (item.kind === 'checkpoint') {
      tracker.observe({ pos });
    } else {
      assert.equal(item.kind, 'surface');
      assert.deepEqual(pos.slice(0, 2), world.spool.slice(0, 2));
      tracker.observe({ pos: [pos[0], pos[1], 3] });
      assert.equal(tracker.snapshot().complete, false, 'a submerged vehicle has not surfaced');
      tracker.observe({ pos });
    }
  }
  assert.equal(tracker.snapshot().complete, true);
  assert.deepEqual(tracker.snapshot().penalties, []);
  return tracker.snapshot();
}

test('both approved vehicles can frame each job, clear the structure and return to the correct boat', () => {
  for (const id of Object.keys(routes)) {
    const contract = contractById(data, id);
    for (const vehicle of contract.vehicles) runOrder(contract, vehicle);
  }
});

test('offshore progression respects logged real hours, exams, the previous watch and post-repair scene', () => {
  const save = defaultSave();
  save.licence = 'grade2';
  save.hours.assisted_s = 50000;
  const ids = Object.keys(routes);
  for (const [index, id] of ids.entries()) {
    const job = contractById(data, id);
    if (!index) {
      assert.ok(contractStatus(job, save, data, scenes).reasons.some(reason => reason.kind === 'contract'));
      save.contracts.c2_escape_event = { completed: 1 };
    }
    if (job.exam) {
      assert.ok(contractStatus(job, save, data, scenes).reasons.some(reason => reason.kind === 'hours'));
      save.hours.real_s = (index === 0 ? 3 : 10) * 3600;
    }
    assert.equal(contractStatus(job, save, data, scenes).available, true);
    const next = contractById(data, ids[index + 1]);
    if (next) assert.equal(contractStatus(next, save, data, scenes).available, false);
    const dive = { id, snapshot: runOrder(job, job.vehicles[0]), examValid: true, real_s: 120, duration_s: 120 };
    const { summary } = settleDive(save, data, job, dive, { sceneKeys: scenes });
    assert.equal(summary.pay.outcome, 'complete');
    assert.equal(save.contracts[id].completed, 1);
    if (job.exam) assert.equal(save.licence, job.exam.grants);
    if (next && !next.exam) assert.ok(summary.unlocks.contracts.some(entry => entry.id === next.id));
  }
  assert.equal(save.logbook.length, 6);
  assert.equal(save.licence, 'senior');
  assert.equal(contractStatus(contractById(data, ids.at(-1)), save, data, new Set(['cable_survey'])).visible, false);
});

test('the wide exposure must include both ends and the scar, even when the centre is clear', () => {
  const job = contractById(data, 'c4_negative');
  const frame = photoItem(job.id, 'frame');
  const state = looking(routes[job.id].frame, frame.face);
  const tracker = createTracker(job);
  assert.equal(tracker.photo(state).accepted, null);
  assert.equal(tracker.confirm('permit'), true);
  const world = scenes.get(job.scenario);
  const shot = capture(state, world, world.vehicle);
  assert.equal(tracker.photo(state, { ...shot, view: 'chase' }).reason, 'offboard');
  assert.equal(tracker.photo(state, { ...shot, visibility: 2.7 }).reason, 'murky');
  const narrow = { ...shot.camera, aspect: 0.18 };
  assert.equal(tracker.photo(state, { ...shot, camera: narrow }).reason, 'offFrame');
  const pitchedUp = { ...state, euler: [0, 30, 0] };
  assert.equal(tracker.photo(pitchedUp).reason, 'offFrame');
  assert.equal(tracker.photo(state, capture(pitchedUp, world, world.vehicle)).reason, 'offFrame');
  assert.equal(tracker.photo(state, shot).accepted, 'frame');
  assert.equal(tracker.photo(state, shot).reason, 'tooFar');
  assert.equal(tracker.snapshot().complete, false);
});

test('a leg occludes its far anode, a moving pilot must steady, and the stop readback needs a deck call', () => {
  const anode = photoItem('c3_window', 'anode');
  const hidden = looking([-4, -4, 12], anode.point);
  assert.equal(photoCheck(anode, hidden, { obstacles: scenes.get('wind_set').obstacles }).reason, 'obscured');
  const job = contractById(data, 'c5_suspend');
  const tracker = createTracker(job);
  const state = looking(routes.c5_suspend.lane, photoItem(job.id, 'lane').face);
  tracker.observe(state, 3.5);
  assert.equal(tracker.confirm('stop'), false);
  assert.equal(tracker.photo({ ...state, vel: [0.6, 0, 0] }).reason, 'station');
  assert.equal(tracker.photo(state).accepted, 'lane');
  assert.equal(linesFor(job.radio, 'lane')[0].speaker, '谷弦');
  assert.equal(tracker.confirm('stop'), true);
  assert.equal(linesFor(job.radio, 'stop')[0].speaker, '方晴');
});

test('event-driven radio uses each locale and only references existing steps or the licence result', async () => {
  try {
    for (const locale of ['zh-Hant', 'zh-Hans', 'ja', 'en']) {
      const copy = await json(`i18n/locales/${locale}/career.copy`);
      registerTranslations(locale, 'career.copy', copy);
      setLanguage(locale);
      for (const id of Object.keys(routes)) {
        const job = contractView(contractById(data, id));
        for (const zone of job.hazards || []) {
          assert.equal(zone.label, copy.contracts[id].hazards[zone.id]);
        }
        for (const { when } of job.radio.lines) {
          assert.ok((when === 'licence' && job.exam) || job.deliverables.some(item => item.id === when));
          assert.deepEqual(linesFor(job.radio, when), [copy.contracts[id].radio.lines[when]]);
        }
      }
    }
  } finally {
    setLanguage('zh-Hant');
  }
});

test('the clearance and case boundaries apply throughout the approach, with no repeated penalties', () => {
  const survey = createTracker(contractById(data, 'c4_negative'));
  for (let i = 0; i < 3; i++) survey.observe({ pos: routes.c4_negative.frame });
  assert.equal(survey.snapshot().penalties.length, 1);
  assert.equal(survey.snapshot().penalties[0].kind, 'safety');
  assert.equal(survey.confirm('permit'), true);
  assert.equal(survey.snapshot().penalties.length, 1);
  const perimeter = createTracker(contractById(data, 'c4_perimeter'));
  const casePhoto = photoItem('c4_perimeter', 'case');
  const rock = photoItem('c4_perimeter', 'rock');
  const pos = routes.c4_perimeter.rock;
  const state = looking(pos, rock.face);
  assert.equal(perimeter.photo(state).accepted, 'rock');
  assert.equal(perimeter.photo(state).reason, 'offFrame', 'the rock alone is not a case detail');
  const close = looking([10.2, 2.31, 24], casePhoto.face);
  perimeter.observe(close);
  assert.equal(perimeter.photo(close).reason, 'tooClose');
  assert.equal(perimeter.snapshot().penalties[0].kind, 'safety');
});

test('shutter evidence stays tied to the captured pose while an asynchronous image is encoded', async () => {
  const world = scenes.get('cable_recheck');
  const item = photoItem('c5_callback', 'sleeve');
  const state = looking(routes.c5_callback.sleeve, item.face);
  const { camera } = capture(state, world, world.vehicle);
  let current = state;
  let received;
  const client = installExpeditionClient({
    getWorld: () => world,
    getState: () => current,
    getSession: () => ({}),
    async capture() {
      current = { ...state, pos: world.start_pos, t: state.t + 0.2 };
      return { blob: new Blob(), evidence: { camera }, view: 'onboard' };
    },
    onShutter(captured, shot) {
      received = { captured, shot };
    },
    freeDive: () => ({ beginPhoto() {}, save() {}, notice() {} }),
    notify() {},
  });
  await client.takePhoto();
  assert.notEqual(received.captured, current);
  assert.equal(received.captured, state);
  assert.equal(received.shot.evidence.camera, camera);
});

test('a narrow sensor accepts both tips level but cropping them after a roll fails', () => {
  const item = photoItem('c3_window', 'anode');
  const world = scenes.get('wind_set');
  const state = looking(routes.c3_window.anode, item.point);
  const shot = capture(state, world, world.vehicle);
  shot.camera.aspect = 0.32;
  assert.ok(photoCheck(item, state, shot).ok);
  const banked = { ...state, euler: [90, ...state.euler.slice(1)] };
  const rolled = capture(banked, world, world.vehicle);
  rolled.camera.aspect = 0.32;
  assert.equal(photoCheck(item, banked, rolled).reason, 'offFrame');
  const legacy = { point: item.point, standoff: item.standoff };
  assert.ok(photoCheck(legacy, banked, rolled).ok, 'legacy contracts retain the historical bearing check');
});
