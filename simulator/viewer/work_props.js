// The three standard manipulator exercise objects. Each remains one mesh, centred on the host's grip point.
import * as THREE from 'three';
import {mergeGeometries} from 'three/addons/utils/BufferGeometryUtils.js';

const STEEL = 0x939f9e;
const RUBBER = 0x283437;
const PAINT = 0xf4a332;
const WHITE = 0xe1e6dc;

function drum(y, r, h, top = r) {
  return new THREE.CylinderGeometry(top, r, h, 14).translate(0, y, 0);
}

function box(x, y, width, height, depth) {
  return new THREE.BoxGeometry(width, height, depth).translate(x, y, 0);
}

function canister() {
  return [
    [drum(-.15, .66, 1.59), WHITE],
    [drum(-.9, .69, .2), RUBBER],
    [drum(.49, .69, .1), STEEL],
    [drum(.71, .71, .26), PAINT],
    [drum(.9, .48, .13), STEEL],
    [drum(-.54, .67, .13), PAINT],
  ];
}

function toolCase() {
  return [
    [box(0, -.35, 1.65, 1.2, 1.05), PAINT],
    [box(0, -.93, 1.7, .14, 1.1), RUBBER],
    [box(0, .22, 1.7, .12, 1.1), RUBBER],
    [box(0, .36, 1.65, .2, 1.05), PAINT],
    [box(0, .87, .92, .16, .16), STEEL],
    ...[-1, 1].flatMap(function end(sign) {
      return [[box(sign * .4, .63, .12, .46, .14), STEEL],
        [box(sign * .61, .2, .17, .39, 1.14), STEEL]];
    }),
  ];
}

function ballast() {
  return [
    [drum(-.88, .98, .24), RUBBER],
    [drum(-.43, .93, .7, .62), 0x58666b],
    [drum(-.05, .65, .14), PAINT],
    [drum(.1, .33, .22), STEEL],
    [new THREE.TorusGeometry(.35, .11, 6, 14).translate(0, .51, 0), PAINT],
  ];
}

const KITS = {'work-0': canister, 'work-1': toolCase, 'work-2': ballast};

export function workProp(ob) {
  if (!Object.hasOwn(KITS, ob.id)) {
    // Preserve the legacy placeholder for custom objects and for the pen's separate dressing.
    const color = ob.mass > 10 ? 0x555d61 : ob.mass > 2 ? 0xd09130 : 0xc9dadb;
    return new THREE.Mesh(new THREE.CylinderGeometry(ob.radius, ob.radius, ob.radius * 1.8, 12),
      new THREE.MeshStandardMaterial({color, metalness: .45, roughness: .5}));
  }
  const parts = KITS[ob.id]().map(function tint([geometry, hex]) {
    const color = new THREE.Color(hex);
    const attr = new THREE.Float32BufferAttribute(new Float32Array(geometry.attributes.position.count * 3), 3);
    for (let i = 0; i < attr.count; i++) attr.setXYZ(i, color.r, color.g, color.b);
    geometry.setAttribute('color', attr);
    return geometry;
  });
  const geometry = mergeGeometries(parts);
  for (const part of parts) part.dispose();
  geometry.scale(ob.radius, ob.radius, ob.radius);
  return new THREE.Mesh(geometry, new THREE.MeshStandardMaterial({vertexColors: true, metalness: .18, roughness: .68}));
}
