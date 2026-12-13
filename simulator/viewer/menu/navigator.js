// Gamepad and keyboard navigation for the launch menu and the pause menu, driven only by the `menu` context
// of input/bindings.js: focus moves spatially between the visible controls of the active screen (or of an
// open modal dialog), confirm clicks, back closes the dialog or steps back, LB/RB switch tabs and the right
// stick turns the hangar turntable. Also renders the footer button prompts for the device in use.
import { rowsFor } from "../input/keyboard_layout.js";
import { inputPreferences } from '../input/preferences.js';
import { createResolver, familyMenuBindings, inputIds, keyLabel, keyRow, padLabel } from '../input/bindings.js';
import { createDevices } from '../input/devices.js';
import { deviceFamily, glyph, padNames } from '../input/glyphs.js';

import { localize } from '../i18n/index.js';

const STRINGS = localize('menu.navigator', {
  move: '移動',
  stickNames: { a0: 'L', a1: 'L', a2: 'R', a3: 'R' },
  keyboardMove: '↑↓←→',
  padMove: '✛',
});

const MENU = new Set(['menu']);
const REPEAT_DELAY_MS = 380;
const REPEAT_MS = 140;
const STICK = 0.6;
const ROTATE_DEADZONE = 0.15;
const FOCUSABLE = 'button, a[href], input:not([type=hidden]), select, summary, [tabindex="0"], ' +
  '.console-settings .menu-hints tr[tabindex]';
let menuRows;
let menuPad = {};
function updateMenuRows(rows) {
  menuRows = rows;
  menuPad = Object.fromEntries(rows.filter(row => row.context === 'menu').map(row => [row.action, row.pad]));
}
updateMenuRows(rowsFor(inputPreferences));
globalThis.document?.addEventListener('rov-key-rows', event => updateMenuRows(event.detail.rows));

export async function loadControllerDatabase() {
  try {
    const response = await fetch(new URL('../input/controller-db.json', import.meta.url));
    return await response.json();
  } catch {
    return {};
  }
}

function isText(element) {
  if (!element) return false;
  if (element.tagName === 'TEXTAREA') return true;
  return element.tagName === 'INPUT' && !['range', 'checkbox', 'radio', 'button', 'submit'].includes(element.type);
}

function visible(element) {
  if (element.disabled || element.closest('[inert]')) return false;
  if (!element.checkVisibility({ checkVisibilityCSS: true })) return false;
  const box = element.getBoundingClientRect();
  return box.width > 0 && box.height > 0;
}

// The topmost modal dialog owns navigation while it is open.
export function topDialog() {
  const open = [...document.querySelectorAll('dialog[open]')].filter(function modal(dialog) {
    return dialog.matches(':modal');
  });
  return open.at(-1) || null;
}

function centre(box) {
  return { x: box.left + box.width / 2, y: box.top + box.height / 2 };
}

// Nearest control in the pressed direction; distance across the direction counts double.
export function nearestInDirection(from, candidates, direction) {
  const origin = centre(from);
  let best = null;
  let bestScore = Infinity;
  for (const candidate of candidates) {
    const point = centre(candidate.box);
    const dx = point.x - origin.x;
    const dy = point.y - origin.y;
    const along = { left: -dx, right: dx, up: -dy, down: dy }[direction];
    const across = direction === 'left' || direction === 'right' ? Math.abs(dy) : Math.abs(dx);
    if (along <= 4) continue;
    const score = along + across * 2.2;
    if (score < bestScore) {
      bestScore = score;
      best = candidate.item;
    }
  }
  return best;
}

// A settings row can end in a short switch or a long slider. Prefer the adjacent row before
// comparing horizontal positions so a width change never makes the pad skip an entire setting.
function verticalSetting(panel, current, candidates, direction) {
  const rows = candidates.filter(({ item }) => panel.contains(item) && item.closest('.menu-tab-body'));
  if (current.matches('[role="tab"]')) {
    if (direction === 'up') return null;
    return rows.find(({ item }) => item.matches('[aria-pressed=true]'))?.item || rows[0]?.item;
  }
  const origin = centre(current.getBoundingClientRect());
  const sign = direction === 'down' ? 1 : -1;
  let next = null;
  let distance = Infinity;
  let offset = Infinity;
  for (const { item, box } of rows) {
    const point = centre(box);
    const dy = (point.y - origin.y) * sign;
    const dx = Math.abs(point.x - origin.x);
    if (dy <= 4) continue;
    if (dy < distance - 4 || (Math.abs(dy - distance) <= 4 && dx < offset)) {
      next = item;
      distance = dy;
      offset = dx;
    }
  }
  return next || (direction === 'up' ? panel.querySelector('[role="tab"][aria-selected=true]') : null);
}

function capFor(action, family) {
  const row = menuRows.find(row => row.action === action);
  if (!row) return '';
  if (family === 'keyboard') {
    const key = row.keys?.[0];
    return key ? { text: keyLabel(key) } : null;
  }
  const [id] = inputIds(familyMenuBindings(menuPad, family)[action]);
  if (!id) return null;
  const index = Number(id.slice(1));
  if (id[0] === 'b' && index < 4) return { svg: glyph(index, family) };
  if (id[0] === 'a') return { text: STRINGS.stickNames[id] || id };
  return { text: padLabel(row.pad, padNames(family) || undefined) };
}

function capElement(cap) {
  const node = document.createElement('span');
  node.className = 'menu-cap';
  if (cap.svg) {
    node.classList.add('menu-cap-glyph');
    node.innerHTML = cap.svg;
  } else node.textContent = cap.text;
  return node;
}

// items: [[action or 'navigate', label], …]; actions without a source on this device are left out.
export function renderPrompts(container, items, family) {
  container.replaceChildren();
  for (const [action, label] of items) {
    const caps = action === 'navigate'
      ? [{ text: family === 'keyboard' ? STRINGS.keyboardMove : STRINGS.padMove }]
      : [].concat(action).map(function cap(name) {
        return capFor(name, family);
      });
    if (caps.some(function missing(cap) {
      return !cap;
    })) continue;
    const item = document.createElement('span');
    item.className = 'menu-prompt';
    item.dataset.action = [].concat(action).join(' ');
    for (const cap of caps) item.append(capElement(cap));
    const text = document.createElement('span');
    text.textContent = label;
    item.append(text);
    container.append(item);
  }
}

// handlers: scope() → element whose controls are navigable; back(); tab(direction); rotate(value, dt);
// family(name) when the device in use changes; frame(frame) with every polled device frame.
export function createMenuNavigator({ database = {}, handlers, root = document.documentElement }) {
  const devices = createDevices(database, inputPreferences.custom);
  const resolver = createResolver();
  let active = false;
  let previous = {};
  let editorOwnsPress = false;
  let heldDirection = '';
  let nextRepeat = 0;
  let family = 'keyboard';
  let lastTime = performance.now();
  let lastSignature = '';
  let loop = 0;

  function setFamily(name) {
    if (name === family) return;
    family = name;
    handlers.family?.(name);
  }
  function setInputKind(kind) {
    root.dataset.menuInput = kind;
  }
  function scope() {
    return topDialog() || handlers.scope?.() || document.body;
  }
  function controls(container) {
    return [...container.querySelectorAll(FOCUSABLE)].filter(visible);
  }
  function focus(element) {
    if (!element) return;
    element.focus({ preventScroll: true });
    // Keep the description under the focused control legible at larger interface scales.
    const row = element.closest('.console-settings :is(.fidelity-item, .menu-field, .menu-toggle, .menu-audio label)');
    (row || element).scrollIntoView({ block: 'nearest', inline: 'nearest' });
  }
  function focusFirst(container = scope()) {
    const list = controls(container);
    const explicit = list.find(function marked(element) {
      return element.matches('[data-autofocus]');
    });
    const preferred = explicit || list.find(function marked(element) {
      return element.matches('[aria-pressed=true], [aria-selected=true]');
    });
    focus(preferred || list[0]);
  }
  function stepValue(element, direction) {
    const sign = direction === 'right' ? 1 : -1;
    if (element.tagName === 'SELECT' && element.options.length) {
      const count = element.options.length;
      element.selectedIndex = (element.selectedIndex + sign + count) % count;
      element.dispatchEvent(new Event('change', { bubbles: true }));
      return true;
    }
    if (element.type === 'number' && handlers.adjustNumber) {
      handlers.adjustNumber(element, sign);
      return true;
    }
    if (element.type === 'range') {
      const step = Number(element.step) || 1;
      element.value = String(Number(element.value) + sign * step);
      element.dispatchEvent(new Event('input', { bubbles: true }));
      element.dispatchEvent(new Event('change', { bubbles: true }));
      return true;
    }
    return false;
  }
  function move(direction) {
    const container = scope();
    const current = document.activeElement;
    if (!current || current === document.body || !container.contains(current) || !visible(current)) {
      focusFirst(container);
      return;
    }
    if ((direction === 'left' || direction === 'right') && stepValue(current, direction)) return;
    const candidates = controls(container).filter(function other(element) {
      return element !== current;
    }).map(function measured(element) {
      return { item: element, box: element.getBoundingClientRect() };
    });
    const panel = current.closest('.console-settings');
    if (panel && (direction === 'up' || direction === 'down')) {
      return focus(verticalSetting(panel, current, candidates, direction));
    }
    // Wide journal cards have centres farther apart than the tabs above. Enter on the suggested
    // order, and prefer the next card on the same row over an accidental jump back to the tab bar.
    if (current.matches('.field-story [role="tab"][aria-selected="true"]') && direction === 'down') {
      const order = candidates.find(({ item }) => item.matches('.field-order[data-autofocus]'));
      if (order) return focus(order.item);
    }
    const box = current.getBoundingClientRect();
    if (current.matches('.field-order') && (direction === 'left' || direction === 'right')) {
      const row = candidates.filter(function sameRow(candidate) {
        return candidate.item.matches('.field-order') && Math.abs(candidate.box.top - box.top) < 4;
      });
      const next = nearestInDirection(box, row, direction);
      if (next) return focus(next);
    }
    focus(nearestInDirection(box, candidates, direction));
  }
  function accept() {
    const container = scope();
    const current = document.activeElement;
    if (!current || !container.contains(current) || current === container) {
      focusFirst(container);
      return;
    }
    if (current.tagName === 'SELECT') {
      stepValue(current, 'right');
      return;
    }
    if (isText(current)) {
      current.select?.();
      return;
    }
    current.click();
  }
  function back() {
    const dialog = topDialog();
    if (dialog) {
      const cancel = new Event('cancel', { cancelable: true });
      dialog.dispatchEvent(cancel);
      if (!cancel.defaultPrevented && dialog.open) dialog.close();
      return;
    }
    handlers.back?.();
  }
  function run(action) {
    if (action === 'menuStick') move('down');
    else if (action === 'menuStickX') move('right');
    else if (action === 'menuRotate') handlers.rotate?.(1, 0.1);
    else if (action === 'menuUp') move('up');
    else if (action === 'menuDown') move('down');
    else if (action === 'menuLeft') move('left');
    else if (action === 'menuRight') move('right');
    else if (action === 'accept') accept();
    else if (action === 'back') back();
    else if (action === 'tabPrevious') handlers.tab?.(-1);
    else if (action === 'tabNext') handlers.tab?.(1);
  }
  function foreignPanel() {
    return !!(document.getElementById('inputSettings')?.open || document.getElementById('cinematicPlayer'));
  }
  function onKey(event) {
    if (!active || event.defaultPrevented) return;
    const modifierKey = /^(Control|Meta|Alt)(Left|Right)$/.test(event.code);
    if (!modifierKey && (event.ctrlKey || event.metaKey || event.altKey)) return;
    if (foreignPanel()) return;
    const row = keyRow(event.code, MENU, menuRows);
    if (!row || row.context !== 'menu') return;
    setFamily('keyboard');
    setInputKind('key');
    const text = isText(event.target);
    if (text && !['menuUp', 'menuDown', 'back'].includes(row.action)) return;
    event.preventDefault();
    if (event.repeat && !row.action.startsWith('menu')) return;
    if (text && row.action === 'back') {
      event.target.blur();
      focus(event.target);
      return;
    }
    run(row.action);
  }
  function directionOf(values) {
    if (values.menuUp > 0.5 || values.menuStick < -STICK) return 'up';
    if (values.menuDown > 0.5 || values.menuStick > STICK) return 'down';
    if (values.menuLeft > 0.5 || values.menuStickX < -STICK) return 'left';
    if (values.menuRight > 0.5 || values.menuStickX > STICK) return 'right';
    return '';
  }
  function sample(now) {
    const dt = Math.min(0.1, (now - lastTime) / 1000);
    lastTime = now;
    const frame = devices.poll('auto');
    const editing = foreignPanel();
    handlers.frame?.(frame);
    if (editing || foreignPanel()) editorOwnsPress = true;
    else if (!frame.snapshot?.buttons.some(value => value > 0.5)) editorOwnsPress = false;
    if (!active || !frame.pad || handlers.blockPad?.() || editorOwnsPress) {
      if (frame.snapshot) resolver.block(frame.snapshot);
      previous = {};
      heldDirection = '';
      return;
    }
    const values = resolver.resolve(familyMenuBindings(menuPad, deviceFamily(frame.pad.id)), frame.snapshot, MENU, now);
    const signature = frame.snapshot.buttons.map(function pressed(value) {
      return value > 0.5 ? 1 : 0;
    }).join('') + frame.snapshot.axes.map(function moved(value) {
      return Math.abs(value) > 0.3 ? 1 : 0;
    }).join('');
    if (signature !== lastSignature && signature.includes('1')) {
      setFamily(deviceFamily(frame.pad.id));
      setInputKind('pad');
    }
    lastSignature = signature;
    const direction = directionOf(values);
    if (direction && (direction !== heldDirection || now >= nextRepeat)) {
      nextRepeat = now + (direction === heldDirection ? REPEAT_MS : REPEAT_DELAY_MS);
      move(direction);
    }
    heldDirection = direction;
    for (const action of ['accept', 'back', 'tabPrevious', 'tabNext']) {
      if (values[action] > 0.5 && !(previous[action] > 0.5)) run(action);
    }
    if (Math.abs(values.menuRotate || 0) > ROTATE_DEADZONE) handlers.rotate?.(values.menuRotate, dt);
    previous = values;
  }
  function tick(now) {
    sample(now);
    loop = requestAnimationFrame(tick);
  }
  // Buttons already down when the menu takes over (the press that opened it) stay ignored until released.
  function setActive(value) {
    if (value === active) return;
    active = value;
    previous = {};
    heldDirection = '';
    const frame = devices.poll('auto');
    if (frame.snapshot) resolver.block(frame.snapshot);
  }
  function start() {
    if (!loop) loop = requestAnimationFrame(tick);
  }
  function stop() {
    cancelAnimationFrame(loop);
    loop = 0;
  }
  // In the game the flight input layer reports the device in use (pad id, '' for keys); follow it so a pause menu
  // opened by holding a pad button shows that pad's prompts even if the button was released before the first sample.
  function deviceChanged(event) {
    const id = event.detail;
    if (id === 'touch') return;
    setFamily(deviceFamily(id || ''));
    setInputKind(id ? 'pad' : 'key');
  }
  document.addEventListener('rov-key-rows', function refreshPrompts() {
    if (active) handlers.family?.(family);
  });
  addEventListener('keydown', onKey);
  document.addEventListener('rov-input-device', deviceChanged);
  addEventListener('pointerdown', function pointer(event) {
    if (event.pointerType === 'mouse') setInputKind('pointer');
  });
  setInputKind('pointer');
  return {
    setActive,
    start,
    stop,
    focusFirst,
    move,
    accept,
    back,
    get family() {
      return family;
    },
    get active() {
      return active;
    },
  };
}
