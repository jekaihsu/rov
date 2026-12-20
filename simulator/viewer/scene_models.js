/** Place distance-field scene assets; authored LODs share one collision field and coordinate frame.
 * Wreck LODs switch by camera distance (THREE.LOD). Only the level the camera is
 * actually on is fetched; the others wait until the view crosses their distance. Menu backgrounds
 * load the wreck's mid LOD so the launch stage stays cheap. */
import * as THREE from 'three';
import {loadGLTF} from './glb.js';
import {levelIndexForDistance, watchLodQuality} from './model_lod.js';

const cache = new Map();

// Distances in metres from the camera: high detail first, then mid, then far.
// The castle mesh is already quantized; a second simplify pass does not get it under the file cap,
// so a dive that can see it still fetches korean_castle.glb and nothing else.
const SCENE_LODS = {
  'models/wreck_chenjiao.glb': [0, 40, 100],
};
const WRECK_BASE = 'models/wreck_chenjiao.glb';
const MENU_MID_LOD = new Set([WRECK_BASE]);
const WRECK_LOD_DISTANCES = SCENE_LODS[WRECK_BASE];

function lodUrls(base) {
  if (!base.endsWith('.glb')) return [base];
  const stem = base.slice(0, -4);
  return [`${stem}.glb`, `${stem}_lod1.glb`, `${stem}_lod2.glb`];
}

function wreckLodUrls(base = WRECK_BASE) {
  return lodUrls(base);
}

function loadCached(url) {
  if (!cache.has(url)) {
    cache.set(url, loadGLTF(url).catch((error) => {
      cache.delete(url);
      console.warn('model', url, error?.message || error);
      return null;
    }));
  }
  return cache.get(url);
}

function markMeshes(root) {
  root.traverse((object) => {
    if (!object.isMesh) return;
    object.userData.paintable = true;
    object.castShadow = false;
    object.receiveShadow = true;
    object.frustumCulled = true;
  });
}

function holderFor(ob, worldGroup, mapPosition) {
  const holder = new THREE.Group();
  const angle = ob.heading_deg * Math.PI / 180;
  mapPosition(ob.origin, holder.position);
  holder.rotation.y = Math.atan2(-Math.cos(angle), -Math.sin(angle));
  worldGroup.add(holder);
  return holder;
}

function placeOne(holder, url, worldGroup, stillCurrent, onPlaced) {
  loadCached(url).then((gltf) => {
    if (stillCurrent && !stillCurrent()) {
      holder.removeFromParent();
      return;
    }
    if (!gltf || holder.parent !== worldGroup) return;
    const model = gltf.scene.clone(true);
    markMeshes(model);
    holder.add(model);
    onPlaced?.();
  });
  return holder;
}

// Fetch the LOD the camera is on. The renderer calls LOD.update(camera) every frame for an auto-updating LOD,
// even an empty one; onBeforeRender only runs for drawable objects, so an empty LOD never chose a level there.
function placeProgressive(holder, urls, distances, worldGroup) {
  const lod = new THREE.LOD();
  lod.name = 'SceneModelLOD';
  lod.frustumCulled = false;
  holder.add(lod);
  const have = new Array(urls.length).fill(false);
  const pending = new Set();
  const probe = new THREE.Vector3();
  const table = distances.map(function level(distance) {
    return {distance};
  });

  function addLevel(index, gltf) {
    if (!gltf || holder.parent !== worldGroup || have[index]) return;
    const model = gltf.scene.clone(true);
    markMeshes(model);
    model.userData.lodBaseDistance = distances[index];
    lod.addLevel(model, distances[index]);
    have[index] = true;
    watchLodQuality(lod);
  }

  function request(index) {
    if (index == null || have[index] || pending.has(index)) return;
    pending.add(index);
    loadCached(urls[index]).then(function loaded(gltf) {
      pending.delete(index);
      addLevel(index, gltf);
    });
  }

  const switchLevel = lod.update.bind(lod);
  lod.update = function chooseLevel(camera) {
    lod.getWorldPosition(probe);
    request(levelIndexForDistance(table, camera.position.distanceTo(probe)));
    switchLevel(camera);
  };
  return lod;
}

/** Menu / background: farthest authored LOD (cheap), unless the model is a large wreck or castle —
 * then use the mid LOD so the site card still reads as a hull inside the menu fog.
 * `stillCurrent` (optional) aborts a stale async load when the menu has already switched scenes.
 * `onPlaced` invalidates a still frame only after the model joins the current scene. */
export function placeSceneModelLow(ob, worldGroup, mapPosition, stillCurrent = null, onPlaced = null) {
  const holder = holderFor(ob, worldGroup, mapPosition);
  let url = ob.model;
  if (MENU_MID_LOD.has(ob.model)) {
    url = lodUrls(ob.model)[1] || lodUrls(ob.model).at(-1);
  }
  placeOne(holder, url, worldGroup, stillCurrent, onPlaced);
  return holder;
}

export function placeSceneModel(ob, worldGroup, mapPosition, _detail = 'medium') {
  // `_detail` kept for call-site compatibility; wreck LODs switch by camera distance.
  const holder = holderFor(ob, worldGroup, mapPosition);
  const distances = SCENE_LODS[ob.model];
  if (!distances) {
    placeOne(holder, ob.model, worldGroup, null);
    return holder;
  }
  placeProgressive(holder, lodUrls(ob.model), distances, worldGroup);
  return holder;
}

export {WRECK_LOD_DISTANCES, wreckLodUrls};
