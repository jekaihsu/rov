// Ship-space clearances and force balance for the film's working recovery sequence.
import {register} from 'node:module';
import {readFileSync} from 'node:fs';
import assert from 'node:assert/strict';
import test from 'node:test';

register('../tools/three_resolve_hooks.mjs', import.meta.url);
const THREE = await import('three');
const {buildCableShip} = await import('../viewer/story/cinematic/cable_ship.js');
const {HULL, deckHeight} = await import('../viewer/story/cinematic/cable_ship_hull.js');
const {cableRun} = await import('../viewer/story/cinematic/ship_equipment.js');
const {createRecoveryCycle, recoveryCycle} = await import('../viewer/story/cinematic/ship_hydraulics.js');

function close(actual, expected, tolerance = 1e-7) {
  assert.ok(Math.abs(actual - expected) < tolerance, `${actual} vs ${expected} within ${tolerance}`);
}

function workingShip() {
  const original = globalThis.document;
  const gradient = {addColorStop() {}};
  const ctx = new Proxy({}, {get: () => () => gradient});
  globalThis.document = {createElement: () => ({getContext: () => ctx})};
  try {
    return buildCableShip({working: true});
  } finally {
    if (original) globalThis.document = original;
    else delete globalThis.document;
  }
}

const ship = workingShip();
const {group, rig} = ship;
const D = HULL.freeboard;
const wheel = rig.wheel.axis;
const boom = rig.boom.axis;
const up = new THREE.Vector3(0, 1, 0);

test('both cylinders share the inertial and eccentric load before hauling', () => {
  const parked = recoveryCycle(0);
  const deployed = recoveryCycle(8.4);
  assert.deepEqual(recoveryCycle(-1), parked);
  assert.deepEqual(recoveryCycle(2.1), parked);
  close(recoveryCycle(8.5).reach, deployed.reach);
  close(recoveryCycle(60).haul, recoveryCycle(12.6).haul);
  close(deployed.oil, .0103 * (6.3 - .85));
  close(deployed.lower, .507);
  close(deployed.haul, 0);
  close(recoveryCycle(12.6).haul, .57 * (4.1 - .87));
  let previous = parked;
  for (let i = 0; i <= 135; i++) {
    const state = rig.update(i / 10);
    assert.ok(state.flow >= 0 && state.flow <= .0103);
    assert.ok(state.portPressure > state.starboardPressure && state.portPressure < 5e6);
    assert.ok(state.starboardPressure > 0);
    assert.ok(state.tilt <= previous.tilt && state.reach >= previous.reach);
    if (i < 85) close(state.haul, 0);
    previous = state;
    // Independent check from the actual moving rod tip and pin, including its lateral offset.
    const head = new THREE.Vector3(0, D + 8.6, -38.5).sub(boom.position).applyQuaternion(boom.quaternion);
    const frame = 9800 * (.42 * head.lengthSq() * state.alpha - 9.81 * .6 * head.z);
    const hoist = -state.tension * (head.z * Math.cos(state.swing) + head.y * Math.sin(state.swing));
    for (const side of [-1, 1]) {
      const ram = group.getObjectByName('ram-' + side);
      const rod = ram.getObjectByName('piston');
      const eye = new THREE.Vector3(side * 4.3, D + 6.7, -37.22).sub(boom.position).applyQuaternion(boom.quaternion);
      const axis = up.clone().applyQuaternion(ram.quaternion);
      const length = rod.position.y + rod.scale.y / 2;
      const tip = ram.position.clone().addScaledVector(axis, length).sub(boom.position);
      close(tip.distanceTo(eye), 0);
      close(length, state.reach);
      close((length - parked.reach) * 2 * Math.PI * .1 ** 2, state.oil);
      const radius = rod.geometry.parameters.radiusTop;
      assert.ok(radius > 0 && radius < .1);
      const lever = Math.abs(tip.cross(axis).x);
      const pressure = side > 0 ? state.portPressure : state.starboardPressure;
      const torque = pressure * Math.PI * (.1 ** 2 - radius ** 2) * lever;
      close(torque, frame / 2 + hoist * (4.3 + side * .16) / 8.6, 1e-6);
    }
  }
});

test('pressure preflight catches a single overloaded arm, reduced flow keeps the cable engine stopped', () => {
  const braking = recoveryCycle(8.399);
  assert.ok(braking.pressure < 4.09e6 && braking.portPressure > 4.09e6);
  for (const settings of [{pressureLimit: 4.09e6}, {loadKg: 4500}]) {
    const inhibited = createRecoveryCycle(settings);
    const parked = inhibited(0);
    assert.ok(parked.brake && parked.requiredPressure > (settings.pressureLimit ?? 5e6));
    assert.deepEqual(inhibited(11), parked);
    for (const key of ['oil', 'flow', 'haul', 'tilt', 'lower', 'portPressure', 'starboardPressure']) {
      close(parked[key], 0);
    }
  }
  const slow = createRecoveryCycle({maxFlow: .006});
  close(slow(4).flow, .006);
  close(slow(9).oil, .006 * (6.3 - .85));
  close(slow(12).haul, 0);
  close(slow(12).lower, 0);
  assert.ok(slow(12).reach < recoveryCycle(12).reach);
});

test('the moving axle excites a damped pendulum, reproducible at arbitrary film times', () => {
  const before = rig.update(8.731);
  const position = group.getObjectByName('lifting-block').position.clone();
  for (const time of [11, 5.6, 0, 11.67, 2.2]) rig.update(time);
  assert.deepEqual(rig.update(8.731), before);
  assert.deepEqual(group.getObjectByName('lifting-block').position, position);
  assert.ok(recoveryCycle(3.18).swing > .05 && before.swing < -.05);
  assert.ok(recoveryCycle(8.2).tension > 520 * 9.81);
  assert.ok(recoveryCycle(2.8).tension < 520 * 9.81);
  // With the brake holding the frame and the fall length fixed, pendulum energy must decay.
  let energy = Infinity;
  for (let i = 841; i < 1600; i++) {
    const {swing, swingRate, tension} = recoveryCycle(i / 100);
    const length = 1.91 + .507;
    const next = .5 * (length * swingRate) ** 2 + 9.81 * length * (1 - Math.cos(swing));
    assert.ok(next <= energy + 1e-7);
    close(tension, 520 * (9.81 * Math.cos(swing) + length * swingRate ** 2));
    energy = next;
  }
  assert.ok(energy < .0002);
});

test('rendered acceleration and total fall tension agree at the block during both ramps', () => {
  const dt = .01;
  const block = group.getObjectByName('lifting-block');
  for (const t of [2.4, 3.8, 5.4, 6.9, 7.94, 8.22, 9.51]) {
    const samples = [t - dt, t, t + dt].map(function pose(seconds) {
      const state = rig.update(seconds);
      return {position: block.position.clone(), tilt: boom.rotation.x, state};
    });
    const [before, current, after] = samples;
    const {state} = current;
    close((before.tilt + after.tilt - 2 * current.tilt) / dt ** 2, state.alpha, 3e-7);
    const acceleration = before.position.add(after.position).addScaledVector(current.position, -2);
    acceleration.divideScalar(dt ** 2);
    const radial = new THREE.Vector3(0, -Math.cos(state.swing), Math.sin(state.swing));
    close(520 * (9.81 * Math.cos(state.swing) - acceleration.dot(radial)), state.tension, .003);
  }
});

test('each lower ram bearing sits on a sole plate reaching down to the local deck', () => {
  const paint = group.children.find(part => part.name === 'outfit-dark');
  const frame = group.children.find(part => part.name === 'outfit-frame');
  for (const side of [-1, 1]) {
    const foot = group.getObjectByName('ram-' + side).position;
    const floor = deckHeight(foot.z);
    function baseBounds(mesh) {
      const bounds = new THREE.Box3();
      const {position} = mesh.geometry.attributes;
      const p = new THREE.Vector3();
      for (let i = 0; i < position.count; i++) {
        p.fromBufferAttribute(position, i);
        if (Math.abs(p.x - foot.x) > .61 || Math.abs(p.z - foot.z) > .74 || p.y > floor + .42) continue;
        bounds.expandByPoint(p);
      }
      return bounds;
    }
    const sole = baseBounds(paint);
    const mount = baseBounds(frame);
    assert.ok(sole.min.y <= deckHeight(sole.max.z));
    assert.ok(sole.max.y >= mount.min.y && mount.min.y > floor);
  }
});

test('the swinging lifting block clears the flange envelope through roll, pitch and heading', () => {
  const ring = group.getObjectByName('lifting-ring');
  const block = group.getObjectByName('lifting-block');
  const falls = group.getObjectByName('purchase');
  const flange = rig.wheel.parts.getObjectByName('outfit-frame').geometry;
  flange.computeBoundingBox();
  const radius = flange.boundingBox.max.y - wheel.position.y;
  assert.ok(wheel.position.y - radius > deckHeight(wheel.position.z) + .09);
  const matrix = new THREE.Matrix4();
  for (let i = 0; i <= 1350; i++) {
    const t = i / 100;
    group.rotation.set(i % 2 ? -.012 : .012, t * .4, .018 * Math.sin(t));
    const state = rig.update(t);
    group.updateMatrixWorld(true);
    const head = rig.boom.parts.localToWorld(new THREE.Vector3(.16, D + 8.6, -38.5));
    const drop = head.sub(block.getWorldPosition(new THREE.Vector3()));
    close(drop.length(), 1.91 + state.lower);
    close(drop.normalize().dot(up), Math.cos(state.swing));
    const centre = group.worldToLocal(ring.getWorldPosition(new THREE.Vector3()));
    const gap = Math.hypot(centre.y - wheel.position.y, centre.z - wheel.position.z) - radius;
    assert.ok(gap > ring.geometry.parameters.radius + ring.geometry.parameters.tube + .2);
    for (let j = 0; j < 4; j++) {
      falls.getMatrixAt(j, matrix);
      const end = new THREE.Vector3(0, .5, 0).applyMatrix4(matrix);
      const pin = block.worldToLocal(group.localToWorld(end));
      close(Math.abs(pin.x), .18, 1e-5);
      close(Math.hypot(pin.y, pin.z), .46 + .034, 1e-5);
    }
  }
  group.rotation.set(0, 0, 0);
});

test('the filmed vessel drives lateral swing and fall tension, also at four times the shot swell', () => {
  const film = JSON.parse(readFileSync(new URL('../viewer/story/cinematic/harbor.json', import.meta.url)));
  const spec = film.sets.recovery.actors.find(actor => actor.recoveryAt != null);
  const ring = group.getObjectByName('lifting-ring');
  const block = group.getObjectByName('lifting-block');
  function sweep(actor) {
    // Independent finite differences on the rendered block in world space. Reproduce sets.js bob()
    // from the shot, including its absolute time, rather than applying a second oscillation to the hook.
    function frame(seconds) {
      const time = seconds + actor.recoveryAt;
      const phase = actor.phase || 0;
      const swell = actor.swell * .5;
      group.position.y = Math.sin(time * .55 + phase) * .22 * swell;
      group.rotation.z = Math.sin(time * .43 + phase) * .018 * swell;
      group.rotation.x = Math.sin(time * .37 + phase * 1.7) * .012 * swell;
      const state = rig.update(seconds, actor);
      group.updateMatrixWorld(true);
      const centre = group.worldToLocal(ring.getWorldPosition(new THREE.Vector3()));
      const gap = Math.hypot(centre.y - wheel.position.y, centre.z - wheel.position.z) - 1.84 - .368;
      const position = block.getWorldPosition(new THREE.Vector3());
      const head = rig.boom.parts.localToWorld(new THREE.Vector3(.16, D + 8.6, -38.5));
      const radial = position.clone().sub(head).normalize();
      return {state, gap, position, radial};
    }
    let closest = Infinity;
    let lateral = 0;
    let tensionChange = 0;
    const replay = frame(7.321);
    for (let i = 0; i <= 1350; i++) {
      const t = i / 100;
      const {gap, state} = frame(t);
      const still = recoveryCycle(t);
      closest = Math.min(closest, gap);
      lateral = Math.max(lateral, Math.abs(Math.sin(state.sway) * (1.91 + state.lower)));
      tensionChange = Math.max(tensionChange, Math.abs(state.tension - still.tension));
      close(state.haul, still.haul);
      assert.ok(state.tension > 0 && state.portPressure < 5e6 && state.starboardPressure < 5e6);
    }
    assert.deepEqual(frame(7.321), replay);
    for (const t of [.6, 2.4, 3.8, 5.4, 6.9, 7.94, 8.22, 9.51, 12.1]) {
      const {position, radial, state} = frame(t);
      const accel = frame(t - .01).position.add(frame(t + .01).position).addScaledVector(position, -2);
      accel.multiplyScalar(100 ** 2);
      close(520 * (-9.81 * radial.y - accel.dot(radial)), state.tension, .003);
    }
    return {closest, lateral, tensionChange};
  }
  const shot = sweep(spec);
  const rough = sweep({...spec, swell: 4 * spec.swell});
  assert.ok(shot.closest > .24 && rough.closest > .20);
  assert.ok(shot.lateral > .003 && rough.lateral > 3.9 * shot.lateral);
  assert.ok(shot.tensionChange > 10 && rough.tensionChange > 3.9 * shot.tensionChange);
  group.rotation.set(0, 0, 0);
  group.position.y = 0;
  rig.update(0);
});

test('jaws clamp the line and counter-rotate at the same speed as the guides, sheave and white mark', () => {
  const path = new THREE.CatmullRomCurve3(cableRun(true).map(p => new THREE.Vector3(...p)));
  const samples = path.getSpacedPoints(6000);
  const tyres = group.getObjectByName('grip-tyres');
  const mark = group.getObjectByName('haul-mark');
  const radius = tyres.geometry.parameters.radiusTop;
  const guides = group.getObjectsByProperty('name', 'guide');
  const matrix = new THREE.Matrix4();
  assert.equal(tyres.count, 18);
  assert.ok(samples.at(-1).y < 0);
  assert.equal(guides.length, 5);
  for (const guide of guides) {
    const gap = Math.min(...samples.map(p => p.distanceTo(guide.position)));
    close(gap, .22 + .084, .002);
  }
  const tail = samples.filter(p => p.z < -36);
  close(Math.min(...tail.map(p => p.distanceTo(wheel.position))), 1.73, .002);
  for (const t of [0, 8.5, 9, 10, 11.5, 12.6, 13, 9, 0]) {
    const {haul} = rig.update(t);
    close(wheel.rotation.x * 1.73, haul);
    for (const guide of guides) close(guide.rotation.x * .22, haul);
    const gap = Math.min(...tail.map(p => p.distanceTo(mark.position)));
    assert.ok(gap < .008);
    const dz = wheel.position.z - mark.position.z;
    const dy = mark.position.y - wheel.position.y;
    close(.59 + (dy < 0 ? dy : Math.atan2(dy, dz) * 1.73), haul);
    let last;
    for (let i = 0; i < tyres.count; i++) {
      tyres.getMatrixAt(i, matrix);
      const centre = new THREE.Vector3().setFromMatrixPosition(matrix);
      const side = Math.sign(centre.x);
      close(Math.abs(centre.x) - radius, .084);
      if (t === 8.5) close(Math.min(...samples.map(p => p.distanceTo(centre))), radius + .084, .001);
      if (last) assert.ok(centre.distanceTo(last) > 2 * radius + .01);
      last = centre;
      const contact = new THREE.Vector3(-side, 0, 0).transformDirection(matrix);
      close(contact.z, Math.sin(haul / radius));
      close(contact.x, -side * Math.cos(haul / radius));
    }
  }
});

test('switchable work lights follow the boom and moving parts are batched', () => {
  const lamps = rig.boom.parts.children.filter(mesh => mesh.material.emissive.getHex() !== 0);
  assert.equal(lamps.length, 2);
  ship.setLights(.5);
  for (const lamp of lamps) close(lamp.material.emissiveIntensity, 3);
  ship.setLights(0);
  for (const lamp of lamps) close(lamp.material.emissiveIntensity, 0);
  let draws = 0;
  let faces = 0;
  group.traverseVisible(function count(mesh) {
    if (!mesh.isMesh) return;
    draws++;
    faces += (mesh.geometry.index || mesh.geometry.attributes.position).count / 3 * (mesh.count || 1);
  });
  assert.ok(draws <= 80 && faces < 90000, `${draws} meshes, ${faces} triangles`);
});
