// The wet cable of the pilot's own vehicle: a thin line on every frame, so it stays readable at any distance, and the
// tube at the rate its quality tier allows. Both follow one path (drawn_path.js), so they never part.
import * as THREE from 'three';
import {setCableBlend} from '../state_buffer.js';
import {sternJacket} from './deck_lead.js';
import {DrawnPath} from './drawn_path.js';
import {blendNodes} from './node_blend.js';
import {cableTensionColor} from './snag_focus.js';
import {SurfaceLift} from './surface_lift.js';

const TRACE = 256;              // points of the thin line; every node gets one

setCableBlend(blendNodes);

/** line: THREE.Line with position and colour buffers. gate: createCableTubeGate(...) of the tube. */
export function createWetRun(line, cable, gate) {
  const path = new DrawnPath();
  const trace = Array.from({length: TRACE}, () => new THREE.Vector3());
  const along = [];
  const color = new THREE.Color();
  let lift = new SurfaceLift();

  function drawLine(tether, points) {
    const {position, color: tint} = line.geometry.attributes;
    path.place(trace, along);
    for (let i = 0; i < TRACE; i++) {
      position.setXYZ(i, trace[i].x, trace[i].y, trace[i].z);
      cableTensionColor(tether, along[i], points, color);
      tint.setXYZ(i, color.r, color.g, color.b);
    }
    line.geometry.setDrawRange(0, TRACE);
    position.needsUpdate = true;
    tint.needsUpdate = true;
  }

  /**
   * points: display nodes, spool to vehicle. into: direction in which the cable enters the hull, or null.
   * hull: HullLift of the vehicle, or null. sleeves: parts of the site drawn thicker than they collide
   * (StructureSet.sleeves).
   */
  function draw(points, tether,
      {into = null, hull = null, vessel = null, camera = null, sleeves = [], now = performance.now()} = {}) {
    if (lift.sleeves !== sleeves && (sleeves.length || lift.sleeves.length)) lift = new SurfaceLift(sleeves);
    lift.hull = hull;
    path.trace(points, tether, into, {lift, eye: camera?.position});
    drawLine(tether, points);
    if (!gate.shouldRebuild(now) && cable.mesh.visible) {
      cable.pinStart(points[0]);
      cable.pinEnd(points.at(-1));
      return;
    }
    const daylight = vessel && camera?.position.y > 0;
    cable.follow(path, function jacket(s, out, point) {
      cableTensionColor(tether, s, points, out);
      if (daylight) sternJacket(out, point, points[0], camera.position.y);
    });
  }
  return {draw, path};
}
