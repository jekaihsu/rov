// The drawn cable follows the solver: through every node, straight up to a loaded corner, even where it is slack,
// with the ends the hull and the stern give it, and without a jump when the solver adds or removes nodes.
import assert from 'node:assert/strict';
import {register} from 'node:module';
import test from 'node:test';

register('../tools/three_resolve_hooks.mjs', import.meta.url);
const THREE = await import('three');
const {Cable} = await import('../viewer/cable.js');
const {createDeckLead} = await import('../viewer/tether/deck_lead.js');
const {DrawnPath, bendShape} = await import('../viewer/tether/drawn_path.js');
const {CABLE_EI, CABLE_RADIUS_M} = await import('../viewer/tether/jacket.js');
const {blendNodes, pairNodes} = await import('../viewer/tether/node_blend.js');
const {createTetherOutlet, leaveDirection} = await import('../viewer/tether/outlet.js');

function vectors(rows) {
  return rows.map(row => new THREE.Vector3(...row));
}

function ringsOf(points, options, count = 241) {
  const rings = vectors(Array.from({length: count}, () => [0, 0, 0]));
  const along = new DrawnPath().set(points, options).place(rings);
  return {rings, along};
}

function distanceToChain(p, chain) {
  let nearest = Infinity;
  const target = new THREE.Vector3();
  for (let i = 1; i < chain.length; i++) {
    const line = new THREE.Line3(chain[i - 1], chain[i]);
    nearest = Math.min(nearest, line.closestPointToPoint(p, true, target).distanceTo(p));
  }
  return nearest;
}

function sharpestTurn(rings) {
  let worst = 0;
  for (let i = 1; i < rings.length - 1; i++) {
    const before = rings[i].clone().sub(rings[i - 1]);
    const after = rings[i + 1].clone().sub(rings[i]);
    if (before.length() > 1e-9 && after.length() > 1e-9) worst = Math.max(worst, before.angleTo(after));
  }
  return THREE.MathUtils.radToDeg(worst);
}

const corner = vectors([[0, 0, 0], [1, 0, 0], [2, 0, 0], [2, 1, 0], [2, 2, 0]]);

test('the bend between two nodes is the exact shape of a stiff line under tension', () => {
  for (const sigma of [0.1, 0.31, 2, 12, 60]) {
    const h = 1e-4;
    assert.ok(Math.abs(bendShape(0, sigma)) < 1e-12 && Math.abs(bendShape(1, sigma)) < 1e-12);
    assert.ok(Math.abs((bendShape(h, sigma) - bendShape(0, sigma)) / h - 1) < .01);
    assert.ok(Math.abs((bendShape(1, sigma) - bendShape(1 - h, sigma)) / h) < .01);
  }
  for (const sigma of [2, 6]) {               // y'''' = sigma^2 y''
    const h = .02;
    const y = k => bendShape(.4 + k * h, sigma);
    const second = k => (y(k - 1) - 2 * y(k) + y(k + 1)) / h ** 2;
    const fourth = (second(-1) - 2 * second(0) + second(1)) / h ** 2;
    assert.ok(Math.abs(fourth / (sigma ** 2 * second(0)) - 1) < .02);
  }
  assert.ok(Math.abs(bendShape(.3, .299) - bendShape(.3, .301)) < 1e-3);
});

test('every node has a ring at each quality tier, and rings advance along the cable', () => {
  const nodes = vectors(Array.from({length: 73}, (_, i) => [i * .4, Math.sin(i * .5), Math.cos(i * .3)]));
  for (const count of [97, 161, 241]) {
    const {rings, along} = ringsOf(nodes, {pull: () => 3}, count);
    for (const node of nodes) assert.ok(rings.some(ring => ring.distanceTo(node) < 1e-9));
    for (let i = 1; i < count; i++) assert.ok(along[i] >= along[i - 1]);
    assert.equal(along[0], 0);
    assert.equal(along.at(-1), 1);
    assert.ok(rings.at(-1).distanceTo(nodes.at(-1)) < 1e-9);
  }
});

test('a loaded cable runs straight up to a corner; a plain spline swings out beside it', () => {
  const {rings} = ringsOf(corner, {pull: () => 40});
  const worst = Math.max(...rings.map(p => distanceToChain(p, corner)));
  // A stiff line leaves the corner along the bisector and settles sqrt(EI / T) sin 45 beside the chord.
  assert.ok(worst < Math.sqrt(CABLE_EI / 40) * Math.SQRT1_2 * 1.02, `${worst} m off the pull line`);
  assert.ok(sharpestTurn(rings) < 12);
  const plain = new THREE.CatmullRomCurve3(corner, false, 'centripetal').getPoints(240);
  assert.ok(Math.max(...plain.map(p => distanceToChain(p, corner))) > 3 * worst);
});

test('a line bowed by the current is an even arc, not a polygon, however hard it is pulled', () => {
  const radius = 27;
  const nodes = Array.from({length: 11}, (_, i) => [radius * Math.sin(.18 * i), -radius * Math.cos(.18 * i), 0]);
  const {rings} = ringsOf(vectors(nodes), {pull: () => 40});
  for (const p of rings) assert.ok(Math.abs(p.length() - radius) < .003, `${p.length() - radius} m`);
  assert.ok(sharpestTurn(rings) < .7);                                // the nodes themselves turn by 10 degrees
});

test('a slack bight is drawn round through widely spaced nodes', () => {
  const radius = 1.5;
  const bight = Array.from({length: 9}, (_, i) => {
    const angle = Math.PI * i / 8;
    return [radius * Math.cos(angle), radius * Math.sin(angle), 0];
  });
  const {rings} = ringsOf(vectors(bight), {pull: () => 0});
  const inner = rings.filter(p => Math.abs(p.x) < radius * Math.cos(Math.PI / 8));
  for (const p of inner) assert.ok(Math.abs(p.length() - radius) < .006);
  assert.ok(sharpestTurn(rings) < 4);
});

test('the ends leave in the directions given to them', () => {
  const start = new THREE.Vector3(0, -1, 0);
  const end = new THREE.Vector3(1, 1, 0).normalize();
  const {rings} = ringsOf(vectors([[0, 0, 0], [1, -1, 0], [2, -1, 0], [3, 0, 0]]), {pull: () => 2, start, end}, 2001);
  assert.ok(rings[1].clone().sub(rings[0]).angleTo(start) < .05);
  assert.ok(rings.at(-1).clone().sub(rings.at(-2)).angleTo(end) < .05);
});

// The gap between the drawn pieces and the curve they stand for, seen from the eye: the worst angle in degrees.
function worstCorner(path, rings, along, eye) {
  const p = new THREE.Vector3();
  let worst = 0;
  for (let k = 1; k < rings.length; k++) {
    const line = new THREE.Line3(rings[k - 1], rings[k]);
    for (const part of [.25, .5, .75]) {
      const u = (along[k - 1] + part * (along[k] - along[k - 1])) * (path.count - 1);
      const i = Math.min(path.count - 2, Math.floor(u));
      path.at(i, u - i, p);
      const gap = line.closestPointToPoint(p, true, new THREE.Vector3()).distanceTo(p);
      worst = Math.max(worst, gap / Math.max(.2, p.distanceTo(eye)));
    }
  }
  return THREE.MathUtils.radToDeg(worst);
}

test('a bend close to the lens is drawn as round as the long bows far away', () => {
  // 30 m of cable in wide bows, and a loop of 25 cm radius half a metre in front of the camera.
  const far = Array.from({length: 40}, (_, i) => [30 - .75 * i, 2 * Math.sin(.4 * i), .3 * Math.cos(.7 * i)]);
  const loop = Array.from({length: 14}, (_, i) => [.6 - .25 * Math.sin(.25 * i), .25 - .25 * Math.cos(.25 * i), 0]);
  const nodes = vectors([...far, ...loop]);
  const eye = new THREE.Vector3(.4, .2, .5);
  const pixel = 60 / 1080;                                              // degrees
  for (const [count, most] of [[97, 4.5], [161, 2.2], [241, 1.3]]) {
    const rings = vectors(Array.from({length: count}, () => [0, 0, 0]));
    const path = new DrawnPath().set(nodes, {pull: () => .2, eye});
    const seen = worstCorner(path, rings, path.place(rings), eye);
    const blind = new DrawnPath().set(nodes, {pull: () => .2});
    assert.ok(seen < most * pixel, `${count} rings: ${seen / pixel} pixels`);
    assert.ok(seen < .4 * worstCorner(blind, rings, blind.place(rings), eye));
  }
});

test('the clamp on the back holds the cable upright, leaning toward its pull', () => {
  const back = new THREE.Vector3(0, .2, .02);
  const degrees = (x, y, z) => {
    const out = leaveDirection(back, new THREE.Vector3(x, y, z));
    assert.ok(Math.abs(out.length() - 1) < 1e-12);
    return THREE.MathUtils.radToDeg(Math.asin(out.y));
  };
  assert.ok(Math.abs(degrees(0, 0, -1) - 60) < 1e-9);                   // trailing aft, as in the footage
  assert.ok(Math.abs(degrees(.5, -.4, 0) - 60) < 1e-9);                 // over the side
  assert.ok(Math.abs(degrees(0, 1, 0) - 90) < 1e-9);
  assert.ok(Math.abs(degrees(.1, 1, 0) - 90 + THREE.MathUtils.radToDeg(Math.atan(.1))) < 1e-9);
  assert.ok(leaveDirection(back, new THREE.Vector3(1, 0, 0)).x > .49);
  // A gland in the stern, and one whose hull brings a sleeve that points aft.
  for (const y of [.05, .15]) {
    assert.deepEqual(leaveDirection(new THREE.Vector3(0, y, -.2), back).toArray(), [0, 0, -1]);
  }

  const pose = new THREE.Group();
  pose.position.set(3, -7, 1);
  pose.rotation.set(.1, 1.3, -.2);
  pose.updateMatrixWorld(true);
  const flat = [[2.4, .2], [1.2, .2], [.6, .2], [.36, .2], [.24, .2], [.12, .2], [0, .2]];
  const nodes = flat.map(([x, y]) => pose.localToWorld(new THREE.Vector3(x, y, .02)));
  const host = nodes.map(p => p.clone());
  const pin = createTetherOutlet();
  const tip = pin({model: new THREE.Group()}, nodes, {}, pose, back);
  assert.ok(tip.distanceTo(host.at(-1)) < 1e-9);
  const height = p => pose.worldToLocal(p.clone()).y - back.y;
  assert.ok(height(nodes.at(-2)) > .035 && height(nodes.at(-2)) < .055);
  for (const i of [0, 1, 2, 3]) assert.ok(nodes[i].distanceTo(host[i]) < 1e-9);
  const path = new DrawnPath().trace(nodes, {tension_rov: 40, tension_spool: 40}, pin.into);
  const rings = vectors(Array.from({length: 241}, () => [0, 0, 0]));
  path.place(rings);
  assert.ok(rings.at(-1).clone().sub(rings.at(-2)).angleTo(pin.into) < THREE.MathUtils.degToRad(4));
  assert.ok(sharpestTurn(rings) < 6);
  for (const p of rings) assert.ok(height(p) > -.002);
});

test('the tube is as thick as the real cable and follows the path', () => {
  const cable = new Cable(new THREE.MeshBasicMaterial(), {segments: 96, radial: 5});
  assert.equal(cable.radius, CABLE_RADIUS_M);
  assert.equal(CABLE_RADIUS_M, .0095 / 2);
  const path = new DrawnPath().set(corner, {pull: () => 5});
  cable.follow(path);
  const position = cable.geometry.attributes.position;
  const p = new THREE.Vector3();
  for (let i = 0; i <= 96; i++) {
    p.fromBufferAttribute(position, i * 6);
    assert.ok(Math.abs(p.distanceTo(cable._p[i]) - CABLE_RADIUS_M) < 1e-6);
  }
  const moved = corner.at(-1).clone().add(new THREE.Vector3(.03, .01, 0));
  cable.pinEnd(moved);
  assert.ok(cable._p[96].distanceTo(moved) < 1e-9);
  assert.ok(sharpestTurn(cable._p) < 30);
  cable.geometry.dispose();
});

function drift(nodes, by) {
  return nodes.map(([x, y, z]) => [x + by, y + .5 * by, z]);
}

function drawn(nodes) {
  return ringsOf(vectors(nodes), {pull: () => 1}, 401).rings;
}

function farthestApart(a, b) {
  return Math.max(...a.map(p => distanceToChain(p, b)));
}

test('nodes added and removed between two snapshots do not make the drawn cable jump', () => {
  const arc = Array.from({length: 21}, (_, i) => [2 * Math.cos(i * .15), 2 * Math.sin(i * .15), .1 * i]);
  const without = arc.filter((_, i) => i !== 7 && i !== 13);
  const step = .03;
  for (const [from, to] of [[arc, drift(without, step)], [without, drift(arc, step)],
    [arc.filter((_, i) => i !== 5), drift(arc.filter((_, i) => i !== 15), step)]]) {
    const curves = [0, .25, .5, .75, .999].map(k => drawn(blendNodes(from, to, k)));
    assert.ok(farthestApart(curves[0], drawn(from)) < .004);
    assert.ok(farthestApart(curves.at(-1), drawn(to)) < .004);
    for (let i = 1; i < curves.length; i++) {
      assert.ok(farthestApart(curves[i], curves[i - 1]) < step * 1.118 * .25 + .003);
    }
  }
});

test('the deck lead meets the wet cable at the stern without a kink', () => {
  const boat = new THREE.Group();
  const exit = new THREE.Object3D();
  exit.position.set(0, 1.3, 2.6);
  boat.add(exit);
  boat.userData = {exit, transomY: .75, sternZ: 0, deckY: .4};
  boat.position.set(3, .1, 4);
  boat.rotation.set(.05, 1.1, -.08);
  boat.updateMatrixWorld(true);
  const stern = boat.localToWorld(new THREE.Vector3(0, 0, -.1));
  const next = boat.localToWorld(new THREE.Vector3(.4, -1, -1.2));
  const host = p => [p.z, -p.x, -p.y];
  const deck = createDeckLead(boat);
  deck.update({nodes: [host(stern), host(next)], tension_spool: 25});
  const lead = boat.getObjectByName('deck-tether');
  const position = lead.geometry.attributes.position;
  const ring = lead.geometry.index.getX(2);
  const centre = i => {
    const sum = new THREE.Vector3();
    for (let j = 0; j < ring - 1; j++) sum.add(new THREE.Vector3().fromBufferAttribute(position, i * ring + j));
    return boat.localToWorld(sum.divideScalar(ring - 1));
  };
  const rings = Array.from({length: position.count / ring}, (_, i) => centre(i));
  assert.ok(rings.at(-1).distanceTo(stern) < 1e-6);
  const arriving = rings.at(-1).clone().sub(rings.at(-2));
  assert.ok(arriving.angleTo(next.clone().sub(stern)) < THREE.MathUtils.degToRad(12));
  assert.ok(sharpestTurn(rings) < 25);
  // The transom's corner stays inside the bend: no ring is nearer the hull than the two places it rides over.
  for (const p of rings) {
    const at = boat.worldToLocal(p.clone());
    if (at.z > -.06 && at.z < .08) assert.ok(at.y > .75 + .01, `${at.y} m`);
  }
  deck.dispose();
});

test('equal lists are paired by index and a cable laid out afresh is held', () => {
  const from = [[0, 0, 0], [1, 0, 0], [2, 0, 0]];
  assert.deepEqual(blendNodes(from, [[0, 0, 1], [1, 0, 1], [2, 0, 1]], .5), [[0, 0, .5], [1, 0, .5], [2, 0, .5]]);
  assert.deepEqual(blendNodes(from, null, .5), from);
  assert.equal(blendNodes(undefined, from, .5), undefined);
  const other = Array.from({length: 60}, (_, i) => [40 + i, 9, 3]);
  assert.deepEqual(blendNodes(from, other, .5), from);
  assert.deepEqual(pairNodes(from, from), [[0, 0], [1, 1], [2, 2]]);
});
