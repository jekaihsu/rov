// Decode shipped crew GLBs offline and check rig seams and PPE geometry, including compressed exports.
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {test} from 'node:test';
import {Matrix4, Quaternion, Vector3} from '../viewer/vendor/three/build/three.module.js';
import {MeshoptDecoder} from '../viewer/vendor/three/examples/jsm/libs/meshopt_decoder.module.js';

const PEOPLE = ['lin_cen', 'zhou_kai', 'fang_qing', 'ma_li', 'yeh_li', 'weng_ci'];
const COMPONENTS = {SCALAR: 1, VEC2: 2, VEC3: 3, VEC4: 4, MAT4: 16};
const TYPES = {
  5120: [1, 'getInt8', 127], 5121: [1, 'getUint8', 255],
  5122: [2, 'getInt16', 32767], 5123: [2, 'getUint16', 65535],
  5125: [4, 'getUint32', 4294967295], 5126: [4, 'getFloat32', 1],
};
const METRES = 1.75 / 4.84;
await MeshoptDecoder.ready;

function loadAsset(id) {
  const file = readFileSync(new URL(`../viewer/models/crew/${id}.glb`, import.meta.url));
  const jsonLength = file.readUInt32LE(12);
  const document = JSON.parse(file.subarray(20, 20 + jsonLength));
  const binary = file.subarray(28 + jsonLength);
  const views = document.bufferViews.map(function decodeView(view) {
    const extension = view.extensions?.EXT_meshopt_compression;
    if (!extension) return binary.subarray(view.byteOffset || 0, (view.byteOffset || 0) + view.byteLength);
    const out = new Uint8Array(extension.count * extension.byteStride);
    const start = extension.byteOffset || 0;
    MeshoptDecoder.decodeGltfBuffer(out, extension.count, extension.byteStride,
      binary.subarray(start, start + extension.byteLength), extension.mode, extension.filter);
    return out;
  });
  for (const [index, accessor] of document.accessors.entries()) {
    const view = document.bufferViews[accessor.bufferView];
    const [bytes] = TYPES[accessor.componentType];
    const width = COMPONENTS[accessor.type];
    const required = (accessor.byteOffset || 0) + (accessor.count - 1) * (view.byteStride || bytes * width) +
      bytes * width;
    assert.ok(required <= views[accessor.bufferView].byteLength, `${id} accessor ${index} exceeds its buffer view`);
  }
  function accessor(index) {
    const acc = document.accessors[index];
    assert.equal(acc.sparse, undefined, 'test decoder requires dense accessors');
    const view = document.bufferViews[acc.bufferView];
    const bytes = views[acc.bufferView];
    const data = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
    const width = COMPONENTS[acc.type];
    const [size, get, maximum] = TYPES[acc.componentType];
    const stride = view.byteStride || width * size;
    return Array.from({length: acc.count}, function row(_, rowIndex) {
      return Array.from({length: width}, function column(_, columnIndex) {
        const value = data[get]((acc.byteOffset || 0) + rowIndex * stride + columnIndex * size, true);
        return acc.normalized ? Math.max(-1, value / maximum) : value;
      });
    });
  }
  const parents = new Map();
  document.nodes.forEach(function parent(node, index) {
    for (const child of node.children || []) parents.set(child, index);
  });
  const worlds = [];
  function world(index) {
    if (worlds[index]) return worlds[index];
    const node = document.nodes[index];
    const local = node.matrix ? new Matrix4().fromArray(node.matrix) : new Matrix4().compose(
      new Vector3().fromArray(node.translation || [0, 0, 0]),
      new Quaternion().fromArray(node.rotation || [0, 0, 0, 1]),
      new Vector3().fromArray(node.scale || [1, 1, 1]),
    );
    worlds[index] = parents.has(index) ? world(parents.get(index)).clone().multiply(local) : local;
    return worlds[index];
  }
  document.nodes.forEach((_, index) => world(index));
  const primitives = [];
  document.nodes.forEach(function mesh(node) {
    if (node.mesh == null) return;
    const skin = document.skins[node.skin];
    const inverse = accessor(skin.inverseBindMatrices).map((values) => new Matrix4().fromArray(values));
    const names = skin.joints.map((index) => document.nodes[index].name);
    const palette = skin.joints.map((index, slot) => world(index).clone().multiply(inverse[slot]));
    for (const primitive of document.meshes[node.mesh].primitives) {
      const attrs = primitive.attributes;
      const positions = accessor(attrs.POSITION);
      const joints = accessor(attrs.JOINTS_0);
      const weights = accessor(attrs.WEIGHTS_0);
      const rest = positions.map(function skinPosition(position, index) {
        const result = new Vector3();
        for (let slot = 0; slot < 4; slot += 1) {
          result.addScaledVector(new Vector3().fromArray(position).applyMatrix4(palette[joints[index][slot]]),
            weights[index][slot]);
        }
        return result;
      });
      primitives.push({
        kind: document.materials[primitive.material].name, rest, joints, weights, names,
        colors: attrs.COLOR_0 == null ? null : accessor(attrs.COLOR_0),
        indices: accessor(primitive.indices).flat(),
      });
    }
  });
  const bones = new Map();
  document.nodes.forEach(function bone(node, index) {
    bones.set(node.name, new Vector3().setFromMatrixPosition(worlds[index]));
  });
  return {document, primitives, bones};
}

const assets = new Map(PEOPLE.map((id) => [id, loadAsset(id)]));

function extent(points, axis) {
  const values = points.map((point) => point[axis]);
  return [Math.min(...values), Math.max(...values)];
}

function weightedNames(primitive, index) {
  return primitive.joints[index].filter((_, slot) => primitive.weights[index][slot] > 0.002)
    .map((joint) => primitive.names[joint]);
}

// Triangle/plane intersection exposes separated finger silhouettes rather than trusting vertex counts.
function crossSections(primitive, origin, direction, distance) {
  const graph = new Map();
  function pointKey(point) {
    return point.toArray().map((value) => Math.round(value * 1e4)).join(',');
  }
  for (let offset = 0; offset < primitive.indices.length; offset += 3) {
    const triangle = primitive.indices.slice(offset, offset + 3).map((index) => primitive.rest[index]);
    const signed = triangle.map((point) => point.clone().sub(origin).dot(direction) - distance);
    const crossed = [];
    for (let edge = 0; edge < 3; edge += 1) {
      const next = (edge + 1) % 3;
      if (signed[edge] * signed[next] >= 0) continue;
      crossed.push(triangle[edge].clone().lerp(triangle[next], signed[edge] / (signed[edge] - signed[next])));
    }
    if (crossed.length !== 2) continue;
    const keys = crossed.map(pointKey);
    for (let end = 0; end < 2; end += 1) {
      if (!graph.has(keys[end])) graph.set(keys[end], {point: crossed[end], neighbors: new Set()});
      graph.get(keys[end]).neighbors.add(keys[1 - end]);
    }
  }
  const seen = new Set();
  const sections = [];
  for (const key of graph.keys()) {
    if (seen.has(key)) continue;
    const queue = [key];
    const section = [];
    while (queue.length) {
      const current = queue.pop();
      if (seen.has(current)) continue;
      seen.add(current);
      section.push(graph.get(current).point);
      queue.push(...graph.get(current).neighbors);
    }
    if (section.length >= 3) sections.push(section);
  }
  return sections;
}

for (const [id, asset] of assets) {
  test(`${id}: every exported skin weight is normalized and references a valid bone`, function () {
    for (const primitive of asset.primitives) {
      primitive.weights.forEach(function checkWeights(weights, index) {
        assert.ok(Math.abs(weights.reduce((sum, weight) => sum + weight, 0) - 1) < 0.002,
          `${primitive.kind} vertex ${index}: weights do not sum to one`);
        assert.ok(weights.every((weight) => Number.isFinite(weight) && weight >= 0 && weight <= 1));
        assert.ok(primitive.joints[index].every((joint) => joint >= 0 && joint < primitive.names.length));
        assert.ok(primitive.rest[index].toArray().every(Number.isFinite));
      });
      assert.ok(primitive.indices.every((index) => index >= 0 && index < primitive.rest.length));
    }
  });

  test(`${id}: vest follows the spine and cannot be pulled apart by arm or finger motion`, function () {
    const vest = asset.primitives.filter((primitive) => ['Vest', 'VestTape'].includes(primitive.kind));
    assert.ok(vest.length >= 2);
    const seams = new Map();
    for (const primitive of vest) {
      primitive.rest.forEach(function checkVertex(point, index) {
        const names = weightedNames(primitive, index);
        assert.ok(names.length && names.every((name) => ['Abdomen', 'Torso'].includes(name)),
          `${primitive.kind} vertex ${index} has non-spine influence: ${names}`);
        const weights = {};
        primitive.joints[index].forEach(function influence(joint, slot) {
          const name = primitive.names[joint];
          weights[name] = (weights[name] || 0) + primitive.weights[index][slot];
        });
        // Material/UV splits must follow exactly the same transform at a shared position.
        const key = point.toArray().map((value) => Math.round(value * 1e4)).join(',');
        const previous = seams.get(key);
        if (previous) {
          for (const name of ['Abdomen', 'Torso']) {
            assert.ok(Math.abs((previous[name] || 0) - (weights[name] || 0)) < 0.005,
              `split seam at ${key}: inconsistent ${name} weights`);
          }
        }
        seams.set(key, weights);
      });
    }
  });

  test(`${id}: vest has a level sewn lower edge instead of a sawtooth cut`, function () {
    const front = asset.primitives.filter((primitive) => primitive.kind === 'Vest')
      .flatMap((primitive) => primitive.rest).filter((point) => point.z > 0);
    const [bottom] = extent(front, 'y');
    const lower = front.filter((point) => point.y < bottom + 0.15);
    for (const side of [-1, 1]) {
      const panel = lower.filter((point) => point.x * side > 0.02);
      const lateral = panel.map((point) => point.x * side);
      const min = Math.min(...lateral);
      const max = Math.max(...lateral);
      const minima = [];
      for (let bin = 0; bin < 6; bin += 1) {
        const low = min + (max - min) * bin / 6;
        const high = min + (max - min) * (bin + 1) / 6;
        const points = panel.filter((point) => point.x * side >= low && point.x * side <= high);
        assert.ok(points.length, 'lower edge has a missing section');
        minima.push(Math.min(...points.map((point) => point.y)));
      }
      assert.ok((Math.max(...minima) - Math.min(...minima)) * METRES < 0.01,
        `lower edge varies by ${(Math.max(...minima) - Math.min(...minima)) * METRES} m`);
    }
  });

  test(`${id}: fitted helmet and chin strap stay attached to the head`, function () {
    const helmet = asset.primitives.filter((primitive) => primitive.kind === 'Helmet');
    const strap = asset.primitives.filter((primitive) => primitive.kind === 'HatBand');
    assert.ok(helmet.length && strap.length);
    for (const primitive of [...helmet, ...strap]) {
      primitive.rest.forEach(function headOnly(_, index) {
        assert.deepEqual(weightedNames(primitive, index), ['Head']);
      });
    }
    const shellPoints = helmet.flatMap((primitive) => primitive.rest);
    const strapPoints = strap.flatMap((primitive) => primitive.rest);
    const [left, right] = extent(shellPoints, 'x');
    const [bottom, top] = extent(shellPoints, 'y');
    const [strapBottom] = extent(strapPoints, 'y');
    assert.ok((right - left) * METRES >= 0.18 && (right - left) * METRES <= 0.32,
      `helmet width ${(right - left) * METRES} m is outside a fitted work helmet`);
    assert.ok((top - bottom) * METRES <= 0.22, 'helmet is too tall');
    assert.ok((bottom - strapBottom) * METRES >= 0.09, 'chin strap does not extend below the brim');
  });

  test(`${id}: both irises are visible in front of the eye shells`, function () {
    const eyes = asset.primitives.filter((primitive) => primitive.kind === 'Eyes');
    assert.equal(eyes.length, 1);
    const eye = eyes[0];
    assert.ok(eye.colors, 'eyes need their restrained iris and sclera colors');
    for (const side of [-1, 1]) {
      const points = eye.rest.map((point, index) => ({point, color: eye.colors[index]}))
        .filter(({point}) => point.x * side > 0 && point.y > 4.25);
      const iris = points.filter(({color}) => color[0] < 0.1).map(({point}) => point);
      const shell = points.filter(({color}) => color[0] >= 0.1).map(({point}) => point);
      assert.ok(iris.length >= 20 && shell.length >= 20, 'each eye needs an iris and a surrounding shell');
      const irisFront = Math.max(...iris.map((point) => point.z));
      const shellFront = Math.max(...shell.map((point) => point.z));
      // An iris buried inside the eye helper produces the previous blank-white-eye defect.
      assert.ok(irisFront > shellFront + 0.0005,
        `${side}: iris ${irisFront} is buried in eye shell ${shellFront}`);
    }
  });

  test(`${id}: each work glove has four separate fitted fingers and an opposed thumb`, function () {
    const gloves = asset.primitives.filter((primitive) => primitive.kind === 'Gloves');
    assert.equal(gloves.length, 1);
    const glove = gloves[0];
    for (const side of ['L', 'R']) {
      const origin = asset.bones.get(`Palm.${side}`);
      const direction = asset.bones.get(`Fingers.${side}`).clone().sub(origin).normalize();
      const hand = glove.rest.filter(function sameHand(_, index) {
        return weightedNames(glove, index).some((name) => name.endsWith(`.${side}`));
      });
      const length = Math.max(...hand.map((point) => point.clone().sub(origin).dot(direction)));
      assert.ok(length * METRES >= 0.14 && length * METRES <= 0.24,
        `${side}: wrist-to-fingertip length ${length * METRES} m`);
      const sections = crossSections(glove, origin, direction, length * 0.72);
      assert.equal(sections.length, 4, `${side}: distal glove cross section must have four fingers, not a mitten`);
      for (const section of sections) {
        const diameter = Math.max(...section.flatMap((point) => section.map((other) => point.distanceTo(other))));
        assert.ok(diameter * METRES >= 0.009 && diameter * METRES <= 0.034,
          `${side}: finger diameter ${diameter * METRES} m`);
      }
      const thumb = glove.rest.filter(function thumbVertex(_, index) {
        return weightedNames(glove, index).some((name) => name.startsWith('Thumb') && name.endsWith(`.${side}`));
      });
      assert.ok(thumb.length >= 12, `${side}: no distinct thumb geometry`);
    }
  });

}


test('all distant crew export complete readable attribute buffers and normalized skin weights', function () {
  for (const id of PEOPLE) {
    const asset = loadAsset(`${id}_lod2`);
    for (const primitive of asset.primitives) {
      assert.equal(primitive.rest.length, primitive.weights.length, id);
      for (const weights of primitive.weights) {
        assert.ok(Math.abs(weights.reduce((sum, weight) => sum + weight, 0) - 1) < 0.002, id);
      }
    }
  }
});
