// Settings section for the fidelity profile: preset selector plus one row per registered item.
// Purely a view over fidelity.js; it holds no state of its own and never sends vehicle controls.
import {getFidelity, fidelityText, PRESET_NAMES} from './fidelity.js';
import {localize} from './i18n/index.js';

const STRINGS = localize('fidelity_panel', {
  title: '擬真設定',
  intro: '真實模式模擬實機操作。輔助功能可逐項調整，超出實機能力的設定會以標記提示。',
  presets: {real: '真實', assisted: '輔助', custom: '自訂'},
  presetGroup: '擬真預設',
  exceeds: '超出真機',
  exceedsHint: '標記亮起時，這項設定超出實機能力。',
  fromUrl: '網址指定',
  fields: {
    keyboardLayout: '鍵盤配置',
    keyboardLayoutHelp: '遙控器配置依搖桿配置對應按鍵。遊戲鍵位用 W/S 前後、A/D 平移、Space/C 升降、Q/E 轉向、T 解鎖。可在控制設定重新指定按鍵。',
    keyboardConsole: '遙控器配置',
    keyboardGame: '遊戲鍵位（WASD）',
    padHaptics: '手把震動',
    padHapticsHelp: '支援震動的手把會在碰撞、纜線受力或纏繞、拍照、解鎖與上鎖時震動。',
    externalFov: '外部視角視野（FOV）',
    externalFovHelp: '調整追蹤、環繞與俯視的視野角度，機載鏡頭不受影響。',
    motionComfort: '動態舒適',
    motionComfortHelp: '關閉追蹤視角隨速度拉遠和擴大視野的效果，停用外部鏡頭晃動，並減少手把震動與介面動畫。',
    nearStart: '從作業點附近開始',
    nearStartHelp: '下次載入場景時，直接從第一個作業點前方幾公尺開始。關閉時從水面下潛。',
    depthHoldStart: '下潛時先開定深',
    depthHoldStartHelp: '每次下潛時自動開啟定深，鬆桿後維持深度。可隨時按定深鍵關閉。',
    cameraLook: '機載鏡頭特性',
    cameraLookHelp: '模擬鏡頭畸變、隨增益提高的感光雜訊與輕微壓縮痕跡。參數為暫定值，低畫質時停用。',
    siltVisibilityFloor: '揚沙能見度下限',
    siltVisibilityFloorHelp: '揚沙最濃時仍保留正常能見度的 25%。實機畫面可能完全看不見。',
    waterBeautify: '水下畫面美化',
    waterBeautifyHelp: '加入淺水光束、焦散與暗角，這些效果不會出現在實機影像中。',
    underwaterAudio: '水下音效',
    underwaterAudioHelp: '播放推進器、碰撞與水下環境聲。實機沒有水聽器，水面操作員聽不到這些聲音。',
    diveMusic: '潛航配樂',
    diveMusicHelp: '下潛時播放背景音樂，事故時轉為緊張配樂。實機操作沒有配樂，選單與結算音樂只受音量控制。',
    autoPayout: '自動收放纜',
    autoPayoutHelp: '模擬恆張力纜盤，張力高時放纜、鬆弛時慢收。這是推估模型，實機由助手手動收放，預設關閉。',
    snagFocus: '勾點張力集中',
    snagFocusHelp: '勾纏時加亮勾點附近的纜線。實機操作只能依靠張力讀數和纜線手通報，預設關閉。',
  },
});
let serial = 0;

// Presentation copy for items registered with plain source labels. Other items
// supply their own localized labels through the fidelity registry.
function panelText(key) {
  return STRINGS.fields[key] ?? fidelityText(key);
}

function element(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text != null) node.textContent = text;
  return node;
}
function choiceControl(item, fidelity) {
  const select = element('select');
  for (const option of item.options) {
    select.append(new Option(panelText(option.labelKey), String(option.value)));
  }
  select.addEventListener('change', function choose() {
    fidelity.set(item.id, select.value);
  });
  return {
    node: select,
    show(value) {
      select.value = String(value);
    }
  };
}
function toggleControl(item, fidelity) {
  const input = element('input');
  input.type = 'checkbox';
  input.addEventListener('change', function toggle() {
    fidelity.set(item.id, input.checked);
  });
  return {
    node: input,
    show(value) {
      input.checked = value;
    }
  };
}
function rangeControl(item, fidelity) {
  const wrap = element('span', 'fidelity-range');
  const input = element('input');
  const output = element('output');
  input.type = 'range';
  input.min = item.min;
  input.max = item.max;
  input.step = item.step ?? 1;
  input.addEventListener('input', function slide() {
    fidelity.set(item.id, Number(input.value));
  });
  wrap.append(input, output);
  return {
    node: wrap,
    input,
    show(value) {
      input.value = value;
      output.textContent = `${value} ${item.unitKey ? fidelityText(item.unitKey) : ''}`.trim();
    }
  };
}
function buildRow(item, fidelity, prefix) {
  const row = element('div', 'fidelity-item');
  row.dataset.fidelityItem = item.id;
  const label = element('label', 'fidelity-label', panelText(item.labelKey));
  const builders = {choice: choiceControl, toggle: toggleControl, range: rangeControl};
  const control = builders[item.type](item, fidelity);
  const field = control.input || control.node;
  field.id = `${prefix}-${item.id}`;
  label.htmlFor = field.id;
  field.disabled = !!fidelity.disabled?.(item.id);
  const head = element('div', 'fidelity-head');
  head.append(label);
  let badge = null;
  if (item.exceedsReal) {
    badge = element('span', 'fidelity-badge', STRINGS.exceeds);
    badge.title = STRINGS.exceedsHint;
    head.append(badge);
  }
  const source = element('span', 'fidelity-source', STRINGS.fromUrl);
  head.append(source, control.node);
  row.append(head);
  if (item.descriptionKey) row.append(element('p', 'fidelity-help', panelText(item.descriptionKey)));
  function show() {
    control.show(fidelity.get(item.id));
    source.hidden = !fidelity.fromUrl(item.id);
    if (badge) badge.classList.toggle('active', fidelity.exceeds(item.id));
  }
  return {row, show};
}
// Mount a related set of preferences beside the controls that use them.
export function mountPreferenceRows(parent, ids) {
  const fidelity = getFidelity();
  const prefix = `pref${serial++}`;
  const rows = fidelity.items().filter(item => ids.includes(item.id)).map(item => buildRow(item, fidelity, prefix));
  parent.append(...rows.map(entry => entry.row));
  function refresh() {
    for (const entry of rows) entry.show();
  }
  fidelity.subscribe(refresh);
  refresh();
}

// Mounts the section into `parent` and keeps it in step with the store. Returns the section element.
export function installFidelityPanel(parent, fidelity = getFidelity()) {
  const prefix = `fidelity${serial++}`;
  const section = element('details', 'fidelity-panel');
  section.open = true;
  section.append(element('summary', '', STRINGS.title));
  section.append(element('p', 'fidelity-help', STRINGS.intro));
  const presets = element('div', 'fidelity-presets');
  presets.setAttribute('role', 'group');
  presets.setAttribute('aria-label', STRINGS.presetGroup);
  const buttons = {};
  function addPreset(name) {
    const button = element('button', '', STRINGS.presets[name]);
    button.type = 'button';
    button.dataset.fidelityPreset = name;
    if (name === 'custom') button.disabled = true;
    else button.addEventListener('click', function choosePreset() {
      fidelity.setPreset(name);
    });
    buttons[name] = button;
    presets.append(button);
  }
  for (const name of [...PRESET_NAMES, 'custom']) addPreset(name);
  section.append(presets);
  const list = element('div', 'fidelity-items');
  section.append(list);
  let rows = [];
  let built = '';
  function render() {
    const items = fidelity.items().filter(item => window.rovDesktop?.edition !== 'steam' || item.id !== 'aiOverlay');
    const signature = items.map(function itemId(item) {
      return item.id;
    }).join('|');
    if (signature !== built) {
      built = signature;
      rows = items.map(function build(item) {
        return buildRow(item, fidelity, prefix);
      });
      list.replaceChildren(...rows.map(function rowNode(entry) {
        return entry.row;
      }));
    }
    const preset = fidelity.preset;
    for (const [name, button] of Object.entries(buttons)) {
      button.setAttribute('aria-pressed', String(name === preset));
    }
    for (const entry of rows) entry.show();
  }
  fidelity.subscribe(render);
  render();
  parent.append(section);
  return section;
}
