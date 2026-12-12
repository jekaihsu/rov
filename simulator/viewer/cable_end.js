// The survey and the watch replay share a tensile failure profile, independent of the ROV tether.
import * as THREE from 'three';
import {mergeGeometries} from 'three/addons/utils/BufferGeometryUtils.js';

function random(seed) {
  let state = seed >>> 0;
  return function next() {
    state = (state * 1664525 + 1013904223) >>> 0;
    return state / 4294967296;
  };
}

// This is a tensile failure. A torn jacket and short, uneven strands stay attached to the tangent
// of the first ring. The axial envelope fits the 1.14-radius allowance of each released leg.
export function tornSection(seed, low = false) {
  const next = random(seed);
  const parts = [];
  function cablePart(geometry, shade) {
    const color = new THREE.Color(shade);
    const rgb = [];
    for (let i = 0; i < geometry.attributes.position.count; i++) rgb.push(color.r, color.g, color.b);
    geometry.setAttribute('color', new THREE.Float32BufferAttribute(rgb, 3));
    parts.push(geometry);
  }
  function sleeve(r, reach, color, count = 24) {
    const geometry = new THREE.CylinderGeometry(r, r, reach + .08, count);
    geometry.rotateX(Math.PI / 2);
    geometry.translate(0, 0, (reach - .08) / 2);
    cablePart(geometry, color);
  }
  sleeve(.997, .015, 0x292a28);
  sleeve(.69, .26, 0x38332a);
  sleeve(.55, .41 + next() * .22, 0xd9d1b6);
  sleeve(.287, .69 + next() * .18, 0xbf7544, 16);
  sleeve(.205, .79 + next() * .21, 0x838990, 16);
  sleeve(.082, 1 + .1 * next(), 0xddac80, 10);
  const count = 22;
  for (let k = 0; k < count; k++) {
    const angle = k * Math.PI * 2 / count;
    const length = .25 + .78 * next();
    const curl = .05 + .27 * next();
    const path = [];
    for (let i = 0; i <= 5; i++) {
      const u = i / 5;
      const a = angle + .30 * length * u;
      const r = .787 + curl * u * u;
      path.push(new THREE.Vector3(r * Math.cos(a), Math.max(-.823, r * Math.sin(a)), u * length - .02));
    }
    const curve = new THREE.CatmullRomCurve3(path);
    cablePart(new THREE.TubeGeometry(curve, low ? 3 : 6, .094, low ? 4 : 7), k % 3 ? 0x858783 : 0x9f9e94);
    const terminal = new THREE.CircleGeometry(.094, low ? 4 : 7);
    terminal.lookAt(curve.getTangent(1));
    terminal.translate(...path.at(-1).toArray());
    cablePart(terminal, 0xbbb5a9);
  }
  return mergeGeometries(parts);
}

export function tipRotation(direction) {
  const forward = direction.clone().normalize();
  const side = new THREE.Vector3(0, 1, 0).cross(forward).normalize();
  const up = forward.clone().cross(side).normalize();
  return new THREE.Quaternion().setFromRotationMatrix(new THREE.Matrix4().makeBasis(side, up, forward));
}
