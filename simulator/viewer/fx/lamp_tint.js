// Amber tint for the vehicle lamps. A training aid so the pilot can pick the vehicle's own light out of the
// water. A real vehicle does not recolour its lamps, so the item is off in `real` and on in `assisted`.
// app.js only hands over the lamp rig; this module paints the spot lights, the legacy beam and the glow
// sprites. Water optics copy each spot's colour every frame, so the lit water follows the same tint.
import {getFidelity, registerFidelityItem} from '../fidelity.js';

const STRINGS = {
  amberLamp: '機載燈琥珀色',
  amberLampHelp: '訓練輔助：把載具燈光染成琥珀色，方便辨認自己的燈。真機燈光不是這個顏色。'
};
export const AMBER_LAMP_ITEM = 'amberLamp';
// Stock colours are the ones the lamp rig is built with (spot and beam 0xfff2dc, glow 0xfff4e6).
export const STOCK_LAMP_COLOR = 0xfff2dc;
export const STOCK_GLOW_COLOR = 0xfff4e6;
// Interface amber (--amber). A presentation choice, not a measured lamp spectrum.
export const AMBER_LAMP_COLOR = 0xffb020;

function amberLampFromUrl(params) {
  if (!params.has(AMBER_LAMP_ITEM)) return undefined;
  const value = params.get(AMBER_LAMP_ITEM);
  return value === '1' || value === 'true';
}

function isOn(value) {
  return value === true;
}

registerFidelityItem({
  id: AMBER_LAMP_ITEM,
  descriptionKey: 'amberLampHelp',
  type: 'toggle',
  defaults: {real: false, assisted: true},
  exceedsReal: true,
  exceeds: isOn,
  urlValue: amberLampFromUrl
}, STRINGS);

function paintObject(object, lampHex, glowHex) {
  if (object.isSpotLight) {
    object.color.setHex(lampHex);
    return;
  }
  if (object.isSprite) {
    object.material.color.setHex(glowHex);
    return;
  }
  const color = object.material?.uniforms?.uColor?.value;
  if (!color || !color.setHex) return;
  color.setHex(lampHex);
}

function paintRig(rig, on) {
  const lampHex = on ? AMBER_LAMP_COLOR : STOCK_LAMP_COLOR;
  const glowHex = on ? AMBER_LAMP_COLOR : STOCK_GLOW_COLOR;
  rig.traverse(function paint(object) {
    paintObject(object, lampHex, glowHex);
  });
}

// Paints `rig` from the current value and again whenever this item changes. Other fidelity changes are ignored.
export function installLampTint(rig, fidelity = getFidelity()) {
  function apply() {
    paintRig(rig, fidelity.get(AMBER_LAMP_ITEM) === true);
  }
  function onFidelity(snapshot, changed) {
    if (!snapshot || !changed.includes(AMBER_LAMP_ITEM)) return;
    apply();
  }
  apply();
  return fidelity.subscribe(onFidelity);
}
