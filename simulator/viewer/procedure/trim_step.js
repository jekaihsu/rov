// Deck trim step and the hands-off watch after launch. The server owns the two kits and the verdict
// (qysim/trim.py, qysim/procedure.py). This module only shows the water, the tools and the pieces,
// then the return to the deck. Neither kit is labelled correct.
import {trimChoiceText, trimWatchPlan} from './deck_flow.js';
import {localize} from '../i18n/index.js';

const STRINGS = localize('procedure.trim_step', {
  kicker: '潛前檢查',
  title: '配平',
  adjustTitle: '回甲板調整',
  watchTitle: '配平測試',
  rule: '海水、只有相機和燈：維持龍骨配重。淡水，或多了夾爪、相機或燈：用另一組。',
  adjustNote: '換一組，再放下水。',
  watchNote: '鬆桿。看它往上、往下，還是歪向一邊。',
  water: {
    fresh: '淡水 {density} kg/m³',
    salt: '海水 {density} kg/m³',
    custom: '水密度 {density} kg/m³',
  },
  gear: {camera: '相機', lamps: '燈', gripper: '夾爪', lamp: '燈'},
  baseline: '{name}：已含在基準質量',
  off: '{name}：未加裝（{kg} kg）',
  extra: '{name}：加裝 {kg} kg',
  keel: '維持龍骨配重',
  both: '浮力塊 {foam} L，配重 {lead} kg',
  foam: '浮力塊 {foam} L',
  lead: '配重 {lead} kg',
  test: '配平測試',
  back: '回甲板調整',
  start: '開始作業',
  anyway: '仍要開始作業',
  again: '再緩放入水',
  verdicts: {
    ok: '這組可以用',
    sink: '往下沉',
    rise: '浮得太快',
    list: '機身歪了',
    heavy: '又沉又歪',
  },
});

function fill(template, values) {
  return String(template).replace(/\{(\w+)\}/g, function value(_, key) {
    return String(values[key] ?? '');
  });
}

function gearLine(row) {
  const name = STRINGS.gear[row.id] || row.id;
  if (row.state === 'baseline') return fill(STRINGS.baseline, {name});
  if (row.state === 'off') return fill(STRINGS.off, {name, kg: row.kg});
  return fill(STRINGS.extra, {name, kg: row.kg});
}

function facts(trim) {
  const list = document.createElement('ul');
  list.className = 'pp-facts';
  const water = STRINGS.water[trim.water] || STRINGS.water.custom;
  const lines = [fill(water, {density: trim.density})];
  for (const row of trim.gear || []) lines.push(gearLine(row));
  for (const line of lines) {
    const item = document.createElement('li');
    item.textContent = line;
    list.append(item);
  }
  return list;
}

function choiceButton(ui, choice, selected) {
  const text = trimChoiceText(choice, STRINGS);
  const node = ui.choice(text, choice.id, selected);
  return node;
}

/** The two kits, on the check step and again after a return to the deck. */
export function renderTrimChoice(p, ui, lead = true) {
  const trim = p.trim || {};
  const count = p.phase === 'checks' ? ui.count(p) : '';
  const parts = ui.header(STRINGS.kicker, count, STRINGS.title);
  parts.push(ui.note(STRINGS.rule), facts(trim));
  const buttons = (trim.choices || []).map(function one(choice) {
    return choiceButton(ui, choice, trim.selected === choice.id);
  });
  if (lead && buttons.length) buttons[0].id = 'procedurePrimary';
  parts.push(...buttons);
  return parts;
}

function watchButton(ui, kind, text, action) {
  const node = kind === 'primary'
    ? ui.primary(text, action)
    : ui.link(text, action, function go() {
      ui.command(action);
    });
  node.dataset.action = action;
  return node;
}

/** Hands-off watch, or the deck again with a fresh pair of kits and a second lowering. */
export function renderTrimPhase(p, ui) {
  if (p.phase === 'trim_adjust') {
    const parts = renderTrimChoice(p, ui, !p.trim?.selected);
    const title = parts.find(function heading(node) {
      return node.classList?.contains('pp-title');
    });
    if (title) title.textContent = STRINGS.adjustTitle;
    const rule = parts.find(function note(node) {
      return node.classList?.contains('pp-note');
    });
    if (rule) rule.textContent = STRINGS.adjustNote;
    if (p.trim?.selected) parts.push(ui.primary(STRINGS.again, 'lower'));
    return parts;
  }
  const trim = p.trim || {};
  const plan = trimWatchPlan(trim.verdict);
  const title = plan.mode === 'watch' ? STRINGS.watchTitle : (STRINGS.verdicts[trim.verdict] || STRINGS.watchTitle);
  const parts = ui.header(STRINGS.kicker, '', title);
  parts.push(ui.note(STRINGS.watchNote));
  if (plan.mode === 'watch') return parts;
  const labels = {start: plan.link === 'start' ? STRINGS.anyway : STRINGS.start, deck: STRINGS.back};
  const actions = {start: 'water_confirm', deck: 'return_deck'};
  parts.push(watchButton(ui, 'primary', labels[plan.primary], actions[plan.primary]));
  parts.push(watchButton(ui, 'link', labels[plan.link], actions[plan.link]));
  return parts;
}

/** Text link on the water check: let go and watch, without replacing the launch action. */
export function trimWaterLink(ui) {
  const node = ui.link(STRINGS.test, 'trim_test', function start() {
    ui.command('trim_test');
  });
  node.dataset.action = 'trim_test';
  return node;
}
