// The stand-in work arm keeps the primitive arm's joints and reach, and its gripper stays linked at every opening.
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {register} from 'node:module';
import test from 'node:test';

register('../tools/three_resolve_hooks.mjs', import.meta.url);
const THREE = await import('three');
globalThis.document = {baseURI: new URL('../viewer/', import.meta.url).href};
globalThis.self = globalThis;
globalThis.createImageBitmap = async function image() { return {}; };
const fetchBlob = globalThis.fetch;
globalThis.fetch = async function localFile(url) {
  if (String(url).startsWith('blob:')) return fetchBlob(url);
  return new Response(await readFile(new URL(url, document.baseURI)));
};
const {loadWorkArm} = await import('../viewer/work_arm.js');

function world(node, x = 0, z = 0) {
  return node.localToWorld(new THREE.Vector3(x * .0007, 0, z * .0007));
}

test('joints, link lengths and joint directions match the manipulator contract', async function joints() {
  const arm = await loadWorkArm(new THREE.Vector3(1, 2, 3));
  arm.update({joints: [0, 0, 0, 0], grip: 1});
  arm.root.updateMatrixWorld(true);
  const [yaw, shoulder, elbow, wrist] = arm.joints.map(joint => world(joint));
  assert.ok(yaw.distanceTo(new THREE.Vector3(1, 2, 3)) < 1e-6);
  assert.ok(Math.abs(elbow.distanceTo(shoulder) - .32) < 1e-6);
  assert.ok(Math.abs(wrist.distanceTo(elbow) - .30) < 1e-6);
  assert.ok(Math.abs(world(arm.tip).distanceTo(wrist) - .12) < 1e-6);
  arm.update({joints: [30, 20, 0, 0], grip: 1});
  arm.root.updateMatrixWorld(true);
  const reach = world(arm.joints[3]);
  assert.ok(reach.x < 1, 'positive yaw turns to starboard');
  assert.ok(reach.y < 2, 'positive bend goes down');
  arm.update({available: false});
  assert.equal(arm.root.visible, false);
});

test('fingers, cranks, links and crosshead stay pinned together from closed to open', async function linkage() {
  const arm = await loadWorkArm(new THREE.Vector3());
  const gaps = [];
  for (const grip of [0, .25, .5, .75, 1]) {
    arm.update({joints: [10, -15, 30, 5], grip});
    arm.root.updateMatrixWorld(true);
    for (const {jaw} of arm.jaws) {
      const side = jaw.parent;
      const drive = side.children.find(node => node.name.startsWith('grip_drive'));
      const idle = side.children.find(node => node.name.startsWith('grip_idle'));
      // Pin C on the drive crank and pin D on the idler, written in the modelled pose.
      assert.ok(world(jaw).distanceTo(world(drive, 16.838, 40.651)) < 2e-6, 'crank to finger at ' + grip);
      assert.ok(world(jaw, 14, -10).distanceTo(world(idle, 16.838, 40.651)) < 2e-6, 'idler to finger at ' + grip);
    }
    const links = [];
    arm.root.traverse(node => { if (node.name.startsWith('grip_link') && node.isMesh) links.push(node); });
    assert.equal(links.length, 2);
    for (const [index, link] of links.entries()) {
      const drive = arm.jaws[index].jaw.parent.children.find(node => node.name.startsWith('grip_drive'));
      const horn = [20 * Math.sin(-Math.PI / 2), 20 * Math.cos(-Math.PI / 2)];
      const rest = [32 + horn[0] - 13, 54 + horn[1] - 32];
      assert.ok(world(link, ...rest).distanceTo(world(drive, ...horn)) < 2e-6, 'link to crank at ' + grip);
    }
    gaps.push(world(arm.jaws[0].jaw).distanceTo(world(arm.jaws[1].jaw)));
  }
  assert.ok(gaps.every((gap, i) => !i || gap > gaps[i - 1] + .01), 'the jaw value opens the fingers');
});
