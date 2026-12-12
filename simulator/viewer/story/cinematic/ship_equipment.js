// Outfitting in local metres, +z forward, +x to port. Keep clear side lanes from the workshop to the stern.
import * as THREE from 'three';
import {socketRise, socketFore, socketOffset} from './ship_hoses.js';
import {installRecoveryDetails} from './recovery_details.js';
import {
  cableRadius, gripRadius, gripStations, pitchRadius, purchaseX, rigRecovery, rollerRadius, wheelY,
} from './ship_hydraulics.js';
import {mergeGeometries} from 'three/addons/utils/BufferGeometryUtils.js';
import {HULL, deckHeight, halfBreadth} from './cable_ship_hull.js';

const D = HULL.freeboard;
const UP = new THREE.Vector3(0, 1, 0);
const AFT = -HULL.length / 2;
const SIDES = [-1, 1];

// One small repeating coating shared by the paint finishes. Project the local position so chips keep
// their physical scale on both the long A-frame legs and the short bearing plates.
function coating() {
  const canvas = document.createElement('canvas');
  canvas.width = 384;
  canvas.height = 384;
  const ctx = canvas.getContext('2d');
  let seed = 39;
  function random() {
    seed = (1664525 * seed + 1013904223) >>> 0;
    return seed / 4294967296;
  }
  ctx.fillStyle = '#f7f7f7';
  ctx.fillRect(0, 0, 384, 384);
  for (let i = 0; i < 220; i++) {
    const x = random() * 384;
    const y = random() * 384;
    const end = y + random() ** 2 * 125 + 1;
    const stain = ctx.createLinearGradient(x, y, x, end);
    stain.addColorStop(0, '#69301330');
    stain.addColorStop(1, '#521f0a00');
    ctx.fillStyle = stain;
    ctx.fillRect(x, y, 1 + random() * 3, end - y);
  }
  for (let i = 0; i < 11000; i++) {
    ctx.fillStyle = i % 11 ? '#4c38251f' : '#48250c4e';
    ctx.fillRect(random() * 384, random() * 384, 1 + 5 * random() ** 8, random() * 2);
  }
  const map = new THREE.CanvasTexture(canvas);
  map.colorSpace = THREE.SRGBColorSpace;
  map.wrapS = map.wrapT = THREE.RepeatWrapping;
  return map;
}

function weather(mesh, paint, onDeck = true) {
  const {position, normal, uv} = mesh.geometry.attributes;
  const tint = new Float32Array(3 * position.count);
  for (let i = 0; i < position.count; i++) {
    const x = position.getX(i);
    const y = position.getY(i);
    const z = position.getZ(i);
    const side = Math.abs(normal.getX(i)) > .65;
    const flat = Math.abs(normal.getY(i)) > .65;
    uv.setXY(i, (side ? z : x) * .43, (flat ? z : y) * .43);
    const clearance = Math.max(0, y - deckHeight(z));
    const ambient = onDeck ? 1 - .68 * Math.exp(-clearance * 1.35) : 1 - .33 * Math.exp(-Math.abs(y - .26) * 12);
    const shade = ambient * (.92 + .08 * normal.getY(i));
    tint.set([shade, shade, shade], 3 * i);
  }
  mesh.geometry.setAttribute('color', new THREE.BufferAttribute(tint, 3));
  mesh.material.vertexColors = true;
  mesh.material.map = paint;
}

// Bake the rigid fittings once by finish. Keep hull, wake, navigation and switchable lamps separate.
export function batchFittings(group, materials, shipSpace = true) {
  if (materials.frame.userData.separateParts) return;
  const batches = new Map();
  const paint = shipSpace ? materials.frame.map || coating() : materials.enamel.map || coating();
  const names = new Map(Object.entries(materials).map(([name, mat]) => [mat, name]));
  for (const mesh of [...group.children]) {
    if (!mesh.isMesh || !names.has(mesh.material) || mesh.material === materials.lamp) continue;
    if (!batches.has(mesh.material)) batches.set(mesh.material, []);
    mesh.updateMatrix();
    const shape = mesh.geometry.index ? mesh.geometry.toNonIndexed() : mesh.geometry;
    shape.applyMatrix4(mesh.matrix);
    batches.get(mesh.material).push(shape);
    group.remove(mesh);
    if (shape !== mesh.geometry) mesh.geometry.dispose();
  }
  for (const [material, parts] of batches) {
    const mesh = new THREE.Mesh(mergeGeometries(parts), material);
    mesh.name = 'outfit-' + names.get(material);
    const name = names.get(material);
    if (name === 'enamel' || (shipSpace && ['white', 'frame', 'red', 'steel', 'dark', 'rubber'].includes(name))) {
      weather(mesh, paint, shipSpace);
    }
    group.add(mesh);
    for (const part of parts) part.dispose();
  }
}

function workshop(group, materials) {
  function put(finish, geometry, x, y, z) {
    const mesh = new THREE.Mesh(geometry, materials[finish]);
    mesh.position.set(x, y, z);
    group.add(mesh);
    return mesh;
  }
  function block(finish, x, y, z, w, h, l) {
    return put(finish, new THREE.BoxGeometry(w, h, l), x, y, z);
  }
  function strut(finish, a, b, width, depth = width) {
    const d = new THREE.Vector3(...b).sub(new THREE.Vector3(...a));
    const mid = new THREE.Vector3(...a).addScaledVector(d, .5);
    const mesh = block(finish, ...mid, width, d.length(), depth);
    mesh.quaternion.setFromUnitVectors(UP, d.normalize());
    return mesh;
  }
  function drum(finish, x, y, z, radius, length, segments = 20) {
    const shape = new THREE.CylinderGeometry(radius, radius, length, segments);
    const mesh = put(finish, shape, x, y, z);
    mesh.rotation.z = Math.PI / 2;
    return mesh;
  }
  function post(finish, x, y, z, radius, length, segments = 12) {
    return put(finish, new THREE.CylinderGeometry(radius, radius, length, segments), x, y, z);
  }
  function roll(finish, x, y, z, radius, thickness, segments = 24) {
    const mesh = put(finish, new THREE.TorusGeometry(radius, thickness, 4, segments), x, y, z);
    mesh.rotation.y = Math.PI / 2;
    return mesh;
  }
  function line(finish, points, radius, count, sides = 6) {
    const curve = new THREE.CatmullRomCurve3(points.map(p => new THREE.Vector3(...p)));
    put(finish, new THREE.TubeGeometry(curve, count, radius, sides), 0, 0, 0);
  }
  return {block, strut, drum, post, roll, line, put};
}

// A cradle with diagonal braces, shaft bearings, flanges, wound outer layer and outboard motor.
function recoveryWinch(kit, side) {
  const {block, strut, drum, roll} = kit;
  const x = side * 3.34;
  const y = D + 2.23;
  const z = -23.5;
  block('dark', x, D + .12, z, 3.65, .22, 4.65);
  drum('cable', x, y, z, 1.62, 2.48, 32);
  // The underside of every turn is buried in the steel drum. Align its shoulders with the 32-sided rim.
  for (let i = -9; i <= 9; i++) {
    const winding = roll('rubber', x + i * .13, y, z, 1.62, .069, 32);
    const faces = winding.geometry.index.array;
    const band = faces.length / 4;
    winding.geometry.setIndex(new THREE.BufferAttribute(
      new Uint16Array([...faces.slice(0, band), ...faces.slice(-band)]), 1));
  }
  for (const face of SIDES) {
    const fx = x + face * 1.49;
    drum('red', x + face * 1.28, y, z, 1.96, .12, 32);
    roll('red', x + face * 1.32, y, z, 1.93, .085, 32);
    for (let k = 0; k < 8; k++) {
      const angle = k * Math.PI / 4;
      strut('red', [x + face * 1.37, y, z],
        [x + face * 1.37, y + Math.cos(angle) * 1.84, z + Math.sin(angle) * 1.84], .065, .11);
    }
    block('frame', fx, D + .29, z, .39, .24, 4.4);
    for (const end of SIDES) strut('frame', [fx, D + .3, z + end * 1.91], [fx, y, z], .24, .32);
    drum('frame', fx, y, z, .56, .32);
    drum('steel', fx + face * .18, y, z, .32, .15);
  }
  drum('dark', x + side * 1.92, y, z, .42, .49);
  for (let i = 0; i < 4; i++) drum('steel', x + side * (1.78 + i * .1), y, z, .45, .035);
  kit.line('cable', [[x + side * 2, y, z], [x + side * 2, y - .5, z + .8],
    [x + side * 1.66, D + .46, z + 1.6]], .055, 10);
}

// A continuous laid-up line from the last turn in the aft tank, through the centre tensioner and
// over the stern roller. Stop at the secured end on the chute, above water while under way.
export function cableRun(working = false) {
  const points = [];
  for (let i = 0; i <= 12; i++) {
    const a = i * Math.PI / 24;
    points.push([4.02 * Math.cos(a), D + 1.068 + .612 * i / 12, -14.8 - 4.02 * Math.sin(a)]);
  }
  points.push([-.7, D + 1.8, -19.08], [-.84, D + 1.82, -19.65], [-.55, D + 1.8, -20.42],
    [0, D + 1.8, -22.18], [0, D + 1.8, -22.56],
    [0, D + 1.8, -25], [0, D + 1.8, -28], [0, D + 1.8, -30],
    [0, D + 1.8, -30.4], [0, D + 1.84, -31.3], [0, D + 2.29, -33.3], [0, D + 3.04, -35.5],
    [0, D + 3.81, -38.04]);
  for (let i = -3; i <= 16; i++) {
    const a = Math.PI * i / 32;
    points.push([0, wheelY + pitchRadius * Math.cos(a), AFT - pitchRadius * Math.sin(a)]);
  }
  if (working) {
    // At the tangent the line hangs straight. Farther down the current carries it aft and to port.
    for (let m = .5; m < 16; m += .5) {
      points.push([.002 * m * m, wheelY - m, AFT - pitchRadius - .009 * m * m]);
    }
  }
  return points;
}

// Keep the original spline and its tangent field. Lengthen each chord until a sampled point
// would miss the jacket centreline by more than the tolerance for that part of the run.
function cableStations(curve, working) {
  const divisions = 24 * (curve.points.length - 1);
  const samples = curve.getPoints(divisions);
  const limit = samples.map(({y, z}) => {
    if (z <= AFT + 1 && y >= wheelY - .25) return .0009 ** 2;
    if (z < -22 && z > AFT + 1) return .0006 ** 2;
    return .0022 ** 2;
  });
  const chord = new THREE.Line3();
  const nearest = new THREE.Vector3();
  const indices = [0];
  for (let end = 2; end <= divisions; end++) {
    const start = indices.at(-1);
    chord.set(samples[start], samples[end]);
    for (let i = start + 1; i < end; i++) {
      const distance2 = samples[i].distanceToSquared(chord.closestPointToPoint(samples[i], true, nearest));
      if (distance2 <= limit[i]) continue;
      indices.push(end - 1);
      break;
    }
  }
  indices.push(divisions);
  // The static hexagon must turn between the last horizontal guide and the vertical jaws.
  if (!working) {
    for (const z of [-25, -25.8, -26.6, -30.4]) indices.push(samples.findIndex(point => point.z <= z));
    indices.sort((a, b) => a - b);
  }
  return [...new Set(indices)].map(i => i / divisions);
}

// TubeGeometry samples both position and transported frame through this parameter mapping.
class CableRoute extends THREE.CatmullRomCurve3 {
  constructor(run, working) {
    super(run.map(p => new THREE.Vector3(...p)));
    this.working = working;
    this.stations = cableStations(this, working);
  }

  getUtoTmapping(u) {
    const i = u * (this.stations.length - 1);
    return THREE.MathUtils.lerp(this.stations[Math.floor(i)], this.stations[Math.ceil(i)], i % 1);
  }

  computeFrenetFrames(segments, closed) {
    const frames = super.computeFrenetFrames(segments, closed);
    const {tangents, normals, binormals} = frames;
    // Put a vertex on each jaw instead of leaving a gap behind a polygon flat.
    const z = this.stations.map(t => this.getPoint(t).z);
    const jaw = z.findIndex(value => value <= -26.6);
    const phase = Math.atan2(binormals[jaw].x, normals[jaw].x);
    for (let i = 0; i <= segments; i++) {
      const twist = this.working ? 0 : THREE.MathUtils.smoothstep(z[i], -26.6, -25)
        + THREE.MathUtils.smoothstep(-z[i], 30.4, 31.3);
      normals[i].applyAxisAngle(tangents[i], phase + twist * Math.PI / 6);
      binormals[i].crossVectors(tangents[i], normals[i]);
    }
    return frames;
  }
}

function payout(kit, rig) {
  const {block, strut, drum, post} = kit;
  const run = cableRun(!!rig);
  const wheel = rig?.wheel.kit || kit;
  const route = new CableRoute(run, !!rig);
  const tube = new THREE.TubeGeometry(route, route.stations.length - 1, cableRadius, rig ? 12 : 6);
  kit.put('cable', tube, 0, 0, 0).name = 'stern-cable-run';
  // Horizontal guide rollers, paired vertical cheeks and yellow crash bars.
  for (const [z, height, slope] of [[-22.2, 1.8, 0], [-25, 1.8, 0], [-31.3, 1.84, .1],
    [-33.3, 2.29, .28], [-35.5, 3.04, .32]]) {
    const y = D + height;
    const axle = y - (rollerRadius + cableRadius) * Math.hypot(1, slope);
    if (rig) rig.addRoller(axle, z);
    else drum('steel', 0, axle, z, rollerRadius, 1.18);
    for (const side of SIDES) {
      const x = side * .59;
      block('frame', x, (y + deckHeight(z)) / 2, z, .19, y - deckHeight(z), .28);
      block('frame', x, deckHeight(z) + .12, z, .4, .2, .68);
      post('dark', x, y + .15, z, .16, .65);
      post('frame', x, y + .5, z, .185, .06);
    }
  }
  for (const side of SIDES) {
    const x = side * .84;
    block('dark', x, D + .12, -28.6, .98, .23, 4.62);
    block('frame', x, D + .84, -28.6, .62, 1.56, 4.32);
    block('red', x, D + 1.74, -28.6, .64, .24, 4.4);
    // Clear of the side guides. The shafts are fixed in a projecting lower bearing shelf.
    block('dark', side * .44, D + 1.49, -28.6, .54, .17, 3.93);
    const jaw = side * (gripRadius + cableRadius);
    for (const z of gripStations) {
      if (!rig) post('rubber', jaw, D + 1.8, z, gripRadius, .39);
      post('steel', jaw, D + 1.79, z, .115, .5);
    }
    strut('frame', [x, D + 1.46, -31.3], [x, D + 3.15, -36.5], .15, .28);
    const sx = side * 1.46;
    block('frame', sx, D + .52, -37.8, .48, .42, 4.3);
    strut('frame', [sx, D + .62, -35.9], [sx, wheelY, AFT], .34, .44);
    strut('frame', [sx, D + .62, -36.5], [x, D + 3.15, -36.5], .15, .22);
    block('frame', sx, D + 1.47, AFT, .38, 1.93, .9);
    wheel.drum('frame', side * 1.05, wheelY, AFT, 1.84, .16, 40);
    if (rig) {
      for (let i = 0; i < 12; i++) {
        const a = Math.PI * i / 6;
        const height = wheelY + Math.cos(a) * 1.47;
        const zBolt = AFT + Math.sin(a) * 1.47;
        wheel.drum('dark', side * 1.14, height, zBolt, .09, .036, 8);
        wheel.drum('steel', side * 1.165, height, zBolt, .062, .05, 6);
      }
      wheel.block('white', side * 1.135, wheelY + 1.44, AFT + .27, .018, .69, .13);
    }
    drum('steel', sx, wheelY, AFT, .45, .74);
    drum('dark', side * 1.84, wheelY, AFT, .29, .11);
    wheel.roll('steel', side * .9, wheelY, AFT, 1.61, .065, 40);
  }
  wheel.drum('rubber', 0, wheelY, AFT, pitchRadius - cableRadius, 1.96, rig ? 80 : 40);
  if (!rig) drum('steel', 0, wheelY, AFT - pitchRadius, .105, 2.3);
  for (const s of SIDES) {
    for (let i = 1; i <= 6; i++) wheel.roll('dark', s * i * .13, wheelY, AFT, 1.63, .035, 32);
  }
}

// Hinged stern frame with twin hydraulic stays, a reeved purchase and a parked lifting block.
function sternFrame(kit, rig) {
  const boom = rig?.boom.kit || kit;
  const {block, strut, drum, roll} = kit;
  const top = D + 9.5;
  const hoistX = rig ? purchaseX : 0;
  const z = AFT + .5;
  boom.block('frame', 0, top, z, 8.85, 1.03, .96);
  for (const s of SIDES) {
    const x = s * 4.85;
    const y = deckHeight(-36.5);
    block('dark', x, y + .15, -36.5, 1.28, .3, 3.4);
    block('frame', x, y + .79, -36.5, .98, 1.22, 1.6);
    boom.strut('frame', [x, y + 1, -36.5], [s * 3.95, top, z], .84, .9);
    boom.strut('frame', [s * 4.15, top - 2.1, z + .42], [s * 2.38, top, z], .4, .6);
    drum('steel', x, y + 1.05, -36.5, .45, 1.28);
    drum('dark', x, y + 1.05, -36.5, .27, 1.38);
    // Pack down to the local deck, which is lower here than under the A-frame hinge.
    const floor = deckHeight(-32.15);
    const sole = y + .09 - floor;
    block('dark', x, floor + sole / 2 - .02, -32.15, 1.12, sole + .04, 1.35);
    const pin = [x, y + .49, -32.15];
    installRecoveryDetails(kit, s, 'seat', pin);
    installRecoveryDetails(kit, s, 'pin', pin);
    if (rig) {
      const z = pin[2] + socketFore;
      for (const sign of SIDES) {
        const cx = x + sign * socketOffset;
        const top = pin[1] + socketRise;
        block('frame', cx, top - .125, z, .146, .065, .151);
        kit.post('steel', cx, top - .078, z, .049, .048, 6);
        kit.post('dark', cx, top - .041, z, .04, .032);
        kit.post('steel', cx, top - .014, z, .031, .032);
      }
    }
    if (!rig) {
      // Under way the rig is locked. The same clevis, a simpler shell and rod share the parked pin axis.
      const axis = new THREE.Vector3(s * 4.3, D + 6.7, -37.22).sub(new THREE.Vector3(...pin));
      const direction = new THREE.Quaternion().setFromUnitVectors(UP, axis.clone().normalize());
      installRecoveryDetails(kit, s, 'ram', pin, direction);
      for (const [finish, r, a, b] of [['enamel', .154, .3, 5.39], ['steel', .07, 5.39, axis.length()]]) {
        const mid = new THREE.Vector3(0, (a + b) / 2, 0).applyQuaternion(direction).add(new THREE.Vector3(...pin));
        kit.post(finish, mid.x, mid.y, mid.z, r, b - a, 12).quaternion.copy(direction);
      }
    }
    boom.drum('frame', s * 4.3, D + 6.7, -37.22, .4, 1);
    if (rig) {
      boom.drum('dark', s * 4.82, D + 6.7, -37.22, .267, .08);
      boom.drum('steel', s * 4.9, D + 6.7, -37.22, .19, .11);
      boom.drum('dark', s * 4.96, D + 6.7, -37.22, .108, .05, 6);
    }
    for (const level of [.15, .66]) {
      boom.strut('rail', [s * 1.2, top + .59 + level, z], [s * 4, top + .59 + level, z], .055);
    }
    for (const end of [1.2, 2.63, 4]) boom.block('rail', s * end, top + .88, z, .06, .8, .06);
    boom.block('dark', s * 3.42, top - .22, z - .51, .9, .4, .16);
    boom.block(rig ? 'lamp' : 'white', s * 3.42, top - .22, z - .61, .78, .31, .05);
    boom.block('frame', hoistX + s * .59, top - .48, z, .22, 2.48, 1.42);
    boom.drum('steel', hoistX + s * .64, top - .95, z, .3, .34);
    if (rig) continue;
    for (const end of SIDES) {
      strut('cable', [s * .18, top - 1.05, z + end * .76], [s * .18, top - 2.87, z + end * .43], .061);
    }
    drum('red', s * .36, top - 2.9, z, .55, .18);
  }
  boom.drum('rubber', hoistX, top - .9, z, .77, 1);
  if (rig) return [];
  drum('dark', 0, top - 2.9, z, .46, .65);
  block('steel', 0, top - 3.48, z, .36, .52, .33);
  roll('steel', 0, top - 3.94, z, .28, .088);
  return [[-3.42, top - .22, z - .65], [3.42, top - .22, z - .65]];
}

// Buoys stowed in low cradles. The centre of the stern stays open for the chute.
function recoveryStores(kit, s) {
  const {block, post, put} = kit;
  for (const z of [-27.7, -29.68]) {
    const x = s * 3.52;
    const y = deckHeight(z);
    block('dark', x, y + .09, z, 1.85, .17, 1.86);
    for (const face of SIDES) {
      block('frame', x + face * .76, y + .4, z, .1, .65, 1.84);
      block('frame', x, y + .59, z + face * .87, 1.61, .18, .12);
    }
    put('orange', new THREE.SphereGeometry(.82, 20, 12), x, y + .97, z);
    put('red', new THREE.TorusGeometry(.815, .028, 4, 20), x, y + .97, z).rotation.x = Math.PI / 2;
    for (const face of SIDES) {
      kit.line('rubber', [[x + .78 * face, y + .6, z], [x + .83 * face, y + 1, z],
        [x + .62 * face, y + 1.54, z], [x + .1 * face, y + 1.79, z]], .04, 12);
    }
    post('dark', x, y + 1.78, z, .2, .16);
    put('steel', new THREE.TorusGeometry(.135, .045, 5, 12), x, y + 1.94, z);
  }
  for (const z of [-33.3, -37.84]) {
    const x = s * 2.91;
    const y = deckHeight(z);
    block('frame', x, y + .13, z, 1.11, .25, 1.14);
    post('dark', x, y + .67, z, .34, .93);
    post('steel', x, y + 1.16, z, .48, .11);
    post('dark', x, y + .3, z, .47, .09);
  }
  for (const x of [2.1, 3.4, 4.75, 6.08, 7.18]) {
    block('rail', s * x, D + .9, AFT + .24, .065, 1.09, .065);
  }
  for (const y of [.91, 1.44]) block('rail', s * 4.64, D + y, AFT + .24, 5.1, .065, .065);
  for (let i = 0; i < 7; i++) {
    block('frame', s * (4.64 + (i - 3) * .75), D + .21, AFT - .025, .43, .25, .07);
  }
}

// Bow lead, fairleads and mooring bitts. Follow the sheer up to the bow, including under the chute.
export function foredeck(group, materials) {
  const {block, post, strut, drum} = workshop(group, materials);
  for (const s of SIDES) {
    for (const z of [23.4, 26.4, 29.4, 32.4, 35.4]) {
      const y = deckHeight(z);
      const end = Math.min(35.8, z + 3);
      if (end > z) strut('steel', [s * .76, y + .45, z], [s * .76, deckHeight(end) + .45, end], .11, .69);
      block('dark', s * .76, y + .32, z, .17, .51, .18);
      if (s > 0) drum('rubber', 0, y + .31, z, .16, 1.49, 12);
    }
    for (const z of [23.6, 28.2]) {
      const y = deckHeight(z);
      const x = s * (z > 26 ? 3.95 : 4.66);
      block('frame', x, y + .19, z, 1.02, .29, 1.69);
      for (const dz of [-.44, .44]) {
        post('dark', x, y + .67, z + dz, .21, .85);
        post('steel', x, y + 1.11, z + dz, .31, .1);
      }
    }
    for (const z of [23, 25, 27, 29, 31, 33]) {
      const x = s * (halfBreadth(z, deckHeight(z), 1) - .2);
      block('steel', x, deckHeight(z) + .62, z, .12, 1.16, .21);
    }
    strut('white', [s * 1.7, deckHeight(35) - 1.88, 35], [s * 1.7, deckHeight(35) - .46, 40], .25, .61);
    for (const x of [1.44, 2.48]) {
      block('frame', s * x, D + 1.66, 22.78, .09, 2.12, .09);
    }
    block('frame', s * 1.96, D + 2.71, 22.78, 1.12, .093, .09);
  }
  // A chain locker hatch alongside the laid-up bow gear.
  for (const s of SIDES) {
    const y = deckHeight(25.7);
    block('steel', s * 2.39, y + .23, 25.7, 1.59, .43, 2.73);
    block('white', s * 2.39, y + .48, 25.7, 1.71, .11, 2.87);
    for (const dz of [-.92, 0, .92]) block('steel', s * 2.39, y + .57, 25.7 + dz, 1.48, .065, .14);
  }
}

// An aft-facing splicing room, stairs, ventilators and comms on the wheelhouse.
export function outfitHouse(group, materials, bridgeY) {
  const {block, post, strut, put} = workshop(group, materials);
  block('white', 0, D + 1.58, 4.33, 10.2, 3.14, 3.56);
  block('white', 0, D + 3.27, 4.27, 10.8, .19, 4.1);
  block('dark', 0, D + 3.14, 2.41, 10.36, .13, .23);
  for (let i = -2; i <= 2; i++) {
    block('dark', i * 1.31, D + 1.97, 2.52, 1.19, 1.14, .1);
    block('glass', i * 1.31, D + 1.97, 2.45, 1.07, .99, .08);
  }
  for (const s of SIDES) {
    block('steel', s * 4.18, D + 1.16, 2.5, 1.17, 2.23, .18);
    block('white', s * 4.18, D + 1.17, 2.39, 1.03, 2.1, .1);
    block('glass', s * 4.18, D + 1.69, 2.31, .56, .57, .08);
    block('dark', s * 4.49, D + 1.04, 2.29, .25, .07, .09);
    for (let i = 0; i < 12; i++) {
      block('steel', s * 5.94, D + (i + 1) * .27, 1.9 + i * .33, 1.05, .1, .36);
    }
    for (const edge of [5.4, 6.48]) {
      strut('steel', [s * edge, D, 1.68], [s * edge, D + 3.25, 5.73], .13, .2);
      strut('rail', [s * edge, D + 1.08, 1.68], [s * edge, D + 4.33, 5.73], .067);
      for (let j = 0; j <= 3; j++) block('rail', s * edge, D + .54 + j * 1.08, 1.68 + j * 1.35, .06, 1.1, .06);
    }
    block('white', s * 3.55, D + 3.94, 4.45, 2.1, 1.2, 2.04);
    for (let i = 0; i < 6; i++) block('dark', s * 3.55, D + 3.57 + i * .15, 3.39, 1.74, .078, .1);
    post('dark', s * .77, bridgeY + 5.08, 9.42, .49, 1.64);
    post('white', s * 3.74, bridgeY + 3.84, 17.5, .51, 1.1);
    put('white', new THREE.SphereGeometry(.94, 16, 10), s * 3.74, bridgeY + 4.85, 17.5);
    for (const z of [15.28, 20.14]) post('steel', s * 4.62, bridgeY + 5.5, z, .047, 4.62, 6);
    for (const z of [15.66, 16.96, 18.26, 19.56]) {
      block('white', s * 5.64, bridgeY + 1.99, z, .09, 1.36, .11);
    }
    for (let i = 0; i < 4; i++) block('glass', s * 8.18, D + 5.52, 9.85 + i * 1.03, .08, .41, .79);
    for (const z of [9.2, 13.6]) {
      strut('rail', [s * 6.22, D + 6.24, z], [s * 7.48, D + 6.33, z], .17);
      strut('cable', [s * 7.48, D + 6.33, z], [s * 7.48, D + 5.15, z], .065);
    }
  }
  for (let i = -4; i <= 4; i++) {
    block('white', i * 1.13, bridgeY + 2, 21.11, .105, 1.7, .12).rotation.x = .28;
    block('white', i * 1.13, bridgeY + 2, 14.25, .105, 1.39, .08);
  }
}

// Hinged access covers on the tensioner and the hydraulic return lines behind them.
function tensionerPanels(kit, s, working) {
  const {block, line, drum} = kit;
  for (const z of [-27.12, -28.61, -30.06]) {
    block('dark', s * 1.17, D + .88, z, .052, 1.12, 1.34);
    block('frame', s * 1.21, D + .88, z, .05, 1.06, 1.28);
    for (const edge of [-.47, .47]) {
      block('steel', s * 1.26, D + .92 + edge, z + .41, .09, .11, .28);
      drum('dark', s * 1.26, D + .88 + edge * .83, z - .46, .044, .086, 6);
    }
    for (let i = 0; i < 4; i++) block('dark', s * 1.25, D + .7 + i * .11, z, .04, .045, .53);
  }
  for (const y of [.34, .5]) {
    line('cable', [[s * 1.22, D + y, -30.66], [s * 1.43, D + y, -30.94], [s * 1.42, D + .25, -31.7],
      [s * 1.1, D + .1, -32.42]], .047, 12);
  }
  for (let i = 0; i < 8; i++) {
    const a = i * Math.PI / 4;
    if (!working) drum('steel', s * 1.17, wheelY + 1.42 * Math.sin(a), AFT + 1.42 * Math.cos(a), .083, .15, 6);
    drum('dark', s * 5.51, deckHeight(-36.5) + 1.05 + .365 * Math.sin(a), -36.5 + .365 * Math.cos(a), .047, .08, 6);
  }
}

// Freeing ports, transom rub strips and rings by the working rails.
function transom(kit, s) {
  const {block, put, roll, strut} = kit;
  for (let j = 0; j < 3; j++) {
    const x = s * (2.56 + j * 1.65);
    block('dark', x, 4.66, AFT - .03, .72, .3, .08);
    block('steel', x, 4.45, AFT - .05, .84, .09, .16);
    block('rubber', x + s * .73, 2.94, AFT - .09, .24, 3.94, .22);
  }
  for (const z of [-37.5, -31.8]) {
    roll('orange', s * 7.4, deckHeight(z) + .67, z, .39, .099, 20);
    for (const dz of [-.39, .39]) {
      block('white', s * 7.4, deckHeight(z) + .67, z + dz, .21, .1, .195);
    }
  }
  for (const z of [-16, -11, 1]) {
    const x = s * 7.67;
    const y = deckHeight(z);
    roll('rubber', x, y - .42, z, .55, .18, 18);
    for (const dz of [-.35, .35]) strut('steel', [s * 7.48, y + 1.1, z + dz], [x, y + .03, z + dz], .06);
  }
  put('orange', new THREE.TorusGeometry(.4, .1, 5, 20), s * 6.08, D + .93, AFT + .17);
}

// Keep editable assembly boundaries only for the authoring export. Shipping meshes still batch by finish.
export function section(parent, name) {
  if (!parent.userData.separateParts) return parent;
  const group = new THREE.Group();
  group.name = name;
  group.userData.separateParts = true;
  parent.add(group);
  return group;
}

export function outfitStern(group, materials, working) {
  function parts(name) {
    return workshop(section(group, name), materials);
  }
  for (const s of SIDES) {
    const side = s > 0 ? 'port' : 'starboard';
    recoveryWinch(parts('winch-' + side), s);
    recoveryStores(parts('stores-' + side), s);
    tensionerPanels(parts('tensioner-' + side), s, working);
    transom(parts('transom-' + side), s);
  }
  // Moving subassemblies without baked vertex shading need their own solid paints.
  const jointPaint = working ? Object.fromEntries(Object.entries(materials).map(
    ([key, value]) => [key, value.clone()])) : null;
  function batchJoint(parts) {
    batchFittings(parts, jointPaint, false);
  }
  const rig = working ? rigRecovery(group, parts => workshop(parts, jointPaint), batchJoint) : null;
  payout(parts('cable-route'), rig);
  const lamps = sternFrame(parts('stern-fixed'), rig);
  if (rig) {
    for (const part of [rig.boom.parts, rig.wheel.parts]) {
      for (const mesh of part.children) {
        const name = Object.keys(jointPaint).find(key => jointPaint[key] === mesh.material);
        mesh.material = materials[name];
      }
      batchFittings(part, materials);
    }
    rig.update(0);
  }
  return {lamps, rig};
}
