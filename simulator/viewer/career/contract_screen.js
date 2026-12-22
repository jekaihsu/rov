// Contract detail screen of the YX board. Big-picture layout: the 3D stage shows the site; the hero block holds
// only what is needed to decide (client and job type, title, seabed depth, current, pay, up to three requirement
// chips with ✓/✗ against the career save, the vehicles it allows) and the one primary button that launches the
// dive. The full work order (brief, conditions, deliverables, every requirement, medal targets, the exam rules)
// opens behind 明細. An exam says before launch that it forces the `real` fidelity preset and restores the
// player's settings afterwards; accepting it takes a second, explicit confirmation.
import { siteFacts } from '../menu/catalogue.js';
import {
  chip,
  createDetailSheet,
  createHero,
  detailButton,
  element,
  linkButton,
  primaryButton,
  statusLine,
} from '../menu/big_picture.js';
import { MEDALS, medalLabel } from '../play/results_model.js';
import { vehicleName } from '../fleet_names.js';
import { moneyText } from './board.js';
import { caseNotesFor } from './case_notes.js';
import { markings, nextOption, preferredMarking, vehicleFit } from './fitting.js';
import {
  clientLabel, contractStatus, contractView, examReasons, gradeFor, hasLicence, itemLabel, jobLabel,
} from './rules.js';
import { COPY } from './copy.js';
import { incidentText, previousIncident } from './incidents.js';
import { basePay, DELIVERABLE_KIND_LABELS } from './scoring.js';

import { localize } from '../i18n/index.js';

const STRINGS = localize('career.contract_screen', {
  kicker: '{client} · {job}',
  client: '業主',
  pay: '基本報酬',
  depth: '海床',
  current: '洋流',
  moneyUnit: '元',
  site: '現場',
  siteLine: '海床 {depth} m · 能見度 {visibility} m · 最大洋流 {current} kn · 纜長 {tether} m',
  brief: '工單',
  deliverables: '交付項目',
  optional: '（加分）',
  requirements: '接案條件',
  licence: '{label}',
  licenceFull: '執照：{label}',
  equipment: '{label}',
  equipmentFull: '裝備：{label}',
  vehicles: '可派載具',
  cycleTool: '更換工具 · {label} ›',
  noTool: '空載',
  autoTool: '已自動安裝 · {label}',
  cycleMark: '標記 · {label} ›',
  none: '無',
  hazard: '警示斜紋',
  number: '巡檢編號',
  dive: '潛水旗',
  medalsTitle: '獎章目標',
  medalItem: '{medal} {min} 分',
  repeat: '這張單已做過，顯示的基本報酬已按首接的 {rate}% 計算。實領依評分與扣款結算。',
  examTitle: 'YX 執照考核',
  examChip: '執照考核 · 強制真實模式',
  examText: '考核全程強制使用「真實」擬真設定（無飛行輔助、無第三人稱、有影像延遲），結束後自動恢復你原本的設定。'
    + '只有真實模式的駕駛時數計入執照；考核中若改開輔助，本次不計。',
  examGrants: '通過後取得：{label}',
  examTerms: '發照條件：{terms}。條件未滿也能接單、照常領薪，之後可再考。',
  accept: '接案下水',
  acceptExam: '接受考核',
  confirmExam: '確認：真實模式下水',
  locked: '尚未開放',
  back: '返回看板',
  provisional: '場景籌備中，座標為暫定。',
  summary: '{licence} · {money} 元',
});
const MAX_CHIPS = 3;

function fixed(value, digits = 0) {
  return Number.isFinite(value) ? value.toFixed(digits) : '—';
}

function check(ok, text) {
  const item = element('li', 'career-check', text);
  item.dataset.ok = String(!!ok);
  return item;
}

function paragraph(text) {
  return element('p', 'bp-sheet-text', text);
}

// The stationery opens beside the normal order. Reuse the details dialog's focus and gamepad handling.
function caseFile() {
  const sheet = createDetailSheet('');
  sheet.element.id = 'contractCaseFile';
  const button = linkButton('contractCaseNotes', '');
  button.setAttribute('aria-haspopup', 'dialog');
  button.setAttribute('aria-controls', sheet.element.id);
  let notes = null;
  function page([label, ...lines]) {
    return sheet.section(label, ...lines.map(paragraph));
  }
  button.addEventListener('click', function readNotes() {
    if (!notes) return;
    sheet.clear();
    sheet.setTitle(notes.title);
    sheet.element.setAttribute('aria-label', notes.title);
    notes.pages.forEach(page);
    if (notes.sealed) {
      const compare = linkButton('contractCaseCompare', notes.action);
      compare.addEventListener('click', function openEnvelope() {
        compare.remove();
        const [original] = notes.sealed.map(page);
        original.focus();
      });
      sheet.body.append(compare);
    }
    sheet.open();
  });
  return {
    update(next, before) {
      sheet.close();
      sheet.clear();
      sheet.setTitle('');
      sheet.element.removeAttribute('aria-label');
      notes = next;
      if (!notes) {
        button.remove();
        return;
      }
      button.textContent = notes.title;
      before.before(button);
    },
  };
}

/** ctx.career: career/menu.js context. ctx.launchContract(contract, model) starts the dive. */
export function buildContractScreen(ctx) {
  const career = ctx.career;
  const root = element('section', 'menu-screen bp-screen');
  root.dataset.screen = 'contract';
  const summary = statusLine('contractSummary');
  const hero = createHero();
  hero.element.classList.add('career-detail');
  hero.title.id = 'contractTitle';
  // Shown for an exam only: the short form of the rule; the full text is in the details sheet.
  const exam = chip(STRINGS.examChip, 'warn');
  exam.id = 'contractExam';
  const vehicles = element('div', 'menu-vehicles');
  vehicles.setAttribute('role', 'radiogroup');
  vehicles.setAttribute('aria-label', STRINGS.vehicles);
  const { button: accept, label: acceptText } = primaryButton('contractAccept', STRINGS.accept);
  accept.dataset.autofocus = '';
  const sheet = createDetailSheet(STRINGS.brief);
  const file = caseFile();
  const back = linkButton('contractBack', STRINGS.back);
  back.addEventListener('click', function goBack() {
    ctx.back();
  });
  const fittings = element('div', 'menu-stickers');
  const tool = element('button', 'menu-chip');
  const marking = element('button', 'menu-chip');
  tool.type = marking.type = 'button';
  tool.id = 'contractTool';
  marking.id = 'contractMarking';
  hero.chips.after(vehicles, fittings);
  hero.actions.append(accept, detailButton('contractDetails', sheet), back);
  root.append(summary, hero.element);
  let contract = null;
  let model = 'x1';
  let confirming = false;
  let fit = null;
  let options = [];
  let preset = 'none';

  function renderFittings() {
    const { save, data } = career;
    fit = vehicleFit(save, data, contract, model);
    options = markings(save, data, model, ctx.steamEdition);
    preset = preferredMarking(save, model, options, ctx.choice.sticker);
    const cosmetic = data.items.find(item => item.sticker === preset);
    const label = cosmetic ? itemLabel(data, cosmetic.id) : STRINGS[preset];
    marking.textContent = STRINGS.cycleMark.replace('{label}', label);
    const current = fit.mounted[0];
    const controls = [];
    if (!fit.required.length && fit.tools.length) {
      tool.textContent = STRINGS.cycleTool.replace('{label}', current ? itemLabel(data, current) : STRINGS.noTool);
      controls.push(tool);
    }
    fittings.replaceChildren(...controls, marking);
    ctx.stage.setTools(model, fit.mounted);
    ctx.stage.setSticker(preset);
  }
  function refreshFit(button) {
    career.commit();
    renderFittings();
    button.focus({ preventScroll: true });
  }
  tool.addEventListener('click', function changeTool() {
    const next = nextOption(['', ...fit.tools], fit.mounted[0] || '');
    if (next) career.save.vehicles[model].tool = next;
    else delete career.save.vehicles[model].tool;
    refreshFit(tool);
  });
  marking.addEventListener('click', function changeMarking() {
    career.save.vehicles[model].marking = nextOption(options, preset);
    refreshFit(marking);
  });

  function renderVehicles() {
    vehicles.replaceChildren(...contract.vehicles.map(function vehicleChip(id) {
      const button = element('button', 'menu-chip', vehicleName(id));
      button.type = 'button';
      button.dataset.vehicle = id;
      button.setAttribute('aria-pressed', String(id === model));
      button.addEventListener('click', function chooseVehicle() {
        model = id;
        ctx.selectModel(id);
        render();
        vehicles.querySelector(`[data-vehicle="${id}"]`)?.focus({ preventScroll: true });
      });
      return button;
    }));
  }
  // Every requirement as {ok, short, full}: the licence, each piece of equipment, then the other lock reasons.
  function requirements(status) {
    const { data, save } = career;
    const grade = gradeFor(data, contract.licence).label;
    const list = [{
      ok: hasLicence(save, data, contract.licence),
      short: STRINGS.licence.replace('{label}', grade),
      full: STRINGS.licenceFull.replace('{label}', grade),
    }];
    for (const id of fit.required) {
      const label = itemLabel(data, id);
      const mounted = fit.mounted.includes(id);
      list.push({
        ok: mounted,
        short: (mounted ? STRINGS.autoTool : STRINGS.equipment).replace('{label}', label),
        full: STRINGS.equipmentFull.replace('{label}', label),
      });
    }
    for (const reason of status.reasons) {
      if (reason.kind === 'licence' || reason.kind === 'equipment') continue;
      list.push({ ok: false, short: reason.text, full: reason.text });
    }
    return list;
  }
  function renderChips(needs) {
    // What is missing comes first, so the three chips always show why a work order is closed.
    const ordered = [...needs].sort(function missingFirst(a, b) {
      return Number(a.ok) - Number(b.ok);
    });
    const chips = ordered.slice(0, contract.exam ? MAX_CHIPS - 1 : MAX_CHIPS).map(function needChip(entry) {
      return chip(`${entry.ok ? '✓' : '✗'} ${entry.short}`, entry.ok ? 'ok' : 'missing');
    });
    if (contract.exam) chips.unshift(exam);
    hero.chips.replaceChildren(...chips);
  }
  function goalItems() {
    const list = contract.deliverables.map(function goal(entry) {
      const kind = DELIVERABLE_KIND_LABELS[entry.kind] || '';
      const label = `${kind ? `${kind} · ` : ''}${entry.label}${entry.required === false ? STRINGS.optional : ''}`;
      return element('li', '', label);
    });
    if (!list.length && contract.radio?.start) list.push(element('li', '', contract.radio.start));
    return list;
  }
  function renderStats(facts, repeat) {
    const stats = [];
    if (facts) {
      stats.push([STRINGS.depth, fixed(facts.deep), 'm']);
      stats.push([STRINGS.current, fixed(contract.currentKn ?? facts.current, 1), 'kn']);
    }
    stats.push([STRINGS.pay, moneyText(basePay(contract, repeat)), STRINGS.moneyUnit]);
    hero.setStats(stats);
  }
  function renderSheet(status, needs, facts) {
    const { data } = career;
    sheet.setTitle(contract.title);
    sheet.clear();
    const notes = [contract.conditions || ''];
    if (status.repeat) notes.push(STRINGS.repeat.replace('{rate}', String(Math.round(career.repeatRate * 100))));
    if (contract.provisional) notes.push(STRINGS.provisional);
    const client = `${clientLabel(data, contract.client)}｜${contract.clientName}`;
    sheet.section(STRINGS.client, paragraph(client));
    const report = incidentText(previousIncident(career.save, contract.id));
    if (report) sheet.section(COPY.tetherIncident.tag, paragraph(report));
    sheet.section(STRINGS.brief, paragraph(contract.brief), paragraph(notes.filter(Boolean).join(' ')));
    if (facts) {
      sheet.section(STRINGS.site, paragraph(STRINGS.siteLine.replace('{depth}', fixed(facts.deep))
        .replace('{visibility}', fixed(facts.visibility))
        .replace('{current}', fixed(contract.currentKn ?? facts.current, 1))
        .replace('{tether}', fixed(facts.tether))));
    }
    const goals = element('ol', 'menu-objectives');
    goals.append(...goalItems());
    sheet.section(STRINGS.deliverables, goals);
    const checks = element('ul', 'career-checks');
    checks.append(...needs.map(function row(entry) {
      return check(entry.ok, entry.full);
    }));
    sheet.section(STRINGS.requirements, checks);
    sheet.section(STRINGS.medalsTitle, paragraph(MEDALS.map(function medalText(medal) {
      return STRINGS.medalItem.replace('{medal}', medalLabel(medal.id)).replace('{min}', String(medal.min));
    }).join(' · ')));
    if (!contract.exam) return;
    const grants = contract.exam.grants ? gradeFor(data, contract.exam.grants).label : '';
    const endorsement = data.endorsements.find(function byId(entry) {
      return entry.id === contract.exam.endorsement;
    })?.label || '';
    const terms = examReasons(contract, career.save, data).map(function text(reason) {
      return reason.text;
    });
    const lines = [STRINGS.examText, STRINGS.examGrants.replace('{label}', grants || endorsement)];
    if (terms.length) lines.push(STRINGS.examTerms.replace('{terms}', terms.join(' · ')));
    sheet.section(STRINGS.examTitle, ...lines.map(function line(text) {
      return paragraph(text);
    }));
  }
  function render() {
    if (!contract) return;
    const { data, save } = career;
    const status = contractStatus(contract, save, data, career.sceneKeys);
    root.dataset.status = status.status;
    root.dataset.contract = contract.id;
    summary.textContent = STRINGS.summary.replace('{licence}', gradeFor(data, save.licence).label)
      .replace('{money}', moneyText(save.money));
    hero.kicker.textContent = STRINGS.kicker.replace('{client}', clientLabel(data, contract.client))
      .replace('{job}', jobLabel(data, contract.job));
    hero.setTitle(contract.title);
    const scene = career.sceneFor(contract.scenario);
    const facts = scene ? siteFacts(scene) : null;
    if (!contract.vehicles.includes(model)) model = contract.vehicles[0];
    if (ctx.choice.model !== model) ctx.selectModel(model);
    renderFittings();
    const needs = requirements(status);
    renderStats(facts, status.repeat);
    renderChips(needs);
    renderSheet(status, needs, facts);
    file.update(caseNotesFor(contract.id, save, status.available), back);
    renderVehicles();
    accept.disabled = !status.available || !fit.ready;
    let label = contract.exam ? STRINGS.acceptExam : STRINGS.accept;
    if (confirming) label = STRINGS.confirmExam;
    if (accept.disabled) label = STRINGS.locked;
    acceptText.textContent = label;
    accept.dataset.confirming = String(confirming);
  }
  accept.addEventListener('click', function acceptContract() {
    if (!contract || accept.disabled) return;
    if (contract.exam && !confirming) {
      confirming = true;
      render();
      return;
    }
    ctx.selectSticker(preset);
    ctx.launchContract(contract, model);
  });
  return {
    element: root,
    pose: 'fitting',
    // The site the 3D stage shows behind the work order.
    sceneKey() {
      return contract?.scenario || '';
    },
    show(next) {
      contract = next ? contractView(next, career.save) : null;
      confirming = false;
      model = ctx.choice.model;
    },
    leave() {
      file.update(null);
      ctx.stage.setTools(model, []);
      ctx.stage.setSticker(ctx.choice.sticker);
    },
    enter() {
      confirming = false;
      render();
    },
  };
}
