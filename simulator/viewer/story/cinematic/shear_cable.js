// Closed, deformable cable sections. All layers are present before contact. Each material has one
// indexed buffer per side, including the individual helical wires and the narrow sheared rims.
import * as THREE from 'three';
import {deformHalf, shearPose} from './shear_motion.js';

const TAU = Math.PI * 2;

// Profiles run from the uncut length towards the end, around the lip and back up the inside.
// A radius, a longitudinal offset and a brightness are recorded at each station.
function profile(radius, bore, bevel, reach) {
  const cut = radius - bevel;
  const long = reach > 3 ? [24, 15, 10, 7, 5, 4, 3, 2.5, 2] : [reach];
  const rows = long.map(d => [radius, d, 1]);
  for (const d of [1.6, 1.28, 1, .75, .53, .36, .23, .13, .077, .042]) {
    if (d < reach && d > bevel) rows.push([radius, d, 1]);
  }
  if (radius === 1) {
    // The unbroken jacket meets on a sharp rim. The duplicate isolates the cut face normals
    // from the skin so no artificial bevel announces the cut before the tool touches it.
    rows.push([radius, .02, 1], [radius, 0, 1], [radius, 0, .93], [cut, 0, .76]);
  } else {
    rows.push([radius, bevel, .97], [radius - .28 * bevel, .27 * bevel, 1.19], [cut, 0, 1.12]);
  }
  if (!bore) {
    rows.push([cut * .72, 0, .86], [cut * .28, 0, 1.1], [0, 0, .96]);
  } else {
    rows.push([(cut + bore) / 2, 0, .91], [bore + bevel * .4, 0, 1], [bore, bevel, .72]);
    for (const d of [.12, .32, .56, 1, 1.5, reach]) rows.push([bore, d, .56]);
  }
  return rows;
}

function section(side, name, color, roughness, metalness, tubes) {
  const rest = [];
  const colors = [];
  const uv = [];
  const index = [];
  for (const tube of tubes) {
    const {radius, bore = 0, bevel, count, reach, inset, noise = 0, pitch = 0, phase = 0, orbit = 0} = tube;
    const rows = profile(radius, bore, bevel, reach);
    const start = rest.length / 8;
    for (let row = 0; row < rows.length; row++) {
      const [r, d, intensity] = rows[row];
      const local = Math.exp(-1.62 * d * d);
      const bend = Math.exp(-.032 * d * d);
      const centre = phase + pitch * d * side;
      const expansion = (tube.flare || 0) * Math.exp(-64 * d * d);
      for (let k = 0; k < count; k++) {
        const v = TAU * (k / count - .25);
        const grain = Math.sin(7 * v + 3 * phase) * .4 + .24 * Math.sin(19 * v) + .36 * Math.cos(37 * v);
        const rho = r * (1 + grain * noise * (radius === 1 ? .018 : .082));
        const y = orbit * Math.cos(centre) + rho * Math.cos(v);
        const z = orbit * Math.sin(centre) + rho * Math.sin(v);
        const rake = (r / radius) * Math.cos(v + 1.3 * phase);
        const tooth = radius === 1 ? grain + .37 * Math.sin(v * 4) : .012 * grain + .41 * rake;
        const lip = inset + noise * (.52 + tooth * .44 + .23 * y);
        rest.push(d, y, z, local, bend, lip, expansion * Math.cos(centre), expansion * Math.sin(centre));
        const tone = intensity * (tube.tint || 1) * (1 + grain * (d < bevel ? .02 : .044));
        colors.push(tone, tone, tone);
        uv.push(d * side / 7, k / count);
        if (!row) continue;
        const a = start + (row - 1) * count + k;
        const b = start + (row - 1) * count + (k + 1) % count;
        if (side > 0) index.push(a, a + count, b, b, a + count, b + count);
        else index.push(a, b, a + count, b, b + count, a + count);
      }
    }
  }
  const geometry = new THREE.BufferGeometry();
  const position = new THREE.BufferAttribute(new Float32Array(rest.length / 8 * 3), 3);
  position.setUsage(THREE.DynamicDrawUsage);
  geometry.setAttribute('position', position);
  geometry.setAttribute('color', new THREE.Float32BufferAttribute(colors, 3));
  geometry.setAttribute('uv', new THREE.Float32BufferAttribute(uv, 2));
  geometry.setIndex(index);
  const material = new THREE.MeshStandardMaterial({color, metalness, roughness, vertexColors: true});
  const object = new THREE.Mesh(geometry, material);
  object.name = name + (side < 0 ? '-left' : '-right');
  object.castShadow = true;
  object.receiveShadow = true;
  object.frustumCulled = false;
  const stock = new Float32Array(rest);
  function update(pose) {
    deformHalf(position.array, stock, pose, side);
    position.needsUpdate = true;
    geometry.computeVertexNormals();
  }
  return {object, update};
}

function wires(side, number, orbit, radius, pitch, outer) {
  const strands = [];
  for (let i = 0; i < number; i++) {
    const phase = TAU * i / number + .17;
    const off = .5 + .5 * Math.sin(i * 42.735 + side);
    const grind = .5 + .5 * Math.cos(i * 91.46);
    const flare = outer ? .004 + .012 * off + .026 * off ** 12 : .002;
    strands.push({radius, count: outer ? 16 : 10, reach: 1.8, orbit, phase, pitch, flare,
      bevel: radius * .12, inset: outer ? .026 + .083 * off : .026 + .024 * off,
      tint: .54 + .53 * grind, noise: radius * (.31 + .27 * off)});
  }
  return strands;
}

export function createSample() {
  const object = new THREE.Group();
  const pieces = [];
  for (const side of [-1, 1]) {
    pieces.push(
      section(side, 'jacket', 0xffffff, .58, .04, [
        {radius: 1, bore: .889, count: 144, reach: 24, bevel: .022, inset: .175, noise: .085},
      ]),
      section(side, 'armour', 0x9da4aa, .365, .7, wires(side, 22, .777, .108, -.36, true)),
      section(side, 'bedding', 0x322e29, .67, .12, [
        {radius: .888, bore: .668, count: 80, reach: 1.9, bevel: .01, inset: .205, noise: .036},
        {radius: .669, bore: .577, count: 96, reach: 1.9, bevel: .013, inset: .129, noise: .045},
      ]),
      section(side, 'insulation', 0xd9d0b2, .5, .075, [
        {radius: .578, bore: .308, count: 96, reach: 1.9, bevel: .018, inset: .077, noise: .027},
      ]),
      section(side, 'sleeve', 0xf68d52, .32, .64, [
        {radius: .31, bore: .237, count: 80, reach: 1.9, bevel: .009, inset: .041, noise: .023},
      ]),
      section(side, 'strand', 0x717d84, .37, .54, wires(side, 12, .186, .048, .85, false)),
      section(side, 'bundle', 0xc57e50, .37, .55, [
        {radius: .14, bore: .077, count: 40, reach: 1.9, bevel: .005, inset: .031, noise: .013},
      ]),
      section(side, 'core', 0xb5e0db, .33, .27, [
        {radius: .079, count: 28, reach: 1.9, bevel: .004, inset: .021, noise: .01},
      ]),
    );
  }
  object.add(...pieces.map(piece => piece.object));
  function update(pose) {
    for (const piece of pieces) piece.update(pose);
  }
  update(shearPose(0));
  return {object, update};
}
