// Film-space sample, in jacket radii. The stroke and elastic response are art-directed for slow motion.
// Neither the vessel's tether solver nor a player's tools read this timeline.
export const CONTACT = 1.22;
export const PARTING = 3.76;

export function ease(a, b, t) {
  const u = Math.max(0, Math.min(1, (t - a) / (b - a)));
  return u * u * (3 - 2 * u);
}

export function shearPose(time) {
  const t = Math.max(0, Math.min(8, time));
  const age = Math.max(0, t - PARTING);
  const grip = ease(CONTACT, 1.8, t);
  const stroke = Math.max(0, Math.min(1, (t - 1.8) / (PARTING - 1.8)));
  const bite = .56 * stroke + .44 * ease(0, 1, stroke);
  const edge = 1.72 - .72 * ease(.27, CONTACT, t) - .28 * grip - 1.72 * bite
    - .10 * ease(0, .12, age) + 2.82 * ease(4.25, 5.45, t);
  const retreat = ease(5.4, 7.7, t);
  return {edge, grip, age, t, tool: [0, 3.7 * retreat, -8.6 * retreat]};
}

// Each released half carries a damped transverse wave. The far length follows the pull out of frame.
// The right end drops below the saddle only once it has cleared the side cheek.
export function endMotion(pose, side) {
  const {age, t} = pose;
  const left = side < 0;
  const phase = age * (left ? 8.4 : 7.8);
  const release = 1 - Math.exp(-4.8 * age) * (Math.cos(phase) + .60 * Math.sin(phase));
  const drift = ease(.07, 1.88, age);
  const sag = ease(.38, 2.16, age);
  const slip = (left ? .95 : 1.35) * release + (left ? .46 : .9) * drift;
  const lift = left ? .23 * release + .31 * drift : .12 * release - 1.09 * sag;
  const sway = left ? .24 * release + .54 * drift : -.23 * release - .65 * drift;
  const movement = .024 * Math.sin(t * 3.8) * drift;
  return {slip, lift, sway, movement};
}

// The front travels through the compressed cross-section. Before it arrives both skins share x=0.
// Clearance follows the bevel. Elastic recovery leaves a flatter cut lip and uneven wire setbacks.
export function deformHalf(array, rest, pose, side) {
  const {grip, edge, age} = pose;
  const {slip, lift, sway, movement} = endMotion(pose, side);
  const rebound = ease(0, .34, age);
  const released = ease(0, .13, age);
  const compress = .14 * grip * (1 - .53 * rebound);
  const blade = age ? -1 - .1 * ease(0, .12, age) : edge;
  for (let j = 0, i = 0; i < array.length; j += 8, i += 3) {
    const d = rest[j];
    const y = rest[j + 1];
    const z = rest[j + 2];
    const local = rest[j + 3];
    const bend = rest[j + 4];
    const front = (y + 1) * (1 - .14 * grip * local) - 1 - blade;
    const opening = Math.max(released, Math.min(1, Math.max(0, front / .42)));
    const spread = Math.max(released, ease(.04, .56, front));
    const pinch = compress * local;
    const loosen = spread * (.22 + .78 * rebound);
    const scar = local * rebound;
    const width = local * (.145 * opening + rest[j + 5] * loosen) + scar * (.048 * y + .026 * z * side);
    const crease = scar * (.115 * Math.max(0, y - .42) + .064 * z * y - .036 * z);
    array[i] = side * (d + width + slip);
    array[i + 1] = (y + 1) * (1 - pinch) - 1 + (lift + movement) * bend + rest[j + 6] * loosen - crease;
    array[i + 2] = z / (1 - pinch) + (sway + movement) * bend + rest[j + 7] * loosen + .048 * scar * y;
  }
}
