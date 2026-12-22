// CAD kits of fixed structures: complete part lists, light far levels, and safe fallbacks (viewer/site_kit.js).
import assert from 'node:assert/strict';
import {execFileSync} from 'node:child_process';
import {register} from 'node:module';
import {test} from 'node:test';

register('../tools/three_resolve_hooks.mjs', import.meta.url);
const {geometryGLTF} = await import('../tools/embedded_model_samples.mjs');
const {loadSiteKit} = await import('../viewer/site_kit.js');
const {buildStructures} = await import('../viewer/structures.js');
const {updatePenFittings} = await import('../viewer/pen_fittings.js');
const {hitSurface} = await import('../viewer/surface_paint.js');
const THREE = await import('three');

const PEN_PARTS = ['anchor', 'band', 'bay', 'buoy', 'clamp', 'control', 'lamp'];

function penWorld() {
  const script = 'import json; from qysim.aquaculture import layout; '
    + 'print(json.dumps([o.as_dict() for o in layout()[0]]))';
  const text = execFileSync('python', ['-c', script], {cwd: new URL('..', import.meta.url), encoding: 'utf8'});
  return {obstacles: JSON.parse(text), seabed_depth: 25};
}

function stubMaterial(kind) {
  const material = new THREE.MeshStandardMaterial();
  material.userData.structureKind = kind;
  return material;
}

const triangles = (geometry) => geometry.index.count / 3;

async function penSet() {
  const world = penWorld();
  const set = buildStructures(world, {detail: 'medium', makeMaterial: stubMaterial, harborLoader: geometryGLTF});
  await Promise.all(set.pendingHarbor);
  const drawn = set.group.children.filter((mesh) => mesh.material?.userData.structureKind === 'pen_fitting');
  return {world, set, drawn, counts: () => drawn.map((mesh) => mesh.count)};
}

function instanceMatrix(mesh, index) {
  const matrix = new THREE.Matrix4();
  mesh.getMatrixAt(index, matrix);
  return matrix;
}

test('both kits carry every part at two levels, coloured and lighter far away', async function levels() {
  for (const [name, parts, limit] of [['pen', PEN_PARTS, 950], ['jacket', ['topside'], 20000]]) {
    const near = await loadSiteKit(name, {loader: geometryGLTF});
    const far = await loadSiteKit(name, {loader: geometryGLTF, detail: 'low'});
    assert.deepEqual([...near.keys()].sort(), parts);
    assert.deepEqual([...far.keys()].sort(), parts);
    for (const part of parts) {
      assert.ok(near.get(part).attributes.color, part + ' colour');
      assert.ok(triangles(near.get(part)) <= limit, part + ' near');
      assert.ok(triangles(far.get(part)) < .6 * triangles(near.get(part)), part + ' far');
    }
  }
});

// Least over greatest distance of a tube's wall from its middle, seen from a point inside: 1 for a perfect circle,
// .966 with twelve sides, .866 with six.
function roundness(geometry, inside, axis) {
  const mesh = new THREE.Mesh(geometry, new THREE.MeshBasicMaterial({side: THREE.DoubleSide}));
  const turn = new THREE.Quaternion().setFromUnitVectors(new THREE.Vector3(0, 1, 0), new THREE.Vector3(...axis));
  const wall = [];
  for (let i = 0; i < 90; i++) {
    const angle = i * Math.PI / 45;
    const outward = new THREE.Vector3(Math.cos(angle), 0, Math.sin(angle)).applyQuaternion(turn);
    wall.push(new THREE.Raycaster(new THREE.Vector3(...inside), outward).intersectObject(mesh)[0].point);
  }
  const middle = new THREE.Box3().setFromPoints(wall).getCenter(new THREE.Vector3());
  const reach = wall.map((at) => at.distanceTo(middle));
  return Math.min(...reach) / Math.max(...reach);
}

test('legs, braces and buoys stay round at both levels', async function round() {
  for (const detail of ['medium', 'low']) {
    const steel = (await loadSiteKit('jacket', {loader: geometryGLTF, detail})).get('topside');
    const buoy = (await loadSiteKit('pen', {loader: geometryGLTF, detail})).get('buoy');
    const tubes = {
      leg: roundness(steel, [4.57, 10, 4.57], [0, 1, 0]),
      brace: roundness(steel, [0, 16.4, 4.35], [1, 0, 0]),
      buoy: roundness(buoy, [0, .05, 0], [0, 1, 0])
    };
    for (const [name, value] of Object.entries(tubes)) assert.ok(value > .96, `${detail} ${name} ${value}`);
  }
});

test('the pen draws its fittings as instances and keeps every collider named', async function instances() {
  const {world, set, drawn, counts} = await penSet();
  assert.equal(drawn.length, PEN_PARTS.length);
  assert.deepEqual(counts(), [24, 24, 4, 4, 1, 4, 4]);
  assert.equal(instanceMatrix(drawn[1], 0).elements[13], -16, 'sinker bands');
  for (const ob of world.obstacles) assert.ok(set.entries.has(ob.name), ob.name);
  set.dispose();
});

test('under water only the fittings within sight are drawn', async function range() {
  const {set, drawn, counts} = await penSet();
  const all = counts();
  const matrices = drawn[0].instanceMatrix.array.slice();
  updatePenFittings(set, new THREE.Vector3(0, -3, 41));
  assert.ok(drawn[0].count > 4 && drawn[0].count < 24, `${drawn[0].count} bays near one side`);
  updatePenFittings(set, new THREE.Vector3(0, -3, 200));
  assert.deepEqual(counts(), [0, 0, 0, 0, 0, 0, 0]);
  updatePenFittings(set, new THREE.Vector3(0, 2, 200));
  assert.deepEqual(counts(), all);
  assert.deepEqual(drawn[0].instanceMatrix.array, matrices);
  set.dispose();
});

test('spray paint finds the true side of a turned fitting', async function paint() {
  const {set, drawn} = await penSet();
  const anchors = drawn.at(-1);
  set.group.updateMatrixWorld(true);
  const at = new THREE.Vector3().setFromMatrixPosition(instanceMatrix(anchors, 1));
  const ray = new THREE.Raycaster(at.clone().add(new THREE.Vector3(3, 0, 0)), new THREE.Vector3(-1, 0, 0));
  const hit = ray.intersectObject(anchors)[0];
  const surface = hitSurface(THREE, hit);
  const normal = hit.face.normal.clone().transformDirection(surface.matrixWorld);
  assert.equal(hit.instanceId, 1);
  assert.ok(normal.x > .6, `normal faces the ray: ${normal.x}`);
  assert.ok(new THREE.Vector3().setFromMatrixPosition(surface.matrixWorld).distanceTo(at) < 1e-6);
  const plain = new THREE.Mesh();
  assert.equal(hitSurface(THREE, {object: plain}), plain);
  set.dispose();
});

test('without a loader the plain saddles, posts, buoys and anchors are drawn', function fallback() {
  const set = buildStructures(penWorld(), {detail: 'medium', makeMaterial: stubMaterial});
  const names = set.group.children.flatMap((mesh) => mesh.userData.colliders || []);
  for (const part of ['saddle', 'post', 'buoy', 'anchor']) assert.ok(names.includes(`pen-${part}-0`), part);
  set.dispose();
});
