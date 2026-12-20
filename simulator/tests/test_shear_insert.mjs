// Geometry checks against the actual exported tool, rendered sample buffers and drag fittings.
import {register} from 'node:module';
import {readFileSync} from 'node:fs';
import assert from 'node:assert/strict';
import test from 'node:test';
import {CONTACT, PARTING, shearPose} from '../viewer/story/cinematic/shear_motion.js';

register('../tools/three_resolve_hooks.mjs', import.meta.url);
const THREE = await import('three');
const {GLTFLoader} = await import('three/addons/loaders/GLTFLoader.js');
const {createSample} = await import('../viewer/story/cinematic/shear_cable.js');
const {batchTool} = await import('../viewer/story/cinematic/shear_surface.js');
const {brokenEnd} = await import('../viewer/story/cinematic/seabed_cable.js');
const bytes = readFileSync(new URL('../viewer/story/cinematic/repair_shear.glb', import.meta.url));
const {scene: tool} = await new GLTFLoader().parseAsync(bytes.buffer.slice(bytes.byteOffset,
  bytes.byteOffset + bytes.length), '');
const sample = createSample();

function bounds(name) {
  return new THREE.Box3().setFromObject(tool.getObjectByName(name), true);
}

function close(a, b, tolerance = .0002) {
  assert.ok(Math.abs(a - b) <= tolerance, a + ' vs ' + b);
}

function jacket(side = 'left') {
  return sample.object.getObjectByName('jacket-' + side).geometry.attributes.position;
}

test('the exported slide brings the bevel to the cable and into the open slot', () => {
  assert.ok(bytes.length < 2_000_000);
  tool.updateMatrixWorld(true);
  const blade = bounds('blade_wedge');
  const bed = bounds('saddle_insert_1');
  const clamp = bounds('blade_crosshead');
  close(blade.min.y, 0);
  close(blade.max.x, .13);
  close(blade.min.z, -1.42);
  close(bed.max.y, -1);
  assert.ok(bed.min.x > blade.max.x);
  close(shearPose(CONTACT).edge + blade.min.y, 1);
  close(shearPose(PARTING).edge, bed.max.y);
  assert.ok(shearPose(4).edge + clamp.min.y > .72);
  assert.ok(shearPose(4).edge > bounds('anvil_carrier').max.y);
  batchTool(tool);
  const fixed = tool.getObjectByName('fixed');
  const slide = tool.getObjectByName('slide');
  assert.ok(fixed.children.length + slide.children.length <= 16);
  assert.ok(fixed.children.length > 0 && slide.children.length > 0);
  close(bounds('slide').min.y, blade.min.y);
  slide.position.y = -1.1;
  close(bounds('slide').min.y, -1.1);
});

test('the intact skins coincide before contact and open from the crown down, without mesh swaps', () => {
  const left = jacket();
  const right = jacket('right');
  const original = left.array.slice();
  sample.update(shearPose(CONTACT));
  const rim = [];
  for (let k = 0; k < left.count; k++) {
    if (left.getX(k) !== 0 || Math.hypot(left.getY(k), left.getZ(k)) < .997) continue;
    close(right.getX(k), 0);
    close(right.getY(k), left.getY(k));
    close(right.getZ(k), left.getZ(k));
    rim.push(k);
  }
  assert.ok(rim.length >= 144);
  const top = rim.reduce((a, b) => left.getY(a) > left.getY(b) ? a : b);
  const bottom = rim.reduce((a, b) => left.getY(a) < left.getY(b) ? a : b);
  sample.update(shearPose(1.8));
  close(left.getY(top), .72, .002);
  close(left.getY(bottom), -1, .002);
  sample.update(shearPose(2.82));
  assert.ok(left.getX(top) < -.14 && right.getX(top) > .14);
  close(left.getX(bottom), 0);
  close(right.getX(bottom), 0);
  sample.update(shearPose(4.4));
  assert.ok(left.getX(top) < -1 && right.getX(bottom) > 1);
  assert.ok(Math.abs(left.getY(top) - right.getY(top)) > .07);
  const after = left.array.slice();
  sample.update(shearPose(-1));
  assert.equal(jacket(), left);
  assert.deepEqual(left.array, original);
  sample.update(shearPose(4.4));
  assert.deepEqual(left.array, after);
});

test('sample vertices stay clear of the sliding bevel, crosshead and saddle on a 48 Hz sweep', () => {
  let clearance = Infinity;
  let floor = Infinity;
  let crosshead = Infinity;
  for (let frame = 55; frame <= 228; frame++) {
    const pose = shearPose(frame / 48);
    sample.update(pose);
    for (const mesh of sample.object.children) {
      const p = mesh.geometry.attributes.position.array;
      for (let i = 0; i < p.length; i += 3) {
        const x = Math.abs(p[i]);
        const y = p[i + 1];
        const z = Math.abs(p[i + 2]);
        if (x > .61) continue;
        if (x >= .17 && z <= 1.52) floor = Math.min(floor, y + 1);
        if (x <= .47 && z <= 1.45) crosshead = Math.min(crosshead, pose.edge + 1.89 - y);
        if (z > 1.42 || y < pose.edge) continue;
        const width = .13 * Math.min((y - pose.edge) / .42, 1);
        clearance = Math.min(clearance, x - width);
      }
    }
  }
  assert.ok(clearance >= -.001, 'bevel clearance ' + clearance);
  assert.ok(crosshead >= -.001, 'clamp clearance ' + crosshead);
  assert.ok(floor >= -.002, 'saddle clearance ' + floor);
});

test('actual drag fitting geometry fits inside each released axial allowance', () => {
  const group = new THREE.Group();
  for (const seed of [80, 82]) {
    brokenEnd(group, new THREE.Vector3(), new THREE.Vector3(0, 0, 1), 1, null, seed);
    const mesh = group.children.at(-1);
    mesh.geometry.computeBoundingBox();
    const {min, max} = mesh.geometry.boundingBox;
    assert.ok(max.z >= 1 && max.z <= 1.12);
    assert.ok(min.y >= -1);
    assert.ok(mesh.geometry.attributes.normal.array.every(Number.isFinite));
  }
});
