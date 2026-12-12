// Watch review only. A submerged bight follows the lateral pull and releases two armoured ends.
// Tube buffers, the silt billboards and the preintegrated solution are reused on every seek.
import * as THREE from 'three';
import {Cable} from '../../cable.js';
import {simulateDrag} from './drag_model.js';

function wisps(group) {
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
  return function disturb(t, model, sample) {
    let visible = 0;
    for (let i = 0; i < count; i++) {
      const at = 1 + (i % 61) * .038;
      const age = t - at;
      if (age < 0 || age > 3.6) continue;
      const [x, y, z] = model.at(at).points[1 + i % 8];
      if (y > .065) continue;
      const phase = 2.4 * i;
      const radius = (.12 + age * .4) * Math.min(1, (3.6 - age) / 1.4) * (.76 + .3 * Math.sin(phase));
      puff.position.set(x - .08 * age + .15 * Math.sin(phase), sample(x, z) + .04 + age * .115,
        (i % 3 ? 1 : -1) * z + .18 * Math.cos(phase + age));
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
  const jaw = new THREE.Mesh(new THREE.TorusGeometry(radius * 1.43, .022, 8, 28, Math.PI * 1.6), metal);
  jaw.rotation.z = -.26;
  eye.add(jaw);
  const stem = new THREE.Mesh(new THREE.CylinderGeometry(.029, .023, .33, 10), metal);
  stem.rotation.z = -.91;
  stem.position.set(.19, .102, 0);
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
  const tube = new Cable(armour, {segments: 80, radial: 12, radius});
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
  brokenEnd(tips, new THREE.Vector3(), axis, radius, armour, 81 + side);
  group.add(tube.mesh, tips);
  const path = [];
  return function position(frame, sample, elapsed) {
    while (path.length < frame.points.length) path.push(new THREE.Vector3());
    for (let i = 0; i < frame.points.length; i++) {
      const [x, y, z] = frame.points[i];
      path[i].set(x, sample(x, z * side) + radius + y, z * side);
    }
    tube.update(path);
    tips.visible = frame.parted;
    tips.scale.setScalar(Math.min(1, Math.max(0, elapsed * 6)));
    tips.position.copy(path[0]);
    direction.subVectors(path[0], path[1]);
    if (path[0].y <= sample(path[0].x, path[0].z) + radius + .03) direction.y = 0;
    tips.quaternion.setFromUnitVectors(axis, direction.normalize());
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
  trail.receiveShadow = true;
  group.add(trail);
  return function expose(distance) {
    geo.setDrawRange(0, Math.round(distance / reach * rows) * across * 6);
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
  const expose = furrow(object, ground, sample, model.at(model.cut).points[0][0]);
  const mist = wisps(object);
  const runs = [-1, 1].map(side => offsetRun(object, spec.radius, side, armour, brokenEnd));
  armour.map.repeat.set(5 / .64, 1);
  armour.metalness = .18;
  armour.roughness = .69;
  function update(time) {
    const t = time - spec.dragAt;
    const frame = model.at(t);
    const after = Math.max(0, t - model.cut);
    for (const run of runs) run(frame, sample, after);
    const [x, y] = model.at(Math.min(t, model.cut)).points[0];
    expose(x);
    eye.position.set(x + after * .87, sample(x, 0) + y + spec.radius + after * .38, 0);
    mist(t, model, sample);
  }
  return {object, update};
}
