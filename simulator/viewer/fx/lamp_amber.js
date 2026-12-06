// Amber tint for the vehicle lamps. A training aid: the real lamps stay the warm white the flight
// view already builds, and this option repaints those lights, the legacy beam and the glow so a
// trainee can separate the vehicle's own light from daylight and the water. It exceeds the real
// vehicle, so it is off in the `real` preset and on in `assisted`. The flight view only installs
// it and calls update(); the launch menu lists it through menu/fidelity_items.js.
import {registerFidelityItem, getFidelity} from '../fidelity.js';

export const LAMP_AMBER_ITEM = 'lampAmber';
// Warm white the flight-view spotlights are built with. Off keeps that colour.
export const REAL_LAMP_COLOR = 0xfff2dc;
// Same amber as the interface token `--amber`. Distinct from the real lamp.
export const AMBER_LAMP_COLOR = 0xffb020;

const STRINGS = {
  lampAmber: '燈光琥珀染色',
  lampAmberHelp: '訓練輔助：把載具燈光染成琥珀色，以便和日光與水色區分。真機燈光不是這個顏色。',
};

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
}, STRINGS);

export function vehicleLampColor(fidelity = getFidelity()) {
  if (fidelity.get(LAMP_AMBER_ITEM) === true) return AMBER_LAMP_COLOR;
  return REAL_LAMP_COLOR;
}

function paintable(target) {
  if (!target) return null;
  if (typeof target.setHex === 'function') return target;
  if (target.material && typeof target.material.color?.setHex === 'function') return target.material.color;
  if (target.color && typeof target.color.setHex === 'function') return target.color;
  if (target.glow) return paintable(target.glow);
  return null;
}

function remember(color, originals) {
  if (originals.has(color)) return;
  if (typeof color.clone === 'function') {
    originals.set(color, color.clone());
    return;
  }
  originals.set(color, color.getHex());
}

function restore(color, saved) {
  if (typeof saved === 'number') {
    if (color.getHex() !== saved) color.setHex(saved);
    return;
  }
  if (typeof color.equals === 'function' && color.equals(saved)) return;
  color.copy(saved);
}

function paint(color, amber, originals) {
  if (!color || typeof color.getHex !== 'function' || typeof color.setHex !== 'function') return;
  remember(color, originals);
  if (amber) {
    if (color.getHex() !== AMBER_LAMP_COLOR) color.setHex(AMBER_LAMP_COLOR);
    return;
  }
  restore(color, originals.get(color));
}

// `lights` are spotlights (or anything with `.color`). `beamColor` is the shared legacy-beam uniform.
// `glows` are sprites, `{glow}` beam records, or colours. Originals are remembered so turning the aid
// off restores the colour the flight view built, including the glow's slightly different white.
export function installVehicleLampTint({lights = [], beamColor = null, glows = [], fidelity = null} = {}) {
  const originals = new WeakMap();
  function store() {
    return fidelity || getFidelity();
  }
  function update() {
    const amber = store().get(LAMP_AMBER_ITEM) === true;
    for (const light of lights) paint(paintable(light), amber, originals);
    paint(paintable(beamColor), amber, originals);
    for (const glow of glows) paint(paintable(glow), amber, originals);
    return amber;
  }
  return {update};
}
