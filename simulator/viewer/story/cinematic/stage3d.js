// 3D stage for storyboard films. One WebGL renderer draws the game's own sets with the dive's sky, sea, sun,
// underwater optics and the cutscene look (light shafts, caustics, vignette held on by cutscene_look.js while the
// film plays). Each shot picks a set and a keyed camera; the picture is deterministic in film time, so the
// review capture tool and the player draw the same frames.
//
//   const stage = await createFilmStage(board, {quality});
//   const canvas = stage.render(shot, shotTime, filmTime);   // WebGL canvas, read it in the same task
//   stage.dispose();
import * as THREE from 'three';
import {createDaylight} from '../../fx/daylight.js';
import {installUnderwaterPipeline} from '../../fx/pipeline.js';
import {applyUnderwaterLighting} from '../../underwater_lighting.js';
import {configureRenderQuality} from '../../render_quality.js';
import {DeployIntro} from '../../deploy_intro.js';
import {interpolateScalar, interpolateVector} from '../../trailer/camera_path.js';
import {buildSet} from './sets.js';
import {loadCrewMember} from '../../crew/stage.js';

// Film-only skies, passed to this renderer's daylight rig; the game's own presets are untouched.
export const FILM_SKIES = Object.freeze({
  morning: Object.freeze({
    sunElevationDeg: 15,
    sunColour: Object.freeze([1.0, 0.8, 0.58]),
    sun: 5.0,
    skyLight: Object.freeze([0.5, 0.64, 0.92]),
    groundLight: Object.freeze([0.1, 0.09, 0.075]),
    zenith: Object.freeze([0.05, 0.17, 0.62]),
    horizon: Object.freeze([0.46, 0.56, 0.82]),
    overcast: 0,
    cloudCover: 0.46,
    cloudLit: Object.freeze([1.2, 1.06, 0.92]),
    cloudShade: Object.freeze([0.42, 0.47, 0.6]),
    hazeDistance: 3000,
    glint: 1.3,
    exposure: 1,
  }),
});

const BASE = new URL('../../', import.meta.url).href;

async function loadWorlds(keys) {
  const response = await fetch(BASE + 'scene_previews.json');
  if (!response.ok) throw new Error('Missing scene_previews.json');
  const scenes = await response.json();
  const worlds = {};
  for (const scene of scenes) {
    if (keys.has(scene.key)) worlds[scene.key] = scene.world;
  }
  return worlds;
}

// The named deck cast the films ask for (crew/roster.js ids), loaded once each; a missing file falls back to the
// generic worker in sets.js.
async function loadCast(specs) {
  const ids = new Set();
  for (const spec of Object.values(specs)) {
    for (const actor of spec.actors || []) {
      for (const {id, rig} of actor.crew || []) {
        if (id || rig) ids.add(id || rig);
      }
    }
  }
  const cast = {};
  for (const id of ids) {
    try {
      cast[id] = await loadCrewMember(id, BASE + 'models/');
    } catch (error) {
      console.warn('[cinematic] crew member unavailable', id, error);
    }
  }
  return cast;
}

function sceneDetail(quality) {
  if (['performance', 'low'].includes(quality)) return 'low';
  if (['high', 'ultra'].includes(quality)) return 'high';
  return 'medium';
}

export async function createFilmStage(board, {quality = 'medium', width = 1600, height = 900} = {}) {
  const renderer = new THREE.WebGLRenderer({antialias: false, powerPreference: 'high-performance'});
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  configureRenderQuality(renderer, quality);
  renderer.setPixelRatio(['performance', 'low'].includes(quality) ? 0.75 : 1);
  renderer.setSize(width, height, false);
  const scene = new THREE.Scene();
  scene.background = new THREE.Color('#0a2a38');
  scene.fog = new THREE.Fog(0x0a2a38, 0.3, 30);
  const camera = new THREE.PerspectiveCamera(40, width / height, 0.05, 6000);
  const daylight = createDaylight(scene, {base: BASE + 'models/', presets: FILM_SKIES});
  const specs = board.sets || {};
  const worlds = await loadWorlds(new Set(Object.values(specs).map(spec => spec.world)));
  const needsBoat = Object.values(specs).some(spec => (spec.actors || []).some(actor => actor.kind === 'workBoat'));
  const assets = needsBoat ? await DeployIntro.loadAssets(BASE + 'models/') : {};
  assets.crew = await loadCast(specs);
  const detail = sceneDetail(quality);
  const sets = {};
  const direct = renderer.render.bind(renderer);
  for (const [id, spec] of Object.entries(specs)) {
    if (spec.insert === 'repairSample') {
      const {buildRepairInsert} = await import('./shear_set.js');
      sets[id] = await buildRepairInsert(detail);
      continue;
    }
    sets[id] = await buildSet(spec, {worlds, detail, assets, lod: detail === 'high' ? 0 : 1});
  }
  let current = null;
  let previous = null;
  // The film's optics pipeline (none in low modes); the game's own stays the page's debug handle afterwards.
  let pipeline = null;
  const gameOptics = globalThis.__underwaterOptics;
  const target = new THREE.Vector3();

  function enter(set) {
    if (current === set) return;
    if (current) scene.remove(current.root);
    current = set;
    scene.add(set.root);
    previous = null;
  }

  function aim(shot, t) {
    const path = shot.camera.path;
    camera.position.fromArray(interpolateVector(path, 'position', t));
    target.fromArray(interpolateVector(path, 'target', t) || [0, 0, 0]);
    camera.lookAt(target);
    camera.fov = interpolateScalar(path, 'fov', t, shot.camera.fov || 40);
    camera.updateProjectionMatrix();
  }

  // Under water the fog carries the site's visibility (the optics read it); above water the daylight rig owns it.
  function water(set) {
    const visibility = set.spec.visibility || set.world.scenario?.visibility_m || 12;
    scene.userData.waterType = set.spec.waterType || set.world.scenario?.water_type;
    scene.userData.waterVisibility = visibility;
    if (camera.position.y < 0) {
      scene.fog.near = 0.3;
      scene.fog.far = visibility * 1.35;
    }
  }

  function render(shot, shotTime, filmTime) {
    const set = sets[shot.set];
    if (!set) throw new Error('Unknown film set: ' + shot.set);
    aim(shot, shotTime);
    if (set.draw) {
      previous = null;
      return set.draw(shotTime, camera, renderer, direct);
    }
    enter(set);
    const dt = previous === null ? 0 : Math.max(0, Math.min(0.1, filmTime - previous));
    previous = filmTime;
    set.update(filmTime, dt, camera);
    water(set);
    daylight.update({camera, world: set.world, dt, renderer, sky: set.spec.sky});
    pipeline = installUnderwaterPipeline(renderer) || pipeline;
    applyUnderwaterLighting(scene, set.state, renderer);
    renderer.render(scene, camera);
    return renderer.domElement;
  }

  // Stills rendered once before the film starts (the log-book photo), as 2D canvases.
  function snapshot(spec, width = 600, height = 400) {
    const shot = {set: spec.set, camera: {fov: spec.fov, path: [{t: 0, position: spec.position, target: spec.target}]}};
    for (let frame = 0; frame < 12; frame++) render(shot, 0, frame * 0.05);
    const still = document.createElement('canvas');
    still.width = width;
    still.height = height;
    const source = render(shot, 0, 0.6);
    const crop = source.height * width / height;
    still.getContext('2d').drawImage(source, (source.width - crop) / 2, 0, crop, source.height, 0, 0, width, height);
    previous = null;
    return still;
  }
  const images = {};
  for (const [id, spec] of Object.entries(board.snapshots || {})) images[id] = snapshot(spec);

  function dispose() {
    for (const set of Object.values(sets)) set.dispose();
    pipeline?.dispose();
    pipeline = null;
    if (gameOptics && !globalThis.__underwaterOptics) globalThis.__underwaterOptics = gameOptics;
    daylight.dispose();
    renderer.dispose();
    renderer.forceContextLoss();
  }

  return {render, dispose, images, renderer, scene, camera};
}
