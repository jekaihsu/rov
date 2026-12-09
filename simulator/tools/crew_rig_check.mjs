// Exercise shipped crew rigs through the production animation/IK, without a browser or network.
// node --no-warnings --experimental-loader ./simulator/tools/crew_node_resolver.mjs \
//   simulator/tools/crew_rig_check.mjs > docs/design/crew-y7/seat-validation.json
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {Box3, Triangle, Vector3} from 'three';
import {GLTFLoader} from 'three/addons/loaders/GLTFLoader.js';
import {MeshoptDecoder} from 'three/addons/libs/meshopt_decoder.module.js';
import {Humanoid} from '../viewer/humanoid.js';
import {actionPose} from '../viewer/crew/actions.js';
import {ROSTER} from '../viewer/crew/roster.js';

function withoutTextures(path) {
  // Keep every mesh, bone and clip byte; texture decoding has no role in skin/contact checks.
  const original = readFileSync(path);
  const jsonLength = original.readUInt32LE(12);
  const document = JSON.parse(original.subarray(20, 20 + jsonLength));
  delete document.images;
  delete document.textures;
  for (const material of document.materials) {
    for (const key of ['normalTexture', 'occlusionTexture', 'emissiveTexture']) {
      delete material[key];
    }
    for (const key of ['baseColorTexture', 'metallicRoughnessTexture']) {
      delete material.pbrMetallicRoughness?.[key];
    }
  }
  let json = Buffer.from(JSON.stringify(document));
  json = Buffer.concat([json, Buffer.alloc((4 - json.length % 4) % 4, 32)]);
  const binary = original.subarray(20 + jsonLength);
  const header = Buffer.alloc(20);
  header.write('glTF');
  header.writeUInt32LE(2, 4);
  header.writeUInt32LE(20 + json.length + binary.length, 8);
  header.writeUInt32LE(json.length, 12);
  header.write('JSON', 16);
  const result = Buffer.concat([header, json, binary]);
  return result.buffer.slice(result.byteOffset, result.byteOffset + result.byteLength);
}

const loader = new GLTFLoader().setMeshoptDecoder(MeshoptDecoder);
const models = new URL('../viewer/models/', import.meta.url);
const worker = await loader.parseAsync(withoutTextures(new URL('worker.glb', models)), '');
// The fixed stool has a 0.40×0.36 m rounded seat at y=.445–.475. Test the solid
// interior, leaving 1 mm at the bevel perimeter and 0.1 mm contact tolerance.
const seat = new Box3(new Vector3(-0.199, 0.4451, -0.179), new Vector3(0.199, 0.4749, 0.179));

function contact(human) {
  human.root.updateMatrixWorld(true);
  let overlapTriangles = 0;
  let insideVertices = 0;
  let supportHeight = Infinity;
  let floor = Infinity;
  const triangle = new Triangle();
  human.model.traverse(function inspect(node) {
    if (!node.isSkinnedMesh) {
      return;
    }
    node.skeleton.update();
    const points = [];
    for (let index = 0; index < node.geometry.attributes.position.count; index += 1) {
      const point = node.getVertexPosition(index, new Vector3()).applyMatrix4(node.matrixWorld);
      points.push(point);
      if (node.material.name !== 'Pants') {
        floor = Math.min(floor, point.y);
      } else if (Math.abs(point.x) < 0.199 && Math.abs(point.z) < 0.179 && point.y > 0.25 && point.y < 0.9) {
        supportHeight = Math.min(supportHeight, point.y);
        if (seat.containsPoint(point)) {
          insideVertices += 1;
        }
      }
    }
    if (node.material.name !== 'Pants') {
      return;
    }
    const indices = node.geometry.index;
    for (let index = 0; index < indices.count; index += 3) {
      triangle.set(points[indices.getX(index)], points[indices.getX(index + 1)], points[indices.getX(index + 2)]);
      if (seat.intersectsTriangle(triangle)) {
        overlapTriangles += 1;
      }
    }
  });
  return {supportGap: supportHeight - 0.475, insideVertices, overlapTriangles, floor};
}

const people = [];
for (const person of ROSTER) {
  const asset = await loader.parseAsync(withoutTextures(new URL(person.file, models)), '');
  const human = new Humanoid({scene: asset.scene, animations: worker.animations}, {
    height: person.height, showVest: true, showHelmet: true,
  });
  human.play('Idle', {fade: 0});
  const samples = [];
  for (let index = 0; index < 9; index += 1) {
    const time = index * Math.PI / (4 * 3.1);
    human.action.time = time;
    human.update(1 / 60, actionPose('screen', time, person.height).pose);
    const sample = {time, clipTime: human.action.time, ...contact(human)};
    assert.ok(sample.supportGap >= 0 && sample.supportGap <= 0.01, `${person.id}: unsupported seat`);
    assert.equal(sample.insideVertices, 0, `${person.id}: vertex in stool`);
    assert.equal(sample.overlapTriangles, 0, `${person.id}: triangle crosses stool`);
    assert.ok(Math.abs(sample.floor) < 0.006, `${person.id}: feet leave deck (${sample.floor} m)`);
    samples.push(sample);
  }
  const heldTime = human.action.time;
  const heldBody = human.b.Body.position.clone();
  human.update(0.1, actionPose('idle', 0.95, person.height).pose);
  const resumedTime = human.action.time;
  const duration = human.action.getClip().duration;
  assert.ok(Math.abs(resumedTime - (heldTime + 0.1) % duration) < 1e-8, `${person.id}: idle clock stays held`);
  assert.equal(human.action.paused, false, `${person.id}: screen leaves the clip paused`);
  assert.ok(heldBody.distanceTo(human.b.Body.position) > 1e-5, `${person.id}: idle base never resumes`);
  people.push({id: person.id, height: person.height, samples, heldToIdle: {heldTime, resumedTime, passed: true}});
  human.dispose();
}
console.log(JSON.stringify({
  command: 'node --no-warnings --experimental-loader ./simulator/tools/crew_node_resolver.mjs ' +
    'simulator/tools/crew_rig_check.mjs',
  formula: {pelvisY: '-0.2375 + (1.8 - height) * 0.41', pelvisZ: 0.16,
    feetZ: '0.5 - (1.8 - height) * 0.5', feetY: 0.02, heldBaseTime: 0.85},
  seatInterior: {min: seat.min.toArray(), max: seat.max.toArray(), supportTop: 0.475},
  people,
}, null, 2));
