// Collision-derived pen surfaces, alpha netting and bounded flow-driven visual displacement.
import * as THREE from 'three';
import {mergeGeometries} from 'three/addons/utils/BufferGeometryUtils.js';

const P = (p) => new THREE.Vector3(-p[1], -p[2], p[0]);
const UP = new THREE.Vector3(0, 1, 0);

// Net look (visual assumptions, not site measurements): 40 mm bar knotless mesh with about 3 mm twine, dark
// dyed nylon, 26 mm ropes along the panel joints and every 4 m of depth, fouling strongest near the surface.
const NET_TILE_M = 0.32;
const NET_PANEL_HALF_M = 18 * Math.sin(Math.PI / 48);
const INTACT_EDGE_DISTANCE_M = 1; // Outside the fray band used by torn panels.

const NET_VERTEX_HEAD = `varying float penDepth;
varying float penFloor;
varying vec2 penUv;
varying vec3 penWorld;
`;
const NET_VERTEX_BODY = `#include <begin_vertex>
penDepth = -position.y;
penFloor = abs(normal.y);
penUv = uv;
penWorld = position;`;
const NET_FRAGMENT_HEAD = `varying float penDepth;
varying float penFloor;
varying vec2 penUv;
varying vec3 penWorld;
float penHash(vec2 p) {
  return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453);
}
float penNoise(vec2 p) {
  vec2 i = floor(p);
  vec2 f = fract(p);
  f = f * f * (3.0 - 2.0 * f);
  float top = mix(penHash(i), penHash(i + vec2(1.0, 0.0)), f.x);
  float bottom = mix(penHash(i + vec2(0.0, 1.0)), penHash(i + vec2(1.0, 1.0)), f.x);
  return mix(top, bottom, f.y);
}
// Smooth multi-octave field for soft algae and mussel patches (no square cells).
float penFbm(vec2 p) {
  float sum = 0.0;
  float amp = 0.5;
  for (int octave = 0; octave < 4; octave++) {
    sum += amp * penNoise(p);
    p = p * 2.07 + vec2(19.3, 7.1);
    amp *= 0.5;
  }
  return sum;
}
`;
// Resolve individual diamond bars in metre coordinates out to four metres. At grazing angles and at
// distance the filtered texture supplies the net's solidity, while growth still follows the panel.
const NET_FRAGMENT_MAP = `
#ifdef USE_MAP
  bool penIsFloor = penFloor > 0.5;
  float penAcross = penIsFloor ? penUv.y : penUv.x;
  float penAlong = penIsFloor ? penUv.x : penDepth;
  float penHalf = penIsFloor ? 1.0 : PEN_PANEL_HALF;
  float penBay = clamp(1.0 - (penAcross / penHalf) * (penAcross / penHalf), 0.0, 1.0);
  float penSag = penIsFloor ? 0.0 : 0.09 * penBay;
  vec2 penField = penIsFloor
    ? penWorld.xz * 0.55
    : vec2(penWorld.x + penWorld.z * 0.55, penWorld.y) * 0.55;
  // Broad, smooth growth field; fine detail only tints colour, never carves square patches.
  float penSoft = penFbm(penField * 0.85 + 2.4);
  float penDetail = penFbm(penField * 2.2 + 8.1);
  float penMussel = penFbm(penField * 1.7 + 15.0);
  vec2 penWander = vec2(penNoise(penField * 2.4 + 3.0), penNoise(penField * 2.4 + 19.0)) - 0.5;
  vec2 penPoint = vec2(penAcross, penAlong + penSag) + 0.06 * penWander
    + 0.015 * vec2(penDetail - 0.5, penSoft - 0.5);
  // Cut ends lose tension: strands unravel and hang along a damaged lip (metres in penUv.y).
  float penFray = penIsFloor ? 0.0 : 1.0 - smoothstep(0.04, 0.85, penUv.y);
  penPoint.x += penFray * (0.05 * sin(penAcross * 19.0) + 0.08 * (penDetail - 0.5));
  penPoint.y += penFray * (0.07 * sin(penAcross * 13.0) + 0.05 * penSoft);

  vec4 penTex = texture2D(map, penPoint / PEN_TILE);
  vec2 diamonds = vec2(penPoint.x + penPoint.y, penPoint.x - penPoint.y) / 0.075;
  vec2 edge = abs(fract(diamonds + 0.5) - 0.5);
  vec2 aa = max(fwidth(diamonds), vec2(0.001));
  float netRange = length(cameraPosition - penWorld);
  // Fouling is strongest under the float collar and fades with depth (algae / mussels). The bottom net
  // collects settled silt and feed fines instead of growth.
  float penGrowth = penIsFloor ? 0.0 : mix(1.0, 0.05, smoothstep(0.5, 9.0, penDepth));
  float algaeMask = smoothstep(0.28, 0.82, penSoft);
  float musselMask = smoothstep(0.48, 0.9, penMussel) * smoothstep(0.25, 0.7, penSoft);
  float penFoul = clamp(penGrowth * (0.25 + 0.55 * algaeMask + 0.4 * musselMask), 0.0, 1.0);
  // Growth thickens the twine into uneven, hairy cords.
  float penHair = penNoise(penPoint * 90.0) * 0.6 + penNoise(penPoint * 260.0) * 0.4;
  float penWidth = 0.028 + penGrowth * (0.03 + 0.08 * algaeMask * penHair);
  vec2 strands = 1.0 - smoothstep(vec2(penWidth), vec2(penWidth) + aa, edge);
  // Mussel clumps hang from the knots: dense under the collar, rare below a few metres.
  vec2 penKnot = floor(diamonds + 0.5);
  vec2 penKnotOffset = fract(diamonds + 0.5) - 0.5;
  vec2 penKnotMetric = vec2(penKnotOffset.x + penKnotOffset.y, penKnotOffset.x - penKnotOffset.y) * 0.5;
  float penKnotPick = penHash(penKnot * 1.37 + 4.1);
  float penMusselOn = step(penKnotPick, penGrowth * penGrowth * (0.15 + 0.65 * musselMask));
  float penMusselSize = 0.09 + 0.06 * penHash(penKnot + 9.7);
  // One or two blue-black shells hang point-up from the knot (byssus at the twine), each a narrow teardrop
  // at its own random angle and size.
  float penShellDistance = 9.0;
  for (int k = 0; k < 2; k++) {
    float tilt = 1.4 * (penHash(penKnot + float(k) * 3.1) - 0.5) + (float(k) - 0.5) * 0.6;
    vec2 axis = vec2(sin(tilt), cos(tilt));
    float size = penMusselSize * (0.75 + 0.5 * penHash(penKnot + float(k) * 7.7));
    vec2 rel = penKnotMetric - axis * size * 1.1;
    float along = dot(rel, axis);
    float across = dot(rel, vec2(axis.y, -axis.x));
    float taper = 0.24 + 0.2 * clamp(along / size + 0.5, 0.0, 1.0);
    float shell = length(vec2(across / taper, along)) - size;
    penShellDistance = min(penShellDistance, k == 1 && penKnotPick > 0.6 * penGrowth ? 9.0 : shell);
  }
  float penShell = penMusselOn * (1.0 - smoothstep(0.0, aa.x, penShellDistance));
  // Filamentous weed hangs through the meshes in patches.
  // Algae mats clog whole meshes near the surface: fibrous, hanging, thinning with depth.
  float penWeedZone = penGrowth * penGrowth * smoothstep(0.45, 0.8, penFbm(penField * 1.8 + 31.0));
  float penFibre = smoothstep(0.3, 0.75, penNoise(vec2(penPoint.x * 70.0, penPoint.y * 9.0)));
  float penStrandId = floor(penPoint.x * 40.0);
  float penWeed = penWeedZone * (0.45 + 0.55 * penFibre);
  float penNear = 1.0 - smoothstep(3.0, 7.0, netRange);

  float penFar = clamp(penTex.a * (1.4 + 1.8 * penFoul), 0.0, 1.0);
  float penBars = max(strands.x, strands.y);
  // Near a tear whole meshes are broken out; a broken mesh keeps short stubs at its knots.
  float penBroken = step(penHash(penKnot * 0.71 + 2.3), penFray * 0.95);
  float penStub = 1.0 - smoothstep(0.16, 0.2, length(penKnotOffset) + 0.08 * penHash(penKnot + 1.9));
  penBars *= mix(1.0, penStub, penBroken);
  penBars = max(penBars, max(penShell, 0.85 * penWeed) * penNear * (1.0 - penFray));
  float penAlpha = mix(penBars, min(0.34, penFar), smoothstep(4.0, 9.0, netRange));
  // Soft film follows the low-frequency field only — no hard tuft cutouts.
  float penFilm = penFoul * algaeMask * mix(0.55, 0.2, smoothstep(4.0, 10.0, netRange));
  penAlpha = max(penAlpha, 0.55 * penFilm * (1.0 - 0.7 * penFray));
  // A thicker, lighter lip along the cut so the opening reads from a few metres away.
  float penLip = penFray * penFray * (0.55 + 0.45 * sin(penAcross * 28.0));
  penAlpha = max(penAlpha, 0.9 * penLip * mix(1.0, 0.45, smoothstep(5.0, 12.0, netRange)));
  float penJoint = penHalf - abs(penAcross);
  float penBand = abs(fract((penAlong + 0.6 * penSag) / 4.0 + 0.5) - 0.5) * 4.0;
  float penRopeDistance = penIsFloor ? penJoint : min(penJoint, penBand);
  float penRope = clamp((0.016 - penRopeDistance) / max(fwidth(penRopeDistance), 1e-4) + 0.5, 0.0, 1.0);
  vec3 penAlgae = mix(vec3(0.16, 0.14, 0.075), vec3(0.14, 0.19, 0.07), clamp(1.0 - penDepth / 6.0, 0.0, 1.0));
  vec3 penMusselTone = mix(vec3(0.16, 0.13, 0.09), vec3(0.28, 0.22, 0.13), musselMask);
  vec3 penTwine = mix(vec3(0.03, 0.035, 0.033), mix(penAlgae, penMusselTone, 0.55 * musselMask), penFoul);
  penTwine *= 0.55 + 0.45 * penTex.r;
  // Fouled cord: olive-brown fuzz whose strength follows the growth gradient from the collar down.
  vec3 penFuzz = mix(vec3(0.2, 0.18, 0.085), vec3(0.13, 0.19, 0.07), algaeMask) * (0.65 + 0.6 * penHair);
  penTwine = mix(penTwine, penFuzz, clamp(penGrowth * 1.15, 0.0, 1.0) * (1.0 - penFray));
  vec3 penWeedTone = mix(vec3(0.12, 0.17, 0.06), vec3(0.2, 0.16, 0.07), penHash(vec2(penStrandId, 5.0)));
  penWeedTone *= 0.7 + 0.5 * penFibre;
  penTwine = mix(penTwine, penWeedTone, penWeed * penNear * (1.0 - max(strands.x, strands.y)));
  // Blue-black valves with a thin brown periostracum edge that keeps neighbouring shells apart.
  vec3 penShellTone = mix(vec3(0.045, 0.055, 0.075), vec3(0.16, 0.12, 0.07),
    smoothstep(-0.018, -0.004, penShellDistance));
  penTwine = mix(penTwine, penShellTone, penShell * penNear);
  // Silt and feed fines settle on the bottom net: a low-contrast mud tone instead of bright cord.
  // Seen from above the bottom net faces the daylight, so its cord is kept dark and the silt film soft.
  float penSilt = penIsFloor ? smoothstep(0.4, 0.85, penSoft) * (0.6 + 0.4 * penDetail) : 0.0;
  penTwine = penIsFloor ? mix(vec3(0.016, 0.016, 0.014), vec3(0.05, 0.045, 0.034), penSilt) : penTwine;
  penTwine = mix(penTwine, vec3(0.34, 0.28, 0.12), penLip);
  penTwine = mix(penTwine, vec3(0.22, 0.17, 0.08), penFray * (1.0 - penLip) * 0.5);
  vec3 penRopeColor = mix(vec3(0.2, 0.21, 0.18), penAlgae * 1.2, 0.65 * penFoul);
  penRopeColor = penIsFloor ? vec3(0.02, 0.02, 0.017) : penRopeColor;
  diffuseColor.rgb *= mix(penTwine, penRopeColor, penRope);
  float penLoose = smoothstep(0.15, 0.8, penDetail + 0.25 * sin(70.0 * penAcross + 9.0 * penAlong));
  penAlpha = max(penAlpha, 0.45 * penSilt);
  // Looking down, every opaque cord shows the bright near-water veil against the dark seabed; the bottom
  // net's thin cord is drawn part-transparent so it reads as netting, not a glowing grid.
  float penFloorFade = penIsFloor ? 0.5 : 1.0;
  diffuseColor.a *= max(penAlpha * mix(1.0, penLoose, penFray * (1.0 - penLip)), penRope) * penFloorFade;
#endif
`;

export function penMaterial(kind) {
  const colors = {pen_net: 0xffffff, pen_frame: 0x182b30, pen_rail: 0xb08d2c, pen_sinker: 0x47463c,
    pen_rope: 0x78705a, pen_buoy: 0xc79532, pen_anchor: 0x595950};
  const material = new THREE.MeshStandardMaterial({color: colors[kind], roughness: kind === 'pen_frame' ? .36 : .88});
  material.userData.structureKind = kind;
  if (kind === 'pen_net') dressNetMaterial(material);
  return material;
}

function dressNetMaterial(material) {
  material.side = THREE.DoubleSide;
  // Enable the alpha-test chunk; the shader replaces it with a low cutoff for the distant haze.
  material.alphaTest = .35;
  material.transparent = true;
  material.depthWrite = false;
  material.defines = {PEN_TILE: NET_TILE_M.toFixed(4), PEN_PANEL_HALF: NET_PANEL_HALF_M.toFixed(4)};
  if (typeof document !== 'undefined') {
    const texture = new THREE.TextureLoader().load('models/aquaculture/net.webp');
    texture.wrapS = texture.wrapT = THREE.RepeatWrapping;
    texture.colorSpace = THREE.NoColorSpace;
    texture.anisotropy = 4;
    material.map = texture;
    material.addEventListener('dispose', () => texture.dispose());
  }
  material.onBeforeCompile = function patchNetShader(shader) {
    shader.vertexShader = NET_VERTEX_HEAD + shader.vertexShader.replace('#include <begin_vertex>', NET_VERTEX_BODY);
    shader.fragmentShader = NET_FRAGMENT_HEAD + shader.fragmentShader
      .replace('#include <map_fragment>', NET_FRAGMENT_MAP)
      .replace('#include <alphatest_fragment>', 'if (diffuseColor.a < 0.03) discard;');
  };
  material.customProgramCacheKey = () => 'pen-net-v6';
}

// A cut net loses tension and the lip rolls outward on itself. The roll stays inside SCENE_TOLERANCE (0.1 m) of
// the panel's collider (radius under 5 cm) and within 0.25 m of the cut, so the collider edge is still drawn
// (tests/test_scene_consistency.py).
const TEAR_ROLL_M = 0.26;

function curlLip(pos, i, edgeDistance, toward, lip) {
  const across = pos.getZ(i);
  const start = 0.13 + 0.1 * Math.abs(Math.sin(across * 3.1 + lip * 1.7)) + 0.02 * Math.sin(across * 23.0);
  const rolled = start - edgeDistance;
  if (rolled <= 0) return;
  const radius = 0.03 + 0.012 * Math.sin(across * 5.3 + 0.8);
  const angle = rolled / radius;
  const shrink = Math.max(0.35, 1 - 0.07 * angle);
  const base = lip - toward * start;
  pos.setY(i, base + toward * radius * shrink * Math.sin(angle));
  pos.setX(i, pos.getX(i) + radius * (1 - shrink * Math.cos(angle)));
}

// Rotationally moulded mooring float with rounded shoulders and a rope eye below the waterline.
function buoyGeometry(radius, length) {
  const half = length * .5 + radius;
  const profile = [[.03, -.83], [.26, -.76], [.65, -.56], [.94, -.30], [1, .16],
    [.96, .40], [.74, .68], [.42, .82], [.15, .86], [0, .86]];
  const body = new THREE.LatheGeometry(profile.map(([r, y]) => new THREE.Vector2(radius * r, half * y)), 20);
  const eye = new THREE.TorusGeometry(radius * .16, radius * .052, 6, 12);
  eye.translate(0, -half * .87, 0);
  const geometry = mergeGeometries([body, eye]);
  body.dispose();
  eye.dispose();
  return geometry;
}

// In the retrieval exercise the host's bed is the sediment on the net, nine metres
// above the local seabed. This permeable layer has no duplicate solid floor collider.
export function insidePenFloor(world) {
  const info = world.scenario?.aquaculture;
  if (!info || world.scenario.key !== 'aquaculture_pen_inside') return null;
  if (Math.abs(info.net_depth - world.seabed_depth) > .02) return null;
  const [north, east] = info.center;
  const cloth = new THREE.CircleGeometry(info.radius, 48);
  cloth.rotateX(-Math.PI / 2);
  cloth.translate(-east, .029 - info.net_depth, north);
  const pos = cloth.attributes.position;
  for (let i = 0; i < pos.count; i++) {
    cloth.attributes.uv.setXY(i, pos.getZ(i) - north, pos.getX(i) + east);
  }
  const floor = new THREE.Mesh(cloth, penMaterial('pen_net'));
  floor.receiveShadow = true;
  return floor;
}

export function buildPenPart(set, ob) {
  let geometry;
  const torn = Boolean(ob.torn_edge);
  if (ob.type === 'box') {
    if (ob.kind === 'pen_net' && ob.half[2] < .1) {
      geometry = new THREE.PlaneGeometry(ob.half[0] * 2, ob.half[1] * 2, Math.ceil(2 * ob.half[0]), 2);
      geometry.rotateX(-Math.PI / 2);
      geometry.rotateY(Math.PI / 2);
    } else if (ob.kind === 'pen_net') {
      const rows = torn ? 32 : Math.ceil(ob.half[2] * 2);
      geometry = new THREE.PlaneGeometry(ob.half[0] * 2, ob.half[2] * 2, torn ? 28 : 4, rows);
      geometry.rotateY(Math.PI / 2);
    } else {
      geometry = new THREE.BoxGeometry(ob.half[1] * 2, ob.half[2] * 2, ob.half[0] * 2);
    }
    const uv = geometry.attributes.uv;
    const pos = geometry.attributes.position;
    const upper = ob.torn_edge === 'bottom';
    const lip = upper ? -ob.half[2] : ob.half[2];
    for (let i = 0; i < uv.count; i++) {
      // Torn panels crowd their rows toward the lip so the rolled edge is smooth.
      if (torn && ob.half[2] >= .1) pos.setY(i, lip + (pos.getY(i) - lip) * (Math.abs(pos.getY(i) - lip) /
        (2 * ob.half[2])) ** 2);
      const y = pos.getY(i);
      // Wall U is metres across. V only drives lip fraying; a large constant disables it on intact walls.
      const edgeDistance = torn ? Math.abs(y - lip) : INTACT_EDGE_DISTANCE_M;
      uv.setXY(i, pos.getZ(i), ob.half[2] < .1 ? pos.getX(i) : edgeDistance);
      if (torn && edgeDistance < TEAR_ROLL_M) curlLip(pos, i, edgeDistance, upper ? -1 : 1, lip);
    }
    geometry.rotateY(-ob.yaw_deg * Math.PI / 180);
    geometry.translate(...P(ob.center).toArray());
  } else {
    const a = P(ob.p0);
    const b = P(ob.p1);
    if (ob.kind === 'pen_rope' && ob.name.endsWith('-3')) {
      const parts = [];
      const count = Math.ceil(a.distanceTo(b) / .18);
      const axis = b.clone().sub(a).normalize();
      const orientation = new THREE.Quaternion().setFromUnitVectors(UP, axis);
      for (let i = 0; i <= count; i++) {
        const link = new THREE.TorusGeometry(.075, .025, 4, set.detailName === 'high' ? 8 : 6);
        link.scale(1, 1.6, 1);
        link.rotateY(i % 2 ? Math.PI / 2 : 0);
        link.applyQuaternion(orientation);
        link.translate(...a.clone().lerp(b, i / count).toArray());
        parts.push(link);
      }
      geometry = mergeGeometries(parts);
      for (const part of parts) part.dispose();
      set.addBatched(ob.kind, geometry, ob.kind, [ob.name], 'solid', [ob]);
      return;
    }
    if (ob.kind === 'pen_buoy') {
      geometry = buoyGeometry(ob.radius, a.distanceTo(b));
      if (b.y < a.y) geometry.rotateX(Math.PI);
    } else if (ob.kind === 'pen_frame') {
      // Fusion bead around each pipe end. A narrow overlapping sleeve closes the mitred joint.
      const length = a.distanceTo(b);
      const profile = [[0, 1.025], [.04, 1.045], [.07, 1], [length - .07, 1], [length, 1.025]];
      geometry = new THREE.LatheGeometry(profile.map(([s, r]) => new THREE.Vector2(r * ob.radius, s - length / 2)), 16);
    } else {
      geometry = new THREE.CapsuleGeometry(ob.radius, a.distanceTo(b), 2, 8);
    }
    geometry.applyQuaternion(new THREE.Quaternion().setFromUnitVectors(UP, b.clone().sub(a).normalize()));
    geometry.translate(...a.add(b).multiplyScalar(.5).toArray());
  }
  const kind = isHandrail(ob) ? 'pen_rail' : ob.kind;
  set.addBatched(kind, geometry, kind, [ob.name], 'solid', [ob]);
}

// The thin ring a metre above the water. It shares the frame's collider kind but is painted for visibility.
function isHandrail(ob) {
  return ob.kind === 'pen_frame' && ob.type === 'cylinder' && ob.radius < .1;
}

// Net cloth motion is slow; 12 Hz is enough to read the current and keeps the pen site under the UHD 620 budget.
// The throttle is kept per structure set and restarts when a different flow source is passed; a missing or
// unready flow puts the cloth back at rest immediately. A host net contact (state.net_contact, NED point and
// offset) pushes the cloth locally every frame while it lasts, then the panel relaxes back to rest.
const PEN_NET_HZ = 12;
const NET_CONTACT_RADIUS_SQ = 2.25;

function netContactPush(contact) {
  if (!contact?.point || !contact?.offset) return null;
  return {point: P(contact.point), offset: P(contact.offset)};
}

export function updatePenNet(set, flow, time, contact) {
  if (!set) return;
  const wall = performance.now();
  const push = netContactPush(contact);
  const pushed = Boolean(push || set.penNetPushed);
  set.penNetPushed = Boolean(push);
  const moving = Boolean(flow?.ready);
  if (moving) {
    const recent = wall - (set.penNetLast ?? -Infinity) < 1000 / PEN_NET_HZ;
    if (recent && set.penNetFlow === flow && !pushed) return;
    set.penNetLast = wall;
    set.penNetFlow = flow;
  } else {
    set.penNetFlow = null;
  }
  const velocity = [0, 0, 0];
  for (const mesh of set.group.children) {
    if (mesh.material?.userData.structureKind !== 'pen_net') continue;
    const position = mesh.geometry.attributes.position;
    const uv = mesh.geometry.attributes.uv;
    if (!moving && !push) {
      if (mesh.userData.penRest) {
        position.array.set(mesh.userData.penRest);
        position.needsUpdate = true;
        delete mesh.userData.penRest;
      }
      continue;
    }
    const rest = mesh.userData.penRest ||= position.array.slice();
    for (let i = 0; i < position.count; i++) {
      const x = rest[i * 3];
      const y = rest[i * 3 + 1];
      const z = rest[i * 3 + 2];
      let sway = 0;
      if (moving && y < 0 && y > -16) {
        const across = Math.min(1, Math.abs(uv.getX(i)) / NET_PANEL_HALF_M);
        const belly = 1 - across * across;
        if (belly > 0) {
          flow.sample(z, -x, -y, wall, velocity);
          const amplitude = .035 * belly * Math.sin(-Math.PI * y / 16);
          sway = amplitude * (.78 + .22 * Math.sin(time * .7 + z * .3 + x * .2));
        }
      }
      const dx = sway ? -sway * Math.tanh(velocity[1]) : 0;
      const dz = sway ? sway * Math.tanh(velocity[0]) : 0;
      const near = push ? (x - push.point.x) ** 2 + (y - push.point.y) ** 2 + (z - push.point.z) ** 2 : Infinity;
      const load = Math.max(0, 1 - near / NET_CONTACT_RADIUS_SQ);
      if (load > 0) {
        position.setXYZ(i, x + dx + push.offset.x * load, y + push.offset.y * load, z + dz + push.offset.z * load);
      } else {
        position.setXYZ(i, x + dx, y, z + dz);
      }
    }
    position.needsUpdate = true;
  }
}
