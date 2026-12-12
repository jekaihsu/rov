// Seabed set dressing for the films: a telecom cable lying on the seabed, partly buried, with its sediment berm,
// armour-wire surface and (optionally) a broken end with splayed armour wires; and an anchor-drag scar, a shallow
// furrow between spoil banks. Both reliefs are patches of the site's own seabed material (it is mapped by world
// position, so a patch continues the floor's texture) raised a few centimetres over the flat floor.
//
//   const relief = createRelief(world, scars);        // height above the floor (m) at x, z
//   seabedCable(spec, {world, relief, ground})        // ground: a seabed material from seabed.js
//   anchorScar(spec, {world, relief, ground})
import * as THREE from 'three';
import {dragScene} from './drag_scene.js';

const LIFT = 0.012;

function random(seed) {
  let state = seed >>> 0;
  return function next() {
    state = (state * 1664525 + 1013904223) >>> 0;
    return state / 4294967296;
  };
}

function smooth(edge0, edge1, value) {
  const t = Math.max(0, Math.min(1, (value - edge0) / (edge1 - edge0)));
  return t * t * (3 - 2 * t);
}

// Signed distance across and fraction along a scar's line for a point.
function scarFrame(scar, x, z) {
  const [x0, z0] = scar.from;
  const [x1, z1] = scar.to;
  const length = Math.hypot(x1 - x0, z1 - z0);
  const ux = (x1 - x0) / length;
  const uz = (z1 - z0) / length;
  const along = (x - x0) * ux + (z - z0) * uz;
  const across = -(x - x0) * uz + (z - z0) * ux;
  return {along, across, length};
}

/** Height (m) of the scar's banks and furrow over the flat floor; 0 away from it. */
export function scarHeight(scar, x, z) {
  const {along, across, length} = scarFrame(scar, x, z);
  const half = (scar.width || 0.8) / 2;
  const reach = half + 1.1;
  const d = Math.abs(across);
  if (d > reach || along < -1 || along > length + 1.5) return 0;
  const taper = smooth(-1, 1.5, along) * (1 - smooth(length - 0.5, length + 1.5, along));
  const bank = (scar.bank || 0.18) * (1 - smooth(half + 0.2, reach, d));
  const furrow = (scar.bank || 0.18) * 0.92 * (1 - smooth(half * 0.55, half + 0.15, d));
  const ripple = 0.015 * Math.sin(along * 2.3 + across * 5.1);
  // The anchor ploughed spoil ahead of it where it came out of the ground.
  const heap = 0.12 * Math.exp(-((along - length - 0.4) ** 2) / 0.5 - (across ** 2) / 0.6);
  return Math.max(0, (bank - furrow + ripple) * taper + heap);
}

export function createRelief(scars) {
  return function relief(x, z) {
    let height = 0;
    for (const scar of scars) height = Math.max(height, scarHeight(scar, x, z));
    return height;
  };
}

function patchGeometry(rows, colours) {
  const positions = [];
  const colourList = [];
  const index = [];
  const width = rows[0].length;
  for (let j = 0; j < rows.length; j++) {
    for (let i = 0; i < width; i++) {
      positions.push(...rows[j][i]);
      colourList.push(...colours[j][i]);
    }
  }
  for (let j = 0; j < rows.length - 1; j++) {
    for (let i = 0; i < width - 1; i++) {
      const a = j * width + i;
      index.push(a, a + 1, a + width, a + 1, a + width + 1, a + width);
    }
  }
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute('position', new THREE.Float32BufferAttribute(positions, 3));
  geometry.setAttribute('color', new THREE.Float32BufferAttribute(colourList, 3));
  geometry.setIndex(index);
  geometry.computeVertexNormals();
  return geometry;
}

// The floor material with vertex colours (disturbed sediment is darker); same world-mapped texture as the floor.
function groundMaterial(ground) {
  const material = ground.clone();
  material.onBeforeCompile = ground.onBeforeCompile;
  material.customProgramCacheKey = ground.customProgramCacheKey;
  material.defines = {...ground.defines};
  material.vertexColors = true;
  return material;
}

/** Anchor-drag scar: a furrow between spoil banks, built as a raised patch of the floor. */
export function anchorScar(spec, {world, relief, ground, floor}) {
  const {length} = scarFrame(spec, spec.to[0], spec.to[1]);
  const half = (spec.width || 0.8) / 2 + 1.2;
  const [x0, z0] = spec.from;
  const ux = (spec.to[0] - x0) / length;
  const uz = (spec.to[1] - z0) / length;
  const rows = [];
  const colours = [];
  for (let along = -1.2; along <= length + 1.8; along += 0.16) {
    const row = [];
    const tone = [];
    for (let across = -half; across <= half + 1e-6; across += 0.1) {
      const x = x0 + ux * along - uz * across;
      const z = z0 + uz * along + ux * across;
      const height = relief(x, z);
      row.push([x, floor(world, x, z) + LIFT + height, z]);
      const fresh = 1 - 0.28 * smooth(0, 0.6, (spec.width || 0.8) / 2 + 0.3 - Math.abs(across));
      tone.push([fresh, fresh * 0.98, fresh * 0.95]);
    }
    rows.push(row);
    colours.push(tone);
  }
  const mesh = new THREE.Mesh(patchGeometry(rows, colours), groundMaterial(ground));
  mesh.receiveShadow = true;
  return {object: mesh, update() {}};
}

function armourTexture() {
  const canvas = document.createElement('canvas');
  canvas.width = 128;
  canvas.height = 64;
  const ctx = canvas.getContext('2d');
  ctx.fillStyle = '#1c1e1f';
  ctx.fillRect(0, 0, 128, 64);
  // Armour wires lay helically: diagonal stripes that tile seamlessly along and around the cable.
  for (let k = -8; k < 16; k++) {
    const gradient = ctx.createLinearGradient(k * 8, 0, k * 8 + 3.5, -3.5);
    gradient.addColorStop(0, '#202223');
    gradient.addColorStop(0.5, '#7d7f78');
    gradient.addColorStop(1, '#202223');
    ctx.fillStyle = gradient;
    ctx.beginPath();
    ctx.moveTo(k * 8, 0);
    ctx.lineTo(k * 8 + 7, 0);
    ctx.lineTo(k * 8 + 7 + 64, 64);
    ctx.lineTo(k * 8 + 64, 64);
    ctx.closePath();
    ctx.fill();
  }
  const texture = new THREE.CanvasTexture(canvas);
  texture.colorSpace = THREE.SRGBColorSpace;
  texture.wrapS = THREE.RepeatWrapping;
  texture.wrapT = THREE.RepeatWrapping;
  return texture;
}

// Samples the route every `step` metres with a gentle lay wander; returns [x, z, distance] triples.
function sampleRoute(route, step) {
  const samples = [];
  let distance = 0;
  for (let i = 0; i < route.length - 1; i++) {
    const [ax, az] = route[i];
    const [bx, bz] = route[i + 1];
    const length = Math.hypot(bx - ax, bz - az);
    const count = Math.max(1, Math.round(length / step));
    for (let k = 0; k < count; k++) {
      const u = k / count;
      const wander = 0.05 * Math.sin((distance + u * length) * 0.9);
      const x = ax + (bx - ax) * u - ((bz - az) / length) * wander;
      const z = az + (bz - az) * u + ((bx - ax) / length) * wander;
      samples.push([x, z, distance + u * length]);
    }
    distance += length;
  }
  const [lx, lz] = route.at(-1);
  samples.push([lx, lz, distance]);
  return samples;
}

// Sediment berm along the cable: fill up to the burial line around it and low banks either side.
function bermPatch(samples, burial, radius, sample, ground) {
  const rows = [];
  const colours = [];
  const reach = radius * 9;
  for (let i = 0; i < samples.length; i++) {
    const [x, z] = samples[i];
    const [nx, nz] = samples[Math.min(samples.length - 1, i + 1)];
    const [px, pz] = samples[Math.max(0, i - 1)];
    const length = Math.hypot(nx - px, nz - pz) || 1;
    const across = [-(nz - pz) / length, (nx - px) / length];
    const row = [];
    const tone = [];
    for (let k = -10; k <= 10; k++) {
      const d = (k / 10) * reach;
      const fill = 2 * radius * burial[i] * (1 - smooth(radius * 0.6, radius * 1.6, Math.abs(d)));
      const bank = radius * (0.5 + burial[i]) * Math.exp(-(((Math.abs(d) - radius * 2.4) / (radius * 1.6)) ** 2));
      const fade = 1 - smooth(reach * 0.6, reach, Math.abs(d));
      const px2 = x + across[0] * d;
      const pz2 = z + across[1] * d;
      row.push([px2, sample(px2, pz2) + LIFT * 1.4 + Math.max(fill, bank) * fade, pz2]);
      const dark = 1 - 0.22 * (1 - smooth(radius, reach * 0.7, Math.abs(d)));
      tone.push([dark, dark * 0.97, dark * 0.93]);
    }
    rows.push(row);
    colours.push(tone);
  }
  const mesh = new THREE.Mesh(patchGeometry(rows, colours), groundMaterial(ground));
  mesh.receiveShadow = true;
  return mesh;
}

// Broken end: the cut sheath, the insulated core standing proud and the armour wires splayed outwards.
function brokenEnd(group, tip, direction, radius, armour, seed) {
  const next = random(seed);
  const forward = direction.clone().normalize();
  const side = new THREE.Vector3(0, 1, 0).cross(forward).normalize();
  const up = forward.clone().cross(side).normalize();
  const wire = new THREE.MeshStandardMaterial({color: 0x6f6b62, roughness: 0.45, metalness: 0.7});
  const count = 16;
  for (let k = 0; k < count; k++) {
    const angle = (k / count) * Math.PI * 2 + next() * 0.2;
    const radial = side.clone().multiplyScalar(Math.cos(angle)).add(up.clone().multiplyScalar(Math.sin(angle)));
    const start = tip.clone().addScaledVector(radial, radius * 0.9);
    const reach = 0.12 + next() * 0.22;
    const bend = start.clone().addScaledVector(forward, reach * 0.45).addScaledVector(radial, reach * 0.35);
    const end = start.clone().addScaledVector(forward, reach * 0.7).addScaledVector(radial, reach * (0.6 + next()));
    // A wire resting on the bed cannot arch back through the ground between its control points.
    bend.y = Math.max(bend.y, tip.y - radius * .74);
    end.y = Math.max(end.y, tip.y - radius * .74);
    const curve = new THREE.CatmullRomCurve3([start, bend, end]);
    group.add(new THREE.Mesh(new THREE.TubeGeometry(curve, 8, 0.0032, 4), wire));
  }
  const core = new THREE.Mesh(new THREE.CylinderGeometry(radius * 0.5, radius * 0.5, radius * 1.6, 12),
    new THREE.MeshStandardMaterial({color: 0xd9d6cc, roughness: 0.5}));
  core.position.copy(tip).addScaledVector(forward, radius * 0.6);
  core.quaternion.setFromUnitVectors(new THREE.Vector3(0, 1, 0), forward);
  group.add(core);
  const cap = new THREE.Mesh(new THREE.CircleGeometry(radius * 0.98, 16), armour);
  cap.position.copy(tip);
  cap.lookAt(tip.clone().add(forward));
  group.add(cap);
}

/** A telecom cable along `route` ([x, z] points): partly buried, bermed, armour-wired, optionally broken. */
export function seabedCable(spec, {world, relief, ground, floor}) {
  const radius = spec.radius || 0.035;
  const sample = (x, z) => floor(world, x, z) + relief(x, z);
  const samples = sampleRoute(spec.route, 0.2);
  const total = samples.at(-1)[2];
  const broken = spec.broken || null;
  const burial = samples.map(function buryAt([, , distance]) {
    let value = (spec.burial ?? 0.45) + 0.22 * Math.sin(distance * 0.33 + 1.3) + 0.1 * Math.sin(distance * 1.7);
    const fromBreak = broken === 'end' ? total - distance : broken === 'start' ? distance : Infinity;
    // The dragged end has been pulled out of the sediment.
    value *= smooth(0.4, 2.4, fromBreak);
    return Math.max(0, Math.min(1, value));
  });
  const points = samples.map(function centreAt([x, z, distance]) {
    const fromBreak = broken === 'end' ? total - distance : broken === 'start' ? distance : Infinity;
    const lift = 0.06 * (1 - smooth(0, 1.6, fromBreak));
    return new THREE.Vector3(x, sample(x, z) + LIFT + radius + lift, z);
  });
  const texture = armourTexture();
  texture.repeat.set(total / 0.11, 1);
  const armour = new THREE.MeshStandardMaterial({map: texture, roughness: 0.48, metalness: 0.35});
  if (spec.dragAt != null) return dragScene(spec, sample, armour, brokenEnd, groundMaterial(ground));
  const group = new THREE.Group();
  const tube = new THREE.Mesh(new THREE.TubeGeometry(new THREE.CatmullRomCurve3(points), points.length * 2, radius, 12),
    armour);
  tube.castShadow = true;
  tube.receiveShadow = true;
  group.add(tube, bermPatch(samples, burial, radius, sample, ground));
  if (broken) {
    const tip = broken === 'end' ? points.at(-1) : points[0];
    const inner = broken === 'end' ? points.at(-3) : points[2];
    brokenEnd(group, tip, tip.clone().sub(inner), radius, armour, spec.route.length * 31);
  }
  // Sparse encrusting growth where the cable has lain exposed for years.
  const growth = new THREE.MeshStandardMaterial({color: 0x7a7458, roughness: 0.95});
  const next = random(5);
  for (let i = 6; i < points.length - 6; i += 7) {
    if (burial[i] > 0.5 || next() < 0.4) continue;
    const patch = new THREE.Mesh(new THREE.SphereGeometry(radius * 1.15, 8, 6), growth);
    patch.position.copy(points[i]);
    patch.position.y += radius * 0.25;
    patch.scale.set(1, 0.5, 1.6 + next() * 2);
    patch.lookAt(points[i + 1].clone().setY(patch.position.y));
    group.add(patch);
  }
  return {object: group, update() {}};
}
