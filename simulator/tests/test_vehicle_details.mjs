// Check shipped glTF optics, animated rotor envelopes and per-level visual budgets.
import {register} from 'node:module';
import {readFile} from 'node:fs/promises';
import assert from 'node:assert/strict';
import test from 'node:test';
import {FLEET} from '../viewer/career/save.js';

register('../tools/three_resolve_hooks.mjs', import.meta.url);
const THREE = await import('three');
const {createVehicleModel} = await import('../viewer/vehicle_models.js');
const {configureRenderQuality} = await import('../viewer/render_quality.js');
globalThis.document = {baseURI: new URL('../viewer/', import.meta.url).href};
globalThis.fetch = async function localFile(url) {
  return new Response(await readFile(new URL(url, document.baseURI)));
};

test('front windows reveal the existing lenses and reflectors in a single pass', async function optics() {
  const vehicle = await createVehicleModel(FLEET[0], {assets: 'training', coverDistance: 0});
  assert.ifError(vehicle.loadError);
  const ray = new THREE.Raycaster();
  const beams = [[0, .180, 'Multicoated lens'], [.001, .056, 'Multicoated lens'],
    [-.094, .179, 'COB phosphor'], [.094, .179, 'COB phosphor']];
  for (const [x, y, target] of beams) {
    ray.set(new THREE.Vector3(x, y + vehicle.model.position.y, 1), new THREE.Vector3(0, 0, -1));
    const hits = ray.intersectObject(vehicle.model);
    assert.match(hits[0].object.material.name, /Optical glass/);
    const image = hits.find(hit => !hit.object.material.transparent);
    assert.ok(image.object.material.name.endsWith(target), target);
  }
  await vehicle.ensureCover(5);
  await vehicle.ensureCover(55);
  let windows = 0;
  vehicle.model.traverse(function check(mesh) {
    const material = mesh.material;
    if (!material?.name.endsWith('Optical glass')) return;
    assert.ok(material.transparent && material.opacity < .3 && !material.depthWrite);
    assert.equal(material.side, THREE.FrontSide);
    windows++;
  });
  assert.equal(windows, 3);
  vehicle.dispose();
});

// The picture quality a player chose. Of the renderer it only needs the shadow switch and the pixel ratio.
function choose(quality) {
  configureRenderQuality({shadowMap: {}, setPixelRatio() {}}, quality);
}

// An outside camera in front of a dive's X1, and what the renderer does with a LOD in every frame.
async function diveView() {
  const vehicle = await createVehicleModel(FLEET[0], {assets: 'training'});
  assert.ifError(vehicle.loadError);
  const levels = vehicle.model.getObjectByName('TrainingLOD');
  const camera = new THREE.PerspectiveCamera();
  function place(metres) {
    camera.position.set(0, 0, metres);
    vehicle.root.updateMatrixWorld(true);
    camera.updateMatrixWorld(true);
  }
  function drawnLevel() {
    levels.update(camera);
    return levels.levels[levels.getCurrentLevel()].object.name;
  }
  // Draws until a level has arrived, or for a number of frames when none is named.
  async function draw(frames, name) {
    for (let frame = 0; frame < frames && !(name && levels.getObjectByName(name)); frame++) {
      levels.update(camera);
      await new Promise(done => setTimeout(done, 10));
    }
  }
  function loaded() {
    return levels.children.map(level => level.name).sort();
  }
  return {vehicle, place, draw, drawnLevel, loaded};
}

test('at high quality a close camera fetches the finest hull, one far away the coarsest', async function streaming() {
  choose('high');
  const view = await diveView();
  assert.deepEqual(view.loaded(), ['LOD1']);
  // Passing by does not fetch anything.
  view.place(1.2);
  view.drawnLevel();
  await new Promise(done => setTimeout(done, 100));
  view.drawnLevel();
  await new Promise(done => setTimeout(done, 100));
  assert.deepEqual(view.loaded(), ['LOD1']);
  for (const [metres, name] of [[1.2, 'LOD0'], [60, 'LOD2'], [4, 'LOD1']]) {
    view.place(metres);
    await view.draw(200, name);
    assert.equal(view.drawnLevel(), name);
  }
  view.vehicle.dispose();
  choose('auto');
});

test('below high quality the hull stays with its first level, however close the camera', async function standard() {
  choose('medium');
  const view = await diveView();
  view.place(1.2);
  await view.draw(70);
  assert.deepEqual(view.loaded(), ['LOD1']);
  assert.equal(view.drawnLevel(), 'LOD1');
  // The quality may change during a dive. A finest hull that is there already is not drawn below high either.
  choose('high');
  await view.draw(200, 'LOD0');
  assert.equal(view.drawnLevel(), 'LOD0');
  for (const quality of ['medium', 'low', 'performance', 'auto']) {
    choose(quality);
    assert.equal(view.drawnLevel(), 'LOD1', quality);
  }
  view.place(60);
  await view.draw(200, 'LOD2');
  assert.equal(view.drawnLevel(), 'LOD2');
  view.vehicle.dispose();
});

function checkRotor(rotor, root) {
  const duct = root.getObjectByName('T' + (rotor.thrusterIndex + 1) + '_open_duct');
  const frame = [];
  root.traverse(function post(mesh) {
    if (mesh.name.startsWith('Frame_upright')) frame.push(mesh);
  });
  assert.equal(frame.length, 4);
  assert.equal(rotor.o.children.length, 3);
  let tip = 0;
  for (const blade of rotor.o.children) {
    const position = blade.geometry.attributes.position;
    for (let i = 0; i < position.count; i++) {
      const p = new THREE.Vector3().fromBufferAttribute(position, i).applyMatrix4(blade.matrix);
      tip = Math.max(tip, Math.hypot(p.x, p.z));
      assert.ok(Math.abs(p.y) < .012, 'blade stays clear of support struts');
    }
  }
  assert.ok(tip > .038);
  // Sweep the entire circumference, including the flats between vertices on coarse ducts.
  for (let i = 0; i < 128; i++) {
    const angle = i * Math.PI / 64;
    const radial = new THREE.Vector3(Math.cos(angle), 0, Math.sin(angle)).applyQuaternion(rotor.base);
    const ray = new THREE.Raycaster(rotor.pos, radial);
    const bore = ray.intersectObject(duct)[0].distance;
    assert.ok(bore > tip + .0008 && bore < .042, 'duct tip clearance');
    const post = ray.intersectObjects(frame)[0];
    if (post) assert.ok(post.distance > bore, 'no frame in the propeller disc');
  }
}

test('all eight rotor discs clear the frame at every LOD within original budgets', async function sweep() {
  const budgets = [37644, 25462, 20828];
  for (const [lod, budget] of budgets.entries()) {
    const vehicle = await createVehicleModel(FLEET[1], {lod, coverDistance: 0});
    assert.ifError(vehicle.loadError);
    assert.equal(vehicle.rotors.length, 8);
    for (const rotor of vehicle.rotors) checkRotor(rotor, vehicle.model);
    let triangles = 0;
    let meshes = 0;
    vehicle.model.traverse(function count(mesh) {
      if (!mesh.isMesh) return;
      meshes++;
      triangles += (mesh.geometry.index?.count ?? mesh.geometry.attributes.position.count) / 3;
    });
    assert.equal(meshes, 141);
    assert.ok(triangles <= budget);
    vehicle.dispose();
  }
});
