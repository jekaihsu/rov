// Composes one storyboard frame: the 3D picture from stage3d.js (with an optional focus pull, a light grade and
// a vignette), then the 2D layers a film may add over it: letterbox bars, the location card, a TV news
// lower third with a ticker, the strait chart, a log-book page, a file-time panel, subtitles and fades.
// Everything is a function of film time, so the player and the review capture draw identical frames.
import {drawChart} from './chart.js';
import {STRINGS} from './copy.js';
import {drawPhone, drawSheet} from './documents.js';

export const WIDTH = 1600;
export const HEIGHT = 900;
const FONT = 'Inter, "Noto Sans TC", "Noto Sans SC", "Noto Sans JP", system-ui, sans-serif';
const SERIF = '"Noto Serif TC", "Noto Serif JP", "Songti TC", serif';
const ACCENT = '#4fd1e0';
const INK = '#eaf4f7';
const DIM = '#a9bcc4';
const scratch = {};
const merged = new WeakMap();
// Text of the board being drawn: the film copy, plus the board's own strings (board.copy) when it brings them.
let words = STRINGS;

/** The strings a board's text keys resolve to. */
export function boardWords(board) {
  if (!board?.copy) return STRINGS;
  if (!merged.has(board)) merged.set(board, {...STRINGS, ...board.copy});
  return merged.get(board);
}

function layer(name) {
  if (!scratch[name]) {
    const canvas = document.createElement('canvas');
    canvas.width = WIDTH;
    canvas.height = HEIGHT;
    scratch[name] = canvas;
  }
  return scratch[name];
}

function ease(value) {
  const t = Math.max(0, Math.min(1, value));
  return t * t * (3 - 2 * t);
}

/** The shot playing at film time `time` and the time inside it. */
export function shotAt(board, time) {
  let t = Math.max(0, time);
  for (let index = 0; index < board.shots.length; index++) {
    const shot = board.shots[index];
    if (t < shot.duration || index === board.shots.length - 1) return {shot, t: Math.min(t, shot.duration), index};
    t -= shot.duration;
  }
  return {shot: board.shots[0], t: 0, index: 0};
}

export function filmDuration(board) {
  return board.shots.reduce((sum, shot) => sum + shot.duration, 0);
}

function write(ctx, value, x, y, {size = 20, colour = INK, weight = 500, spacing = 0, align = 'left', font = FONT,
  shadow = true} = {}) {
  ctx.save();
  ctx.font = `${weight} ${size}px ${font}`;
  ctx.letterSpacing = `${spacing}em`;
  ctx.textAlign = align;
  if (shadow) {
    ctx.shadowColor = 'rgba(0, 0, 0, 0.6)';
    ctx.shadowBlur = 8;
  }
  ctx.fillStyle = colour;
  ctx.fillText(value, x, y);
  ctx.restore();
}

// Depth of field: the frame blurred everywhere, the sharp frame kept inside a soft focus ellipse.
function focusPull(ctx, picture, focus) {
  const blurred = layer('blurred');
  const b = blurred.getContext('2d');
  b.filter = `blur(${focus.blur || 6}px)`;
  b.drawImage(picture, 0, 0, WIDTH, HEIGHT);
  b.filter = 'none';
  ctx.drawImage(blurred, 0, 0);
  const sharp = layer('sharp');
  const s = sharp.getContext('2d');
  s.globalCompositeOperation = 'copy';
  s.drawImage(picture, 0, 0, WIDTH, HEIGHT);
  s.globalCompositeOperation = 'destination-in';
  const radius = (focus.radius || 0.3) * WIDTH;
  s.save();
  s.translate(focus.at[0] * WIDTH, focus.at[1] * HEIGHT);
  s.scale(1, focus.squash || 0.8);
  const mask = s.createRadialGradient(0, 0, radius * 0.55, 0, 0, radius);
  mask.addColorStop(0, 'rgba(0, 0, 0, 1)');
  mask.addColorStop(1, 'rgba(0, 0, 0, 0)');
  s.fillStyle = mask;
  s.fillRect(-WIDTH * 2, -HEIGHT * 2, WIDTH * 4, HEIGHT * 4);
  s.restore();
  s.globalCompositeOperation = 'source-over';
  ctx.drawImage(sharp, 0, 0);
}

function picture(ctx, gl, shot) {
  if (!gl) {
    ctx.fillStyle = '#07121b';
    ctx.fillRect(0, 0, WIDTH, HEIGHT);
    return;
  }
  if (shot.map) {
    ctx.filter = 'blur(10px) brightness(0.55) saturate(0.8)';
    ctx.drawImage(gl, -40, -24, WIDTH + 80, HEIGHT + 48);
    ctx.filter = 'none';
  } else if (shot.focus) {
    focusPull(ctx, gl, shot.focus);
  } else {
    ctx.drawImage(gl, 0, 0, WIDTH, HEIGHT);
  }
}

function grade(ctx, shot) {
  const vignette = ctx.createRadialGradient(WIDTH / 2, HEIGHT / 2, HEIGHT * 0.45, WIDTH / 2, HEIGHT / 2, WIDTH * 0.62);
  vignette.addColorStop(0, 'rgba(0, 0, 0, 0)');
  vignette.addColorStop(1, `rgba(2, 8, 12, ${shot.vignette ?? 0.42})`);
  ctx.fillStyle = vignette;
  ctx.fillRect(0, 0, WIDTH, HEIGHT);
  if (!shot.warmth) return;
  // Low sun from one side: a soft warm wash over that half of the frame.
  const side = shot.warmth.side === 'left' ? 0 : WIDTH;
  const wash = ctx.createLinearGradient(side, 0, WIDTH - side, HEIGHT * 0.3);
  wash.addColorStop(0, `rgba(255, 176, 96, ${shot.warmth.amount || 0.12})`);
  wash.addColorStop(0.7, 'rgba(255, 176, 96, 0)');
  ctx.save();
  ctx.globalCompositeOperation = 'soft-light';
  ctx.fillStyle = wash;
  ctx.fillRect(0, 0, WIDTH, HEIGHT);
  ctx.restore();
}

function bars(ctx, height) {
  if (!height) return;
  ctx.fillStyle = '#000';
  ctx.fillRect(0, 0, WIDTH, height);
  ctx.fillRect(0, HEIGHT - height, WIDTH, height);
}

// Location card in the cold open's style: accent rule, the place, the date letter-spaced below it.
function card(ctx, spec, t, bottom) {
  const alpha = ease((t - (spec.start ?? 0.8)) / 0.8) * (1 - ease((t - (spec.end ?? Infinity)) / 0.6));
  if (alpha <= 0) return;
  ctx.save();
  ctx.globalAlpha = alpha;
  const x = 96;
  const y = bottom - 120;
  ctx.fillStyle = ACCENT;
  ctx.fillRect(x, y - 2, 2, 74);
  write(ctx, words[spec.location], x + 18, y + 32, {size: 32, weight: 600, spacing: 0.08});
  if (spec.date) write(ctx, words[spec.date], x + 18, y + 64, {size: 17, colour: DIM, spacing: 0.18});
  ctx.restore();
}

function subtitle(ctx, spec, t, bottom) {
  const start = spec.start ?? 0;
  const end = spec.end ?? Infinity;
  const alpha = ease((t - start) / 0.35) * (1 - ease((t - end) / 0.35));
  if (alpha <= 0) return;
  ctx.save();
  ctx.globalAlpha = alpha;
  ctx.font = `500 31px ${FONT}`;
  const line = words[spec.line];
  const width = ctx.measureText(line).width;
  // lift: pixels above the usual line, to clear a news lower third.
  const y = bottom - 46 - (spec.lift || 0);
  const box = ctx.createLinearGradient(0, y - 70, 0, y + 22);
  box.addColorStop(0, 'rgba(4, 14, 20, 0)');
  box.addColorStop(0.35, 'rgba(4, 14, 20, 0.55)');
  box.addColorStop(1, 'rgba(4, 14, 20, 0.55)');
  ctx.fillStyle = box;
  ctx.fillRect(WIDTH / 2 - width / 2 - 40, y - 70, width + 80, 92);
  write(ctx, words[spec.speaker], WIDTH / 2, y - 40, {size: 15, colour: ACCENT, weight: 600, spacing: 0.22,
    align: 'center'});
  write(ctx, line, WIDTH / 2, y, {size: 31, align: 'center'});
  ctx.restore();
}

// TV news: station bug top left, a headline bar and a scrolling ticker of the K1 bulletins.
function news(ctx, spec, t) {
  const alpha = ease((t - (spec.start ?? 0.5)) / 0.5);
  if (alpha <= 0) return;
  ctx.save();
  ctx.globalAlpha = alpha;
  ctx.fillStyle = 'rgba(6, 26, 38, 0.88)';
  ctx.fillRect(72, 54, 250, 64);
  ctx.fillStyle = ACCENT;
  ctx.fillRect(72, 54, 6, 64);
  write(ctx, words[spec.station], 96, 96, {size: 28, weight: 700, spacing: 0.12, shadow: false});
  write(ctx, words[spec.programme], 340, 93, {size: 18, colour: INK, weight: 600, spacing: 0.16});
  const slide = 1 - ease((t - (spec.start ?? 0.5) - 0.2) / 0.6);
  const left = 72 - slide * 60;
  ctx.fillStyle = '#c23a2b';
  ctx.fillRect(left, 616, 150, 40);
  write(ctx, words[spec.tag], left + 75, 644, {size: 20, weight: 700, spacing: 0.2, align: 'center',
    shadow: false});
  ctx.fillStyle = 'rgba(244, 246, 240, 0.96)';
  ctx.fillRect(left, 656, WIDTH - 144, 78);
  write(ctx, words[spec.headline], left + 28, 707, {size: 34, colour: '#0f2533', weight: 700, spacing: 0.02,
    shadow: false});
  ctx.fillStyle = 'rgba(8, 30, 44, 0.94)';
  ctx.fillRect(left, 734, WIDTH - 144, 48);
  ctx.fillStyle = ACCENT;
  ctx.fillRect(left, 734, 150, 48);
  write(ctx, words[spec.tickerLabel], left + 75, 766, {size: 19, colour: '#062030', weight: 700, spacing: 0.12,
    align: 'center', shadow: false});
  ctx.beginPath();
  ctx.rect(left + 150, 734, WIDTH - 294, 48);
  ctx.clip();
  ctx.font = `500 24px ${FONT}`;
  const items = spec.ticker.map(key => words[key]).join('     ◆     ') + '     ◆     ';
  const span = ctx.measureText(items).width;
  let x = left + 170 - (t * 95) % span;
  while (x < WIDTH) {
    write(ctx, items, x, 767, {size: 24, colour: INK, shadow: false});
    x += span;
  }
  ctx.restore();
}

function ruledPaper(ctx) {
  ctx.shadowColor = 'rgba(0, 0, 0, 0.55)';
  ctx.shadowBlur = 30;
  ctx.shadowOffsetX = -8;
  ctx.shadowOffsetY = 14;
  ctx.fillStyle = '#efe7d2';
  ctx.fillRect(0, 0, 440, 540);
  ctx.shadowColor = 'transparent';
  ctx.strokeStyle = 'rgba(90, 120, 150, 0.25)';
  ctx.lineWidth = 1;
  for (let y = 120; y < 520; y += 32) {
    ctx.beginPath();
    ctx.moveTo(26, y);
    ctx.lineTo(414, y);
    ctx.stroke();
  }
  ctx.strokeStyle = 'rgba(190, 70, 60, 0.35)';
  ctx.beginPath();
  ctx.moveTo(70, 20);
  ctx.lineTo(70, 520);
  ctx.stroke();
}

function uncheckedField(ctx, ink) {
  ctx.strokeStyle = 'rgba(31, 44, 58, 0.3)';
  ctx.lineWidth = 1;
  for (let x = 84; x < 400; x += 18) {
    ctx.beginPath();
    ctx.moveTo(x, 354);
    ctx.lineTo(Math.min(400, x + 214), 140);
    ctx.stroke();
  }
  ctx.save();
  ctx.translate(242, 250);
  ctx.rotate(-0.18);
  ctx.strokeStyle = '#b2392c';
  ctx.lineWidth = 4;
  ctx.strokeRect(-96, -36, 192, 72);
  write(ctx, STRINGS.bookUnchecked, 0, 14, {size: 38, colour: '#b2392c', weight: 700, align: 'center', font: SERIF,
    shadow: false});
  ctx.restore();
  write(ctx, STRINGS.bookUncheckedNote, 84, 392, {size: 20, colour: ink, font: SERIF, shadow: false});
}

// Paper log-book page sliding in from the right: the August wind-farm entry, with the photo the flashback
// produced, or an "unchecked" field when the flashback ended without one.
function logbook(ctx, spec, t, images, variant) {
  const appear = ease((t - spec.start) / 0.9);
  if (appear <= 0) return;
  ctx.save();
  ctx.translate(1050 + (1 - appear) * 620, 140);
  ctx.rotate(-0.035);
  ruledPaper(ctx);
  const ink = '#1f2c3a';
  write(ctx, STRINGS.bookTitle, 84, 64, {size: 30, colour: ink, weight: 600, font: SERIF, shadow: false});
  write(ctx, STRINGS.bookEntry, 84, 108, {size: 21, colour: ink, font: SERIF, shadow: false});
  ctx.fillStyle = '#d9d2bf';
  ctx.fillRect(84, 140, 316, 214);
  const photo = images?.[spec.photo];
  if (variant !== 'unchecked' && photo) {
    ctx.drawImage(photo, 92, 148, 300, 198);
    ctx.fillStyle = 'rgba(255, 255, 255, 0.55)';
    ctx.fillRect(160, 130, 80, 22);
    write(ctx, STRINGS.bookPhoto, 84, 392, {size: 20, colour: ink, font: SERIF, shadow: false});
  } else {
    uncheckedField(ctx, ink);
  }
  write(ctx, STRINGS.bookSign, 84, 456, {size: 19, colour: 'rgba(31, 44, 58, 0.75)', font: SERIF, shadow: false});
  write(ctx, 'R-1', 300, 458, {size: 26, colour: 'rgba(40, 70, 140, 0.85)', weight: 600, font: SERIF,
    shadow: false});
  ctx.restore();
}

// Original-file times, one row lighting after another as the supervisor pulls them up.
function files(ctx, spec, t) {
  const appear = ease((t - spec.start) / 0.6);
  if (appear <= 0) return;
  ctx.save();
  ctx.globalAlpha = appear;
  const x = 1010;
  const y = 150;
  const height = 74 + spec.rows.length * 52;
  ctx.fillStyle = 'rgba(5, 18, 27, 0.86)';
  ctx.fillRect(x, y, 490, height);
  ctx.fillStyle = ACCENT;
  ctx.fillRect(x, y, 3, height);
  write(ctx, words[spec.title], x + 26, y + 44, {size: 22, weight: 600, spacing: 0.14});
  spec.rows.forEach(function row([name, time], i) {
    const lit = ease((t - spec.start - 0.8 - i * 1.1) / 0.4);
    const top = y + 66 + i * 52;
    ctx.fillStyle = `rgba(79, 209, 224, ${0.16 * lit})`;
    ctx.fillRect(x + 14, top, 462, 44);
    write(ctx, words[name], x + 26, top + 30, {size: 19, colour: DIM, shadow: false});
    write(ctx, time, x + 464, top + 31, {size: 22, colour: lit > 0.5 ? INK : 'rgba(234, 244, 247, 0.4)', weight: 600,
      align: 'right', font: '"JetBrains Mono", ui-monospace, monospace', shadow: false});
  });
  ctx.restore();
}

function fade(ctx, shot, t) {
  const length = shot.fade || 0;
  if (!length) return;
  const opacity = 1 - Math.min(1, t / length, (shot.duration - t) / length);
  if (opacity <= 0) return;
  ctx.fillStyle = `rgba(0, 0, 0, ${opacity})`;
  ctx.fillRect(0, 0, WIDTH, HEIGHT);
}

/**
 * Draws film time `time` into a 1600 x 900 context. `render(shot, shotTime, filmTime)` returns the 3D picture
 * (a canvas) or null; `images` holds stills the stage rendered beforehand (the log-book photo); `variant` picks
 * the log-book page ('photo' or 'unchecked').
 */
export function drawFrame(ctx, board, time, {render = null, images = {}, variant = 'photo'} = {}) {
  const {shot, t, index} = shotAt(board, time);
  words = boardWords(board);
  const gl = shot.set && render ? render(shot, t, time) : null;
  picture(ctx, gl, shot);
  if (shot.map) drawChart(ctx, t, shot.map);
  else grade(ctx, shot);
  const barHeight = shot.bars ?? 0;
  bars(ctx, barHeight);
  const bottom = HEIGHT - barHeight;
  if (shot.logbook) logbook(ctx, shot.logbook, t, images, variant);
  if (shot.files) files(ctx, shot.files, t);
  if (shot.news) news(ctx, shot.news, t);
  if (shot.sheet) drawSheet(ctx, shot.sheet, t, words);
  if (shot.phone) drawPhone(ctx, shot.phone, t, words);
  if (shot.card) card(ctx, shot.card, t, bottom);
  if (shot.subtitle) subtitle(ctx, shot.subtitle, t, bottom);
  fade(ctx, shot, t);
  return {shot, index};
}
