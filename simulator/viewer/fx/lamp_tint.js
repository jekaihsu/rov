// Amber tint for the vehicle lamps. A training aid: a real vehicle's lamps stay their warm white, so this
// item exceeds the real vehicle and is off in the `real` preset. The assisted presentation turns it on.
// `?lampAmber=1` / `?lampAmber=0` overrides the preset for one session, like the other per-item URL flags.
// The amber hex is the interface amber, a presentation colour, not a measured lamp spectrum.
import {registerFidelityItem, getFidelity} from '../fidelity.js';

const STRINGS = {
  lampAmber: '燈光琥珀染色',
  lampAmberHelp: '訓練輔助：把載具燈光染成琥珀色。真機燈光不是這個顏色。',
};

export const LAMP_AMBER_ITEM = 'lampAmber';
export const LAMP_STOCK = 0xfff2dc;
export const LAMP_GLOW_STOCK = 0xfff4e6;
export const LAMP_AMBER = 0xffb020;

function lampAmberFromUrl(params) {
  if (!params.has('lampAmber')) return undefined;
  const value = params.get('lampAmber');
  return value === '1' || value === 'true';
}

function isOn(value) {
  return value === true;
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

export function lampAmberEnabled(fidelity = getFidelity()) {
  return fidelity.get(LAMP_AMBER_ITEM) === true;
}

// `stock` is the colour the lamp already uses. Off leaves it untouched; on replaces it with amber.
export function presentedLampHex(stock, fidelity = getFidelity()) {
  return lampAmberEnabled(fidelity) ? LAMP_AMBER : stock;
}

export function applyLampTint(rig, fidelity = getFidelity()) {
  const light = presentedLampHex(LAMP_STOCK, fidelity);
  const glow = presentedLampHex(LAMP_GLOW_STOCK, fidelity);
  for (const lamp of rig.lights) {
    lamp.color.setHex(light);
  }
  rig.beamMaterial.uniforms.uColor.value.setHex(light);
  for (const beam of rig.beams) {
    beam.glow.material.color.setHex(glow);
  }
}

// Paints the flight lamp rig now and whenever the fidelity item changes.
export function installLampTint(rig, fidelity = getFidelity()) {
  function paint() {
    applyLampTint(rig, fidelity);
  }
  function onFidelityChange(_snapshot, changed) {
    if (changed && changed.indexOf(LAMP_AMBER_ITEM) === -1) return;
    paint();
  }
  paint();
  return fidelity.subscribe(onFidelityChange);
}
