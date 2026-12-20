// Career outfitting: catalogue validation, per-hull preferences, tracker gates, log durability and render cost.
import {register} from 'node:module';
import {readFileSync} from 'node:fs';
import assert from 'node:assert/strict';
import test from 'node:test';
import {careerDataFrom} from '../viewer/career/data.js';
import {createTracker} from '../viewer/career/deliverables.js';
import {markings, nextOption, preferredMarking, requiredTools, vehicleFit} from '../viewer/career/fitting.js';
import {closeAbandonedDive} from '../viewer/career/rules.js';
import {
  CAREER_KEY, FLEET, defaultSave, exportCareer, importCareer, loadCareer, logDive, normalizeSave, storeCareer,
} from '../viewer/career/save.js';
import {purchase, updateBlocks} from '../viewer/career/shop_rules.js';

register('../tools/three_resolve_hooks.mjs', import.meta.url);
const THREE = await import('three');
const {applyVehicleTools} = await import('../viewer/career/tool_models.js');

function catalogue(name) {
  return JSON.parse(readFileSync(new URL('../viewer/career/' + name, import.meta.url)));
}
const data = careerDataFrom({
  contractsFile: catalogue('contracts.json'),
  equipmentFile: catalogue('equipment.json'),
  licencesFile: catalogue('licences.json'),
});
const free = {vehicles: FLEET};
const [small, compact, large] = FLEET;

function memory() {
  const map = new Map();
  return {getItem: key => map.get(key), setItem: (key, value) => map.set(key, value)};
}

test('tool and hull marking survive purchases and export without leaking to other vehicles', function persist() {
  const save = defaultSave();
  save.money = 100000;
  save.licence = 'grade2';
  assert.equal(purchase(save, data, 'cp_probe').ok, true);
  save.vehicles[small].tool = 'cp_probe';
  save.vehicles[small].marking = 'hazard';
  assert.equal(purchase(save, data, 'laser_scaler').ok, true);
  const restored = importCareer(exportCareer(save));
  updateBlocks(restored, data);
  assert.deepEqual(restored.vehicles[small], {block: 3, tool: 'cp_probe', marking: 'hazard'});
  assert.deepEqual(vehicleFit(restored, data, free, compact).mounted, []);
  assert.deepEqual(vehicleFit(restored, data, free, small).mounted, ['cp_probe']);
  const options = markings(restored, data, compact, false);
  assert.equal(preferredMarking(restored, compact, options, 'hazard'), 'none');
  assert.equal(preferredMarking(restored, small, options, 'none'), 'hazard');
  assert.equal(nextOption(['', 'laser_scaler', 'cp_probe'], 'cp_probe'), '');
  const job = data.contracts.find(c => c.id === 'c1_pier_level2');
  assert.deepEqual(requiredTools(job), ['laser_scaler']);
  assert.deepEqual(vehicleFit(restored, data, job, small).mounted, ['laser_scaler']);
  assert.equal(restored.vehicles[small].tool, 'cp_probe');
});

test('imports, restricted tools, locked stickers and missing purchases cannot bypass the catalogue', function gates() {
  const save = defaultSave();
  save.vehicles[small].tool = 'gripper';
  assert.equal(normalizeSave(save).vehicles[small].tool, undefined);
  save.owned.push('gripper', 'sticker_yx_logo');
  assert.deepEqual(vehicleFit(save, data, free, small).tools, []);
  assert.deepEqual(vehicleFit(save, data, free, large).tools, ['gripper']);
  assert.ok(markings(save, data, small, false).includes('yx_logo'));
  assert.ok(!markings(save, data, small, true).includes('yx_logo'));
  assert.ok(!markings(save, data, small, false).includes('yx_stripe'));
  assert.equal(vehicleFit(save, data, {vehicles: [large]}, small).ready, false);
  const job = {...free, deliverables: [{equipment: 'cp_probe'}]};
  assert.equal(vehicleFit(save, data, job, small).ready, false);
  assert.deepEqual(vehicleFit(save, data, job, small).missing, ['cp_probe']);
});

test('only the mounted tool can complete optional work and ownership alone does not enable it', function optional() {
  const job = {...free, deliverables: [
    {id: 'reading', kind: 'state', required: false, equipment: 'cp_probe',
      condition: {path: 'contact', op: 'eq', value: true}},
  ]};
  const save = defaultSave();
  save.owned = ['laser_scaler', 'cp_probe'];
  const mounted = [];
  const tracker = createTracker(job, {owned: mounted});
  for (const id of save.owned) {
    save.vehicles[small].tool = id;
    mounted.splice(0, mounted.length, ...vehicleFit(save, data, job, small).mounted);
    tracker.observe({contact: true}, .1);
    assert.equal(tracker.snapshot().items[0].done, id === 'cp_probe');
  }
});

test('400 full inspections round-trip in the save budget with readings and per-dive equipment', function durable() {
  const storage = memory();
  const save = defaultSave();
  const contract = data.contracts.find(entry => entry.id === 'c1_pier_level1');
  save.money = 2399;
  const deliverables = contract.deliverables.map(d => ({id: d.id, label: d.label, done: true, reading: '5.2 cm'}));
  for (let i = 0; i < 400; i++) {
    logDive(save, {id: String(i), contract: contract.id, vehicle: small, real_s: 60,
      equipment: ['laser_scaler'], deliverables});
  }
  assert.ok(Buffer.byteLength(JSON.stringify(save)) > 512 * 1024);
  storeCareer(save, {storage, mirror: false});
  assert.ok(Buffer.byteLength(storage.getItem(CAREER_KEY)) <= 512 * 1024);
  const restored = loadCareer({storage});
  assert.deepEqual(restored, save);
  restored.activeDive = {contract: contract.id, equipment: ['ut_gauge'], duration_s: 20};
  assert.deepEqual(closeAbandonedDive(normalizeSave(restored)).equipment, ['ut_gauge']);
});

test('one draw per tool at close range, no far draw, hidden onboard and safely replaced', function kit() {
  const model = new THREE.Group();
  model.position.set(0, -.02, -.04);
  const vehicle = {model, arm: {}, cameraAnchor: new THREE.Vector3(0, .03, .39)};
  let released = 0;
  const camera = new THREE.PerspectiveCamera();
  for (const item of data.items.filter(entry => entry.kind === 'equipment')) {
    applyVehicleTools(vehicle, [item.id]);
    const kit = vehicle.toolKit;
    applyVehicleTools(vehicle, [item.id]);
    assert.equal(vehicle.toolKit, kit);
    assert.equal(kit.parent, model);
    model.updateMatrixWorld();
    const near = kit.levels[0].object;
    assert.equal(near.children.length, 1);
    const mesh = near.children[0];
    assert.ok(mesh.geometry.index.count / 3 < 1600);
    assert.ok(new THREE.Box3().setFromObject(mesh).min.z > 0);
    mesh.geometry.addEventListener('dispose', function dispose() { released += 1; });
    mesh.material.addEventListener('dispose', function dispose() { released += 1; });
    camera.position.z = 20;
    camera.updateMatrixWorld();
    kit.update(camera);
    assert.equal(near.visible, false);
    camera.position.z = 2;
    camera.updateMatrixWorld();
    kit.update(camera);
    assert.equal(near.visible, true);
  }
  applyVehicleTools(vehicle, []);
  assert.equal(released, data.items.filter(item => item.kind === 'equipment').length * 2);
  assert.equal(model.children.length, 0);
});

test('two instruments cannot share a socket even if both are owned', function incompatible() {
  const save = defaultSave();
  save.owned = ['cp_probe', 'ut_gauge'];
  const job = {...free, equipment: ['ut_gauge'], deliverables: [{equipment: 'cp_probe'}]};
  const fit = vehicleFit(save, data, job, small);
  assert.equal(fit.ready, false);
  assert.deepEqual(fit.mounted, []);
  const model = new THREE.Group();
  const vehicle = {model, cameraAnchor: new THREE.Vector3(0, .03, .39)};
  applyVehicleTools(vehicle, ['cp_probe', 'cp_probe']);
  assert.equal(vehicle.toolKey, 'cp_probe');
  applyVehicleTools(vehicle, save.owned);
  assert.equal(model.children.length, 0);
  applyVehicleTools(vehicle, ['gripper']);
  assert.equal(model.children.length, 0);
});
