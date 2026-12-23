// Distance LOD for the active render quality.
// The metres below are display distances (how far the camera is from the
// model), not vehicle performance parameters. auto, high and ultra keep the
// authored distances. medium and the performance modes pull the coarser levels
// closer so a smaller GPU draws less geometry. Source grade: estimated.

import { assetTextureTier, currentQualityMode, onQualityMode } from './render_quality.js';

export function lodDistanceScale(mode) {
  // 0.9 keeps the training X1's 2.2 m switch beyond the hangar and shop cameras (~1.95 m),
  // so medium still shows the same near mesh as the unscaled table. Chase (~2.7 m) stays on LOD1.
  if (mode === 'medium') return 0.9;
  if (mode === 'low' || mode === 'performance') return 0.45;
  return 1;
}

export function scaledLodDistance(metres, mode) {
  return metres * lodDistanceScale(mode);
}

/**
 * Index of the LOD that a camera at `distanceMetres` would select.
 * `levels[i].distance` is the authored switch distance (0 for the nearest).
 * The quality scale is applied the same way as bindLodQuality.
 */
export function levelIndexForDistance(levels, distanceMetres, mode = currentQualityMode()) {
  const scale = lodDistanceScale(mode);
  let index = 0;
  const distance = Number.isFinite(distanceMetres) ? distanceMetres : 0;
  for (let i = 0; i < levels.length; i += 1) {
    const gate = (levels[i].distance || 0) * scale;
    if (distance + 1e-4 >= gate) index = i;
  }
  return index;
}

/**
 * Metres that count as the nearest a camera can come to this LOD. `lod.userData.nearestCover` (optional) is the
 * distance its first level was chosen for: below high quality a closer camera gets no finer level than that one.
 */
export function nearestCover(lod, mode = currentQualityMode()) {
  return assetTextureTier(mode) === 'high' ? 0 : lod.userData.nearestCover || 0;
}

/** Rewrite a THREE.LOD's level distances from the authored metres stored on each object. */
export function bindLodQuality(lod, mode) {
  if (!lod || !lod.levels) return;
  const scale = lodDistanceScale(mode);
  const nearest = nearestCover(lod, mode);
  for (const level of lod.levels) {
    const object = level.object;
    if (object.userData.lodBaseDistance == null) {
      object.userData.lodBaseDistance = level.distance;
    }
    const metres = object.userData.lodBaseDistance * scale;
    // A LOD draws the last level that starts at or before the camera, so finer ones than the first level never show.
    level.distance = metres <= nearest ? 0 : metres;
  }
  lod.levels.sort((a, b) => a.object.userData.lodBaseDistance - b.object.userData.lodBaseDistance);
}

/**
 * Apply the current quality now, and again whenever the quality mode changes.
 * Returns the unsubscribe function. It is also stored on the LOD so disposal
 * can drop the listener; otherwise a removed model stays reachable forever.
 */
export function watchLodQuality(lod) {
  bindLodQuality(lod, currentQualityMode());
  if (lod.userData.releaseLodQuality) lod.userData.releaseLodQuality();
  const unsubscribe = onQualityMode((mode) => bindLodQuality(lod, mode));
  lod.userData.releaseLodQuality = unsubscribe;
  return unsubscribe;
}

/** Drop quality listeners stored on this object and its children. */
export function releaseLodQuality(root) {
  if (!root || !root.traverse) return;
  root.traverse((object) => {
    const release = object.userData && object.userData.releaseLodQuality;
    if (!release) return;
    release();
    object.userData.releaseLodQuality = null;
  });
}

// Falcon and the heavy configuration. Training X1 keeps its own 0 / 2.2 / 40 m table.
export const FALCON_LOD = Object.freeze([
  Object.freeze({ url: 'models/falcon.glb', distance: 0 }),
  Object.freeze({ url: 'models/falcon_lod1.glb', distance: 16 }),
  Object.freeze({ url: 'models/falcon_lod2.glb', distance: 40 }),
]);

export const HEAVY_LOD = Object.freeze([
  Object.freeze({ url: 'models/bluerov2_heavy.glb', distance: 0 }),
  Object.freeze({ url: 'models/bluerov2_heavy_lod1.glb', distance: 10 }),
  Object.freeze({ url: 'models/bluerov2_heavy_lod2.glb', distance: 28 }),
]);
