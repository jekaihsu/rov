// The support work boat follows the same host snapshot as the underwater line. Old recordings without
// vessel telemetry retain the launch placement and gentle motion. The intro brings its own staged boat.
// The four deck crew from crew/shots.json ("deck-hold") use skinned silhouette LODs and the full rigs only
// for a camera on the deck at medium quality or above (crew/distance.js). Both levels come from the
// same authored meshes and actions. The host resolves collisions with the moving hull and running gear.
//
//   const station = new SpoolStation(scene, loadIntroAssets, renderer);   // renderer optional: pre-uploads maps
//   station.build(world, startNed);          // after every world (re)build
//   each frame: station.update(dt, introBoatShown, camera, sampledState)
//   station.labelPosition(world)             // where the "spool" label sits: the boat's stern
import * as THREE from 'three';
import {deinterleaveGeometry, mergeGeometries} from 'three/addons/utils/BufferGeometryUtils.js';
import {assetTextureTier, renderQualityState} from './render_quality.js';
import {Humanoid} from './humanoid.js';
import {releaseLodQuality} from './model_lod.js';
import {shotById} from './crew/stage.js';
import {actionPose} from './crew/actions.js';
import {DistanceCrew, crewDetailAllowed} from './crew/distance.js';
import {placeWorkBoat} from './deploy_intro.js';
import {launchesFromBoat} from './surface_set.js';
import {hiddenByWater, localBoundingSphere} from './water_cull.js';
import {validVesselPose} from './state_buffer.js';
import {createDeckLead} from './tether/deck_lead.js';
import {stowLiftPendant} from './launch_rig.js';

const LABEL_LIFT = 1.2;

// The station shares source assets with the deck intro. Keep a smaller texture set
// for a vessel seen through water or at a distance. Never mutate the intro's materials.
const stationMaterials = new WeakMap();
const stationMaps = new WeakMap();

function stationMap(source, renderer) {
  if (stationMaps.has(source)) return stationMaps.get(source);
  const image = source.image;
  const scale = 128 / Math.max(image?.width || 0, image?.height || 0);
  if (scale >= 1) return source;
  const canvas = document.createElement('canvas');
  canvas.width = Math.max(1, Math.round(image.width * scale));
  canvas.height = Math.max(1, Math.round(image.height * scale));
  canvas.getContext('2d').drawImage(image, 0, 0, canvas.width, canvas.height);
  const map = source.clone();
  map.source = new THREE.Source(canvas);
  map.needsUpdate = true;
  // Upload once so a world rebuild does not stall on the first frame that shows the boat.
  renderer?.initTexture(map);
  stationMaps.set(source, map);
  return map;
}

function stationMaterial(source, renderer) {
  if (stationMaterials.has(source)) return stationMaterials.get(source);
  const material = source.clone();
  // Three copies userData but not onBeforeCompile. The clone needs its own water shader.
  delete material.userData.waterLighting;
  for (const key of Object.keys(material)) {
    if (material[key]?.isTexture) material[key] = stationMap(material[key], renderer);
  }
  stationMaterials.set(source, material);
  return material;
}

// Packed models keep positions and normals in small integers. Those overflow when a part is moved to its place
// metres away on the boat, so parts that are joined get floats first.
function widenAttributes(geometry) {
  for (const [name, packed] of Object.entries(geometry.attributes)) {
    const wide = new THREE.BufferAttribute(new Float32Array(packed.count * packed.itemSize), packed.itemSize);
    for (let i = 0; i < packed.count; i++) {
      for (let axis = 0; axis < packed.itemSize; axis++) wide.setComponent(i, axis, packed.getComponent(i, axis));
    }
    geometry.setAttribute(name, wide);
  }
}

// The farthest authored LOD has static fittings sharing finishes. Batch each finish
// in level-local space so the chase camera can show the complete deck at one draw per finish.
function batchFarDeck(level) {
  level.updateWorldMatrix(true, true);
  const inverse = level.matrixWorld.clone().invert();
  const groups = new Map();
  level.traverse(mesh => {
    if (!mesh.isMesh || Array.isArray(mesh.material)) return;
    if (!groups.has(mesh.material)) groups.set(mesh.material, []);
    groups.get(mesh.material).push(mesh);
  });
  const batches = [];
  for (const [material, meshes] of groups) {
    if (meshes.length < 2) continue;
    const parts = meshes.map(function deckPart(mesh) {
      const geometry = mesh.geometry.clone();
      deinterleaveGeometry(geometry);
      widenAttributes(geometry);
      return geometry.applyMatrix4(new THREE.Matrix4().multiplyMatrices(inverse, mesh.matrixWorld));
    });
    const merged = mergeGeometries(parts);
    for (const part of parts) part.dispose();
    if (!merged) continue;
    const batch = new THREE.Mesh(merged, material);
    batch.castShadow = true;
    batch.receiveShadow = true;
    for (const mesh of meshes) mesh.removeFromParent();
    level.add(batch);
    batches.push(merged);
  }
  return batches;
}

export class SpoolStation {
  constructor(scene, loadAssets, renderer = null) {
    this.renderer = renderer;
    this.scene = scene;
    this.loadAssets = loadAssets;
    this.boat = null;
    this.crew = null;
    this.people = [];
    this.sphere = null;
    this.generation = 0;
    this.t = 0;
  }

  /** (Re)places the boat for a world; the boat model loads once and is shared with the intro's assets. */
  async build(world, start) {
    this.clear();
    const generation = ++this.generation;
    // An indoor pool is worked from its edge, not from a boat.
    if (!launchesFromBoat(world)) return;
    const assets = await this.loadAssets().catch(() => ({}));
    if (generation !== this.generation) return;
    const boat = placeWorkBoat(assets, world.spool, start);
    boat.name = 'spool-station-boat';
    this.launchPosition = boat.position.clone();
    this.launchRotation = boat.rotation.clone();
    const ud = boat.userData;
    const held = shotById(assets.shots, 'deck-hold');
    if (held) {
      const renderer = this.renderer;
      this.distanceCrew = new DistanceCrew(boat, held, ud, assets.human, {
        allowDetail: function detailTier() {
          return crewDetailAllowed(renderer && renderQualityState(renderer));
        },
      });
    } else if (assets.human) {
      this.crew = new Humanoid(assets.human, {shirt: 0x2b3f55, pants: 0x2a2f36, vest: 0xff6a13, helmet: 0xf4f4ef});
      this.crew.root.position.set(-0.62, ud.deckY, ud.sternZ + 1.1);
      this.crew.root.rotation.y = Math.PI * 0.85;
      this.crew.play('Idle', {at: 0.7});
      boat.add(this.crew.root);
    }
    if (assetTextureTier() === 'standard') {
      // The deployed boat is background scenery for chase cameras. Reserve close
      // detail for the transom underwater, where its propellers are inspection landmarks.
      const levels = ud.lod?.levels;
      if (levels?.length === 3) {
        this.detailLevels = levels;
        this.closeDistances = [levels[1].distance, levels[2].distance];
        levels[1].distance = 2;
        levels[2].distance = 4;
        this.batches = batchFarDeck(levels[2].object);
      }
      const renderer = this.renderer;
      boat.traverse(function reduceStationMaterial(mesh) {
        if (!mesh.isMesh) return;
        mesh.material = Array.isArray(mesh.material)
          ? mesh.material.map(material => stationMaterial(material, renderer))
          : stationMaterial(mesh.material, renderer);
      });
    }
    this.boat = boat;
    // The water surface occludes deck fittings from below. Cache bounds while the boat
    // is level, leaving a margin for the roll, pitch and heave applied in update().
    boat.updateMatrixWorld(true);
    const deckMeshes = [];
    const bounds = new THREE.Box3();
    boat.traverse(function collect(mesh) {
      if (!mesh.isMesh || !mesh.visible || mesh.isSkinnedMesh) return;
      if (!mesh.geometry.boundingBox) mesh.geometry.computeBoundingBox();
      bounds.copy(mesh.geometry.boundingBox).applyMatrix4(mesh.matrixWorld);
      if (bounds.min.y > 0.4) deckMeshes.push(mesh);
    });
    this.deckMeshes = deckMeshes;
    this.submerged = false;
    this.sphere = localBoundingSphere(boat);
    this.scene.add(boat);
  }

  /**
   * introBoat: the deployment intro's own boat is in the scene, so this one stays hidden. camera (optional): the
   * boat is skipped, crew animation included, while the water between it and the camera hides it (water_cull.js).
   */
  update(dt, introBoat, camera = null, state = null) {
    if (!this.boat) return;
    const vessel = state?.vessel;
    const driven = validVesselPose(vessel);
    if (driven) {
      const [north, east, down] = vessel.pos;
      const [w, x, y, z] = vessel.q;
      this.boat.position.set(-east, -down, north);
      this.boat.quaternion.set(-y, -z, x, w).normalize();
      if (!this.deckLead) {
        this.deckLead = createDeckLead(this.boat);
        this.pendant = stowLiftPendant(this.boat);
      }
    } else if (this.deckLead) {
      this.clearRig();
      this.boat.position.copy(this.launchPosition);
      this.boat.rotation.copy(this.launchRotation);
    }
    // Culling and the stern label need the new transform even while the boat is hidden.
    this.boat.updateWorldMatrix(true, false);
    const hidden = introBoat || (!!camera && hiddenByWater(this.boat, this.sphere, camera, this.scene));
    this.boat.visible = !hidden;
    if (hidden) {
      this.distanceCrew?.update(0, this.t, camera, false);
      this.deckLead?.update(state.tether);
      return;
    }
    const submerged = !!camera && camera.position.y < -0.5;
    if (this.pendant) this.pendant.visible = !submerged;
    if (submerged !== this.submerged) {
      if (this.detailLevels) {
        this.detailLevels[1].distance = submerged ? this.closeDistances[0] : 2;
        this.detailLevels[2].distance = submerged ? this.closeDistances[1] : 4;
      }
      for (const mesh of this.deckMeshes) mesh.visible = !submerged;
      if (this.crew) this.crew.root.visible = !submerged;
      this.submerged = submerged;
    }
    this.t += dt;
    if (!driven) {
      this.boat.rotation.z = Math.sin(this.t * 0.9) * 0.018;
      this.boat.rotation.x = Math.sin(this.t * 0.7 + 1) * 0.012;
      this.boat.position.y = Math.sin(this.t * 0.8) * 0.05;
    }
    // A paused or frozen feed holds the gloves and the lead along with the hull.
    const time = driven && Number.isFinite(state.t) ? state.t : this.t;
    const step = driven && (state.paused || time === this.crewTime) ? 0 : dt;
    this.crewTime = time;
    if (!submerged && this.crew) this.crew.update(step, driven ? actionPose('cable', time).pose : undefined);
    this.distanceCrew?.update(step, time, camera, !submerged);
    this.deckLead?.update(state.tether, submerged ? null : this.distanceCrew?.cableTender || this.crew);
  }

  /** The spool label: on the boat's stern above the winch when the boat is shown, else over the spool point. */
  labelPosition(world) {
    if (this.boat) {
      const ud = this.boat.userData;
      return this.boat.localToWorld(new THREE.Vector3(0, ud.deckY + LABEL_LIFT, ud.sternZ + 0.5));
    }
    const s = world.spool;
    return new THREE.Vector3(-s[1], -s[2], s[0]).add(new THREE.Vector3(0, LABEL_LIFT, 0));
  }

  clearRig() {
    this.deckLead?.dispose();
    this.deckLead = null;
    this.pendant?.removeFromParent();
    this.pendant?.geometry.dispose();
    this.pendant?.material.dispose();
    this.pendant = null;
  }

  clear() {
    this.clearRig();
    this.crewTime = null;
    this.distanceCrew?.dispose();
    this.distanceCrew = null;
    this.deckMeshes = [];
    this.detailLevels = null;
    for (const geometry of this.batches || []) geometry.dispose();
    this.batches = [];
    this.generation++;
    if (this.boat) {
      releaseLodQuality(this.boat);
      this.scene.remove(this.boat);
    }
    this.boat = null;
    this.crew = null;
    this.people = [];
  }
}
