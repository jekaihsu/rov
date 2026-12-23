// Display-only connection for the moving umbilical. The solver still applies loads at the gland.
// A fixed neck and bend protector are already part of some hulls, so the free cable starts at the cap.
import * as THREE from 'three';
import {onItsBack} from './deck_clamp.js';
import {HullLift} from './hull_lift.js';

const CLAMP_LEAN = Math.PI / 6;     // a cable that trails aft rises from it at some 60 degrees (footage, an estimate)
const PULL_AT_M = 0.25;             // the pull is read this far along the cable
const STAND_M = 0.35;               // the clamp shapes this much cable: it runs along its pull after a third of it
const EASE_PER_METRE = 4;           // metres of cable over which one metre of offset at the end is taken up
const EASE_LEAST = 0.3;

/**
 * Unit direction, in model space, in which the cable leaves a hull whose sleeve does not give it one.
 * toward: from the gland to a point of the cable a little further on.
 */
export function leaveDirection(gland, toward, out = new THREE.Vector3()) {
  // From a gland in the stern it leaves straight aft.
  return onItsBack(gland) ? leanFromClamp(toward, out) : out.set(0, 0, -1);
}

// The clamp on the back holds the cable upright and lets it lean toward the pull. The manufacturer's footage shows
// this for a cable that trails aft; other directions are assumed alike.
function leanFromClamp(toward, out) {
  const aside = Math.hypot(toward.x, toward.z);
  const lean = Math.min(CLAMP_LEAN, Math.atan2(aside, toward.y));
  const share = aside > 1e-9 ? Math.sin(lean) / aside : 0;
  return out.set(toward.x * share, Math.cos(lean), toward.z * share);
}

// The first node at least PULL_AT_M along the cable from the vehicle.
function pullPoint(points) {
  let i = points.length - 1;
  for (let back = 0; i > 0 && back < PULL_AT_M; i--) back += points[i].distanceTo(points[i - 1]);
  return points[i];
}

// Held upright by its clamp, the cable stands clear of the deck before it bends over into its pull; in the footage it
// has turned within 10 to 15 cm. The solver lets it leave the gland in any direction, so its first nodes are moved
// out here, by 5 cm at most when the pull is level.
function standUp(points, into, bend, last) {
  bend.subVectors(points.at(-1), pullPoint(points)).normalize().sub(into);
  last.copy(points.at(-1));
  let along = 0;
  for (let i = points.length - 2; i > 0; i--) {
    along += points[i].distanceTo(last);
    if (along >= STAND_M) break;
    last.copy(points[i]);
    points[i].addScaledVector(bend, along * (1 - along / STAND_M) ** 2);
  }
}

// The drawn end can lie some centimetres off the solver's last node. Take that up over a stretch of cable,
// or its last short piece would show it as a kink.
function easeOnto(points, tip, shift) {
  shift.subVectors(tip, points.at(-1));
  const reach = Math.max(EASE_LEAST, EASE_PER_METRE * shift.length());
  let back = 0;
  for (let i = points.length - 2; i > 0; i--) {
    back += points[i].distanceTo(points[i + 1]);
    if (back >= reach) break;
    const f = 1 - back / reach;
    points[i].addScaledVector(shift, f * f * (3 - 2 * f));
  }
  points.at(-1).copy(tip);
}

/**
 * Where the free cable leaves a modelled sleeve: a node and the point in its coordinates, with local +Y facing out.
 * Hulls with an upright clamp on the back carry a `tether_outlet` empty at its tip. The outer cap of a spring sleeve
 * also gives the cable its direction (`fixed`). Null when the cable starts at the gland itself.
 */
export function findTetherOutlet(model) {
  const point = new THREE.Vector3();
  const tip = model?.getObjectByName('tether_outlet');
  if (tip) return {node: tip, point, fixed: false};
  const core = model?.getObjectByName('Tether_spring_core');
  if (!core?.geometry) return null;
  // All levels share the same attachment. localToWorld applies both the authored scale and the live vehicle
  // attitude, also after mesh quantisation.
  const geometry = core.geometry;
  if (!geometry.boundingBox) geometry.computeBoundingBox();
  geometry.boundingBox.getCenter(point);
  point.y = geometry.boundingBox.max.y;
  return {node: core, point, fixed: true};
}

/**
 * One per rendered vehicle. Pass the display nodes in spool-to-vehicle order, never the host's NED arrays.
 * The returned world point is reused immediately for the vehicle-side remnant after a cut. Without an
 * authored protector, the pilot view uses its rendered gland and peers retain their packet coordinates.
 * `pinTether.into` is the unit direction in which the cable runs into the hull there, or null. `pinTether.hull`
 * keeps the cable on the drawn hull (hull_lift.js), or is null where that fits the one the host collides with.
 */
export function createTetherOutlet() {
  const world = new THREE.Vector3();
  const into = new THREE.Vector3();
  const pull = new THREE.Vector3();
  const shift = new THREE.Vector3();
  let hull = null;
  let outlet = null;

  function pinTether(vehicle, points, state, pose = null, gland = null) {
    const next = vehicle?.model ?? null;
    if (next !== hull) {
      hull = next;
      outlet = findTetherOutlet(hull);
      pinTether.hull = HullLift.of(outlet?.node) ?? HullLift.of(hull);
    }
    const frame = outlet?.node ?? pose;
    const start = outlet?.point ?? gland;
    pinTether.into = null;
    if (!frame || !start) return null;
    frame.localToWorld(world.copy(start));
    const clamped = outlet ? !outlet.fixed : onItsBack(start);
    if (outlet?.fixed) into.set(0, 1, 0);
    else {
      frame.worldToLocal(pull.copy(points.length > 1 ? pullPoint(points) : world)).sub(start);
      if (clamped) leanFromClamp(pull, into);
      else into.set(0, 0, -1);
    }
    pinTether.into = into.transformDirection(frame.matrixWorld).negate();

    // Once severed, the last spool-side point is a free tip. Only tail_nodes[0] stays on the hull.
    if (state?.broken || points.length < 2) return world;
    easeOnto(points, world, shift);
    if (clamped) standUp(points, into, shift, pull);
    return world;
  }
  pinTether.into = null;
  pinTether.hull = null;
  return pinTether;
}
