// Circular flight chart. Dynamic symbols stay in CSS pixels over a metric, rotatable site plan.
import {fitCanvas, halo, font, INK, ACCENT, DANGER} from './canvas.js';
import {lengthIn, lengthUnit} from '../prefs/display.js';
import {chartObjectives, currentObjective, siteChart} from './chart.js';

const STRINGS = {north: 'N'};
const TETHER = '#edd16a';
const TARGET = '#ffb74d';
const PEER = '#67e39d';
const DARK = '#081e2a';
const LAYERS = [
  ['reef', '#77bfb896', .8, '#5da8a953'],
  ['detail', '#96bdc68c', .8],
  ['structure', '#b8d7df', 1.3, '#557f95a6'],
  ['edge', '#c5e3ed', 1.65],
  ['lines', '#8dadae', 1.1],
];

function drawSite(ctx, paths, pos, scale) {
  ctx.save();
  ctx.scale(scale, scale);
  ctx.translate(-pos[1], pos[0]);
  ctx.lineJoin = 'round';
  ctx.lineCap = 'round';
  for (const [key, stroke, width, fill] of LAYERS) {
    const path = paths.get(key);
    if (!path) continue;
    if (fill) {
      ctx.fillStyle = fill;
      ctx.fill(path);
    }
    ctx.lineWidth = width / scale;
    if (key === 'lines') ctx.setLineDash([3 / scale, 3 / scale]);
    ctx.strokeStyle = stroke;
    ctx.stroke(path);
  }
  ctx.restore();
}

function frame(ctx, radius) {
  ctx.beginPath();
  ctx.arc(0, 0, radius, 0, Math.PI * 2);
  ctx.fillStyle = 'rgba(4, 24, 35, .68)';
  ctx.fill();
  ctx.strokeStyle = '#b8e3eb90';
  ctx.lineWidth = 1;
  ctx.stroke();
  ctx.beginPath();
  ctx.arc(0, 0, radius / 2, 0, Math.PI * 2);
  for (let i = 0; i < 24; i++) {
    const angle = i * Math.PI / 12;
    const x = Math.cos(angle);
    const y = Math.sin(angle);
    const inner = radius - (i % 6 ? 3 : 6);
    ctx.moveTo(x * radius, y * radius);
    ctx.lineTo(x * inner, y * inner);
  }
  ctx.strokeStyle = '#b8e3eb52';
  ctx.stroke();
}

function labels(ctx, radius, rotation, scale, large) {
  halo(ctx);
  ctx.textAlign = 'center';
  ctx.textBaseline = 'middle';
  ctx.font = font(large ? 13 : 10, 700);
  ctx.fillStyle = INK;
  const r = radius - (large ? 13 : 10);
  ctx.fillText(STRINGS.north, Math.sin(rotation) * r, -Math.cos(rotation) * r);
  if (!large) return;
  // A short ruler in the corner outside the disc, readable in either heading mode.
  const maxLength = lengthIn(radius * .36 / scale);
  const units = [100, 50, 25, 20, 10, 5, 2, 1].find(n => n <= maxLength);
  const width = units * scale / lengthIn(1);
  ctx.translate(radius - 1, radius - 3);
  ctx.font = font(11, 600);
  ctx.fillText(`${units} ${lengthUnit()}`, -width / 2, -11);
  ctx.strokeStyle = INK;
  ctx.beginPath();
  ctx.moveTo(-width, -4);
  ctx.lineTo(-width, 0);
  ctx.lineTo(0, 0);
  ctx.lineTo(0, -4);
  ctx.stroke();
}

function drawVehicle(ctx) {
  ctx.fillStyle = ACCENT;
  ctx.strokeStyle = DARK;
  ctx.lineWidth = 1.5;
  ctx.beginPath();
  ctx.moveTo(0, -9);
  ctx.lineTo(-6, 7);
  ctx.lineTo(0, 4);
  ctx.lineTo(6, 7);
  ctx.closePath();
  ctx.fill();
  ctx.stroke();
}

function drawTether(ctx, tether, point) {
  if (!tether?.nodes?.length) return;
  ctx.save();
  ctx.beginPath();
  for (const piece of [tether.nodes, tether.tail_nodes || []]) {
    piece.forEach(function vertex(p, i) {
      const [x, y] = point(p);
      if (i) ctx.lineTo(x, y);
      else ctx.moveTo(x, y);
    });
  }
  if (tether.broken) ctx.setLineDash([4, 4]);
  ctx.strokeStyle = DARK;
  ctx.lineWidth = 3;
  ctx.stroke();
  ctx.strokeStyle = tether.warn || tether.broken ? DANGER : TETHER;
  ctx.lineWidth = 1.6;
  ctx.stroke();
  ctx.restore();
}

function waypoints(ctx, s, w, point, large) {
  const targets = chartObjectives(s, w);
  const current = currentObjective(s, targets);
  // Draw the current station last. A lap and the subsequent photo can share a position.
  function station(target, active) {
    if (!target?.point) return;
    const [x, y] = point(target.point);
    const done = target.done || target.completed;
    ctx.beginPath();
    if (active && !done) {
      if (Math.hypot(x, y) < 9) {
        // When over a station the vehicle would entirely hide the diamond.
        ctx.arc(x, y, 10, 0, Math.PI * 2);
        ctx.strokeStyle = TARGET;
        ctx.lineWidth = 1.7;
        ctx.stroke();
        return;
      }
      const r = large ? 6 : 4;
      ctx.moveTo(x, y - r);
      ctx.lineTo(x + r, y);
      ctx.lineTo(x, y + r);
      ctx.lineTo(x - r, y);
      ctx.closePath();
      ctx.fillStyle = TARGET;
      ctx.strokeStyle = DARK;
    } else {
      ctx.arc(x, y, large ? 3.5 : 2.4, 0, Math.PI * 2);
      ctx.fillStyle = done ? PEER : DARK;
      ctx.strokeStyle = done ? DARK : '#ffe1a9';
    }
    ctx.fill();
    ctx.lineWidth = 1.4;
    ctx.stroke();
  }
  targets.forEach(function other(target, i) {
    if (i !== current) station(target, false);
  });
  station(targets[current], true);
}

// Display the same heading as the instruments. Old recordings without a sensor layer use attitude.
export function drawMinimap(canvas, s, w, northUp, headingDeg = s.euler?.[2] ?? 0) {
  const fitted = fitCanvas(canvas);
  if (!fitted) return;
  const {ctx, width, height} = fitted;
  const radius = Math.min(width, height) / 2 - 2;
  const large = radius >= 90;
  const chart = siteChart(w);
  const scale = radius / (large ? chart.radius : 32);
  const heading = headingDeg * Math.PI / 180;
  const rotation = northUp ? 0 : -heading;
  function point(p) {
    return [(p[1] - s.pos[1]) * scale, -(p[0] - s.pos[0]) * scale];
  }
  ctx.save();
  ctx.translate(width / 2, height / 2);
  frame(ctx, radius);
  ctx.save();
  ctx.beginPath();
  ctx.arc(0, 0, radius - 1, 0, Math.PI * 2);
  ctx.clip();
  ctx.rotate(rotation);
  drawSite(ctx, chart.paths, s.pos, scale);
  drawTether(ctx, s.tether, point);
  waypoints(ctx, s, w, point, large);
  ctx.fillStyle = PEER;
  for (const peer of s.vehicles || []) {
    if (!peer.pos || (peer.vehicle_id || peer.id) === s.vehicle_id) continue;
    const [x, y] = point(peer.pos);
    ctx.fillRect(x - 3, y - 3, 6, 6);
  }
  ctx.rotate(heading);
  drawVehicle(ctx);
  ctx.restore();
  labels(ctx, radius, rotation, scale, large);
  ctx.restore();
}
