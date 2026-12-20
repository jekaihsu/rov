// Original coastal species. The same lateral outline drives the body mesh, markings and far cards.
// Profiles use fractions of total length (station from nose, half-height, half-width, centre).
// Fins use [station, height, lateral spread]. Paired fins root just inside the flank and flare rearwards.
import * as THREE from 'three';
import {profileGeometry} from './fish_life.js';
import {cardGeometry} from './fish_kit.js';

export const COASTAL = Object.freeze({
  mullet: {
    length: .34, depth: .16, eye: [.083, .023, .021], wave: 1.1, sheen: .93,
    paint: ['#223639', '#91a099', '#dedccc', '#86877b'],
    profile: [[0, 0, 0, 0], [.012, .034, .026, .004], [.04, .061, .047, .004], [.09, .077, .06, .004],
      [.17, .093, .07, .002], [.29, .107, .076, 0], [.38, .11, .074, -.006], [.49, .104, .07, -.007],
      [.61, .083, .054, -.003], [.72, .057, .034, 0], [.79, .039, .02, 0], [.836, .037, .017, 0]],
    caudal: [[.806, .034], [.861, .058], [.947, .113], [1, .13], [.984, .088], [.932, .002],
      [.983, -.079], [.999, -.123], [.956, -.11], [.873, -.061], [.804, -.034]],
    dorsal: [[.329, .095], [.35, .155], [.37, .143], [.405, .12], [.478, .092]],
    dorsal2: [[.594, .071], [.622, .131], [.66, .108], [.705, .078], [.739, .061], [.703, .045]],
    anal: [[.568, -.074], [.6, -.137], [.626, -.122], [.673, -.092], [.713, -.077], [.704, -.052]],
    pectoral: [[.187, .021, .062], [.322, .002, .116], [.296, -.019, .113], [.242, -.031, .094],
      [.192, -.012, .062]],
    pelvic: [[.323, -.089, .02], [.395, -.137, .058], [.442, -.129, .072], [.372, -.092, .027]],
  },
  barracuda: {
    length: .51, depth: .13, eye: [.148, .018, .017], wave: 1.28, sheen: 1,
    paint: ['#233d45', '#9cadb2', '#dedfcc', '#9d9b62'],
    profile: [[0, 0, 0, 0], [.009, .012, .01, -.005], [.04, .017, .019, -.003],
      [.096, .032, .031, 0], [.15, .044, .039, .002], [.23, .057, .044, -.001], [.36, .061, .046, -.003],
      [.56, .054, .038, 0], [.68, .046, .029, 0], [.785, .026, .016, 0], [.846, .02, .013, 0]],
    caudal: [[.829, .016], [.895, .041], [.968, .096], [1, .107], [.95, .035], [.905, 0],
      [.95, -.039], [.999, -.108], [.967, -.093], [.894, -.041], [.827, -.016]],
    dorsal: [[.363, .051], [.395, .103], [.413, .089], [.46, .046]],
    dorsal2: [[.636, .043], [.665, .095], [.687, .077], [.714, .058], [.766, .039], [.748, .028]],
    anal: [[.644, -.04], [.685, -.079], [.716, -.058], [.77, -.035], [.748, -.028]],
    pectoral: [[.212, .005, .035], [.333, -.031, .075], [.299, -.039, .069], [.225, -.023, .036]],
    pelvic: [[.341, -.042, .017], [.421, -.077, .047], [.403, -.061, .039], [.379, -.042, .012]],
  },
  bannerfish: {
    length: .185, depth: .57, eye: [.154, .047, .036], wave: .88, sheen: .27,
    paint: ['#ccc7aa', '#f4eee2', '#fffcf2', '#eabc32'],
    profile: [[0, 0, 0, 0], [.047, .051, .023, 0], [.16, .154, .055, .03], [.325, .234, .081, .04],
      [.444, .259, .083, .024], [.59, .206, .067, .017], [.74, .113, .034, .012], [.83, .051, .02, 0]],
    caudal: [[.8, .049], [.959, .12], [.986, .078], [1, 0], [.985, -.081], [.961, -.119], [.805, -.047]],
    dorsal: [[.264, .222], [.347, .323], [.476, .479], [.594, .548], [.498, .457], [.43, .34], [.394, .221]],
    dorsal2: [[.417, .242], [.687, .252], [.78, .196], [.815, .052], [.676, .105]],
    anal: [[.398, -.18], [.568, -.292], [.741, -.21], [.802, -.06]],
    pectoral: [[.254, .02, .063], [.455, -.086, .146], [.432, -.113, .143], [.323, -.091, .108],
      [.267, -.039, .06]],
    pelvic: [[.27, -.14, .014], [.475, -.343, .066], [.428, -.226, .045], [.362, -.166, .013]],
  },
});

export function coastalSpecies(site, school, coastalId = 'school-3') {
  if (school.species || school.pen || school.wild) return null;
  if (school.id !== coastalId) return null;
  // Choose once, from the spawn depth in metres, so a diving school never swaps species mid-shot.
  const depth = school.pos[2];
  if (!(depth > 0)) return null;
  if (site === 'reef' && depth <= 35) return 'bannerfish';
  if ((site === 'seagrass' || site === 'harbour') && depth <= 12) return 'mullet';
  if (site === 'offshore' && depth < 25) return 'barracuda';
  return null;
}

// Keep the two pectoral outlines last in the mesh so both LODs use the same hinge mask.
const fins = ['caudal', 'dorsal', 'dorsal2', 'anal', 'pelvic', 'pectoral'];
const cache = new Map();

function silhouette(ctx, profile, top) {
  ctx.beginPath();
  for (const s of profile) ctx.lineTo(s[0], top ? s[2] : s[3] + s[1]);
  for (let i = profile.length - 1; i >= 0; i--) {
    const s = profile[i];
    ctx.lineTo(s[0], top ? -s[2] : s[3] - s[1]);
  }
  ctx.closePath();
}

function pigment(ctx, id, fish) {
  const h = fish.profile.reduce((m, s) => Math.max(m, s[1]), 0);
  const colours = ctx.createLinearGradient(0, h, 0, -h);
  colours.addColorStop(0, fish.paint[0]);
  colours.addColorStop(.51, fish.paint[1]);
  colours.addColorStop(.82, fish.paint[2]);
  ctx.fillStyle = colours;
  ctx.fillRect(0, -1, 1, 2);
  if (id === 'bannerfish') {
    ctx.fillStyle = '#1b252a';
    for (const [x, w, a] of [[.164, .064, .36], [.395, .142, .44], [.666, .116, .57]]) {
      ctx.save();
      ctx.translate(x, 0);
      ctx.rotate(a);
      ctx.fillRect(-w / 2, -1, w, 2);
      ctx.restore();
    }
  } else {
    ctx.fillStyle = '#1f2f3578';
    if (id === 'mullet') {
      for (let i = -3; i <= 3; i++) ctx.fillRect(.208, i * .018, .62, .005);
    } else {
      for (let i = 0; i < 16; i++) {
        ctx.beginPath();
        ctx.moveTo(.247 + .034 * i, .055);
        ctx.lineTo(.271 + .034 * i, .055);
        ctx.lineTo(.26 + .034 * i, i % 2 ? .004 : .016);
        ctx.fill();
      }
      ctx.fillRect(.2, -.005, .64, .008);
    }
  }
  ctx.lineWidth = .0016;
  for (let i = 0; i < 43; i++) {
    for (let j = -16; j <= 16; j++) {
      ctx.beginPath();
      ctx.arc(.197 + .015 * i + (j % 2) * .006, j * .014, .008, -.95, .95);
      ctx.strokeStyle = j % 3 ? '#ffffff45' : '#36452f40';
      ctx.stroke();
    }
  }
  const [x, y, r] = fish.eye;
  const cheek = ctx.createRadialGradient(x, y, r, x, y, 3 * r);
  cheek.addColorStop(0, '#eed4a02c');
  cheek.addColorStop(.53, '#3752544c');
  cheek.addColorStop(.75, '#f2ecd643');
  cheek.addColorStop(1, '#1c323b00');
  ctx.fillStyle = cheek;
  ctx.fillRect(0, -1, 1, 2);
  ctx.strokeStyle = '#202426bd';
  ctx.lineWidth = .005;
  ctx.beginPath();
  ctx.moveTo(0, -.003);
  ctx.lineTo(x * (id === 'barracuda' ? 1.08 : .89), -r * .72);
  ctx.moveTo(x + 2.66 * r, y + r * 1.31);
  ctx.quadraticCurveTo(x + 4 * r, 0, x + 2.6 * r, -3 * r);
  ctx.stroke();
  for (const [size, colour] of [[1.17, '#2c3538'], [1, '#d2b776'], [.69, '#0c1114'], [.24, '#f9f9f6']]) {
    ctx.fillStyle = colour;
    ctx.beginPath();
    ctx.arc(x, y + (size < .4 ? r * .38 : 0), r * size, 0, Math.PI * 2);
    ctx.fill();
  }
}

// Mesh atlas: upper 320 rows skin, lower 192 fin membranes. The card uses the kit's 5:3 side/top split.
// Draw the same outlines on both, but never project skin or stripes onto a pectoral crossing the flank.
const SKIN_ROWS = 320;
const FIN_ROWS = 192;

function paintFin(ctx, fish, id, part) {
  const points = fish[part];
  if (!points) return;
  ctx.save();
  ctx.beginPath();
  for (const [s, y] of points) ctx.lineTo(s, y);
  ctx.closePath();
  const pennant = id === 'bannerfish' && part === 'dorsal';
  const dark = id === 'bannerfish' && ['anal', 'pelvic'].includes(part);
  ctx.fillStyle = pennant ? '#f4f2de' : dark ? '#30363b' : fish.paint[3];
  ctx.fill();
  ctx.clip();
  const [x, y] = points[0];
  const final = points[points.length - 1];
  const ink = ctx.createLinearGradient(x, y, points[2][0], points[2][1]);
  ink.addColorStop(0, '#18242a5b');
  ink.addColorStop(.8, '#f4f8e337');
  ink.addColorStop(1, '#14273526');
  ctx.fillStyle = ink;
  ctx.fill();
  // Radiating rays follow the outer edge, including both lobes of a forked tail.
  ctx.strokeStyle = '#16233062';
  ctx.lineWidth = .0017;
  ctx.beginPath();
  for (let i = 0; i < points.length - 1; i++) {
    const [a, b] = points[i];
    const [c, d] = points[i + 1];
    const rays = Math.ceil(Math.hypot(c - a, d - b) / .011);
    for (let j = 0; j < rays; j++) {
      const tip = b + (d - b) * j / rays;
      const t = part === 'caudal' ? THREE.MathUtils.clamp(.5 - tip * 3, 0, 1) : .1;
      ctx.moveTo(x + (final[0] - x) * t, y + (final[1] - y) * t);
      ctx.lineTo(a + (c - a) * j / rays, tip);
    }
  }
  ctx.stroke();
  ctx.restore();
}

function paint(id, card) {
  const fish = COASTAL[id];
  const canvas = document.createElement('canvas');
  // The near mesh shares its normalised UV layout with the mid mesh. Far cards are
  // tens of pixels long and do not need a second full-resolution skin resident in memory.
  const scale = card ? .25 : .5;
  canvas.width = 512 * scale;
  canvas.height = (card ? 256 : SKIN_ROWS + FIN_ROWS) * scale;
  const ctx = canvas.getContext('2d');
  ctx.scale(scale, scale);
  const height = card ? 160 : SKIN_ROWS;
  ctx.save();
  ctx.translate(512, height / 2);
  ctx.scale(-512, -height / (fish.depth * 2));
  if (card) {
    for (const part of fins) paintFin(ctx, fish, id, part);
    silhouette(ctx, fish.profile, false);
    ctx.clip();
  }
  pigment(ctx, id, fish);
  ctx.restore();
  if (card) {
    ctx.translate(512, 208);
    ctx.scale(-512, 480);
    silhouette(ctx, fish.profile, true);
    ctx.fillStyle = fish.paint[0];
    ctx.fill();
    ctx.fillRect(.80, -.004, .20, .008);
  } else {
    ctx.translate(512, SKIN_ROWS + FIN_ROWS / 2);
    ctx.scale(-512, -FIN_ROWS / (2 * fish.depth));
    ctx.fillStyle = fish.paint[3];
    ctx.fillRect(0, -fish.depth, 1, fish.depth * 2);
    for (const part of fins) paintFin(ctx, fish, id, part);
  }
  const texture = new THREE.CanvasTexture(canvas);
  texture.colorSpace = THREE.SRGBColorSpace;
  texture.flipY = false;
  return texture;
}

function appendFins(out, fish) {
  // A triangle fan overlaps at the tail fork and the trailing dorsal filament. Triangulate the concave
  // silhouette once per fin. The shared mapped material already lights both faces.
  for (const key of fins) {
    const outline = fish[key];
    if (!outline) continue;
    const contour = outline.map(([s, y]) => new THREE.Vector2(s, y));
    const triangles = THREE.ShapeUtils.triangulateShape(contour, []);
    for (const side of outline[0].length === 3 ? [-1, 1] : [0]) {
      const start = out.positions.length / 3;
      for (const [s, y, spread = 0] of outline) {
        out.positions.push(side * spread * fish.length, y * fish.length, (.5 - s) * fish.length);
        out.colours.push(...fish.colours.fin);
        out.sheen.push(0);
      }
      for (const [a, b, c] of triangles) out.indices.push(start + a, start + b, start + c);
    }
  }
}

function attachPectorals(geometry, fish) {
  // Replace one float per vertex with two normalised bytes: reflectance and a pectoral flag.
  // The hinge is the line between the first and last points, mirrored in the shader for the other side.
  const {position, aSheen} = geometry.attributes;
  const first = position.count - 2 * fish.pectoral.length;
  const packed = new THREE.Uint8BufferAttribute(position.count * 2, 2, true);
  for (let i = 0; i < position.count; i++) packed.setXY(i, aSheen.getX(i), i >= first ? 1 : 0);
  geometry.setAttribute('aSheen', packed);
  const root = new THREE.Vector3().fromBufferAttribute(position, first + fish.pectoral.length);
  const axis = new THREE.Vector3().fromBufferAttribute(position, position.count - 1).sub(root).normalize();
  geometry.userData.pectoral = {root, axis};
}

export function coastalGeometry(id, level) {
  const fish = COASTAL[id];
  const swim = {length: 1, snout: .47, lambda: fish.wave, amp: id === 'bannerfish' ? .76 : .93};
  if (level === 'card') {
    const positions = [-.53, -fish.depth, -.1, .47, fish.depth, .1];
    const card = cardGeometry({positions, swim}, fish.length);
    card.userData.fishSpecies = id;
    return card;
  }
  const detail = level === 'full' ? {rings: 44, around: 22} : {rings: 20, around: 12};
  const source = {...fish, colours: {back: [0, 0, 0], flank: [1, 1, 1], belly: [1, 1, 1], fin: [0, 0, 0]}};
  const g = profileGeometry(id, source, {...detail, appendFins});
  const p = g.attributes.position;
  const uv = [];
  const bodyCount = 2 + detail.rings * detail.around;
  for (let i = 0; i < p.count; i++) {
    const v = .5 - p.getY(i) / (2 * fish.depth * fish.length);
    const row = i < bodyCount ? v * SKIN_ROWS : SKIN_ROWS + v * FIN_ROWS;
    uv.push(.5 + p.getZ(i) / fish.length, row / (SKIN_ROWS + FIN_ROWS));
  }
  g.translate(0, 0, -.03 * fish.length);
  attachPectorals(g, fish);
  g.setAttribute('uv', new THREE.Float32BufferAttribute(uv, 2));
  g.userData.fishSwim = {
    body: {snout: .47 * fish.length, length: fish.length, wave: 2 * Math.PI / fish.wave},
    envelope: [.02, -.08, .16].map(k => k * swim.amp),
  };
  return g;
}

export async function loadCoastal(id) {
  if (!cache.has(id)) {
    cache.set(id, {id, length: COASTAL[id].length, map: paint(id, false), cardMap: paint(id, true),
      full: coastalGeometry(id, 'full'), distance: coastalGeometry(id, 'distance'), card: coastalGeometry(id, 'card')});
  }
  return cache.get(id);
}
