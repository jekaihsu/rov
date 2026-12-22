// Compact a static habitat batch outside the water's visibility range. Positions are in three.js world space.
// The photo system needs the original entity identity even when its instance index changes; batches it does not
// identify (structure fittings) have no targets and no observationEntities.
export function habitatRange(mesh, targets, visibility) {
  const source = mesh.instanceMatrix.array.slice();
  const colors = mesh.instanceColor?.array.slice();
  const entities = mesh.userData.observationEntities?.slice();
  const active = new Uint8Array(mesh.count).fill(1);
  // Allow for tall, bending kelp, the radius of a rock and a short interval between distance checks.
  const range2 = (2 * visibility + 4) ** 2;
  let previous;
  return function updateRange(position) {
    const above = position.y >= 0;
    if (previous && above === (previous.y >= 0) && previous.distanceToSquared(position) < .25) return;
    if (!previous) previous = position.clone();
    else previous.copy(position);
    let changed = false;
    for (let i = 0; i < active.length; i++) {
      const offset = 16 * i + 12;
      const x = source[offset] - position.x;
      const y = source[offset + 1] - position.y;
      const z = source[offset + 2] - position.z;
      const show = above || x * x + y * y + z * z <= range2;
      if (show !== Boolean(active[i])) {
        active[i] = Number(show);
        changed = true;
      }
    }
    if (!changed) return;
    let count = 0;
    for (let i = 0; i < active.length; i++) {
      if (targets[i]) targets[i].instanceIds[0] = active[i] ? count : -1;
      if (!active[i]) continue;
      mesh.instanceMatrix.array.set(source.subarray(i * 16, i * 16 + 16), count * 16);
      if (colors) mesh.instanceColor.array.set(colors.subarray(i * 3, i * 3 + 3), count * 3);
      if (entities) mesh.userData.observationEntities[count] = entities[i];
      count++;
    }
    if (entities) mesh.userData.observationEntities.length = count;
    mesh.count = count;
    mesh.instanceMatrix.needsUpdate = true;
    if (colors) mesh.instanceColor.needsUpdate = true;
    mesh.computeBoundingSphere();
  };
}
