// The dive boat uses the actual crew meshes at both distances. Near the deck it loads
// the detailed characters; beyond 12 m it uses skinned, one-material silhouette LODs
// derived from those characters. The same storyboard and actions drive both levels.
import * as THREE from 'three';
import {Humanoid} from '../humanoid.js';
import {actionPose} from './actions.js';
import {crewById} from './roster.js';
import {createCrewRadio} from './props.js';
import {loadCrewMember, spawnCrew} from './stage.js';

const NEAR_DISTANCE = 10;
const FAR_DISTANCE = 12;
const worldPosition = new THREE.Vector3();
const lowLibraries = new Map();
const nearLibraries = new Map();

function loadLow(id) {
  if (!lowLibraries.has(id)) {
    const request = Humanoid.load(`models/crew/${id}_lod2.glb`);
    lowLibraries.set(id, request);
    request.catch(function forgetFailedLod() {
      lowLibraries.delete(id);
    });
  }
  return lowLibraries.get(id);
}

// Geometry belongs to these libraries, not to the per-world actor clones. Reusing
// it also prevents a world rebuild from leaving a new set of GPU buffers behind.
function loadNear(id) {
  if (!nearLibraries.has(id)) {
    const request = loadCrewMember(id);
    nearLibraries.set(id, request);
    request.catch(function forgetFailedNear() {
      nearLibraries.delete(id);
    });
  }
  return nearLibraries.get(id);
}

function placeHuman(human, member, deck, parent) {
  human.root.position.set(member.at[0], deck.deckY + member.at[1], deck.sternZ + member.at[2]);
  human.root.rotation.y = member.yaw;
  human.play('Idle');
  parent.add(human.root);
  human.update(0, actionPose(member.action, 0, human.height).pose);
}

function disposeHuman(human) {
  human?.dispose();
}

export class DistanceCrew {
  constructor(parent, shot, deck, worker) {
    this.group = new THREE.Group();
    this.group.name = 'crew-distance';
    parent.add(this.group);
    this.alive = true;
    this.members = shot.cast.map(function createMember(member) {
      return {member, person: crewById(member.id), low: null, near: null, loading: false, detailed: false};
    });
    this.deck = deck;
    const owner = this;
    this.ready = Promise.all(this.members.map(async function loadLowMember(entry) {
      const lib = await loadLow(entry.member.id);
      if (!owner.alive) return;
      lib.animations = worker?.animations || [];
      entry.low = spawnCrew(lib, entry.person);
      placeHuman(entry.low, entry.member, deck, owner.group);
    }));
    // A failed asset stays observable to diagnostics without an unhandled rejection.
    this.ready.catch(function recordLoadFailure(error) {
      owner.group.userData.loadError = String(error);
    });
    this.elapsed = 0;
  }

  async loadDetailed(entry) {
    if (entry.loading || entry.near || entry.failed) return;
    entry.loading = true;
    try {
      const lib = await loadNear(entry.member.id);
      if (!this.alive) return;
      entry.near = spawnCrew(lib, entry.person);
      placeHuman(entry.near, entry.member, this.deck, this.group);
      entry.near.root.visible = false;
      if (entry.member.action === 'radio') entry.radio = createCrewRadio(entry.near);
    } catch (error) {
      entry.failed = true;
      this.group.userData.loadError = String(error);
    } finally {
      entry.loading = false;
    }
  }

  update(dt, time, camera, visible) {
    this.group.visible = visible;
    if (!visible) return;
    this.elapsed += dt;
    const lowStep = this.elapsed >= 0.1;
    for (const entry of this.members) {
      if (!entry.low) continue;
      entry.low.root.getWorldPosition(worldPosition);
      worldPosition.y += entry.person.height * 0.5;
      const distance = camera ? camera.position.distanceTo(worldPosition) : 0;
      const wantsDetail = distance < (entry.detailed ? FAR_DISTANCE : NEAR_DISTANCE);
      if (wantsDetail && !entry.near) this.loadDetailed(entry);
      entry.detailed = wantsDetail && !!entry.near;
      entry.low.root.visible = !entry.detailed;
      if (entry.near) entry.near.root.visible = entry.detailed;
      const posed = actionPose(entry.member.action, time, entry.person.height);
      if (entry.detailed) {
        entry.near.update(dt, posed.pose);
        entry.radio?.update();
      }
      else if (lowStep) entry.low.update(this.elapsed, posed.pose);
    }
    if (lowStep) this.elapsed = 0;
  }

  dispose() {
    this.alive = false;
    for (const entry of this.members) {
      entry.radio?.dispose();
      disposeHuman(entry.low);
      disposeHuman(entry.near);
    }
    this.group.removeFromParent();
  }
}
