// The detailed deck crew loads only for a camera standing on the deck at medium quality or above;
// a chase camera beside the boat, or a performance tier, keeps the distance models (texture budget).
import assert from 'node:assert/strict';
import {spawnSync} from 'node:child_process';
import {fileURLToPath} from 'node:url';
import {test} from 'node:test';

const MODULE = JSON.stringify(new URL('../viewer/crew/distance.js', import.meta.url).href);
const RUNNER = `
import * as THREE from 'three';
import {DistanceCrew, crewDetailAllowed} from ${MODULE};

function fakeCrew(allowed) {
  const boat = new THREE.Group();
  boat.add(new THREE.Mesh(new THREE.BoxGeometry(4, 2, 12)));
  const crew = Object.create(DistanceCrew.prototype);
  crew.group = new THREE.Group();
  boat.add(crew.group);
  boat.position.set(30, 0, -5);
  boat.rotation.y = 0.7;
  boat.updateMatrixWorld(true);
  crew.deck = {deckY: 1};
  crew.footprint = new THREE.Box3(new THREE.Vector3(-2.25, -1.25, -6.25), new THREE.Vector3(2.25, 1.25, 6.25));
  crew.allowDetail = () => allowed;
  crew.elapsed = 0;
  crew.requests = 0;
  crew.loadDetailed = function countRequest() {
    this.requests += 1;
  };
  const root = new THREE.Object3D();
  crew.group.add(root);
  root.position.set(0, 1, -3);
  crew.members = [{member: {action: 'idle'}, person: {height: 1.75}, low: {root, update() {}}, near: null}];
  return {boat, crew};
}

function cameraAt(boat, x, y, z) {
  const camera = new THREE.PerspectiveCamera();
  camera.position.copy(boat.localToWorld(new THREE.Vector3(x, y, z)));
  return camera;
}

function requestsFor(allowed, local) {
  const {boat, crew} = fakeCrew(allowed);
  crew.update(0.016, 0, cameraAt(boat, ...local), true);
  return crew.requests;
}

const states = {
  performance: crewDetailAllowed({mode: 'performance'}),
  low: crewDetailAllowed({mode: 'low'}),
  medium: crewDetailAllowed({mode: 'medium'}),
  high: crewDetailAllowed({mode: 'high'}),
  ultra: crewDetailAllowed({mode: 'ultra'}),
  autoFull: crewDetailAllowed({mode: 'auto', effectsSuppressed: false}),
  autoLow: crewDetailAllowed({mode: 'auto', effectsSuppressed: true}),
  none: crewDetailAllowed(undefined),
};
const {boat, crew} = fakeCrew(true);
const onDeck = {
  standing: crew.cameraOnDeck(cameraAt(boat, 0.5, 2.6, -1)),
  besideHull: crew.cameraOnDeck(cameraAt(boat, 4, 2.6, -1)),
  astern: crew.cameraOnDeck(cameraAt(boat, 0, 1.6, -9)),
  waterLevel: crew.cameraOnDeck(cameraAt(boat, 0.5, 0.4, -1)),
  overhead: crew.cameraOnDeck(cameraAt(boat, 0.5, 8, -1)),
};
const requests = {
  deckAllowed: requestsFor(true, [0.5, 2.6, -1]),
  deckPerformance: requestsFor(false, [0.5, 2.6, -1]),
  chaseAllowed: requestsFor(true, [0, 1.6, -9]),
};
console.log(JSON.stringify({states, onDeck, requests}));
`;

function runChecks() {
  const resolver = fileURLToPath(new URL('../tools/crew_node_resolver.mjs', import.meta.url));
  const result = spawnSync(process.execPath, [
    '--no-warnings', '--experimental-loader', resolver, '--input-type=module', '-e', RUNNER,
  ], {encoding: 'utf8', timeout: 30000});
  assert.equal(result.status, 0, result.stderr || result.error?.message);
  return JSON.parse(result.stdout.trim().split('\n').pop());
}

test('detailed crew needs medium quality or above and a camera standing on the deck', function () {
  const report = runChecks();
  assert.deepEqual(report.states, {
    performance: false, low: false, medium: true, high: true, ultra: true,
    autoFull: true, autoLow: false, none: false,
  });
  assert.deepEqual(report.onDeck, {
    standing: true, besideHull: false, astern: false, waterLevel: false, overhead: false,
  });
  assert.deepEqual(report.requests, {deckAllowed: 1, deckPerformance: 0, chaseAllowed: 0});
});
