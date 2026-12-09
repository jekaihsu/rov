// Harbour inspection props from the original GLBs in models/harbor (metres, glTF Y up), three levels each.
// Single props, chain strands and pile growth share one rule: every level covers a distance band and dissolves
// in and out by the distance of each fragment, so neighbouring modules change detail together, without edges.
// The far level of a whole strand, or of one pile's growth, is merged into a single draw.
import * as THREE from 'three';
import {mergeGeometries} from 'three/addons/utils/BufferGeometryUtils.js';
import {loadGLTF} from './glb.js';

const assets = new WeakMap();
// [start, end] in metres per level; each edge dissolves over the following metre.
const RELIEF_BANDS = [[-1, 3.5], [3.5, 5.5], [5.5, 7.5]];
const HARDWARE_BANDS = [[-1, 2.5], [2.5, 5], [5, 13]];
const SURFACE_KEYS = ['map', 'normalMap', 'metalnessMap', 'roughnessMap', 'aoMap'];
const eye = new THREE.Vector3();
const sphere = new THREE.Sphere();
const box = new THREE.Box3();

function cacheFor(set) {
  let cache = assets.get(set);
  if (!cache) {
    cache = new Map();
    assets.set(set, cache);
    set.group.addEventListener('dispose', function forgetHarbor() {
      assets.delete(set);
    });
  }
  return cache;
}

function wrapPile(geometry, radius) {
  // Model Y is height off the substrate. Bend both the positions and the authored smooth normals.
  const p = geometry.attributes.position;
  const n = geometry.attributes.normal;
  for (let i = 0; i < p.count; i++) {
    const a = p.getX(i) / radius;
    // Seat the holdfast in the coating, including the largest projecting valve lips.
    const r = radius + p.getY(i) - .008;
    const c = Math.cos(a);
    const s = Math.sin(a);
    const nx = n.getX(i);
    const ny = n.getY(i);
    p.setXYZ(i, r * s, -p.getZ(i), r * c - radius);
    n.setXYZ(i, nx * c + ny * s, -n.getZ(i), -nx * s + ny * c);
  }
}

// Keep the attributes every harbour material reads. Growth carries its sway weight (authored as COLOR_0.r).
function plain(geometry, attached) {
  const out = new THREE.BufferGeometry();
  for (const key of ['position', 'normal', 'uv']) out.setAttribute(key, geometry.attributes[key].clone());
  if (attached) {
    const weights = new Float32Array(geometry.attributes.position.count);
    const color = geometry.attributes.color;
    if (color) for (let i = 0; i < weights.length; i++) weights[i] = color.getX(i);
    out.setAttribute('sway', new THREE.BufferAttribute(weights, 1));
  }
  out.setIndex(geometry.index ? geometry.index.clone() : null);
  return out;
}

function swayShader(shader, phase, flow) {
  shader.uniforms.harborTime = phase;
  shader.uniforms.harborFlow = {value: flow};
  shader.vertexShader = 'uniform float harborTime;\nuniform vec3 harborFlow;\nattribute float sway;\n'
    + shader.vertexShader.replace('#include <project_vertex>', `
      #include <project_vertex>
      vec4 rooted = modelMatrix * vec4(transformed, 1.);
      float drift = sway * sway * (0.65 + 0.35 * sin(harborTime * 1.8 + rooted.x + rooted.z + sway * 2.0));
      mvPosition.xyz += mat3(viewMatrix) * harborFlow * drift;
      gl_Position = projectionMatrix * mvPosition;`);
  shader.fragmentShader = shader.fragmentShader.replace('#include <color_fragment>', `
      #include <color_fragment>
      float tunic = step(.375, vMapUv.y) * step(vMapUv.y, .5);
      // Screen-door transmission keeps the softer tunic partially see-through without sorting patches.
      float sampleId = fract(dot(floor(gl_FragCoord.xy), vec2(.75488, .56984)));
      if (tunic > .5 && sampleId < .24) discard;`);
}

function dissolveShader(shader, band) {
  shader.uniforms.fadeBand = band;
  shader.vertexShader = 'varying vec3 fadeWorld;\n' + shader.vertexShader.replace('#include <fog_vertex>', `
      #include <fog_vertex>
      fadeWorld = (modelMatrix * vec4(transformed, 1.)).xyz;`);
  shader.fragmentShader = 'uniform vec2 fadeBand;\nvarying vec3 fadeWorld;\n'
    + shader.fragmentShader.replace('#include <alphatest_fragment>', `
      #include <alphatest_fragment>
      float fadeDistance = distance(fadeWorld, cameraPosition);
      float grain = fract(52.9829189 * fract(dot(gl_FragCoord.xy, vec2(.06711056, .00583715))));
      if (grain > smoothstep(fadeBand.x, fadeBand.x + 1., fadeDistance)
          || grain <= smoothstep(fadeBand.y, fadeBand.y + 1., fadeDistance)) discard;`);
}

// One material per atlas and level, shared by every prop that samples that atlas.
function bandMaterial(set, base, level, attached) {
  const cache = cacheFor(set);
  const bands = attached ? RELIEF_BANDS : HARDWARE_BANDS;
  const key = 'material/' + (attached ? 'relief' : base.map?.name || base.uuid) + '/' + level;
  if (cache.has(key)) return cache.get(key);
  const material = base.clone();
  material.vertexColors = false;
  const band = {value: new THREE.Vector2(...bands[level])};
  const variant = attached ? 'harbor-relief' : 'harbor-hardware';
  material.customProgramCacheKey = function harborProgram() {
    return variant;
  };
  if (attached) {
    const phase = {value: 0};
    const direction = THREE.MathUtils.degToRad(set.world.current?.mid_dir || 0);
    const strength = Math.min(.045, .046 * (set.world.current?.mid_kn || 0));
    const flow = new THREE.Vector3(-Math.sin(direction), 0, Math.cos(direction)).multiplyScalar(strength);
    material.onBeforeRender = function tickSway() {
      phase.value = performance.now() * .001;
    };
    material.onBeforeCompile = function compileRelief(shader) {
      swayShader(shader, phase, flow);
      dissolveShader(shader, band);
    };
  } else {
    material.onBeforeCompile = function compileHardware(shader) {
      dissolveShader(shader, band);
    };
  }
  material.userData.band = bands[level];
  cache.set(key, material);
  return material;
}

// Show a level only while some part of it lies inside its band. The nearest point comes from the bounding
// box, which follows a long pile or strand closely; the farthest from the bounding sphere.
function showBands(camera) {
  eye.setFromMatrixPosition(camera.matrixWorld);
  for (const {object} of this.levels) {
    const [start, end] = object.material.userData.band;
    const near = box.copy(object.geometry.boundingBox).applyMatrix4(object.matrixWorld).distanceToPoint(eye);
    sphere.copy(object.geometry.boundingSphere).applyMatrix4(object.matrixWorld);
    object.visible = near < end + 1 && eye.distanceTo(sphere.center) + sphere.radius > start;
  }
}

function bandedGroup(set, name, role) {
  const lod = new THREE.LOD();
  lod.name = name;
  lod.userData.role = role;
  lod.update = showBands;
  set.group.add(lod);
  return lod;
}

function addLevel(lod, geometry, material, level, obstacles) {
  geometry.computeBoundingBox();
  geometry.computeBoundingSphere();
  const mesh = new THREE.Mesh(geometry, material);
  mesh.name = 'LOD' + level;
  mesh.userData.role = lod.userData.role;
  mesh.userData.paintable = lod.userData.role === 'solid';
  mesh.userData.colliders = obstacles.map(ob => ob.name);
  lod.addLevel(mesh, level);
  return mesh;
}

function source(set, name) {
  const cache = cacheFor(set);
  if (cache.has(name)) return cache.get(name);
  const url = new URL('./models/harbor/' + name + '.glb', import.meta.url);
  const loading = (set.harborLoader || loadGLTF)(url.href).then(function shareAtlas({scene}) {
    const levels = [0, 1, 2].map(i => scene.getObjectByName('LOD' + i));
    const material = levels[0].material;
    // Standalone props embed their atlas. Share each named surface or hardware map across the set.
    for (const key of SURFACE_KEYS) {
      const texture = material[key];
      if (!texture) continue;
      const id = 'atlas/' + texture.name;
      if (!cache.has(id)) {
        cache.set(id, texture);
        set.group.addEventListener('dispose', function releaseAtlas() {
          texture.dispose();
        });
      }
      material[key] = cache.get(id);
      if (material[key] !== texture) texture.dispose();
    }
    return {material, geometries: levels.map(mesh => mesh.geometry)};
  });
  cache.set(name, loading);
  return loading;
}

// Bent copies of a growth module for one pile radius, shared by every module of that kind and radius.
function bent(set, name, radius) {
  const cache = cacheFor(set);
  const key = name + '/' + radius;
  if (!cache.has(key)) {
    cache.set(key, source(set, name).then(function bendModule({material, geometries}) {
      return {material, geometries: geometries.map(function bendLevel(geometry) {
        const copy = plain(geometry, true);
        wrapPile(copy, radius);
        return copy;
      })};
    }));
  }
  return cache.get(key);
}

function track(set, ready) {
  if (set.pendingHarbor) set.pendingHarbor.push(ready);
  else ready.catch(error => console.error('Harbor props', error));
}

function loads(set) {
  return Boolean(set.harborLoader) || typeof document !== 'undefined';
}

function merged(parts, level, attached) {
  return mergeGeometries(parts.map(function placePart({asset, matrix}) {
    const geometry = attached ? asset.geometries[level].clone() : plain(asset.geometries[level], false);
    return geometry.applyMatrix4(matrix);
  }));
}

/** A single seabed prop (crab pot, tyre, parted hawser) at a structure-set position. */
export function prop(set, name, position, {rotation, scale, obstacles = []} = {}) {
  const lod = bandedGroup(set, name, 'solid');
  lod.position.copy(position);
  if (rotation) lod.quaternion.copy(rotation);
  if (scale) lod.scale.copy(scale);
  for (const ob of obstacles) set.anchor(ob, lod);
  if (!loads(set)) return lod;
  track(set, source(set, name).then(function placeProp({material, geometries}) {
    if (!assets.has(set)) return;
    geometries.forEach((geometry, level) => {
      const mesh = addLevel(lod, plain(geometry, false), bandMaterial(set, material, level, false), level, obstacles);
      if (!level) for (const ob of obstacles) set.anchor(ob, mesh);
    });
  }));
  return lod;
}

// All runs of one strand register before any asset resolves, so the far level merges them in one pass.
function farStrand(set, strandKey) {
  const cache = cacheFor(set);
  const key = 'strand/' + strandKey;
  if (cache.has(key)) return cache.get(key);
  const far = {parts: [], obstacles: [], runs: [], lod: bandedGroup(set, strandKey + ' far', 'solid')};
  cache.set(key, far);
  if (loads(set)) {
    track(set, Promise.resolve().then(() => Promise.all(far.runs)).then(function mergeFar() {
      if (!assets.has(set) || !far.parts.length) return;
      const material = bandMaterial(set, far.parts[0].asset.material, 2, false);
      addLevel(far.lod, merged(far.parts, 2, false), material, 2, far.obstacles);
    }));
  }
  return far;
}

/**
 * A run of repeated hardware along one collider, e.g. chain links with one shackle. ``parts`` are
 * {name, matrix} in structure-set coordinates. Near levels draw once per run, the far level once per strand.
 */
export function strand(set, strandKey, parts, obstacles) {
  const lod = bandedGroup(set, strandKey, 'solid');
  for (const ob of obstacles) set.anchor(ob, lod);
  const far = farStrand(set, strandKey);
  far.obstacles.push(...obstacles);
  if (!loads(set)) return lod;
  const names = [...new Set(parts.map(part => part.name))];
  const ready = Promise.all(names.map(name => source(set, name))).then(function placeRun(loaded) {
    if (!assets.has(set)) return;
    const byName = new Map(names.map((name, i) => [name, loaded[i]]));
    const placed = parts.map(part => ({asset: byName.get(part.name), matrix: part.matrix}));
    for (const level of [0, 1]) {
      const material = bandMaterial(set, loaded[0].material, level, false);
      const mesh = addLevel(lod, merged(placed, level, false), material, level, obstacles);
      if (!level) for (const ob of obstacles) set.anchor(ob, mesh);
    }
    far.parts.push(...placed);
  });
  far.runs.push(ready);
  track(set, ready);
  return lod;
}

/**
 * Attached growth on one pile. ``modules`` are {name, matrix} in structure-set coordinates. Each module's
 * near levels draw on their own; the far level of the whole pile is one merged draw.
 */
export function growth(set, ob, modules) {
  const far = bandedGroup(set, ob.name + ' growth far', 'attached');
  const near = modules.map(function nearModule({name, matrix}) {
    const lod = bandedGroup(set, name, 'attached');
    matrix.decompose(lod.position, lod.quaternion, lod.scale);
    return lod;
  });
  if (!loads(set)) return;
  const ready = Promise.all(modules.map(({name}) => bent(set, name, ob.radius))).then(function placeGrowth(loaded) {
    if (!assets.has(set)) return;
    const material = loaded[0].material;
    loaded.forEach(({geometries}, i) => {
      for (const level of [0, 1]) {
        addLevel(near[i], geometries[level], bandMaterial(set, material, level, true), level, [ob]);
      }
    });
    const parts = loaded.map((asset, i) => ({asset, matrix: modules[i].matrix}));
    addLevel(far, merged(parts, 2, true), bandMaterial(set, material, 2, true), 2, [ob]);
  });
  track(set, ready);
}
