// The dry run from the drum, through the fairlead and over the transom to the
// solver's first node. The wet run and any severed tips remain separate.
import * as THREE from 'three';
import {Cable} from '../cable.js';
import {CABLE_TUBE_ROUGHNESS, CABLE_TUBE_SHADE, tensionColor, warnLoad} from './tension.js';

export function createDeckLead(boat) {
  const {exit, fairlead, transomY, sternZ} = boat.userData;
  const material = new THREE.MeshStandardMaterial({roughness: CABLE_TUBE_ROUGHNESS});
  // 60 rings per span set is divisible by the 3, 4, 5 or 6 spans used with optional grips and fairlead.
  const lead = new Cable(material, {segments: 60, radial: 6, fadeNearCamera: true});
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
  function update(tether, tender) {
    const node = tether?.nodes?.[0];
    if (!node || tether.nodes.length < 2) return lead.hide();
    const grip = tender?.b;
    const path = grip?.MiddleHandR && grip.MiddleHandL ? held : points;
    let changed = !lead.mesh.visible || lead.curve.points !== path;
    if (path === held) {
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
    if (changed) lead.update(path);
    tensionColor(tether.tension_spool || 0, material.color, warnLoad(tether)).multiplyScalar(CABLE_TUBE_SHADE);
  }
  function dispose() {
    lead.mesh.removeFromParent();
    lead.dispose();
    material.dispose();
  }
  return {update, dispose};
}
