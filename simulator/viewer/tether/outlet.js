// Display-only connection for the moving umbilical. The solver still applies loads at the gland.
// A fixed neck and bend protector are already part of some hulls, so the free cable starts at the cap.
import * as THREE from 'three';

/**
 * One per rendered vehicle. Pass the display nodes in spool-to-vehicle order, never the host's NED arrays.
 * The returned world point is reused immediately for the vehicle-side remnant after a cut. Without an
 * authored protector, the pilot view uses its rendered gland and peers retain their packet coordinates.
 */
export function createTetherOutlet() {
  const local = new THREE.Vector3();
  const world = new THREE.Vector3();
  let hull = null;
  let core = null;

  return function pinTether(vehicle, points, state, pose = null, gland = null) {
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
    if (core?.geometry) core.localToWorld(world.copy(local));
    else if (pose && gland) pose.localToWorld(world.copy(gland));
    else return null;

    // Once severed, the last spool-side point is a free tip. Only tail_nodes[0] stays on the hull.
    if (!state?.broken && points.length > 1) points.at(-1).copy(world);
    return world;
  };
}
