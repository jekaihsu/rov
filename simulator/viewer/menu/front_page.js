// The field journal shares work orders, progress and medals with the career board and dive results.
import { menuGlyph } from './console_marks.js';
import { fleetSymbol, svgNode } from '../brand/marks.js';
import { boardChapters, nextShift, recommendedContract } from '../career/rules.js';
import { basePay } from '../career/scoring.js';
import { moneyText } from '../career/board.js';
import { shopTitle } from '../career/shop.js';
import { medalLabel } from '../play/results_model.js';
import { chapterCardData } from '../brand/chapters.js';
import { titleCard } from '../brand/chapter_card.js';
import { replayTitle } from '../story/cold_open_menu.js';
import { STRINGS as BETWEEN } from '../story/between_model.js';
import { mountBetweenLog } from '../story/between_log.js';
import { createSettingsPanel, element } from './settings.js';
import { localize } from '../i18n/index.js';
import {
  backdropChapter as chapterForBackdrop,
  backdropLocation as locationForBackdrop,
  backdropScene as sceneForBackdrop,
  journalCard,
} from './journal_backdrop.js';

const STRINGS = localize('menu.front_page', {
  resume: '繼續', story: '劇情', training: '訓練', settings: '設定', exit: '離開',
  internal: '內部工具', locked: '尚未開放',
  shiftPay: '基本報酬 {amount} 元',
  shiftRepeat: '重接底薪 {amount} 元',
  locations: {
    tutorial_pool: '清晨 · 室內水池',
    open_water: '日間 · 港外',
    harbor_inspection: '日間 · 港口',
    aquaculture_pen: '陰天 · 養殖場外海',
    harbor_shallows: '上午 · 港內淺灘',
    cable_survey: '礫環海峽 · 斷端勘查',
    cable_recheck: '礫環海峽 · 接續後複查',
    prologue: '清晨 · 室內水池',
    ch1: '日間 · 港口',
    ch2: '陰天 · 養殖場外海',
    ch3: '上午 · 離岸風場',
    ch4: '礫環海峽 · 海纜勘查',
    ch5: '礫環海峽 · 海纜修復',
  },
});

export function internalLabel() {
  return STRINGS.internal;
}

function journal(career) {
  return boardChapters(career.data, career.save, career.sceneKeys);
}

export function assignment(career) {
  return recommendedContract(career.data, career.save, career.sceneKeys);
}

export function backdropChapter(career, next) {
  return chapterForBackdrop(career, next);
}

export function backdropScene(career, next = assignment(career)) {
  return sceneForBackdrop(career, next);
}

export function backdropLocation(career, next = assignment(career)) {
  return locationForBackdrop(STRINGS.locations, career, next);
}

export function buildFrontPage(ctx) {
  const root = element('section', 'menu-screen field-home');
  root.dataset.screen = 'main';
  const place = element('p', 'field-location');
  const site = element('span');
  place.append(menuGlyph('pin'), site);
  const heading = element('h1', 'field-title');
  const count = element('p', 'field-progress');
  const name = element('span');
  const tally = element('span', 'field-count');
  const marks = element('span', 'field-marks');
  marks.setAttribute('aria-hidden', 'true');
  count.append(name, marks, tally);
  const list = element('nav', 'field-actions');
  const hull = element('div', 'field-hull');
  const actions = {
    resume() { ctx.openContract(assignment(ctx.career)); },
    story() { ctx.go('story'); },
    training() { ctx.openTraining('drills'); },
    settings() { ctx.go('settings'); },
    exit() {
      if (window.rovDesktop) window.close();
      else ctx.go('title');
    },
  };
  for (const [id, action] of Object.entries(actions)) {
    const button = element('button', 'field-action');
    button.append(menuGlyph(id), element('span', '', STRINGS[id]), menuGlyph('arrow'));
    button.id = 'entry-' + id;
    button.addEventListener('click', action);
    list.append(button);
  }
  root.append(place, heading, count, list, hull);
  function enter() {
    ctx.choice.multiplayer = false;
    ctx.choice.contract = '';
    ctx.choice.exam = false;
    const target = assignment(ctx.career);
    const chapter = journal(ctx.career).find(group => group.chapter.id === target?.chapter);
    const rows = chapter?.contracts || [];
    site.textContent = backdropLocation(ctx.career, target);
    heading.textContent = target?.title || STRINGS.story;
    heading.toggleAttribute('data-long', heading.textContent.length > 20);
    let complete = 0;
    marks.replaceChildren();
    for (const {contract} of rows) {
      const tick = element('i');
      if (ctx.career.save.contracts[contract.id]?.completed) {
        tick.dataset.done = '';
        complete++;
      } else if (contract.id === target?.id) tick.dataset.current = '';
      marks.append(tick);
    }
    count.hidden = !rows.length;
    name.textContent = chapter?.chapter.title || '';
    tally.textContent = `${complete} / ${rows.length}`;
    const vehicle = ctx.data.vehicles.find(item => item.id === ctx.choice.model);
    hull.replaceChildren();
    if (vehicle) {
      const icon = svgNode(fleetSymbol(vehicle.id, {size: 48}));
      icon.setAttribute('aria-hidden', 'true');
      hull.append(icon, element('span', '', vehicle.name));
    }
    list.firstChild.disabled = !target;
  }
  return { element: root, pose: 'main', enter };
}

// Contract.order is a sorting key with gaps. Number work orders in their displayed order.
function journalNumber(contract, index) {
  const number = String(index + 1).padStart(2, '0');
  if (contract.chapter === 'shifts') return number;
  const prefix = contract.id.split('_')[0].toUpperCase();
  return contract.chapter === 'prologue' ? prefix : `${prefix} / ${number}`;
}

export function buildStory(ctx) {
  const root = element('section', 'menu-screen field-story');
  root.dataset.screen = 'story';
  root.append(element('h1', 'menu-heading', STRINGS.story));
  const refreshers = [];
  const tabs = journal(ctx.career).map(function chapterTab(group) {
    return {
      id: group.chapter.id,
      label: group.chapter.title.split(/\s*[·・]\s*/)[0],
      mount(pane) {
        const grid = element('div', 'field-grid');
        pane.append(grid);
        function refresh() {
          const current = journal(ctx.career).find(item => item.chapter.id === group.chapter.id);
          grid.replaceChildren();
          const practice = group.chapter.id === 'shifts';
          const suggestion = practice ? nextShift(current.contracts, ctx.career.save) : null;
          let focused = false;
          for (const [index, { contract, status }] of current.contracts.entries()) {
            const button = element('button', 'field-order');
            button.dataset.order = contract.id;
            button.setAttribute('aria-disabled', String(!status.available));
            button.classList.toggle('is-locked', !status.available);
            if (status.available && !focused && (!suggestion || suggestion.contract.id === contract.id)) {
              button.dataset.autofocus = '';
              focused = true;
            }
            const record = ctx.career.save.contracts[contract.id];
            button.dataset.medal = record?.medal || 'none';
            if (!status.available) {
              button.title = status.reasons.map(reason => reason.text).join('\n');
              button.setAttribute('aria-description', button.title);
            }
            const pay = status.repeat ? STRINGS.shiftRepeat : STRINGS.shiftPay;
            const sub = practice ? pay.replace('{amount}', moneyText(basePay(contract, status.repeat)))
              : medalLabel(button.dataset.medal);
            button.append(titleCard({
              number: journalNumber(contract, index),
              client: group.chapter.title,
              title: contract.title,
              ...journalCard(contract, status, sub, STRINGS.locked),
            }));
            button.addEventListener('click', function openOrder() {
              if (status.available) ctx.openContract(contract);
            });
            grid.append(button);
          }
          if (group.chapter.id === 'prologue') {
            const replay = element('button', 'field-order');
            const data = chapterCardData({id: 'cold_open', title: replayTitle()});
            replay.append(titleCard(data));
            replay.addEventListener('click', ctx.replayColdOpen);
            replay.id = 'journalReplay';
            if (!focused) replay.dataset.autofocus = '';
            grid.append(replay);
          }
        }
        refreshers.push(refresh);
        refresh();
      },
    };
  });
  tabs.push({
    id: 'log',
    label: BETWEEN.logTab,
    mount(pane) {
      mountBetweenLog(pane);
    },
  });
  const gear = element('button', 'bp-link', shopTitle());
  gear.addEventListener('click', ctx.openShop);
  if (tabs.length) {
    const panel = createSettingsPanel({tabs, idPrefix: 'journal'});
    root.append(panel.element, gear);
    return {element: root, tabs: panel, pose: 'training', enter};
  }
  root.append(gear);
  return {element: root, pose: 'training', enter};

  function enter() {
    for (const refresh of refreshers) refresh();
  }
}
