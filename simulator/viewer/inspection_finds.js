// Local metre-scale shapes for the survey subjects in qysim/inspection_finds.py.
import * as THREE from 'three';
import {mergeGeometries} from 'three/addons/utils/BufferGeometryUtils.js';

export const FIND_COLORS = {
  grate_fish: 0x9caaa0, barnacle: 0xb9b29a, scuff: 0x714538, shackle: 0x57483d, feed: 0x846944,
};

export function findGeometry(kind) {
  const parts = [];
  if (kind === 'grate_fish') {
    const body = new THREE.SphereGeometry(1, 10, 6);
    body.scale(.009, .042, .13);
    const tail = new THREE.ConeGeometry(.048, .083, 3);
    tail.rotateX(Math.PI / 2);
    tail.scale(.15, 1, 1);
    tail.translate(0, 0, -.14);
    return mergeGeometries([body, tail]);
  }
  if (kind === 'shackle') {
    const bow = new THREE.TorusGeometry(.28, .045, 7, 20, Math.PI * 1.65);
    bow.rotateX(-1.32);
    bow.scale(1, 1, 1.4);
    bow.translate(0, .08, 0);
    return bow;
  }
  const count = kind === 'feed' ? 100 : 58;
  for (let i = 0; i < count; i++) {
    const theta = i * 2.39996;
    const r = Math.sqrt((i + .5) / count);
    const a = r * Math.cos(theta);
    const b = r * Math.sin(theta);
    let part;
    if (kind === 'barnacle') {
      const size = .023 + .032 * (.5 + .5 * Math.sin(16 * i));
      const profile = [[1, 0], [.7, .7], [.42, .92], [.23, .3]];
      part = new THREE.LatheGeometry(profile.map(([x, y]) => new THREE.Vector2(x * size, y * size)), 7);
      part.rotateZ(-Math.PI / 2);
      part.translate(0, b * .24 + .08 * Math.sin(a * 6), a * 1.6);
    } else if (kind === 'feed') {
      part = new THREE.DodecahedronGeometry(.042 + .01 * Math.cos(i));
      part.translate(a * .53, .13 * (1 - r), b * .41);
    } else {
      part = new THREE.CircleGeometry(1, 5);
      part.rotateX(Math.PI / 2);
      part.scale(.008 + .022 * (1 - r), 1, .12 + .22 * (1 - r));
      part.translate(b * .23 + a * .12, -.002 * Math.sin(i), a * 1.4);
    }
    parts.push(part.index ? part.toNonIndexed() : part);
  }
  return mergeGeometries(parts);
}

// A holdfast on a rope or net: a tuft of fine filaments with a few ruffled sheet blades, in mixed olive, brown and
// green (vertex colours). Normals lean a little upward and both faces share them, so thin blades shade alike from
// either side instead of flashing pale.
// Relative tints; the material colour (environment.js) sets the olive base.
const WEED_TONES = [[1, .96, .9], [.95, .72, .62], [.78, 1, .78], [1.1, .98, .95]];

function weedRibbon(positions, colors, indices, spec) {
  const {angle, length, width, steps, ruffle, tone, seed} = spec;
  const base = positions.length / 3;
  for (let step = 0; step <= steps; step++) {
    const t = step / steps;
    const curl = angle + .7 * t + .25 * Math.sin(3.1 * t + seed);
    const reach = (.1 + .45 * length) * t;
    const half = width * Math.sin(Math.PI * Math.min(1, .15 + t)) * (1 - .9 * t ** 5);
    const shade = .75 + .35 * t;
    for (const side of [-1, 1]) {
      const wave = side * half * (1 + ruffle * Math.sin(19 * t + seed * 1.7));
      positions.push(reach * Math.cos(curl) - wave * Math.sin(curl),
        length * t * (1 - .45 * t) - .08 * length * t * t,
        reach * Math.sin(curl) + wave * Math.cos(curl));
      colors.push(tone[0] * shade, tone[1] * shade, tone[2] * shade);
    }
    if (!step) continue;
    const i = base + step * 2;
    indices.push(i - 2, i, i - 1, i, i + 1, i - 1);
  }
}

export function attachedKelp() {
  const positions = [];
  const colors = [];
  const indices = [];
  for (let k = 0; k < 28; k++) {
    const blade = k < 6;
    weedRibbon(positions, colors, indices, {
      angle: k * 2.39996 + .2 * Math.sin(k), seed: k,
      length: blade ? .34 + .22 * (.5 + .5 * Math.sin(k * 1.7)) : .14 + .36 * (.5 + .5 * Math.sin(k * 3.7)),
      width: blade ? .035 : .004 + .004 * (.5 + .5 * Math.sin(k * 5.3)),
      steps: blade ? 9 : 5, ruffle: blade ? .55 : .1,
      tone: WEED_TONES[k % WEED_TONES.length],
    });
  }
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute('position', new THREE.Float32BufferAttribute(positions, 3));
  geometry.setAttribute('color', new THREE.Float32BufferAttribute(colors, 3));
  geometry.setIndex(indices);
  geometry.computeVertexNormals();
  const normal = geometry.attributes.normal;
  for (let i = 0; i < normal.count; i++) {
    const lean = new THREE.Vector3(normal.getX(i) * .5, normal.getY(i) * .5 + .35, normal.getZ(i) * .5).normalize();
    normal.setXYZ(i, lean.x, lean.y, lean.z);
  }
  // Both faces carry the same leaning normals (drawn front-side only), so neither side flips dark or pale.
  const front = geometry.index.array;
  const both = new Uint32Array(front.length * 2);
  both.set(front);
  for (let i = 0; i < front.length; i += 3) {
    both[front.length + i] = front[i];
    both[front.length + i + 1] = front[i + 2];
    both[front.length + i + 2] = front[i + 1];
  }
  geometry.setIndex(new THREE.BufferAttribute(both, 1));
  return geometry;
}
