// Repeatable surface maps for the inspection insert. The jacket's painted tracer rides the material
// coordinates through the pinch, so viewers can track the release independently on either side.
import {mergeGeometries} from 'three/addons/utils/BufferGeometryUtils.js';
import * as THREE from 'three';

export function seeded(seed) {
  let value = seed;
  return function random() {
    value = (Math.imul(value, 1664525) + 1013904223) >>> 0;
    return value / 4294967296;
  };
}

function repeat(bytes, size, colour = true) {
  const texture = new THREE.DataTexture(bytes, size, size);
  if (colour) texture.colorSpace = THREE.SRGBColorSpace;
  texture.wrapS = texture.wrapT = THREE.RepeatWrapping;
  texture.magFilter = THREE.LinearFilter;
  texture.minFilter = THREE.LinearMipmapLinearFilter;
  texture.generateMipmaps = true;
  texture.anisotropy = 4;
  texture.needsUpdate = true;
  return texture;
}

function grainTile(size, jacket) {
  const pixels = new Uint8ClampedArray(size * size * 4);
  const heights = new Uint8ClampedArray(pixels.length);
  const random = seeded(jacket ? 91 : 345);
  const tau = Math.PI * 2;
  for (let j = 0; j < size; j++) {
    const v = j / size;
    const fibre = random() * 18;
    for (let i = 0; i < size; i++) {
      const u = i / size;
      const k = 4 * (j * size + i);
      const grain = random() - .5;
      const layer = Math.cos((u * 9 + v * 22) * tau + .25 * Math.sin(tau * (u * 4 + v * 3)));
      const weave = Math.cos((u * 37 - v * 82) * tau + .15 * grain);
      const track = (2 + 2 * u - v + .006 * grain + .0014 * layer) % 1;
      const chalk = jacket && track > .10 && track < .196;
      const stipple = grain * 23 + .33 * fibre + layer * 3.4 + weave * 4;
      const tone = (jacket ? 32 : 219) + stipple;
      const patina = chalk && random() > .047 ? 1 : 0;
      pixels[k] = tone + patina * 146;
      pixels[k + 1] = tone + patina * 104 + (jacket ? 4 : 0);
      pixels[k + 2] = tone + patina * 12 + (jacket ? 5 : 0);
      pixels[k + 3] = 255;
      const lay = jacket ? 32 * layer + 14 * weave + fibre : 1.4 * fibre;
      heights.fill(111 + grain * 45 + lay, k, k + 3);
      heights[k + 3] = 255;
    }
  }
  return {map: repeat(new Uint8Array(pixels.buffer), size),
    bumpMap: repeat(new Uint8Array(heights.buffer), size, false)};
}

// Batch static fittings separately from the moving carriage. Quantized glTF positions are local
// to each component. Expand them before transforming so the baking step cannot clip them to [-1,1].
function machineStock(part) {
  const {position, normal} = part.geometry.attributes;
  const stock = new THREE.BufferGeometry();
  const points = [];
  const normals = [];
  const uv = [];
  const p = new THREE.Vector3();
  const n = new THREE.Vector3();
  for (let i = 0; i < position.count; i++) {
    p.fromBufferAttribute(position, i).applyMatrix4(part.matrixWorld);
    n.fromBufferAttribute(normal, i).transformDirection(part.matrixWorld);
    points.push(p.x, p.y, p.z);
    normals.push(n.x, n.y, n.z);
    const top = Math.abs(n.y) > Math.max(Math.abs(n.x), Math.abs(n.z));
    const a = !top && Math.abs(n.x) > Math.abs(n.z) ? p.z : p.x;
    uv.push(a * .45, (top ? p.z : p.y) * .45);
  }
  stock.setIndex(part.geometry.index);
  stock.setAttribute('position', new THREE.Float32BufferAttribute(points, 3));
  stock.setAttribute('normal', new THREE.Float32BufferAttribute(normals, 3));
  stock.setAttribute('uv', new THREE.Float32BufferAttribute(uv, 2));
  return stock;
}

export function batchTool(tool) {
  tool.updateMatrixWorld();
  for (const id of ['fixed', 'slide']) {
    const block = tool.getObjectByName(id);
    const batches = new Map();
    block.traverse(function collect(part) {
      if (!part.isMesh) return;
      if (!batches.has(part.material)) batches.set(part.material, []);
      batches.get(part.material).push(machineStock(part));
    });
    block.clear();
    for (const [material, geometries] of batches) {
      const mesh = new THREE.Mesh(mergeGeometries(geometries), material);
      mesh.name = id + '-' + material.name;
      mesh.castShadow = true;
      mesh.receiveShadow = true;
      block.add(mesh);
    }
  }
}

export function dressSample(sample, tool, low) {
  const jacket = grainTile(low ? 256 : 512, true);
  const stock = grainTile(256, false);
  for (const part of sample.children) {
    const skin = part.name.startsWith('jacket');
    const maps = skin ? jacket : stock;
    Object.assign(part.material, maps, {bumpScale: skin ? .012 : .0016});
  }
  batchTool(tool);
  tool.traverse(function finish(part) {
    if (!part.isMesh) return;
    const surface = part.material;
    Object.assign(surface, stock, {bumpScale: surface.metalness > .5 ? .0026 : .004});
  });
}
