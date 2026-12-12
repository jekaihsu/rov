// Physical site fittings. Every loose wire and raised splice band is within the collider dressing allowance.
import * as THREE from 'three';

function point([n, e, d]) {
  return new THREE.Vector3(-e, -d, n);
}

// A berm slopes back into the same sand on both flanks. It breaks up near the cable
// where the armour crosses the bed. Keep the surface inside the buried collider's silhouette.
function spoil(a, b, set) {
  const across = 10;
  const along = set.detailName === 'low' ? 26 : 58;
  const geo = new THREE.PlaneGeometry(1, 1, across, along);
  const p = geo.attributes.position;
  const colours = [];
  const tangent = b.clone().sub(a).setY(0).normalize();
  const centre = new THREE.Vector3();
  for (let i = 0; i < p.count; i++) {
    const u = i % (across + 1) / across * 2 - 1;
    const v = Math.floor(i / (across + 1)) / along;
    centre.lerpVectors(a, b, v);
    const noise = Math.sin(38 * centre.z + u * 6) * Math.cos(21 * centre.x + 3 * u);
    const w = .19 + .033 * Math.sin(12 * centre.z) + .018 * noise;
    const x = centre.x + tangent.z * w * u;
    const z = centre.z - tangent.x * w * u;
    const peak = Math.max(0, centre.y + .19 - set.seabedY);
    const bed = Math.min(1, Math.abs(z - 10.17) * 2.4 + .17);
    const slope = (1 - u * u) ** 2;
    const height = Math.max(0, peak + .032 * noise + .019 * Math.cos(17 * z)) * slope;
    const taper = Math.min(1, v * 16, (1 - v) * 16);
    p.setXYZ(i, x, set.seabedY - .006 + height * bed * taper, z);
    const tone = 1 - (.29 + .14 * noise + .12 * Math.sin(39 * z)) * slope;
    colours.push(tone, tone * (1 - slope * .085), tone * (1 - slope * .14));
  }
  geo.setAttribute('color', new THREE.Float32BufferAttribute(colours, 3));
  geo.computeVertexNormals();
  return geo;
}

function splice(a, b, axis, radius, r, tube, merged, fit) {
  const sleeve = [];
  const bands = [];
  const bolts = [];
  const at = s => a.clone().lerp(b, s);
  sleeve.push(tube(at(.14), at(.86), radius * .89, r));
  const up = new THREE.Vector3(0, 1, 0);
  const side = up.clone().cross(axis);
  for (const end of [0, 1]) {
    const boot = s => at(end + (end ? -s : s));
    sleeve.push(tube(boot(0), boot(.155), .051, r, false, .098));
    for (let j = 0; j < 6; j++) {
      const t = .013 + .019 * j;
      sleeve.push(tube(boot(t), boot(t + .01), .061 + .007 * j, r));
    }
    for (const t of [.135, .204]) {
      bands.push(tube(boot(t), boot(t + .022), radius, r));
    }
    for (let j = 0; j < 10; j++) {
      const angle = Math.PI * j / 5;
      const normal = up.clone().multiplyScalar(Math.cos(angle)).addScaledVector(side, Math.sin(angle));
      const base = boot(.146).addScaledVector(normal, radius);
      bolts.push(tube(base, base.clone().addScaledVector(normal, .008), .009, 6));
    }
  }
  for (const t of [.45, .475, .541]) bands.push(tube(at(t), at(t + .009), .097, r));
  fit(merged(sleeve), 'cableJacket', 'solid').material.color.multiplyScalar(.44);
  fit(merged(bands), 'steelPlate', 'solid').material.color.multiplyScalar(.6);
  fit(merged(bolts), 'anode');
}

export function shoreCable(set, ob, tube, merged) {
  const a = point(ob.p0);
  const b = point(ob.p1);
  const axis = b.clone().sub(a).normalize();
  const radius = ob.radius;
  const r = set.detail.radial;
  function fit(shape, material, role = 'attached') {
    return set.add(shape, material, [ob.name], role, [ob]);
  }
  if (ob.kind === 'survey_outcrop') {
    const g = new THREE.CapsuleGeometry(radius, a.distanceTo(b), 6, r);
    const p = g.attributes.position;
    for (let i = 0; i < p.count; i++) {
      const ripple = .94 + .053 * Math.sin(26 * p.getY(i) + 12 * p.getX(i)) * Math.cos(19 * p.getZ(i));
      p.setXYZ(i, p.getX(i) * ripple, p.getY(i), p.getZ(i) * ripple);
    }
    g.computeVertexNormals();
    g.applyQuaternion(new THREE.Quaternion().setFromUnitVectors(new THREE.Vector3(0, 1, 0), axis));
    g.translate(...a.clone().lerp(b, .5));
    fit(g, 'rock', 'solid');
    return;
  }
  if (ob.kind === 'sand_ridge') {
    fit(spoil(a, b, set), 'spoil', 'solid').material.vertexColors = true;
    return;
  }
  if (ob.kind === 'splice') {
    splice(a, b, axis, radius, r, tube, merged, fit);
    return;
  }
  const run = fit(tube(a, b, radius, r), 'cableJacket', 'solid');
  run.material.color.multiplyScalar(.52);
  if (ob.kind !== 'frayed_end') return;
  const side = new THREE.Vector3(0, 1, 0).cross(axis).normalize();
  const up = axis.clone().cross(side);
  const wires = [];
  for (let k = 0; k < 16; k++) {
    const angle = Math.PI * k / 8;
    const normal = side.clone().multiplyScalar(Math.cos(angle)).addScaledVector(up, Math.sin(angle));
    const start = b.clone().addScaledVector(normal, radius * .86);
    const mid = start.clone().addScaledVector(axis, .055).addScaledVector(normal, .008);
    const end = mid.clone().addScaledVector(axis, .03 + .021 * Math.cos(k * 5));
    end.addScaledVector(normal, .029 + .011 * Math.sin(k * 3));
    wires.push(new THREE.TubeGeometry(new THREE.CatmullRomCurve3([start, mid, end]), 5, .0032, 4));
  }
  fit(merged(wires), 'steelPlate');
  fit(tube(b, b.clone().addScaledVector(axis, .065), .02, 10), 'anode');
}
