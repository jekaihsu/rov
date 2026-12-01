// DOM-only recovery stays usable without a WebGL context or game modules.
import { localize, registerTranslations, resolveLanguage } from './i18n/core.js';

const STRINGS = localize('recovery', {
  safe: '安全模式 · 最低畫質，已關閉後處理',
  graphics: '無法建立繪圖環境，請更新顯示驅動程式後重試。',
  context: '繪圖環境已中斷。',
  frontend: '載入失敗，請重試以重新載入遊戲檔案。',
  retry: '重試',
  menu: '主選單',
  logs: '開啟紀錄資料夾',
  copy: '複製錯誤摘要',
  dismiss: '關閉',
  blocked: '系統無法啟用顯卡加速。',
});

const loaded = new Map();

function currentLanguage() {
  let stored;
  try {
    stored = JSON.parse(localStorage.getItem('rov.display.v1') || '{}').language;
  } catch {
    // Recovery also works when storage is unavailable.
  }
  const query = new URLSearchParams(location.search).get('lang');
  return resolveLanguage({ query, stored, browser: navigator.languages });
}

function labels() {
  return loaded.get(currentLanguage()) || STRINGS;
}

async function loadRecoveryLanguage() {
  const language = currentLanguage();
  if (language === 'zh-Hant' || loaded.has(language)) return;
  try {
    const address = new URL(`./i18n/locales/${language}/recovery.json`, import.meta.url);
    const response = await fetch(address);
    if (!response.ok) return;
    const table = await response.json();
    registerTranslations(language, 'recovery', table);
    loaded.set(language, table);
  } catch {
    // Source strings remain available when the dictionary cannot be fetched.
  }
}

function productName() {
  const name = globalThis.window?.rovDesktop?.productName;
  if (typeof name === 'string' && name) return name;
  return 'ROV Simulator';
}

function button(host, label, action) {
  const control = document.createElement('button');
  control.type = 'button';
  control.textContent = label;
  control.addEventListener('click', action);
  host.append(control);
}

export function diagnosticActions(host, code) {
  const text = labels();
  if (window.rovDesktop?.openLogs) button(host, text.logs, () => window.rovDesktop.openLogs());
  const offlineBody = host.querySelector('.offline-body')?.textContent;
  const detail = code === 'offline' ? offlineBody : text[code] || text.frontend;
  const summary = [productName(), code, detail].filter(Boolean).join(' · ');
  button(host, text.copy, async function copySummary() {
    try {
      await navigator.clipboard.writeText(summary);
    } catch {
      const field = document.createElement('input');
      field.readOnly = true;
      field.value = summary;
      host.append(field);
      field.select();
    }
  });
}

function recover(code) {
  const url = new URL(location.href);
  const graphics = ['graphics', 'context'].includes(code);
  window.rovDesktop?.record?.(code);
  if (graphics && !url.searchParams.has('safe')) {
    url.searchParams.set('safe', '1');
    url.searchParams.set('recovery', code);
    location.replace(url);
    return;
  }
  const previous = document.getElementById('recoveryPanel');
  if (previous?.open && previous.dataset.code !== 'timeout') return;
  previous?.remove();
  const panel = document.createElement('dialog');
  panel.id = 'recoveryPanel';
  panel.dataset.code = code;
  const text = labels();
  const detail = document.createElement('p');
  detail.textContent = text[code] || text.frontend;
  panel.append(detail);
  button(panel, text.retry, () => location.reload());
  button(panel, text.menu, () => {
    for (const key of ['play', 'replay', 'menu', 'recovery']) url.searchParams.delete(key);
    location.assign(url);
  });
  diagnosticActions(panel, code);
  panel.addEventListener('cancel', event => event.preventDefault());
  document.body.append(panel);
  panel.showModal();
}

export async function installRecovery() {
  await loadRecoveryLanguage();
  const query = new URLSearchParams(location.search);
  addEventListener('webglcontextlost', event => {
    if (!event.target.matches?.('canvas.gl,canvas.menu-canvas')) return;
    event.preventDefault();
    recover('context');
  }, true);
  addEventListener('error', event => {
    if (event.error) recover('frontend');
  });
  addEventListener('unhandledrejection', () => recover('frontend'));
  if (query.has('safe')) {
    const banner = document.createElement('aside');
    banner.id = 'safeNotice';
    const text = labels();
    const reason = query.get('recovery');
    const knownReason = ['graphics', 'context', 'blocked'].includes(reason);
    banner.textContent = knownReason ? text[reason] + ' ' + text.safe : text.safe;
    if (knownReason) diagnosticActions(banner, reason);
    button(banner, text.dismiss, () => banner.remove());
    document.body.append(banner);
  }
}

export function bootFailure(error) {
  recover(/webgl|creating.*context/i.test(error?.message || '') ? 'graphics' : 'frontend');
}

export function startupWatchdog() {
  const timer = setTimeout(() => recover('timeout'), 60000);
  return function finished() {
    clearTimeout(timer);
    document.querySelector('#recoveryPanel[data-code="timeout"]')?.remove();
  };
}
