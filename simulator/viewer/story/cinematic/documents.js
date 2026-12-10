// 2D documents a storyboard may lay over the 3D picture: a phone showing one text message, and a paper sheet
// (work log or watch sheet) with a few labelled rows and a handwritten note. Only things a person would hold up
// to the camera are drawn flat; people, deck, sea and sky stay in the 3D stage. Functions of shot time only.
const FONT = 'Inter, "Noto Sans TC", "Noto Sans SC", "Noto Sans JP", system-ui, sans-serif';
const SERIF = '"Noto Serif TC", "Noto Serif JP", "Songti TC", serif';
const ACCENT = '#4fd1e0';
const INK = '#1f2c3a';
const RED = '#b2392c';

function ease(value) {
  const t = Math.max(0, Math.min(1, value));
  return t * t * (3 - 2 * t);
}

/** Lines of `text` no wider than `width`: words for spaced scripts, characters for CJK. */
export function wrapText(ctx, text, width) {
  if (!text) return [];
  const spaced = /\s/.test(text.trim());
  const parts = spaced ? text.split(/(\s+)/) : Array.from(text);
  const lines = [];
  let line = '';
  for (const part of parts) {
    const next = line + part;
    if (line && ctx.measureText(next.trimEnd()).width > width) {
      lines.push(line.trim());
      line = part.trimStart();
    } else {
      line = next;
    }
  }
  if (line.trim()) lines.push(line.trim());
  return lines;
}

function rounded(ctx, x, y, width, height, radius) {
  ctx.beginPath();
  ctx.moveTo(x + radius, y);
  ctx.arcTo(x + width, y, x + width, y + height, radius);
  ctx.arcTo(x + width, y + height, x, y + height, radius);
  ctx.arcTo(x, y + height, x, y, radius);
  ctx.arcTo(x, y, x + width, y, radius);
  ctx.closePath();
}

function text(ctx, value, x, y, {size = 20, colour = INK, weight = 500, font = FONT, align = 'left'} = {}) {
  ctx.font = `${weight} ${size}px ${font}`;
  ctx.textAlign = align;
  ctx.fillStyle = colour;
  ctx.fillText(value, x, y);
}

function paragraph(ctx, value, x, y, width, {size, colour, weight, font, leading = 1.45} = {}) {
  ctx.font = `${weight || 500} ${size}px ${font || FONT}`;
  const lines = wrapText(ctx, value, width);
  lines.forEach(function line(entry, index) {
    text(ctx, entry, x, y + index * size * leading, {size, colour, weight, font});
  });
  return y + lines.length * size * leading;
}

// A phone held up to the lens: dark handset, status clock, the sender, one message and its attachment caption.
export function drawPhone(ctx, spec, t, words) {
  const appear = ease((t - (spec.start ?? 0.4)) / 0.7);
  if (appear <= 0) return;
  const width = 400;
  const height = 620;
  const x = 1090;
  const y = 120 + (1 - appear) * 260;
  ctx.save();
  ctx.globalAlpha = appear;
  ctx.translate(x + width / 2, y + height / 2);
  ctx.rotate(0.03);
  ctx.translate(-width / 2, -height / 2);
  ctx.shadowColor = 'rgba(0, 0, 0, 0.55)';
  ctx.shadowBlur = 36;
  ctx.shadowOffsetY = 16;
  rounded(ctx, 0, 0, width, height, 44);
  ctx.fillStyle = '#111619';
  ctx.fill();
  ctx.shadowColor = 'transparent';
  rounded(ctx, 14, 14, width - 28, height - 28, 32);
  ctx.fillStyle = '#eef1f2';
  ctx.fill();
  text(ctx, spec.clock || '', 44, 54, {size: 17, weight: 600});
  ctx.fillStyle = 'rgba(31, 44, 58, 0.12)';
  ctx.fillRect(14, 74, width - 28, 1);
  text(ctx, words[spec.from] || '', width / 2, 112, {size: 22, weight: 700, align: 'center'});
  const reveal = ease((t - (spec.start ?? 0.4) - 0.6) / 0.4);
  ctx.globalAlpha = appear * reveal;
  ctx.font = `500 24px ${FONT}`;
  const lines = wrapText(ctx, words[spec.text] || '', width - 110);
  const bubble = 34 + lines.length * 34;
  rounded(ctx, 34, 150, width - 80, bubble, 20);
  ctx.fillStyle = '#ffffff';
  ctx.fill();
  lines.forEach(function line(entry, index) {
    text(ctx, entry, 54, 190 + index * 34, {size: 24});
  });
  const caption = words[spec.note];
  if (caption) {
    const top = 150 + bubble + 18;
    rounded(ctx, 34, top, 150, 104, 14);
    ctx.fillStyle = '#d8d1bd';
    ctx.fill();
    ctx.strokeStyle = 'rgba(31, 44, 58, 0.35)';
    ctx.lineWidth = 2;
    ctx.strokeRect(54, top + 22, 110, 60);
    paragraph(ctx, caption, 200, top + 28, width - 240, {size: 17, colour: 'rgba(31, 44, 58, 0.75)'});
  }
  ctx.restore();
}

// A paper sheet slid in from the right: a title, labelled rows (a blank value is circled), a handwritten note.
export function drawSheet(ctx, spec, t, words) {
  const appear = ease((t - (spec.start ?? 0.4)) / 0.9);
  if (appear <= 0) return;
  const width = 460;
  const height = 520;
  ctx.save();
  ctx.translate(1050 + (1 - appear) * 620, 130);
  ctx.rotate(-0.03);
  ctx.shadowColor = 'rgba(0, 0, 0, 0.55)';
  ctx.shadowBlur = 30;
  ctx.shadowOffsetX = -8;
  ctx.shadowOffsetY = 14;
  ctx.fillStyle = '#efe7d2';
  ctx.fillRect(0, 0, width, height);
  ctx.shadowColor = 'transparent';
  ctx.strokeStyle = 'rgba(90, 120, 150, 0.25)';
  ctx.lineWidth = 1;
  for (let line = 120; line < height - 20; line += 34) {
    ctx.beginPath();
    ctx.moveTo(26, line);
    ctx.lineTo(width - 26, line);
    ctx.stroke();
  }
  ctx.strokeStyle = 'rgba(190, 70, 60, 0.35)';
  ctx.beginPath();
  ctx.moveTo(70, 20);
  ctx.lineTo(70, height - 20);
  ctx.stroke();
  text(ctx, words[spec.title] || '', 84, 70, {size: 28, weight: 600, font: SERIF});
  let top = 146;
  for (const [label, value] of spec.rows || []) {
    text(ctx, words[label] || '', 84, top, {size: 21, font: SERIF});
    const shown = words[value] || '';
    if (shown) {
      text(ctx, shown, 250, top, {size: 22, colour: RED, weight: 600, font: SERIF});
      ctx.strokeStyle = RED;
      ctx.lineWidth = 2.5;
      ctx.beginPath();
      ctx.ellipse(250 + ctx.measureText(shown).width / 2, top - 8, ctx.measureText(shown).width / 2 + 16, 22,
        -0.05, 0, Math.PI * 2);
      ctx.stroke();
    }
    top += 68;
  }
  const write = ease((t - (spec.start ?? 0.4) - 0.9) / 0.8);
  ctx.globalAlpha = write;
  paragraph(ctx, words[spec.note] || '', 84, top + 6, width - 120, {size: 24, colour: '#24407a', font: SERIF,
    leading: 1.42});
  ctx.globalAlpha = 1;
  ctx.fillStyle = ACCENT;
  ctx.fillRect(0, 0, 4, height);
  ctx.restore();
}
