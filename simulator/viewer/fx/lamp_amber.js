// Amber tint for the vehicle lamps. A training aid, not a real-vehicle behaviour: each lamp keeps the
// warm white it was built with unless this presentation option is on. It is registered like the other
// presentation options (off in `real`, on in `assisted`) and changes only colour. Power, aim and the
// lamp switch stay as they are. The first call on a three.js colour remembers it and restores that
// colour when the aid is off, so callers do not keep a second copy of their stock hex.
import {getFidelity, registerFidelityItem} from '../fidelity.js';

const STRINGS = {
  lampAmber: '琥珀燈光',
  lampAmberHelp: '訓練輔助：把載具燈光染成琥珀色。真機燈光不是這個顏色。',
};
export const LAMP_AMBER_ITEM = 'lampAmber';
export const LAMP_AMBER = 0xffb020;
const stockHex = new WeakMap();

function isOn(value) {
  return value === true;
}

function lampAmberFromUrl(params) {
  if (!params.has(LAMP_AMBER_ITEM)) return undefined;
  const flag = params.get(LAMP_AMBER_ITEM);
  return flag === '1' || flag === 'true';
}

registerFidelityItem({
  id: LAMP_AMBER_ITEM,
  labelKey: LAMP_AMBER_ITEM,
  descriptionKey: 'lampAmberHelp',
  type: 'toggle',
  defaults: {real: false, assisted: true},
  exceedsReal: true,
  exceeds: isOn,
  urlValue: lampAmberFromUrl,
}, STRINGS);

export function lampAmberOn(fidelity = getFidelity()) {
  return fidelity.get(LAMP_AMBER_ITEM) === true;
}

// Paint one lamp, beam or glow colour. A missing colour is ignored so a half-built rig can still hook up.
export function tintLamp(color, fidelity = getFidelity()) {
  if (!color || typeof color.getHex !== 'function' || typeof color.setHex !== 'function') return;
  if (!stockHex.has(color)) stockHex.set(color, color.getHex());
  const next = lampAmberOn(fidelity) ? LAMP_AMBER : stockHex.get(color);
  if (color.getHex() !== next) color.setHex(next);
}

// `beam` is the shared cone material; `beams` is the viewer's list of {l, glow} lamp rigs.
export function installLampAmber({beam, beams}, fidelity = getFidelity()) {
  function apply() {
    tintLamp(beam?.uniforms?.uColor?.value, fidelity);
    for (const entry of beams || []) {
      tintLamp(entry.l?.color, fidelity);
      tintLamp(entry.glow?.material?.color, fidelity);
    }
  }
  apply();
  return fidelity.subscribe(function onLampAmber(_snapshot, changed) {
    if (!changed || changed.includes(LAMP_AMBER_ITEM)) apply();
  });
}
