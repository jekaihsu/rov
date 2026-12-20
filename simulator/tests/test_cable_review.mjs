// Physical cut, independent display of the loose spans, and review from a decimated replay.
import test from 'node:test';
import assert from 'node:assert/strict';
import {register} from 'node:module';
import {simulateDrag} from '../viewer/story/cinematic/drag_model.js';
import {createDiveRecord} from '../viewer/debrief/dive_record.js';
import {extractEventsFromFrames} from '../viewer/debrief/events.js';
register('../tools/three_resolve_hooks.mjs', import.meta.url);
const THREE = await import('three');
const {Cable} = await import('../viewer/cable.js');
const {createFracture} = await import('../viewer/tether/fracture.js');
const {deckWatch} = await import('../viewer/crew/deck_watch.js');

test('a transverse pull lifts the bight, releases and settles without burying nodes', () => {
  const model = simulateDrag();
  assert.ok(model.cut > 2.5 && model.cut < 3.6);
  assert.ok(model.peak >= 485);
  const held = model.at(model.cut - .1);
  const late = model.at(6.9);
  assert.equal(held.parted, false);
  assert.ok(held.points[0][0] > 1 && held.points[0][1] > .1);
  assert.equal(late.parted, true);
  assert.ok(late.points[0][2] > .15 && late.tension < held.tension * .1);
  for (let i = 0; i < 420; i++) {
    const points = model.at(i / 60).points;
    for (const [x, y, z] of points) assert.ok(y >= 0 && Number.isFinite(x + y + z));
    assert.deepEqual(points.at(-1), [0, 0, 5]);
  }
  assert.deepEqual(model.at(-1), model.at(0));
  assert.deepEqual(model.at(model.cut - .1), held);
  assert.deepEqual(model.at(10), simulateDrag().at(7));
});

test('each span has an outward skin, including after a change of quality', () => {
  const cable = new Cable(new THREE.MeshBasicMaterial());
  for (const radial of [5, 8, 12]) {
    cable.setOptions({radial, segments: 14});
    cable.update([new THREE.Vector3(), new THREE.Vector3(0, 0, 4)]);
    const {index, attributes} = cable.geometry;
    for (let i = 0; i < index.count; i += 3) {
      const triangle = new THREE.Triangle().setFromAttributeAndIndices(
        attributes.position, index.getX(i), index.getX(i + 1), index.getX(i + 2));
      const normal = new THREE.Vector3().fromBufferAttribute(attributes.normal, index.getX(i));
      assert.ok(normal.dot(triangle.getNormal(new THREE.Vector3())) > .75);
    }
  }
});

test('the two exposed ends follow separate paths and disappear on a pre-cut seek', () => {
  const scene = new THREE.Scene();
  const cable = new Cable(new THREE.MeshBasicMaterial());
  const view = createFracture(scene, cable);
  const points = [new THREE.Vector3(), new THREE.Vector3(0, -1, 0)];
  const gland = new THREE.Vector3(-2, -1, 6);
  const state = {broken: true, tail_nodes: [[6, 2, 1.1], [4, 2, 1]]};
  view.update(points, state, gland);
  const [outside, inside, tail] = view.group.children;
  assert.ok(outside.visible && inside.visible && tail.visible);
  assert.deepEqual(outside.position.toArray(), [0, -1, 0]);
  assert.deepEqual(inside.position.toArray(), [-2, -1, 4]);
  const pos = tail.geometry.attributes.position;
  for (let i = 0; i < pos.count; i++) assert.ok(pos.getZ(i) >= 4);
  assert.equal(pos.getZ(0), gland.z);
  view.update(points, {broken: true}, gland);
  assert.ok(outside.visible && !inside.visible && !tail.visible);
  view.update(points, {broken: false}, gland);
  assert.ok(!view.group.visible);
  view.dispose();
  assert.equal(scene.children.length, 0);
});

test('report marks a single break without a prior snag and before the next delivered frame', () => {
  const fracture = {t: 1.42, point: [0, 0, 1], where: 'chafe', tension_n: 81, from_spool_m: 2.56};
  const nodes = [[0, 0, 0], [0, 0, 1]];
  const tail = [[2, 0, 1], [1, 0, 1]];
  const tether = {broken: true, nodes, tail_nodes: tail, fracture};
  const frames = [{t: 1, tether: {nodes}}, {t: 1.6, tether}, {t: 2, tether}];
  const log = createDiveRecord({});
  for (const frame of frames) log.observe(frame);
  const summary = log.snapshot();
  assert.deepEqual(summary.cable, nodes);
  assert.deepEqual(summary.tail, tail);
  assert.deepEqual(summary.fracture, fracture);
  const events = summary.events.filter(e => e.kind === 'broken');
  assert.deepEqual(events.map(e => e.t), [1.42]);
  assert.match(events[0].detail, /2.56 m.*81 N/);
  const markers = extractEventsFromFrames(frames).filter(e => e.kind === 'tether_break');
  assert.equal(markers.length, 1);
  assert.equal(markers[0].t, 1.42);
  assert.equal(markers[0].where, 'chafe');
  assert.equal(extractEventsFromFrames([{t: 5, tether: {broken: true}}])[0].t, 5);
});

test('deck watch call and stop cues are continuous and seekable for both roles', () => {
  for (const role of ['caller', 'signal']) {
    const call = deckWatch(role, 2, 1.74);
    let hand = deckWatch(role, 0, 1.74).handR;
    for (let i = 1; i <= 840; i++) {
      const next = deckWatch(role, i / 60, 1.74).handR;
      assert.ok(Math.hypot(...next.map((x, j) => x - hand[j])) < .045);
      hand = next;
    }
    assert.deepEqual(deckWatch(role, 2, 1.74), call);
    assert.ok(deckWatch(role, 12, 1.74).handR[1] > deckWatch(role, 8, 1.74).handR[1] + .25);
  }
});

test('camera leaves the daylight grade behind when it goes under again', async () => {
  const {CameraOutputPass} = await import('../viewer/fx/camera_output.js');
  const output = new CameraOutputPass();
  const shader = output.material.fragmentShader;
  assert.ok(shader.lastIndexOf('daylightGrade(') > shader.lastIndexOf('sRGBTransferOETF('));
  for (const daylight of [false, true, false]) {
    output.configure({applyExposure: true, look: null, vignette: 0, daylight});
    assert.equal(output.material.uniforms.uDaylight.value, daylight);
    assert.equal(output.material.uniforms.uApplyExposure.value, 1);
  }
  output.dispose();
});

test('batched drag marks keep the same continuous sand shading at all three detail tiers', async () => {
  const {buildStructures} = await import('../viewer/structures.js');
  const {readFileSync} = await import('node:fs');
  const catalogue = JSON.parse(readFileSync(new URL('../viewer/scene_previews.json', import.meta.url)));
  const world = catalogue.find(item => item.key === 'cable_survey').world;
  function makeMaterial(kind) {
    const material = new THREE.MeshStandardMaterial();
    material.userData.structureKind = kind;
    return material;
  }
  for (const detail of ['low', 'medium', 'high']) {
    const set = buildStructures(world, {detail, makeMaterial});
    const ridges = set.group.children.filter(m => m.material?.userData.structureKind === 'spoil');
    assert.ok(ridges.length > 0);
    for (const part of ridges) {
      const {position, color, normal} = part.geometry.attributes;
      assert.equal(part.material.vertexColors, true);
      assert.equal(color.count, position.count);
      for (let i = 0; i < color.count; i++) {
        assert.ok(color.getX(i) > .3 && color.getX(i) <= 1);
        assert.ok(normal.getY(i) > 0);
      }
    }
  }
});
