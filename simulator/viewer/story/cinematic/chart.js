// Original illustrative chart of the fictional strait for storyboard films (docs/story/content-safety.md): three
// staggered long islands round a shallow inner sea (Wuting), the broken islets of the strait and the far
// archipelago (Sekava). Layers, back to front: depth-shaded sea with isobath bands, land with relief shading and
// a cast shadow, the wind farm, cable routes, an animated ship track and pulsing report markers. Canvas 2D only,
// drawn in 1600 x 900 frame units; every position here is invented and relative to the harbour.
import {STRINGS} from './copy.js';

const SEA_DEEP = '#0b2a3d';
const SEA_MID = '#14425a';
const SHOAL = ['rgba(64, 140, 160, 0.22)', 'rgba(96, 170, 182, 0.26)', 'rgba(150, 204, 204, 0.34)'];
const LAND_LIGHT = '#c9c19c';
const LAND_DARK = '#7d7d5c';
const INK = '#eef3ea';
const ACCENT = '#4fd1e0';
const WARN = '#ffb347';

// Islands as (centre, radii, angle, seed). Wuting's three long islands lie staggered round the inner sea; the
// middle one carries the harbour on its concave shore.
const ISLANDS = [
  {x: 470, y: 300, rx: 210, ry: 54, angle: -0.42, seed: 1, nation: 'wuting'},
  {x: 600, y: 470, rx: 250, ry: 62, angle: -0.38, seed: 2, nation: 'wuting', bay: 0.32},
  {x: 450, y: 650, rx: 200, ry: 50, angle: -0.35, seed: 3, nation: 'wuting'},
  {x: 980, y: 380, rx: 34, ry: 16, angle: 0.4, seed: 4},
  {x: 1030, y: 470, rx: 24, ry: 13, angle: -0.2, seed: 5},
  {x: 1005, y: 560, rx: 40, ry: 15, angle: 0.7, seed: 6},
  {x: 1075, y: 640, rx: 22, ry: 11, angle: 0.1, seed: 7},
  {x: 940, y: 690, rx: 26, ry: 12, angle: -0.5, seed: 8},
  {x: 1330, y: 300, rx: 150, ry: 46, angle: 0.5, seed: 9, nation: 'sekava'},
  {x: 1400, y: 520, rx: 170, ry: 52, angle: 0.42, seed: 10, nation: 'sekava'},
  {x: 1310, y: 720, rx: 120, ry: 40, angle: 0.3, seed: 11, nation: 'sekava'},
];
export const PLACES = Object.freeze({
  harbour: [668, 500],
  farm: [825, 278],
  strait: [1012, 508],
  outerEdge: [1120, 300],
});

function wobble(seed, angle) {
  return 1 + 0.09 * Math.sin(angle * 3 + seed * 1.7) + 0.05 * Math.sin(angle * 7 + seed * 3.1)
    + 0.03 * Math.sin(angle * 13 + seed * 5.3);
}

// Coastline of one island, grown by `grow` frame units for the isobath bands.
function outline(island, grow = 0) {
  const points = [];
  const cos = Math.cos(island.angle);
  const sin = Math.sin(island.angle);
  for (let i = 0; i < 72; i++) {
    const a = i / 72 * Math.PI * 2;
    let r = wobble(island.seed, a);
    if (island.bay && Math.cos(a - Math.PI / 2) > 0.6) r -= island.bay * (Math.cos(a - Math.PI / 2) - 0.6) * 2;
    const x = Math.cos(a) * (island.rx * r + grow);
    const y = Math.sin(a) * (island.ry * r + grow);
    points.push([island.x + x * cos - y * sin, island.y + x * sin + y * cos]);
  }
  return points;
}

// Reuse the same contour polygons for relief, the coastline and the chart clearance checks.
export const SHORELINES = ISLANDS.map(island => outline(island));

function trace(ctx, points) {
  ctx.beginPath();
  for (let i = 0; i < points.length; i++) {
    const [x, y] = points[i];
    const [nx, ny] = points[(i + 1) % points.length];
    if (i === 0) ctx.moveTo((x + nx) / 2, (y + ny) / 2);
    else ctx.quadraticCurveTo(x, y, (x + nx) / 2, (y + ny) / 2);
  }
  ctx.closePath();
}

function sea(ctx, box) {
  const gradient = ctx.createLinearGradient(box.x, box.y, box.x + box.w, box.y + box.h);
  gradient.addColorStop(0, SEA_MID);
  gradient.addColorStop(0.55, SEA_DEEP);
  gradient.addColorStop(1, '#081f2e');
  ctx.fillStyle = gradient;
  ctx.fillRect(box.x, box.y, box.w, box.h);
  // The inner sea is shallow and paler.
  const inner = ctx.createRadialGradient(560, 480, 20, 560, 480, 320);
  inner.addColorStop(0, 'rgba(70, 150, 160, 0.35)');
  inner.addColorStop(1, 'rgba(70, 150, 160, 0)');
  ctx.fillStyle = inner;
  ctx.fillRect(box.x, box.y, box.w, box.h);
}

function graticule(ctx, box) {
  ctx.strokeStyle = 'rgba(200, 230, 235, 0.07)';
  ctx.lineWidth = 1;
  for (let x = box.x + 40; x < box.x + box.w; x += 120) {
    ctx.beginPath();
    ctx.moveTo(x, box.y);
    ctx.lineTo(x, box.y + box.h);
    ctx.stroke();
  }
  for (let y = box.y + 30; y < box.y + box.h; y += 120) {
    ctx.beginPath();
    ctx.moveTo(box.x, y);
    ctx.lineTo(box.x + box.w, y);
    ctx.stroke();
  }
}

function shoals(ctx) {
  const bands = [42, 22, 9];
  for (let band = 0; band < bands.length; band++) {
    ctx.fillStyle = SHOAL[band];
    for (const island of ISLANDS) {
      trace(ctx, outline(island, bands[band] * Math.min(1, island.rx / 120 + 0.35)));
      ctx.fill();
    }
  }
  ctx.strokeStyle = 'rgba(190, 230, 236, 0.18)';
  ctx.setLineDash([3, 5]);
  for (const island of ISLANDS) {
    trace(ctx, outline(island, 30 * Math.min(1, island.rx / 120 + 0.35)));
    ctx.stroke();
  }
  ctx.setLineDash([]);
}

function land(ctx) {
  for (const [i, island] of ISLANDS.entries()) {
    const points = SHORELINES[i];
    ctx.save();
    ctx.shadowColor = 'rgba(0, 10, 18, 0.55)';
    ctx.shadowBlur = 18;
    ctx.shadowOffsetX = 7;
    ctx.shadowOffsetY = 10;
    trace(ctx, points);
    const relief = ctx.createLinearGradient(island.x - island.rx, island.y - island.ry, island.x + island.rx,
      island.y + island.ry);
    relief.addColorStop(0, LAND_LIGHT);
    relief.addColorStop(1, LAND_DARK);
    ctx.fillStyle = relief;
    ctx.fill();
    ctx.restore();
    // Ridge line and hill shading inside the larger islands.
    if (island.rx > 100) {
      ctx.save();
      trace(ctx, points);
      ctx.clip();
      const ridge = ctx.createRadialGradient(island.x - island.rx * 0.2, island.y - island.ry * 0.3, 4, island.x,
        island.y, island.rx);
      ridge.addColorStop(0, 'rgba(255, 250, 225, 0.35)');
      ridge.addColorStop(0.5, 'rgba(110, 120, 80, 0.15)');
      ridge.addColorStop(1, 'rgba(40, 50, 35, 0.35)');
      ctx.fillStyle = ridge;
      ctx.fillRect(island.x - island.rx * 1.3, island.y - island.rx, island.rx * 2.6, island.rx * 2);
      ctx.restore();
    }
    ctx.strokeStyle = 'rgba(245, 240, 214, 0.7)';
    ctx.lineWidth = 1.4;
    trace(ctx, points);
    ctx.stroke();
  }
}

// Keep the entire array on the shelf north of the middle island, including the last two rows.
export function farmSites() {
  const [cx, cy] = PLACES.farm;
  const points = [];
  for (let row = -2; row <= 2; row++) {
    for (let column = -3; column <= 3; column++) {
      const x = cx + column * 17 + row * 6;
      const y = cy + row * 15 - column * 4;
      points.push([x, y]);
    }
  }
  return points;
}

function farm(ctx) {
  ctx.fillStyle = 'rgba(238, 243, 234, 0.85)';
  for (const [x, y] of farmSites()) {
    ctx.beginPath();
    ctx.arc(x, y, 2.3, 0, Math.PI * 2);
    ctx.fill();
  }
}

function text(ctx, value, x, y, {size = 18, colour = INK, weight = 600, align = 'left', spacing = 0.06} = {}) {
  ctx.save();
  ctx.font = `${weight} ${size}px Inter, "Noto Sans TC", "Noto Sans JP", system-ui, sans-serif`;
  ctx.textAlign = align;
  ctx.letterSpacing = `${spacing}em`;
  ctx.lineWidth = 4;
  ctx.strokeStyle = 'rgba(5, 20, 30, 0.75)';
  ctx.strokeText(value, x, y);
  ctx.fillStyle = colour;
  ctx.fillText(value, x, y);
  ctx.restore();
}

function names(ctx) {
  text(ctx, STRINGS.mapWuting, 470, 560, {size: 26, spacing: 0.3});
  text(ctx, STRINGS.mapSekava, 1360, 420, {size: 24, spacing: 0.3, align: 'center'});
  text(ctx, STRINGS.mapStrait, 1010, 250, {size: 20, colour: '#bfe3e8', spacing: 0.4, align: 'center', weight: 500});
  text(ctx, STRINGS.mapHarbour, PLACES.harbour[0] + 14, PLACES.harbour[1] - 22, {size: 17});
  text(ctx, STRINGS.mapFarm, PLACES.farm[0], PLACES.farm[1] - 46, {size: 16, align: 'center', weight: 500});
  ctx.fillStyle = INK;
  ctx.beginPath();
  ctx.arc(PLACES.harbour[0], PLACES.harbour[1], 6, 0, Math.PI * 2);
  ctx.fill();
}

export function bezierPoint([a, b, c], u) {
  const v = 1 - u;
  return [v * v * a[0] + 2 * v * u * b[0] + u * u * c[0], v * v * a[1] + 2 * v * u * b[1] + u * u * c[1]];
}

// A route drawn from its start up to `progress` (0..1), with a soft glow under the line.
function route(ctx, curve, progress, {colour = ACCENT, dash = null, width = 3} = {}) {
  if (progress <= 0) return null;
  const steps = 80;
  ctx.save();
  ctx.lineCap = 'round';
  ctx.setLineDash(dash || []);
  for (const [lineWidth, alpha] of [[width * 4, 0.16], [width, 1]]) {
    ctx.beginPath();
    for (let i = 0; i <= steps * progress; i++) {
      const [x, y] = bezierPoint(curve, i / steps);
      if (i === 0) ctx.moveTo(x, y);
      else ctx.lineTo(x, y);
    }
    ctx.globalAlpha = alpha;
    ctx.strokeStyle = colour;
    ctx.lineWidth = lineWidth;
    ctx.stroke();
  }
  ctx.restore();
  return bezierPoint(curve, Math.min(1, progress));
}

function ship(ctx, curve, progress) {
  const head = bezierPoint(curve, progress);
  const back = bezierPoint(curve, Math.max(0, progress - 0.02));
  const angle = Math.atan2(head[1] - back[1], head[0] - back[0]);
  ctx.save();
  ctx.translate(head[0], head[1]);
  ctx.rotate(angle);
  ctx.fillStyle = '#ffffff';
  ctx.shadowColor = 'rgba(0, 0, 0, 0.5)';
  ctx.shadowBlur = 6;
  ctx.beginPath();
  ctx.moveTo(11, 0);
  ctx.lineTo(-7, -6);
  ctx.lineTo(-4, 0);
  ctx.lineTo(-7, 6);
  ctx.closePath();
  ctx.fill();
  ctx.restore();
}

// A report marker: rings that pulse outwards once it lights, with its label in a tag beside it.
function marker(ctx, [x, y], age, label, colour) {
  if (age < 0) return;
  const appear = Math.min(1, age / 0.5);
  ctx.save();
  for (let ring = 0; ring < 3; ring++) {
    const phase = (age * 0.8 + ring / 3) % 1;
    ctx.globalAlpha = (1 - phase) * 0.7 * appear;
    ctx.strokeStyle = colour;
    ctx.lineWidth = 2;
    ctx.beginPath();
    ctx.arc(x, y, 8 + phase * 38, 0, Math.PI * 2);
    ctx.stroke();
  }
  ctx.globalAlpha = appear;
  ctx.fillStyle = colour;
  ctx.beginPath();
  ctx.arc(x, y, 7, 0, Math.PI * 2);
  ctx.fill();
  ctx.font = '600 19px Inter, "Noto Sans TC", "Noto Sans JP", system-ui, sans-serif';
  const width = ctx.measureText(label).width + 28;
  const left = x + 22;
  ctx.fillStyle = 'rgba(6, 22, 32, 0.86)';
  ctx.fillRect(left, y - 34, width, 36);
  ctx.fillStyle = colour;
  ctx.fillRect(left, y - 34, 3, 36);
  ctx.fillStyle = INK;
  ctx.fillText(label, left + 14, y - 10);
  ctx.restore();
}

function furniture(ctx, box, title) {
  // Title block, north arrow, scale bar and the "original illustration" note.
  ctx.fillStyle = 'rgba(5, 18, 27, 0.8)';
  ctx.fillRect(box.x + 28, box.y + 26, 420, 66);
  ctx.fillStyle = ACCENT;
  ctx.fillRect(box.x + 28, box.y + 26, 3, 66);
  text(ctx, title, box.x + 48, box.y + 68, {size: 26, spacing: 0.08});
  const nx = box.x + box.w - 60;
  const ny = box.y + 70;
  ctx.fillStyle = INK;
  ctx.beginPath();
  ctx.moveTo(nx, ny - 28);
  ctx.lineTo(nx + 9, ny);
  ctx.lineTo(nx, ny - 6);
  ctx.lineTo(nx - 9, ny);
  ctx.closePath();
  ctx.fill();
  text(ctx, 'N', nx, ny + 24, {size: 16, align: 'center'});
  const sx = box.x + box.w - 250;
  const sy = box.y + box.h - 40;
  ctx.fillStyle = INK;
  ctx.fillRect(sx, sy, 160, 3);
  ctx.fillRect(sx, sy - 6, 2, 9);
  ctx.fillRect(sx + 80, sy - 4, 2, 7);
  ctx.fillRect(sx + 158, sy - 6, 2, 9);
  text(ctx, STRINGS.mapScale, sx + 80, sy - 12, {size: 14, align: 'center', weight: 500});
  text(ctx, STRINGS.mapNote, box.x + 30, box.y + box.h - 24, {size: 14, colour: '#9fb8bf', weight: 500, spacing: 0.1});
}

/**
 * Draws the chart inside `box` for shot time t. `spec`: {title, cable?: [a, b, c], track?: {curve, start, end},
 * markers?: [{at: place or [x, y], start, label, warn?}]} with curves as three [x, y] frame points.
 */
export function drawChart(ctx, t, spec, box = {x: 90, y: 60, w: 1420, h: 780}) {
  ctx.save();
  ctx.shadowColor = 'rgba(0, 0, 0, 0.6)';
  ctx.shadowBlur = 40;
  ctx.fillStyle = SEA_DEEP;
  ctx.fillRect(box.x, box.y, box.w, box.h);
  ctx.restore();
  ctx.save();
  ctx.beginPath();
  ctx.rect(box.x, box.y, box.w, box.h);
  ctx.clip();
  sea(ctx, box);
  graticule(ctx, box);
  shoals(ctx);
  land(ctx);
  farm(ctx);
  if (spec.cable) route(ctx, spec.cable, 1, {colour: 'rgba(255, 236, 190, 0.75)', dash: [10, 7], width: 2});
  if (spec.track) {
    const progress = Math.max(0, Math.min(1, (t - spec.track.start) / (spec.track.end - spec.track.start)));
    route(ctx, spec.track.curve, progress, {colour: ACCENT, width: 3});
    if (progress > 0) ship(ctx, spec.track.curve, progress);
  }
  names(ctx);
  for (const item of spec.markers || []) {
    const at = typeof item.at === 'string' ? PLACES[item.at] : item.at;
    marker(ctx, at, t - item.start, STRINGS[item.label], item.warn ? WARN : ACCENT);
  }
  furniture(ctx, box, STRINGS[spec.title]);
  // Slight vignette so the chart reads as a lit sheet, not a flat fill.
  const shade = ctx.createRadialGradient(800, 450, 300, 800, 450, 900);
  shade.addColorStop(0, 'rgba(0, 0, 0, 0)');
  shade.addColorStop(1, 'rgba(0, 0, 0, 0.35)');
  ctx.fillStyle = shade;
  ctx.fillRect(box.x, box.y, box.w, box.h);
  ctx.restore();
  ctx.strokeStyle = 'rgba(220, 235, 238, 0.35)';
  ctx.lineWidth = 1;
  ctx.strokeRect(box.x + 0.5, box.y + 0.5, box.w - 1, box.h - 1);
}
