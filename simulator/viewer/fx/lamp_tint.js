// Amber tint for the vehicle lamps. A training aid, not a real-vehicle behaviour: the rig is built with
// warm-white lamps, and this item recolours those lamps only. It is off in the real preset and on in the
// assisted preset. Lamp power, physics and the protocol are unchanged. The simulator entry calls
// installLampTint once the rig exists; the hook applies the current value and follows later changes.
import { registerFidelityItem, getFidelity } from '../fidelity.js';
import { localize } from '../i18n/index.js';

const STRINGS = localize('fx.lamp_tint', {
  amberLamp: '琥珀燈色',
  amberLampHelp: '訓練輔助：把載具的燈染成琥珀色。真機的燈是白光。',
});

export const AMBER_LAMP_ITEM = 'amberLamp';
// The whites are the hexes the lamp rig is built with. The ambers are a presentation choice, not a measurement.
export const LAMP_WHITE = 0xfff2dc;
export const GLOW_WHITE = 0xfff4e6;
export const LAMP_AMBER = 0xffb020;
export const GLOW_AMBER = 0xffc46a;

function isOn(value) {
  return value === true;
}

function amberLampFromUrl(params) {
  if (!params.has('amberLamp')) return undefined;
  const value = params.get('amberLamp');
  return value === '1' || value === 'true';
}

registerFidelityItem({
  id: AMBER_LAMP_ITEM,
  labelKey: AMBER_LAMP_ITEM,
  descriptionKey: 'amberLampHelp',
  type: 'toggle',
  defaults: { real: false, assisted: true },
  exceedsReal: true,
  exceeds: isOn,
  urlValue: amberLampFromUrl,
}, STRINGS);

export function amberLampEnabled(fidelity = getFidelity()) {
  return fidelity.get(AMBER_LAMP_ITEM) === true;
}

function paint(beams, beamColor, enabled) {
  const light = enabled ? LAMP_AMBER : LAMP_WHITE;
  const glow = enabled ? GLOW_AMBER : GLOW_WHITE;
  beamColor.setHex(light);
  for (const beam of beams) {
    beam.l.color.setHex(light);
    beam.glow.material.color.setHex(glow);
  }
}

// `beams` are the vehicle lamp rig entries `{l, glow}`; `beamColor` is the shared beam-shader colour.
export function installLampTint({ beams, beamColor, fidelity = getFidelity() }) {
  function update() {
    paint(beams, beamColor, amberLampEnabled(fidelity));
  }
  function onChange(_snapshot, changed) {
    if (!changed || changed.includes(AMBER_LAMP_ITEM)) update();
  }
  const unsubscribe = fidelity.subscribe(onChange);
  update();
  return { update, unsubscribe };
}
