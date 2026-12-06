// Places named crew from a storyboard shot and keeps their faces out of close-up.
// Character files carry no textures of their own: every person samples the same worker finish maps
// and the shared 512² authored cloth normal, so four people do not multiply texture memory.
// Clips are the worker file's, retargeted
// by bone name (cad/build_crew_characters.py strips animation tracks out of the character files).

import * as THREE from 'three';
import {Humanoid} from '../humanoid.js';
import {actionPose} from './actions.js';
import {createCrewRadio} from './props.js';
import {ROSTER, crewById} from './roster.js';
import {avoidFaceCloseup, validateCrewStoryboard} from './storyboard.js';

const headPoint = new THREE.Vector3();
const clothNormals = new Map();
const workerLibraries = new Map();

function loadWorker(base) {
  const url = `${base}worker.glb`;
  if (!workerLibraries.has(url)) {
    const loading = Humanoid.load(url);
    workerLibraries.set(url, loading);
    loading.catch(function retryWorkerAfterFailure() {
      workerLibraries.delete(url);
    });
  }
  return workerLibraries.get(url);
}

async function clothNormal(base) {
  const url = `${base}crew/cloth-normal.png`;
  if (!clothNormals.has(url)) {
    const loading = new THREE.TextureLoader().loadAsync(url).then(function prepare(texture) {
      texture.flipY = false;
      texture.wrapS = THREE.RepeatWrapping;
      texture.wrapT = THREE.RepeatWrapping;
      texture.colorSpace = THREE.NoColorSpace;
      return texture;
    });
    clothNormals.set(url, loading);
    loading.catch(function retryClothAfterFailure() {
      clothNormals.delete(url);
    });
  }
  return clothNormals.get(url);
}

function applyClothNormal(lib, normal) {
  lib.scene.traverse(function cloth(node) {
    if (!node.isMesh) return;
    for (const material of materialList(node)) {
      if (!/^(Shirt|Pants|Vest|Gloves)$/.test(material.name)) continue;
      material.normalMap = normal;
      material.normalScale.set(0.22, 0.22);
      material.needsUpdate = true;
    }
  });
}

function materialList(mesh) {
  return Array.isArray(mesh.material) ? mesh.material : [mesh.material];
}

/** Copy the dressed worker's maps onto a character library so the weave is shared, not re-uploaded. */
export function shareCrewMaps(sourceLib, targetLib) {
  const named = new Map();
  sourceLib.scene.traverse((node) => {
    if (!node.isMesh) return;
    for (const material of materialList(node)) named.set(material.name, material);
  });
  const shirt = named.get('Shirt');
  targetLib.scene.traverse((node) => {
    if (!node.isMesh) return;
    for (const material of materialList(node)) {
      const source = named.get(material.name) || (material.name === 'Pants' ? shirt : null);
      if (!source) continue;
      if (source.map) material.map = source.map;
      if (source.normalMap) material.normalMap = source.normalMap;
      if (source.roughnessMap) {
        material.roughnessMap = source.roughnessMap;
        material.roughness = source.roughness;
      }
      if (source.metalnessMap) {
        material.metalnessMap = source.metalnessMap;
        material.metalness = source.metalness;
      }
      material.needsUpdate = true;
    }
  });
}

/** One named person, sharing the worker's maps and clips. Used where the full cast would be wasted. */
export async function loadCrewMember(id, base = 'models/') {
  const person = crewById(id);
  if (!person) return null;
  const worker = await loadWorker(base);
  const lib = await Humanoid.load(`${base}${person.file}`);
  shareCrewMaps(worker, lib);
  applyClothNormal(lib, await clothNormal(base));
  lib.animations = worker.animations;
  lib.character = person;
  return lib;
}

/** Worker rig plus every character. A missing character file is omitted; the worker is required. */
export async function loadCrewLibs(base = 'models/') {
  const worker = await loadWorker(base);
  const loaded = await Promise.all(ROSTER.map(async (person) => {
    try {
      const lib = await Humanoid.load(`${base}${person.file}`);
      shareCrewMaps(worker, lib);
      applyClothNormal(lib, await clothNormal(base));
      lib.animations = worker.animations;
      lib.character = person;
      return [person.id, lib];
    } catch (error) {
      return [person.id, null];
    }
  }));
  return {worker, crew: Object.fromEntries(loaded)};
}

export async function loadCrewShots() {
  const response = await fetch(new URL('./shots.json', import.meta.url));
  if (!response.ok) throw new Error(`crew shots ${response.status}`);
  return validateCrewStoryboard(await response.json(), 'crew/shots.json');
}

export function shotById(shots, id) {
  return (shots || []).find((shot) => shot.id === id) || null;
}

/**
 * Spawn one character. `showVest` / `showHelmet` default on for deck work; the console picture
 * passes false so the pilot under cover is not wearing a hard hat into the chair.
 */
export function spawnCrew(lib, person, {showVest = true, showHelmet = true} = {}) {
  return new Humanoid(lib, {
    height: person.height,
    showVest,
    showHelmet,
    animations: lib.animations,
  });
}

/**
 * Add the shot's cast to `parent` (the boat). `deck` is `{deckY, sternZ}`: `at` is
 * [port metres, metres above the deck, metres forward of the transom].
 */
export function placeShot(parent, libs, shot, deck) {
  const people = [];
  for (const member of shot.cast) {
    const person = crewById(member.id);
    const lib = libs?.[member.id];
    if (!person || !lib) continue;
    const human = spawnCrew(lib, person);
    human.root.position.set(member.at[0], deck.deckY + member.at[1], deck.sternZ + member.at[2]);
    human.root.rotation.y = member.yaw;
    human.play('Idle');
    parent.add(human.root);
    const radio = member.action === 'radio' ? createCrewRadio(human) : null;
    people.push({id: member.id, action: member.action, clip: 'Idle', human, radio});
  }
  return people;
}

/** Advance everyone except ids in `skip` (the launch drives those hands itself). */
export function updateCast(people, time, dt, skip = null) {
  for (const member of people) {
    if (skip && skip.has(member.id)) continue;
    const posed = actionPose(member.action, time, member.human.height);
    if (member.clip !== posed.clip) {
      member.human.play(posed.clip, {fade: 0.25});
      member.clip = posed.clip;
    }
    member.human.update(dt, posed.pose);
    member.radio?.update();
  }
}

export function crewHeadPoints(people) {
  const heads = [];
  for (const member of people) {
    const bone = member.human?.b?.Head;
    if (!bone) continue;
    bone.getWorldPosition(headPoint);
    heads.push([headPoint.x, headPoint.y, headPoint.z]);
  }
  return heads;
}

/** Pull `camera` back when a head would fill the frame. `look` is the world point it is aimed at. */
export function guardCrewCamera(camera, look, people) {
  const heads = crewHeadPoints(people);
  if (!heads.length || !look) return false;
  const next = avoidFaceCloseup(
    [camera.position.x, camera.position.y, camera.position.z],
    [look.x, look.y, look.z],
    heads,
    camera.fov || 46,
  );
  if (!next.moved) return false;
  camera.position.set(next.position[0], next.position[1], next.position[2]);
  camera.lookAt(look.x, look.y, look.z);
  return true;
}
