// Amber lamp tint: a training presentation option. The vehicle lamps keep their warm white unless this
// is on, in which case those lamps are recoloured amber. It changes colour only. Lamp power and the
// protocol stay as they are. A real vehicle does not do this, so the real preset leaves it off.
import {getFidelity, registerFidelityItem} from '../fidelity.js';

const STRINGS = {
  amberLamp: '琥珀燈光',
  amberLampHelp: '訓練輔助：把載具燈光染成琥珀色。真機燈光不是這個顏色。',
};

export const AMBER_LAMP_ITEM = 'amberLamp';
// The colours the vehicle lamps are built with (app.js spot, beam and glow).
export const REAL_LAMP_COLOR = 0xfff2dc;
export const REAL_GLOW_COLOR = 0xfff4e6;
export const AMBER_LAMP_COLOR = 0xffb000;

function isOn(value) {
  return value === true;
}

function amberLampFromUrl(params) {
  if (!params.has('amberLamp')) return undefined;
  return params.get('amberLamp') === '1' || params.get('amberLamp') === 'true';
}

registerFidelityItem({
  id: AMBER_LAMP_ITEM,
  descriptionKey: 'amberLampHelp',
  type: 'toggle',
  defaults: {real: false, assisted: true},
  exceedsReal: true,
  exceeds: isOn,
  urlValue: amberLampFromUrl,
}, STRINGS);

export function amberLampEnabled(fidelity = getFidelity()) {
  return fidelity.get(AMBER_LAMP_ITEM) === true;
}

// Colours for the spot and beam (`lamp`) and the glow sprite (`glow`).
export function lampColors(enabled) {
  if (enabled) return {lamp: AMBER_LAMP_COLOR, glow: AMBER_LAMP_COLOR};
  return {lamp: REAL_LAMP_COLOR, glow: REAL_GLOW_COLOR};
}

function paint(color, hex) {
  color.set(hex);
}

function applyLampColors({lights, beamMaterial, beams, enabled}) {
  const colors = lampColors(enabled);
  for (const light of lights) paint(light.color, colors.lamp);
  paint(beamMaterial.uniforms.uColor.value, colors.lamp);
  for (const beam of beams) paint(beam.glow.material.color, colors.glow);
}

// Paints the player's lamps and follows fidelity changes in flight. `lights` are the vehicle spot
// lights, `beamMaterial` is their shared beam shader, and `beams` carry the glow sprites.
export function installLampTint({lights, beamMaterial, beams, fidelity = getFidelity()}) {
  function apply() {
    applyLampColors({lights, beamMaterial, beams, enabled: amberLampEnabled(fidelity)});
  }
  apply();
  return fidelity.subscribe(function onFidelity(_snapshot, changed) {
    if (!changed || changed.includes(AMBER_LAMP_ITEM)) apply();
  });
}
