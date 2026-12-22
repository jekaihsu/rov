// Display-only connection for the moving umbilical. The solver still applies loads at the gland.
// A fixed neck and bend protector are already part of some hulls, so the free cable starts at the cap.
import * as THREE from 'three';

/**
 * Where the free cable leaves a hull: a node and a point in its coordinates, with local +Y facing out. Hulls with an
 * upright bend restrictor carry a `tether_outlet` empty at its tip; on a spring sleeve it is the outer cap. Null when
 * the cable starts at the gland itself.
 */
export function findTetherOutlet(model) {
  const point = new THREE.Vector3();
  const tip = model?.getObjectByName('tether_outlet');
  if (tip) return {node: tip, point};
  const core = model?.getObjectByName('Tether_spring_core');
  if (!core?.geometry) return null;
  // All levels share the same attachment. localToWorld applies both the authored scale and the live vehicle
  // attitude, also after mesh quantisation.
  const geometry = core.geometry;
  if (!geometry.boundingBox) geometry.computeBoundingBox();
  geometry.boundingBox.getCenter(point);
  point.y = geometry.boundingBox.max.y;
  return {node: core, point};
}

/**
 * One per rendered vehicle. Pass the display nodes in spool-to-vehicle order, never the host's NED arrays.
 * The returned world point is reused immediately for the vehicle-side remnant after a cut. Without an
 * authored protector, the pilot view uses its rendered gland and peers retain their packet coordinates.
 */
export function createTetherOutlet() {
  const world = new THREE.Vector3();
  let hull = null;
  let outlet = null;

  return function pinTether(vehicle, points, state, pose = null, gland = null) {
    const next = vehicle?.model ?? null;
    if (next !== hull) {
      hull = next;
      outlet = findTetherOutlet(hull);
    }
    if (outlet) outlet.node.localToWorld(world.copy(outlet.point));
    else if (pose && gland) pose.localToWorld(world.copy(gland));
    else return null;

    // Once severed, the last spool-side point is a free tip. Only tail_nodes[0] stays on the hull.
    if (!state?.broken && points.length > 1) points.at(-1).copy(world);
    return world;
  };
}
