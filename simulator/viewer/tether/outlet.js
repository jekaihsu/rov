// Display-only connection for the moving umbilical. The solver still applies loads at the gland.
// A fixed neck and bend protector are already part of some hulls, so the free cable starts at the cap.
import * as THREE from 'three';

const DECK_CLAMP_HEIGHT = 0.15;     // a gland this far above the hull's centre sits on its back
const EASE_PER_METRE = 4;           // metres of cable over which one metre of offset at the end is taken up
const EASE_LEAST = 0.3;

/** Unit direction, in model space, in which the cable leaves a hull without a modelled sleeve. */
export function leaveDirection(gland, out = new THREE.Vector3()) {
  // Clamped on the back the cable rises at some 60 degrees and trails aft (manufacturer's footage, an
  // estimate); from a gland in the stern it leaves straight aft.
  if (gland.y >= DECK_CLAMP_HEIGHT) return out.set(0, Math.sin(Math.PI / 3), -Math.cos(Math.PI / 3));
  return out.set(0, 0, -1);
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
 * One per rendered vehicle. Pass the display nodes in spool-to-vehicle order, never the host's NED arrays.
 * The returned world point is reused immediately for the vehicle-side remnant after a cut. Without an
 * authored protector, the pilot view uses its rendered gland and peers retain their packet coordinates.
 * `pinTether.into` is the unit direction in which the cable runs into the hull there, or null.
 */
export function createTetherOutlet() {
  const local = new THREE.Vector3();
  const world = new THREE.Vector3();
  const into = new THREE.Vector3();
  const shift = new THREE.Vector3();
  let hull = null;
  let core = null;

  function pinTether(vehicle, points, state, pose = null, gland = null) {
    const next = vehicle?.model ?? null;
    if (next !== hull) {
      hull = next;
      core = hull?.getObjectByName('Tether_spring_core');
      if (core?.geometry) {
        // All levels share the same attachment. Local +Y faces out of the sleeve, including after
        // mesh quantisation: localToWorld applies both the authored scale and the live vehicle attitude.
        const geometry = core.geometry;
        if (!geometry.boundingBox) geometry.computeBoundingBox();
        geometry.boundingBox.getCenter(local);
        local.y = geometry.boundingBox.max.y;
      }
    }
    pinTether.into = null;
    if (core?.geometry) {
      core.localToWorld(world.copy(local));
      pinTether.into = into.set(0, -1, 0).transformDirection(core.matrixWorld);
    } else if (pose && gland) {
      pose.localToWorld(world.copy(gland));
      pinTether.into = leaveDirection(gland, into).transformDirection(pose.matrixWorld).negate();
    } else return null;

    // Once severed, the last spool-side point is a free tip. Only tail_nodes[0] stays on the hull.
    if (!state?.broken && points.length > 1) easeOnto(points, world, shift);
    return world;
  }
  pinTether.into = null;
  return pinTether;
}
