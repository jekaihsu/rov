// Support-vessel presentation in a shared room, recorded playback and legacy worlds.
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {register} from 'node:module';
import test from 'node:test';
import {createRenderState, sampleSnapshots, validVesselPose} from '../viewer/state_buffer.js';
import {validateReplay} from '../viewer/replay_store.js';

register('../tools/three_resolve_hooks.mjs', import.meta.url);
const THREE = await import('three');
const {GLTFLoader} = await import('three/addons/loaders/GLTFLoader.js');
const {Cable} = await import('../viewer/cable.js');
const {Humanoid} = await import('../viewer/humanoid.js');
const {sternJacket} = await import('../viewer/tether/deck_lead.js');
const {createFlightLog} = await import('../viewer/play/flight_log.js');
const {SpoolStation} = await import('../viewer/spool_station.js');
const {launchesFromBoat} = await import('../viewer/surface_set.js');

const world = {scenario: {key: 'jacket_inspection'}, spool: [-4, 0, 0]};
const start = [14.8, 10, 6];

// Load the delivered transforms and anchor names without decoding textures or accessing the DOM.
async function boatAnchors() {
  const bytes = readFileSync(new URL('../viewer/models/workboat.glb', import.meta.url));
  const gltf = JSON.parse(bytes.subarray(20, 20 + bytes.readUInt32LE(12)));
  const {asset, scene, scenes} = gltf;
  const nodes = gltf.nodes.map(({mesh, ...transform}) => transform);
  const model = await new GLTFLoader().parseAsync(JSON.stringify({asset, scene, scenes, nodes}), '');
  return {boat: model.scene};
}

function frame(t, pos, yaw, pitch, roll) {
  const q = new THREE.Quaternion().setFromEuler(new THREE.Euler(roll, pitch, yaw, 'ZYX'));
  const eye = new THREE.Vector3(-5.95, 0, 0).applyQuaternion(q).add(new THREE.Vector3(...pos));
  const spool = eye.toArray();
  const vessel = {pos, q: [q.w, q.x, q.y, q.z], spool, spool_velocity: [0, 0, .5]};
  const nodes = [spool.map(value => +value.toFixed(3)), [0, 1, 4], [2, 1, 5]];
  return {t, vessel, tether: {nodes}, vehicles: [{id: 'peer', tether: {nodes}}]};
}

function point([n, e, d]) {
  return new THREE.Vector3(-e, -d, n);
}

function ringCenter(lead, index) {
  const vertices = lead.geometry.attributes.position;
  const sides = lead.geometry.index.getX(2) - 1;
  const first = index === -1 ? vertices.count - sides - 1 : index * (sides + 1);
  const center = new THREE.Vector3();
  for (let i = 0; i < sides; i++) center.add(new THREE.Vector3().fromBufferAttribute(vertices, first + i));
  return lead.localToWorld(center.divideScalar(sides));
}

test('shortest arc carries the shared stern around a turn across a cable remesh', () => {
  const a = frame(0, [0, 1, -.1], Math.PI * .75, 0, 0);
  const b = frame(1, [1, 2, .1], -Math.PI * .75, 0, 0);
  b.tether.nodes.splice(1, 1);
  const source = structuredClone([a, b]);
  const result = sampleSnapshots([a, b], .5);
  assert.deepEqual(result.vessel.pos, [.5, 1.5, 0]);
  assert.ok(point(result.vessel.spool).distanceTo(point([6.45, 1.5, 0])) < 1e-8);
  assert.deepEqual(result.tether.nodes[0], result.vessel.spool);
  assert.deepEqual(result.vehicles[0].tether.nodes[0], result.vessel.spool);
  assert.deepEqual([a, b], source);
  assert.deepEqual(sampleSnapshots([a, b], 2).vessel, b.vessel, 'no invented drift past a recording');
  assert.deepEqual(sampleSnapshots([a, b], 0).vessel, a.vessel);
});

test('workboat carries the loaded drum and line through roll, pitch, heave and a pause', async () => {
  const station = new SpoolStation(new THREE.Scene(), boatAnchors);
  await station.build(world, start);
  const boat = station.boat;
  const {sternZ, exit, fairlead} = boat.userData;
  assert.equal(sternZ, -5.8);
  assert.ok(exit && fairlead);
  const state = sampleSnapshots([frame(0, [8, 2, -.2], 1.7, .12, -.24)], 0);
  station.update(.02, false, null, state);
  const lead = boat.getObjectByName('deck-tether');
  assert.ok(lead.visible);
  const pendant = boat.getObjectByName('stowed-hoist');
  const top = boat.getObjectByName('LiftBlock').getWorldPosition(new THREE.Vector3());
  const hook = boat.getObjectByName('LiftHook').getWorldPosition(new THREE.Vector3());
  const support = new THREE.Line3(pendant.localToWorld(new THREE.Vector3(0, -.5, 0)),
    pendant.localToWorld(new THREE.Vector3(0, .5, 0)));
  assert.ok(support.closestPointToPoint(top, true, new THREE.Vector3()).distanceTo(top) < 1e-6);
  assert.ok(support.end.distanceTo(hook) < .11);
  assert.ok(boat.position.distanceTo(point(state.vessel.pos)) < 1e-9);
  const orientation = new THREE.Quaternion().setFromEuler(new THREE.Euler(-.12, -1.7, -.24, 'YXZ'));
  assert.ok(orientation.angleTo(boat.quaternion) < 1e-7);
  const wet = point(state.tether.nodes[0]);
  const guide = boat.localToWorld(new THREE.Vector3(0, 0, sternZ - .15));
  assert.ok(guide.distanceTo(wet) < 1e-8);
  assert.ok(ringCenter(lead, 0).distanceTo(exit.getWorldPosition(new THREE.Vector3())) < 1e-6);
  assert.ok(ringCenter(lead, -1).distanceTo(wet) < 1e-6);
  const label = station.labelPosition(world);
  station.update(.25, false, null, {...state, paused: true});
  assert.ok(station.labelPosition(world).distanceTo(label) < 1e-9);
  station.update(.25, true, null, state);
  assert.equal(boat.visible, false);
  station.clear();
  assert.equal(lead.parent, null);
  assert.equal(pendant.parent, null);
});

test('held deck line touches the gloves and clears the legs on the workboat and fallback hull', async context => {
  const {shots} = JSON.parse(readFileSync(new URL('../viewer/crew/shots.json', import.meta.url)));
  context.mock.method(Humanoid, 'load', async function localCrew(url) {
    const bytes = readFileSync(new URL('../viewer/' + url, import.meta.url));
    return new GLTFLoader().parseAsync(bytes.buffer.slice(bytes.byteOffset, bytes.byteOffset + bytes.byteLength), '');
  });
  for (const assets of [await boatAnchors(), {}]) {
    const station = new SpoolStation(new THREE.Scene(), async () => ({...assets, shots}));
    await station.build(world, start);
    await station.distanceCrew.ready;
    const tender = station.distanceCrew.cableTender;
    const home = tender.root.position.clone();
    const state = sampleSnapshots([frame(0, [8, 2, -.2], 1.7, .12, -.24)], 0);
    for (let i = 0; i < 4; i++) {
      state.t = i * .4;
      station.update(.4, false, null, state);
      const lead = station.boat.getObjectByName('deck-tether');
      const ringSize = lead.geometry.index.getX(2);
      const count = lead.geometry.attributes.position.count / ringSize;
      const rings = Array.from({length: count}, (_, j) => ringCenter(lead, j));
      for (const hand of [tender.b.MiddleHandR, tender.b.MiddleHandL]) {
        const grip = hand.getWorldPosition(new THREE.Vector3());
        assert.ok(rings.some(p => p.distanceTo(grip) < 1e-6));
      }
      for (const ring of rings) {
        const p = tender.root.worldToLocal(ring);
        assert.ok(Math.hypot(p.x, p.z) > .25, 'lead must clear the stance');
      }
      const vertices = lead.geometry.attributes.position.array;
      const held = vertices.slice();
      station.update(.4, false, null, state);
      assert.deepEqual(vertices, held, 'a frozen frame holds the lead');
    }
    station.update(.1, false);
    assert.deepEqual(tender.root.position, home);
    station.clear();
  }
});

test('daylight jacket meets the cable at the waterline without brightening the underwater view', () => {
  const spool = new THREE.Vector3(0, -.1, 0);
  const original = new THREE.Color('#e9c534');
  const color = original.clone();
  sternJacket(color, spool, spool, 2);
  assert.ok(color.r > original.r);
  for (const [position, eye] of [[spool, -2], [point([0, 0, 1]), 2], [point([3, 0, 0]), 2]]) {
    sternJacket(color.copy(original), position, spool, eye);
    assert.ok(color.equals(original));
  }
});

test('the deck run follows the spool-side cut piece and restores legacy placement without a pose', async () => {
  const station = new SpoolStation(new THREE.Scene(), async () => ({}));
  await station.build(world, start);
  const boat = station.boat;
  const home = boat.position.clone();
  const yaw = boat.rotation.y;
  const state = frame(0, [3, 2, -.5], -.6, .1, .2);
  state.tether.broken = true;
  state.tether.tail_nodes = [[4, 1, 2], [4, 1, 3]];
  const sampled = sampleSnapshots([state], 0);
  station.update(.1, false, null, sampled);
  const lead = boat.getObjectByName('deck-tether');
  assert.ok(ringCenter(lead, -1).distanceTo(point(sampled.tether.nodes[0])) < 1e-6);
  assert.deepEqual(sampled.tether.tail_nodes, state.tether.tail_nodes);
  assert.deepEqual(sampled.tether.nodes.at(-1), state.tether.nodes.at(-1));
  station.update(.1, false, null, {vessel: state.vessel});
  assert.equal(lead.visible, false);
  station.update(.1, false, null, {});
  assert.equal(boat.getObjectByName('deck-tether'), undefined);
  assert.equal(boat.position.x, home.x);
  assert.equal(boat.position.z, home.z);
  assert.equal(boat.rotation.y, yaw);
  assert.equal(boat.position.y, Math.sin(station.t * .8) * .05);
  assert.equal(validVesselPose({...state.vessel, q: [0, 0, 0, 0]}), false);
  assert.equal(validVesselPose({...state.vessel, pos: [0, Infinity, 0]}), false);
  station.clear();
});

test('fixed underwater and pool endpoints do not create launch boats', async () => {
  const station = new SpoolStation(new THREE.Scene(), boatAnchors);
  assert.ok(launchesFromBoat(world));
  for (const site of [
    {spool: [2, 1, 98], scenario: {key: 'submerged'}},
    {spool: [16, 0, 0], fixed_spool: true, scenario: {key: 'aquaculture_pen_inside'}},
    {spool: [0, 0, 0], fixed_spool: true, scenario: {key: 'shore'}},
    {spool: [0, 0, 0], scenario: {key: 'tutorial_pool'}},
    {spool: [0, 0, 0], scenario: {key: 'custom', biome: 'pool'}},
    {spool: [0, 0, 0], scenario: {key: 'custom', enclosed: true}},
  ]) {
    assert.equal(launchesFromBoat(site), false);
    await station.build(site, start);
    assert.equal(station.boat, null);
    assert.ok(station.labelPosition(site).distanceTo(point(site.spool).add(new THREE.Vector3(0, 1.2, 0))) < 1e-8);
  }
});

test('between tube rebuilds only the wet cable start ring moves, without accumulating float drift', () => {
  const cable = new Cable(new THREE.MeshStandardMaterial(), {segments: 16, radial: 5});
  const home = point([12, -8, .01]);
  cable.update([home, point([12, -8, 8])]);
  const rest = cable.pos.slice(18);
  const target = home.clone();
  for (let i = 0; i < 200; i++) {
    target.x = home.x + Math.cos(i) * .006;
    target.y = home.y + Math.sin(i) * .01;
    cable.pinStart(target);
    assert.ok(ringCenter(cable.mesh, 0).distanceTo(target) < 1e-6);
  }
  assert.deepEqual(cable.pos.slice(18), rest);
  cable.dispose();
  cable.material.dispose();
});

test('flight log round-trip and backward seeks keep the same deck endpoint as the sampled replay', async () => {
  const site = {...world, current: {}, obstacles: [], seabed_depth: 32};
  const log = createFlightLog({getWorld: () => site});
  for (const t of [0, .25, .5]) {
    log.update({...frame(t, [8, t, -t], .4, t / 5, t / 8), nav: {}, rc: {}, pos: [1, 1, 3], q: [1, 0, 0, 0]});
  }
  const data = validateReplay(JSON.parse(JSON.stringify(log.snapshot())));
  const {frames} = data.clips[0];
  assert.equal(frames.length, 3);
  const station = new SpoolStation(new THREE.Scene(), boatAnchors);
  await station.build(site, start);
  let wet;
  const render = createRenderState({
    P: point, Q() {}, rovG: new THREE.Group(), fleet: {ingest() {}},
    updateTether(tether) {
      wet = point(tether.nodes[0]);
    },
  });
  for (const t of [.125, .5, .25, .125, 0]) {
    render.update(sampleSnapshots(frames, t), data);
    station.update(.02, false, null, render.state);
    const lead = station.boat.getObjectByName('deck-tether');
    assert.ok(lead.visible);
    assert.ok(ringCenter(lead, -1).distanceTo(wet) < 1e-6);
    assert.ok(station.boat.position.distanceTo(point([8, t, -t])) < 1e-9);
  }
  station.clear();
});
