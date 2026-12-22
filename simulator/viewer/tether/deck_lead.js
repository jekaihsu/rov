// The dry run from the drum, through the fairlead and over the transom to the
// solver's first node, which it reaches in the direction of the wet run. The wet run and any severed tips remain
// separate.
import * as THREE from 'three';
import {Cable} from '../cable.js';
import {DrawnPath} from './drawn_path.js';
import {CABLE_TUBE_ROUGHNESS, CABLE_TUBE_SHADE, tensionColor, warnLoad} from './tension.js';

// The drum and above-water jacket share a daylight finish. Ease back to the matte, fouled tube
// within two metres of the stern, preserving the underwater view and the sea's own occlusion.
const DAYLIGHT_SHADE = .8;
export function sternJacket(color, point, spool, eyeHeight) {
  const near = 1 - THREE.MathUtils.smoothstep(point.distanceToSquared(spool), .25, 4);
  const surface = THREE.MathUtils.smoothstep(point.y, -.9, -.2);
  const above = THREE.MathUtils.smoothstep(eyeHeight, 0, .5);
  color.multiplyScalar(THREE.MathUtils.lerp(1, DAYLIGHT_SHADE / CABLE_TUBE_SHADE, near * surface * above));
}

export function createDeckLead(boat) {
  const {exit, fairlead, transomY, sternZ} = boat.userData;
  const material = new THREE.MeshStandardMaterial({roughness: CABLE_TUBE_ROUGHNESS});
  // DrawnPath puts a ring at each grip, at the fairlead and at the transom.
  const lead = new Cable(material, {segments: 60, radial: 6, fadeNearCamera: true});
  const path = new DrawnPath();
  lead.mesh.name = 'deck-tether';
  boat.add(lead.mesh);
  function local(node, target = new THREE.Vector3()) {
    return boat.worldToLocal(node.getWorldPosition(target));
  }
  const end = new THREE.Vector3();
  const points = [local(exit)];
  if (fairlead) points.push(local(fairlead));
  // Clear the top edge before turning down the outside of the transom.
  points.push(new THREE.Vector3(0, transomY + .05, sternZ + .08),
    new THREE.Vector3(0, transomY + .02, sternZ - .06), end);
  // From the starboard side the tender takes the line in the right hand and pays out with the left.
  const right = new THREE.Vector3(), left = new THREE.Vector3();
  const held = [...points.slice(0, -3), right, left, ...points.slice(-3)];
  const target = new THREE.Vector3();
  const wet = new THREE.Vector3();          // direction of the wet run at the stern, in the boat's frame
  const ahead = new THREE.Vector3();
  // Stand clear of the lead. Restore the storyboard placement on LOD changes and old replays.
  let actor = null;
  const home = new THREE.Vector3();
  let yaw = 0;
  function placeTender(root) {
    if (root === actor) return;
    if (actor) {
      actor.position.copy(home);
      actor.rotation.y = yaw;
    }
    actor = root;
    if (!actor) return;
    home.copy(actor.position);
    yaw = actor.rotation.y;
    actor.position.set(-.92, boat.userData.deckY, sternZ + .85);
    actor.rotation.y = 1.2;
  }
  function update(tether, tender) {
    const node = tether?.nodes?.[0];
    placeTender(tender?.root);
    if (!node || tether.nodes.length < 2) return lead.hide();
    const grip = tender?.b;
    const run = grip?.MiddleHandR && grip.MiddleHandL ? held : points;
    let changed = !lead.mesh.visible || path.points !== run;
    if (run === held) {
      local(grip.MiddleHandR, target);
      changed ||= right.distanceToSquared(target) > 1e-12;
      right.copy(target);
      local(grip.MiddleHandL, target);
      changed ||= left.distanceToSquared(target) > 1e-12;
      left.copy(target);
    }
    boat.worldToLocal(target.set(-node[1], -node[2], node[0]));
    changed ||= end.distanceToSquared(target) > 1e-12;
    end.copy(target);
    const next = tether.nodes[1];
    boat.worldToLocal(ahead.set(-next[1], -next[2], next[0])).sub(end).normalize();
    changed ||= wet.distanceToSquared(ahead) > 1e-8;
    wet.copy(ahead);
    if (changed) lead.follow(path.set(run, {pull: () => tether.tension_spool || 0, end: wet}));
    tensionColor(tether.tension_spool || 0, material.color, warnLoad(tether)).multiplyScalar(DAYLIGHT_SHADE);
  }
  function dispose() {
    placeTender(null);
    lead.mesh.removeFromParent();
    lead.dispose();
    material.dispose();
  }
  return {update, dispose};
}
