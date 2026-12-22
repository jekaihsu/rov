// Career runtime of a contract dive (the game page with ?contract=<id>): tracks the work order's deliverables
// (deliverables.js) from the state stream and photo events, counts real and assisted pilot time apart, keeps the
// dive open in the save (so a closed page still logs its hours), shows the checklist on the in-flight objective
// card and the pause menu, and settles the dive into the career when the job is done, handed in early or, for a
// story-chapter contract, when the chapter ends. The results screen then shows the career outcome. An exam
// (?exam=1) checks the whole time that nothing beyond the real vehicle is on; if something is, the exam is void.
// Chapter-1 tools (laser scaler, fouling rating, same-angle compare assist) are presentation-layer wiring around
// the tracker. Directed Chapter-1 dives (story/chapter1.js) speak their own radio and may hold the results screen
// for their report card: settle dispatches a cancelable 'career-report' event first.
import { showTitleCard } from '../brand/chapter_card.js';
import { chapterCardData } from '../brand/chapters.js';
import { getFidelity } from '../fidelity.js';
import { blockFor } from '../fleet_names.js';
import { localize } from '../i18n/index.js';
import { formatTime } from '../play/results_model.js';
import { loadCareerData } from './data.js';
import { installChapter2Radio } from './chapter2_radio.js';
import { createTracker } from './deliverables.js';
import { vehicleFit } from './fitting.js';
import { applyVehicleTools } from './tool_models.js';
import { PHOTO_VERDICT_ITEM } from './fidelity_item.js';
import { createHoleReport } from './hole_report.js';
import { installFoulingRating } from './fouling_rating.js';
import { installLaserScaler } from './laser_scaler.js';
import { installPhotoCompareOverlay } from './photo_compare.js';
import { checkpoint } from './incidents.js';
import { createPilotClock } from './pilot_clock.js';
import { createCareerRadio } from './radio.js';
import { CHAPTER1_MISSIONS } from '../story/chapter1_model.js';
import { chapterView, contractById, contractStatus, contractView, examReasons, itemLabel } from './rules.js';
import { loadDiveSave } from './dive_save.js';
import { storeCareer } from './save.js';
import { partialAccepted, payout, DELIVERABLE_KIND_LABELS } from './scoring.js';
import { settleDive } from './settle.js';

const STRINGS = localize('career.dive', {
  card: 'YX 工單',
  meters: '{d} m',
  submit: '提前交件',
  submitPartial: '再按一次：部分交件（約 {pay} 元）',
  submitAbort: '再按一次：中止作業（不支付報酬）',
  confirm: '確認：{label}',
  report: '回報：{label}',
  penaltiesOne: '扣分項目 {n}',
  penaltiesMany: '扣分項目 {n}',
  examOn: '執照考核中 · 真實模式',
  practice: '考核練習，本次不發照。{reason}',
  examVoid: '考核期間開啟了超出真機的設定，本次不計入執照。',
  photoSaved: '照片已存檔，交件後由客戶審閱。',
  outcome: { complete: '委託完成', partial: '部分交件', aborted: '中止作業' },
  aborted: '未達部分交件門檻，這次沒有報酬；時數已記入日誌。',
  broken: '臍帶纜斷裂，已登記待檢。維修費尚未估價。',
  partial: '已交出部分成果，按比例支付。',
  examPassed: '考核通過：{label}',
  examFailed: '考核未通過：{reason}',
  rows: { deliverables: '交付項目', time: '作業時間' },
});
const PERSIST_MS = 5000;
const TIMED_KINDS = new Set(['station_keep', 'inspect', 'measure', 'probe']);

function element(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text != null) node.textContent = text;
  return node;
}

function uniqueId() {
  return globalThis.crypto?.randomUUID?.() || `dive-${Date.now()}-${Math.random().toString(36).slice(2)}`;
}

/** True while nothing beyond the real vehicle is on: every fidelity item at real, no server flight assist. */
export function realNow(fidelity, state) {
  const beyond = fidelity.items().some(function exceeds(item) {
    return item.exceedsReal && fidelity.exceeds(item.id);
  });
  return !beyond && !(Number(state?.assist?.level) > 0) && !state?.remote_control;
}

function noop() {
  return null;
}

const INERT = {
  active: false,
  update: noop,
  photo: noop,
  panel: noop,
  pauseActions() {
    return [];
  },
  decorate(outcome) {
    return outcome;
  },
  retry: noop,
};

/**
 * send: socket sender; getWorld(): the world message; getCamMode(): current view; showResult(outcome): open the
 * results screen. Returns {update(state), photo(), panel(state), pauseActions(), decorate(outcome), retry()}.
 */
export function installCareerDive({ send, getWorld, getCamMode, getVehicle, showResult, readOnly = false,
  search = globalThis.location?.search || '' }) {
  const params = new URLSearchParams(search);
  const contractId = params.get('contract');
  if (!contractId || readOnly) return INERT;
  const fidelity = getFidelity();
  const examLaunch = params.get('exam') === '1';
  let data = null;
  let contract = null;
  let save = null;
  let tracker = null;
  // Filled when the server confirms the vehicle. The tracker and ruler retain this same array.
  const mounted = [];
  let fittedVehicle = null;
  let dive = null;
  let settled = false;
  let clock = null;
  let practiceReason = '';
  let lastPersist = 0;
  let examVoid = false;
  let confirmSubmit = false;
  let feedback = '';
  let lastState = null;
  let doneIds = new Set();
  let chapterCardShown = false;
  let laser = null;
  let fouling = null;
  let compareOverlay = null;
  const careerRadio = createCareerRadio();
  const node = element('div', 'career-checklist');
  const subhead = element('p', 'objective-subhead');
  const list = element('ol', 'objective-steps career-steps');
  const status = element('p', 'career-status');
  const actions = element('div', 'career-card-actions');
  const note = element('p', 'objective-feedback');
  note.setAttribute('role', 'status');
  const holeReport = createHoleReport({
    onSubmit(id, values) {
      submitReport(id, values);
    },
  });
  node.append(careerRadio.element, subhead, list, status, actions, holeReport.root, note);
  let cueRadio = { observe() {}, dispose() {} };

  loadCareerData().then(function ready(loaded) {
    data = loaded;
    save = loadDiveSave();
    const raw = contractById(data, contractId);
    contract = raw ? contractView(raw, save) : null;
    if (contract) start();
  }).catch(function noCareer(error) {
    console.error(error);
  });

  function exam() {
    return !!contract?.exam && examLaunch;
  }
  function openChapterCard() {
    // Story-chapter contracts already get a card from brand/chapter_card.js via campaign state.
    if (chapterCardShown || !contract || !data || contract.runtime === 'chapter') return;
    const chapter = data.chapters.find(function byId(entry) {
      return entry.id === contract.chapter;
    });
    if (!chapter) return;
    chapterCardShown = true;
    const title = String(chapterView(chapter).title || '').replace(' · ', '｜');
    showTitleCard(chapterCardData({
      id: chapter.id,
      title,
      scenario: contract.scenario,
    }));
  }
  // Directed Chapter-1 dives speak through their own crew (story/chapter1.js); the contract radio stays silent.
  function playRadio(id) {
    if (CHAPTER1_MISSIONS.includes(contract?.id)) return;
    careerRadio.play(id);
  }
  // A directed dive may hold the results screen: the Chapter 1 report card cancels 'career-report', the Chapter 2
  // wrap-up (story/chapter2.js) cancels 'rov-career-result'; either then calls show() later.
  function presentResult(outcome, snapshot) {
    let shown = false;
    const show = function show() {
      if (shown) return;
      shown = true;
      showResult?.(outcome);
    };
    const detail = { contract, outcome, snapshot, show };
    const report = new CustomEvent('career-report', { cancelable: true, detail });
    if (globalThis.document?.dispatchEvent?.(report) === false) return;
    const result = new CustomEvent('rov-career-result', {
      cancelable: true,
      detail: {contract: contract.id, outcome, show},
    });
    if (globalThis.document?.dispatchEvent?.(result) !== false) show();
  }
  function applyLaserReading(result) {
    if (!tracker || !result?.id) return;
    tracker.setMeasureResult(result.id, result);
  }
  function start() {
    fittedVehicle = null;
    mounted.length = 0;
    tracker = createTracker(contract, {
      owned: mounted,
      itemLabel(id) {
        return itemLabel(data, id);
      },
    });
    laser?.dispose?.();
    fouling?.close?.();
    compareOverlay?.dispose?.();
    laser = installLaserScaler({
      getState() {
        return lastState;
      },
      getWorld,
      getCamMode,
      owned: mounted,
      onGrowthPick(kind, reading) {
        void kind;
        applyLaserReading(reading);
      },
    });
    fouling = installFoulingRating({
      onRated(id, value) {
        tracker?.rate(id, value);
      },
    });
    compareOverlay = installPhotoCompareOverlay();
    settled = false;
    clock = createPilotClock();
    const missing = [...contractStatus(contract, save, data).reasons, ...examReasons(contract, save, data)];
    practiceReason = missing[0]?.text || '';
    examVoid = false;
    confirmSubmit = false;
    feedback = '';
    dive = null;
    doneIds = new Set();
    careerRadio.bind(contract.radio || null);
    cueRadio.dispose?.();
    cueRadio = installChapter2Radio(contract.radio?.cues || []);
    holeReport.hide();
    if (contract.runtime !== 'chapter') playRadio('start');
    openChapterCard();
  }
  function openDive(state) {
    const model = state.model_id || params.get('model') || 'x1';
    const fit = vehicleFit(save, data, contract, model);
    if (!fit.ready) return;
    mounted.push(...fit.mounted);
    dive = {
      id: uniqueId(),
      contract: contract.id,
      client: contract.client,
      title: contract.title,
      site: contract.scenario,
      startedAt: new Date().toISOString(),
      vehicle: model,
      equipment: mounted.slice(),
      block: blockFor(model, save),
      exam: exam(),
      real_s: 0,
      assisted_s: 0,
      duration_s: 0,
      deliverables: [],
    };
    save.activeDive = { ...dive };
    storeCareer(save, { mirror: false });
  }
  function inScene(state) {
    const world = getWorld();
    if (world?.scenario?.key !== (contract.launchScenario || contract.scenario)) return false;
    if (contract.runtime !== 'chapter') return true;
    // A campaign may report the break and its terminal status together, immediately before decorate().
    return state.campaign?.chapter === contract.campaignChapter &&
      (state.campaign?.status === 'active' || (dive && state.tether?.broken));
  }
  function countTime(state, observing) {
    const { dt, pilot } = clock.advance(state, observing);
    if (!dt) return 0;
    dive.duration_s += dt;
    if (realNow(fidelity, state)) dive.real_s += pilot;
    else {
      dive.assisted_s += pilot;
      if (exam()) examVoid = true;
    }
    return dt;
  }
  function persist(snapshot, force = false) {
    const now = performance.now();
    if (!force && now - lastPersist < PERSIST_MS) return;
    lastPersist = now;
    save.activeDive = checkpoint(dive, snapshot);
    storeCareer(save, { mirror: false });
  }
  function announceProgress(snapshot) {
    for (const item of snapshot.items || []) {
      if (!item.done || doneIds.has(item.id)) continue;
      doneIds.add(item.id);
      playRadio(item.id);
    }
  }
  function syncTools(state, snapshot) {
    const reading = laser?.reading?.();
    if (reading?.growth) applyLaserReading(reading);
    else if (reading?.id && Number.isFinite(reading.thickness_cm)) applyLaserReading(reading);
    laser?.update(state, snapshot);
    const pending = (snapshot.items || []).find(function waiting(item) {
      return item.pendingRating && !item.done;
    });
    if (pending) fouling?.prompt(pending.id, pending.label);
    const compareItem = (snapshot.items || []).find(function next(item) {
      return item.kind === 'photo' && !item.done && !item.pendingRating;
    });
    const def = contract.deliverables?.find(function match(entry) {
      return entry.id === compareItem?.id;
    });
    if (def?.compare) compareOverlay?.update(def, state);
    else compareOverlay?.update(null, state);
  }
  function update(state) {
    lastState = state;
    if (!contract || settled || !state || !inScene(state)) return;
    // Retry is asynchronous. A final broken frame from the old simulation cannot start a second dive.
    if (!dive && !state.tether?.broken) openDive(state);
    if (!dive || (state.model_id && state.model_id !== dive.vehicle)) return;
    const vehicle = getVehicle?.();
    if (vehicle && vehicle !== fittedVehicle && vehicle.definition.id === dive.vehicle) {
      applyVehicleTools(vehicle, mounted);
      fittedVehicle = vehicle;
    }
    const before = tracker.snapshot();
    const observing = (before.items || []).some(function running(item) {
      return TIMED_KINDS.has(item.kind) && !item.done && item.progress > 0;
    });
    const dt = countTime(state, observing);
    syncTools(state, before);
    tracker.observe(state, dt);
    const snapshot = tracker.snapshot();
    persist(snapshot, snapshot.tetherBroken && !before.tetherBroken);
    cueRadio.observe(state, snapshot);
    if (contract.runtime === 'chapter') return;
    announceProgress(snapshot);
    syncTools(state, snapshot);
    if (snapshot.tetherBroken) settle(true);
    else if (snapshot.complete) settle(false);
  }
  function visibility(state) {
    const measured = Number(state?.turbidity?.visibility_m);
    return Number.isFinite(measured) ? measured : Number(getWorld()?.scenario?.visibility_m) || 12;
  }
  function photo(state = lastState, shot = null) {
    if (!tracker || settled || !state || !dive) return null;
    if (state.model_id && state.model_id !== dive.vehicle) return null;
    const result = tracker.photo(state, {
      view: shot?.view ?? getCamMode(),
      visibility: visibility(state),
      camera: shot?.evidence?.camera,
      obstacles: getWorld()?.obstacles,
    });
    if (result.accepted) clock.shutter(state);
    const verdict = fidelity.get(PHOTO_VERDICT_ITEM) === true;
    feedback = verdict ? result.message : STRINGS.photoSaved;
    if (result?.pendingRating && result.accepted) {
      const item = tracker.snapshot().items.find(function match(entry) {
        return entry.id === result.accepted;
      });
      fouling?.prompt(result.accepted, item?.label || result.accepted);
    }
    return result;
  }
  function settle(submitted, chapterOutcome = null) {
    if (settled || !dive) return null;
    settled = true;
    const snapshot = tracker.snapshot();
    if (chapterOutcome) Object.assign(snapshot, chapterSnapshot(chapterOutcome, snapshot.tetherBroken));
    const catalogue = getWorld()?.catalogue || [];
    const sceneKeys = catalogue.length ? new Set(catalogue.map(function key(entry) {
      return entry.key;
    })) : null;
    // Keep the validated flag on the outcome: settleDive only sees a shallow copy of dive.
    const examValid = exam() && !examVoid;
    const result = settleDive(save, data, contract, {
      ...dive, snapshot, submitted, examValid,
    }, { sceneKeys });
    save = result.save;
    storeCareer(save, { mirror: !result.duplicate });
    // The original report already awarded progress. Do not emit another result from a delayed snapshot.
    if (result.duplicate) return null;
    if (result.summary.exam.passed) playRadio('licence');
    else if (result.summary.pay.outcome === 'complete') playRadio('done');
    else if (result.summary.pay.outcome === 'partial') playRadio('partial');
    const outcome = careerOutcome(result.summary, snapshot, chapterOutcome, examValid && !practiceReason);
    if (!chapterOutcome) presentResult(outcome, snapshot);
    return outcome;
  }
  function chapterSnapshot(outcome, broken) {
    const lost = Math.max(0, 100 - (Number(outcome.score) || 0));
    return {
      items: [{ id: 'chapter', kind: 'state', label: outcome.title, required: true, done: !broken, reading: '' }],
      done: broken ? 0 : 1, total: 1, requiredDone: broken ? 0 : 1, requiredTotal: 1,
      complete: !broken && !!outcome.success,
      penalties: lost ? [{ kind: 'contact', label: STRINGS.rows.deliverables, points: lost }] : [],
    };
  }
  function reasonFor(summary) {
    const pay = summary.pay;
    const parts = [];
    if (pay.outcome === 'aborted') parts.push(summary.line.incident ? STRINGS.broken : STRINGS.aborted);
    if (pay.outcome === 'partial') parts.push(STRINGS.partial);
    const comments = contract.settleComments || {};
    if (pay.outcome === 'complete' && comments[pay.medal]) parts.push(comments[pay.medal]);
    else if (pay.outcome === 'aborted' && comments.abort) parts.push(comments.abort);
    if (summary.exam.taken && summary.exam.passed) {
      parts.push(STRINGS.examPassed.replace('{label}', summary.exam.granted));
    } else if (summary.exam.taken && summary.exam.reason) {
      parts.push(STRINGS.examFailed.replace('{reason}', summary.exam.reason));
    }
    return parts.join(' ');
  }
  function careerOutcome(summary, snapshot, chapterOutcome, examValid = false) {
    const pay = summary.pay;
    const rows = [{ id: 'deliverables', label: STRINGS.rows.deliverables, detail: `${snapshot.done}/${snapshot.total}`,
      points: Math.round(100 * snapshot.done / Math.max(1, snapshot.total)) }];
    for (const penalty of snapshot.penalties) {
      rows.push({ id: penalty.kind, label: penalty.label, detail: '', points: -penalty.points });
    }
    rows.push({ id: 'time', label: STRINGS.rows.time, detail: formatTime(dive.duration_s), points: null });
    return {
      ...(chapterOutcome || {}),
      kind: 'career',
      id: contract.id,
      recordKey: `career:${contract.id}`,
      title: contract.title,
      heading: STRINGS.outcome[pay.outcome],
      success: pay.outcome !== 'aborted',
      reason: reasonFor(summary),
      score: pay.score,
      medal: pay.medal,
      elapsed: dive.duration_s,
      limit: null,
      rows: chapterOutcome?.rows || rows,
      contacts: snapshot.penalties.filter(function contact(entry) {
        return entry.kind === 'contact';
      }).length,
      rewards: summary.line.incident ? [] : chapterOutcome?.rewards || [],
      next: null,
      chapter: contract.chapter || (contract.runtime === 'chapter' ? contract.campaignChapter : null),
      career: summary,
      // Steam achievement inputs (S4): visibility, exam flags, tether discipline, medal map.
      visibility_m: visibility(lastState),
      measured: snapshot.items.some(function item(entry) {
        return entry.kind === 'measure' && entry.done;
      }),
      examPassed: !!summary.exam?.passed,
      examValid: !!examValid,
      tetherDiscipline: lastState?.tether_ops?.discipline_score,
      tetherBroken: !!summary.line.incident,
      contracts: save.contracts,
    };
  }
  function submit() {
    if (!tracker || settled || !dive) return;
    if (!confirmSubmit) {
      confirmSubmit = true;
      return;
    }
    settle(true);
  }
  function confirmItem(id) {
    tracker?.confirm(id);
  }
  function submitReport(id, values) {
    if (!tracker || settled) return null;
    const result = tracker.report(id, values);
    feedback = result.message;
    holeReport.status(result.ok ? '' : result.message);
    if (result.ok) {
      holeReport.hide();
      careerRadio.play(id);
    }
    return result;
  }
  function distanceText(item, state) {
    const pos = state?.pos;
    if (!item.point || item.done || !Array.isArray(pos)) return '';
    const gap = Math.hypot(pos[0] - item.point[0], pos[1] - item.point[1], pos[2] - item.point[2]);
    return STRINGS.meters.replace('{d}', gap.toFixed(1));
  }
  function submitLabel(snapshot) {
    if (!confirmSubmit) return STRINGS.submit;
    if (!partialAccepted(contract, snapshot)) return STRINGS.submitAbort;
    const estimate = payout(contract, snapshot, { submitted: true,
      repeat: (save.contracts[contract.id]?.completed || 0) > 0 });
    return STRINGS.submitPartial.replace('{pay}', estimate.net.toLocaleString('en-US'));
  }
  function renderItems(snapshot, state) {
    list.replaceChildren(...snapshot.items.map(function line(item) {
      const row = element('li', '', `${DELIVERABLE_KIND_LABELS[item.kind] || ''} · ${item.label}`);
      row.dataset.complete = String(item.done);
      row.dataset.item = item.id;
      if (!item.required) row.dataset.optional = 'true';
      const detail = item.reading || item.note || distanceText(item, state);
      if (detail) row.append(element('small', '', detail));
      if (item.handover) row.append(element('small', '', item.handover));
      if (!item.done && item.progress > 0) {
        const bar = element('progress');
        bar.max = 1;
        bar.value = item.progress;
        row.append(bar);
      }
      return row;
    }));
  }
  function renderActions(snapshot) {
    const buttons = snapshot.items.filter(function confirmable(item) {
      return item.confirmable;
    }).map(function confirmButton(item) {
      const button = element('button', 'objective-accept', STRINGS.confirm.replace('{label}', item.label));
      button.type = 'button';
      button.dataset.confirm = item.id;
      button.addEventListener('click', function confirmClick() {
        confirmItem(item.id);
      });
      return button;
    });
    const reporting = snapshot.items.find(function reportable(item) {
      return item.reportable;
    });
    if (reporting) {
      holeReport.show(reporting);
      const button = element('button', 'objective-accept', STRINGS.report.replace('{label}', reporting.label));
      button.type = 'button';
      button.dataset.report = reporting.id;
      button.addEventListener('click', function openReport() {
        holeReport.show(reporting);
      });
      buttons.push(button);
    } else {
      holeReport.hide();
    }
    if (contract.runtime !== 'chapter') {
      const button = element('button', 'objective-link', submitLabel(snapshot));
      button.type = 'button';
      button.id = 'careerSubmit';
      button.addEventListener('click', submit);
      buttons.push(button);
    }
    actions.replaceChildren(...buttons);
  }
  // Objective card section: {title, count, node} while a contract dive runs, else null.
  function panel(state) {
    if (!contract || !tracker || settled || !contract.deliverables.length) return null;
    const snapshot = tracker.snapshot();
    subhead.textContent = contract.title;
    renderItems(snapshot, state);
    const lines = [];
    if (snapshot.penalties.length) {
      const template = snapshot.penalties.length === 1 ? STRINGS.penaltiesOne : STRINGS.penaltiesMany;
      lines.push(template.replace('{n}', String(snapshot.penalties.length)));
    }
    if (exam() && practiceReason) lines.push(STRINGS.practice.replace('{reason}', practiceReason));
    else if (exam()) lines.push(examVoid ? STRINGS.examVoid : STRINGS.examOn);
    status.textContent = lines.join(' · ');
    status.dataset.warn = String(examVoid || (exam() && !!practiceReason));
    renderActions(snapshot);
    note.textContent = feedback;
    return { title: STRINGS.card, count: `${snapshot.done}/${snapshot.total}`, node };
  }
  // Pause-menu buttons (gamepad reachable): confirmations and the early hand-in.
  function pauseActions() {
    if (!contract || !tracker || settled || !dive) return [];
    const snapshot = tracker.snapshot();
    const list = snapshot.items.filter(function confirmable(item) {
      return item.confirmable;
    }).map(function confirmAction(item) {
      return { id: `confirm-${item.id}`, label: STRINGS.confirm.replace('{label}', item.label), run() {
        confirmItem(item.id);
      } };
    });
    if (contract.runtime !== 'chapter') {
      list.push({ id: 'careerSubmit', label: submitLabel(snapshot), keepOpen: !confirmSubmit, run: submit });
    }
    return list;
  }
  // Story-chapter contracts end with the chapter's own results; settle them into the career on the way.
  function decorate(outcome) {
    if (!contract || contract.runtime !== 'chapter' || settled) return outcome;
    if (outcome?.kind !== 'chapter' || outcome.id !== contract.campaignChapter) return outcome;
    return settle(false, outcome) || outcome;
  }
  function retry() {
    if (!contract) return;
    if (contract.runtime === 'chapter') {
      send({ type: 'operation', action: 'campaign_start', beats: true, chapter: contract.campaignChapter });
    } else {
      send({ type: 'reset' });
    }
    save = loadDiveSave();
    start();
  }
  const api = {
    get active() {
      return !!contract;
    },
    get contract() {
      return contract;
    },
    update,
    photo,
    panel,
    pauseActions,
    decorate,
    retry,
    // Browser checks drive the tracker with scripted states (tools/browser_career_smoke.py).
    observe(state) {
      update(state);
    },
    photoAt(state) {
      lastState = state;
      return photo();
    },
    confirm: confirmItem,
    rate(id, value) {
      return tracker?.rate(id, value);
    },
    setMeasureResult(id, result) {
      return tracker?.setMeasureResult(id, result);
    },
    get exam() {
      return exam();
    },
    get real() {
      return realNow(fidelity, lastState);
    },
    snapshot() {
      return tracker?.snapshot() || null;
    },
    submit,
    report: submitReport,
    get settled() {
      return settled;
    },
  };
  window.__career = api;
  return api;
}
