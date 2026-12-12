// Watch review only. A submerged bight follows the lateral pull and releases two armoured ends.
// Tube buffers, the silt billboards and the preintegrated solution are reused on every seek.
import * as THREE from 'three';
import {Cable} from '../../cable.js';
import {simulateDrag} from './drag_model.js';

function wisps(group, model) {
  const canvas = document.createElement('canvas');
  canvas.width = canvas.height = 96;
  const ctx = canvas.getContext('2d');
  const fog = ctx.createRadialGradient(48, 48, 0, 48, 48, 48);
  fog.addColorStop(0, '#f5e6bc');
  fog.addColorStop(.47, '#ccb68666');
  fog.addColorStop(1, '#b59d7600');
  ctx.fillStyle = fog;
  ctx.fillRect(0, 0, 96, 96);
  const texture = new THREE.CanvasTexture(canvas);
  texture.colorSpace = THREE.SRGBColorSpace;
  const material = new THREE.MeshBasicMaterial({map: texture, depthWrite: false, transparent: true, opacity: .13});
  const count = 160;
  const puffs = new THREE.InstancedMesh(new THREE.PlaneGeometry(), material, count);
  puffs.frustumCulled = false;
  group.add(puffs);
  const puff = new THREE.Object3D();
  const frame = {};
  const sources = Array.from({length: count}, (_, i) => {
    const at = 1 + (i % 61) * .038;
    model.at(at, frame);
    const [x, y, z] = (i % 3 ? frame.points : frame.opposite)[1 + i % 8];
    return {at, x, y, z};
  });
  return function disturb(t, sample) {
    let visible = 0;
    for (let i = 0; i < count; i++) {
      const {at, x, y, z} = sources[i];
      const age = t - at;
      if (age < 0 || age > 3.6 || y > .065) continue;
      const phase = 2.4 * i;
      const fade = Math.min(1, age / .15, (3.6 - age) / 1.4);
      const radius = (.12 + age * .4) * fade * (.76 + .3 * Math.sin(phase));
      puff.position.set(x - .08 * age + .15 * Math.sin(phase), sample(x, z) + .04 + age * .115,
        z + .18 * Math.cos(phase + age));
      puff.rotation.set(-.43, -2.26 + .24 * Math.sin(phase), .5 * phase, 'YXZ');
      puff.scale.set(radius * 1.37, radius, 1);
      puff.updateMatrix();
      puffs.setMatrixAt(visible++, puff.matrix);
    }
    puffs.count = visible;
    puffs.instanceMatrix.needsUpdate = true;
  };
}

function haulingEye(group, radius) {
  const metal = new THREE.MeshStandardMaterial({color: 0x796651, roughness: .72, metalness: .25});
  const rope = new THREE.MeshStandardMaterial({color: 0x494844, roughness: .76});
  const eye = new THREE.Group();
  eye.name = 'drag-grapnel';
  const jaw = new THREE.Mesh(new THREE.TorusGeometry(radius + .042, .022, 8, 28, Math.PI * 1.6), metal);
  // Seat the cable on the loaded side of the jaw, with the opening clear of its trailing face.
  jaw.position.x = .02;
  jaw.rotation.z = -.26;
  eye.add(jaw);
  const stem = new THREE.Mesh(new THREE.CylinderGeometry(.029, .023, .264, 10), metal);
  stem.rotation.z = -.94;
  stem.position.set(.206, .119, 0);
  const shackle = new THREE.Mesh(new THREE.TorusGeometry(.057, .017, 6, 20), metal);
  shackle.position.set(.355, .229, 0);
  const wire = new THREE.Mesh(new THREE.CylinderGeometry(.018, .018, 7, 9), rope);
  wire.position.set(2.66, 2.935, 0);
  wire.rotation.z = -.704;
  eye.add(stem, shackle, wire);
  group.add(eye);
  return eye;
}

function offsetRun(group, radius, side, armour, brokenEnd) {
  const tube = new Cable(armour, {segments: 92, radial: 12, radius});
  tube.mesh.castShadow = true;
  tube.mesh.receiveShadow = true;
  const uv = [];
  for (let i = 0; i <= tube.S; i++) {
    for (let j = 0; j <= tube.R; j++) uv.push(i / tube.S, j / tube.R);
  }
  tube.geometry.setAttribute('uv', new THREE.Float32BufferAttribute(uv, 2));
  const tips = new THREE.Group();
  const axis = new THREE.Vector3(0, 0, -side);
  const direction = new THREE.Vector3();
  const control = new THREE.Vector3();
  const uvBuffer = tube.geometry.attributes.uv;
  const now = new THREE.Vector3();
  const previous = new THREE.Vector3();
  brokenEnd(tips, new THREE.Vector3(), axis, radius, armour, 81 + side);
  group.add(tube.mesh, tips);
  tube.mesh.name = 'drag-jacket-' + side;
  tips.name = 'drag-end-' + side;
  const path = [];
  const contact = new THREE.Vector3();
  const held = new THREE.Vector3(0, 0, side);
  return function position(frame, sample, elapsed) {
    const nodes = side > 0 ? frame.points : frame.opposite;
    while (path.length < nodes.length + 3) path.push(new THREE.Vector3());
    for (let i = 0; i < nodes.length; i++) {
      const [x, y, z] = nodes[i];
      path[i + 3].set(x, sample(x, z) + radius + y, z);
    }
    // Both jackets share a straight throat inside the grapnel. After release, the short bend
    // relaxes towards each leg's own tangent. Leave room for 1.12 radii of exposed core.
    contact.copy(path[3]);
    const release = THREE.MathUtils.smoothstep(elapsed, 0, .16);
    direction.subVectors(path[4], contact).normalize().lerp(held, 1 - release).normalize();
    path[0].copy(contact).addScaledVector(direction, frame.parted ? 1.14 * radius : 0);
    path[1].copy(contact).addScaledVector(direction, 1.84 * radius);
    // A short quadratic bend spreads the change of tangent over the first two simulation links.
    // Forcing the whole first link through a short straight guide made a second, reverse kink.
    control.copy(path[1]).addScaledVector(direction, 1.65 * radius);
    for (let i = 2; i <= 4; i++) {
      const u = (i - 1) * .25;
      path[i].copy(path[1]).multiplyScalar((1 - u) ** 2);
      path[i].addScaledVector(control, 2 * u * (1 - u)).addScaledVector(path[5], u ** 2);
    }
    tube.update(path);
    // The first few rings are much closer together. Map the lay by travelled distance from the eye.
    let distance = frame.parted ? 1.14 * radius : 0;
    for (let i = 0; i <= tube.S; i++) {
      tube.curve.getPoint(i / tube.S, now);
      if (i) distance += now.distanceTo(previous);
      for (let j = 0; j <= tube.R; j++) uvBuffer.setXY(i * (tube.R + 1) + j, side * distance / 5, side * j / tube.R);
      previous.copy(now);
    }
    uvBuffer.needsUpdate = true;
    tips.visible = frame.parted;
    tips.position.copy(path[0]);
    // Match the first rendered ring even on sloping terrain.
    tube.curve.getPoint(1 / tube.S, direction);
    direction.subVectors(path[0], direction).normalize();
    tips.quaternion.setFromUnitVectors(axis, direction);
  };
}

// Re-use the world's sand, including its wet ripples, with shallow irregular shoulders.
function furrow(group, ground, sample, reach) {
  const rows = 72;
  const across = 20;
  const geo = new THREE.PlaneGeometry(.56, reach, across, rows);
  const pos = geo.attributes.position;
  const colours = [];
  for (let i = 0; i < pos.count; i++) {
    const x = reach * .5 - pos.getY(i);
    const z = pos.getX(i);
    const d = Math.abs(z + .012 * Math.sin(21 * x) + .008 * Math.sin(8 * x + 43 * z));
    const taper = Math.min(1, 9 * x, 8 * (reach - x));
    const ridge = Math.exp(-(((d - .138) / .047) ** 2)) * (.024 + .008 * Math.cos(53 * x + z * 17));
    const lane = Math.exp(-((d / .116) ** 2));
    const dark = 1 - taper * (.43 * lane + 5 * ridge);
    colours.push(dark, dark, dark);
    pos.setXYZ(i, x, sample(x, z) + .001 + ridge * taper, z);
  }
  geo.setAttribute('color', new THREE.Float32BufferAttribute(colours, 3));
  geo.computeVertexNormals();
  const trail = new THREE.Mesh(geo, ground);
  trail.name = 'drag-furrow';
  trail.receiveShadow = true;
  group.add(trail);
  // Advance the leading edge to the contact, not to the nearest row. Restore the old edge
  // from immutable vertices first so a backward seek exposes the same undisturbed bed.
  const original = pos.array.slice();
  const stride = 3 * (across + 1);
  pos.setUsage(THREE.DynamicDrawUsage);
  let previous = 0;
  return function expose(distance) {
    const progress = THREE.MathUtils.clamp(distance / reach, 0, 1) * rows;
    const edge = Math.ceil(progress);
    const offset = edge * stride;
    if (previous) pos.array.set(original.subarray(previous, previous + stride), previous);
    if (edge > 0) {
      for (let i = offset; i < offset + stride; i++) {
        pos.array[i] = THREE.MathUtils.lerp(original[i], original[i - stride], edge - progress);
      }
    }
    previous = offset;
    pos.needsUpdate = true;
    geo.setDrawRange(0, edge * across * 6);
  };
}

export function dragScene(spec, sample, armour, brokenEnd, ground) {
  const model = simulateDrag();
  const object = new THREE.Group();
  const eye = haulingEye(object, spec.radius);
  const bed = sample(0, 0);
  const light = new THREE.SpotLight(0xfff3d9, 54, 7, .6, .8, 1.5);
  light.position.set(2.15, bed + 1.82, -1.2);
  light.target.position.set(.84, bed, 0);
  object.add(light, light.target);
  // The disturbed strip grows only as far as the grapnel travelled.
  const {release} = model;
  const expose = furrow(object, ground, sample, release.x);
  const mist = wisps(object, model);
  const frame = {};
  const runs = [-1, 1].map(side => offsetRun(object, spec.radius, side, armour, brokenEnd));
  armour.map.repeat.set(5 / .64, 1);
  armour.metalness = .18;
  armour.roughness = .69;
  function update(time) {
    const t = time === spec.dragAt + model.cut ? model.cut : time - spec.dragAt;
    model.at(t, frame);
    const after = Math.max(0, t - model.cut);
    for (const run of runs) run(frame, sample, after);
    const [x, y] = frame.points[0];
    const at = frame.parted ? release.x : x;
    expose(at);
    // Tow continues through the cut. Blend from the inherited velocity to the unloaded wire speed.
    const lag = -.35 * Math.expm1(-after / .35);
    const lift = frame.parted ? release.y : y;
    eye.position.set(at + release.vx * lag + .87 * (after - lag),
      sample(at, 0) + spec.radius + lift + release.vy * lag + .38 * (after - lag), 0);
    mist(t, sample);
  }
  return {object, update};
}
