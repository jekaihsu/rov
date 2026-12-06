// Amber vehicle-lamp tint. A training aid, not a real-vehicle behaviour: the lamps keep their built colour
// in the `real` preset and turn amber in `assisted`. Only presentation colour changes; power, aim and the
// protocol stay as they are. `?lampAmber=1` / `?lampAmber=0` overrides the preset for one session.
import {registerFidelityItem, getFidelity} from '../fidelity.js';
import {localize} from '../i18n/index.js';

const STRINGS = localize('fx.lamp_tint', {
  lampAmber: '琥珀燈光',
  lampAmberHelp: '訓練輔助：把載具燈光染成琥珀色，方便辨認光束。真機燈光不會變色。',
});

export const LAMP_TINT_ITEM = 'lampAmber';
// Warm white assumed where one lamp colour is shared (the silt veil). Each bound light keeps its own base.
export const STOCK_LAMP = 0xfff2dc;
// The same amber as the UI token --amber. A presentation choice, not a measured lamp spectrum.
export const AMBER_LAMP = 0xffb020;

function lampAmberFromUrl(params) {
  if (!params.has('lampAmber')) return undefined;
  return params.get('lampAmber') === '1' || params.get('lampAmber') === 'true';
}

function isOn(value) {
  return value === true;
}

registerFidelityItem({
  id: LAMP_TINT_ITEM,
  labelKey: LAMP_TINT_ITEM,
  descriptionKey: 'lampAmberHelp',
  type: 'toggle',
  defaults: {real: false, assisted: true},
  exceedsReal: true,
  exceeds: isOn,
  urlValue: lampAmberFromUrl,
}, STRINGS);

export function lampAmberEnabled(fidelity = getFidelity()) {
  return fidelity.get(LAMP_TINT_ITEM) === true;
}

// Writes the presented lamp colour into a three.js Color (or any object with setHex).
export function writeLampColor(color, fidelity = getFidelity()) {
  color.setHex(lampAmberEnabled(fidelity) ? AMBER_LAMP : STOCK_LAMP);
  return color;
}

function paintable(value) {
  return !!value && typeof value.getHex === 'function' && typeof value.setHex === 'function';
}

function collectColors(root) {
  const colors = [];
  const seen = new Set();
  function add(color) {
    if (!paintable(color) || seen.has(color)) return;
    seen.add(color);
    colors.push(color);
  }
  root.traverse(function visit(object) {
    if (object.isSpotLight) add(object.color);
    if (object.isSprite) add(object.material?.color);
    add(object.material?.uniforms?.uColor?.value);
  });
  return colors;
}

// Remembers each colour and repaints it when the fidelity item changes. Returns an unsubscribe.
export function bindLampColors(colors, fidelity = getFidelity()) {
  const bases = colors.map(function baseHex(color) {
    return color.getHex();
  });
  function apply() {
    const amber = lampAmberEnabled(fidelity);
    colors.forEach(function paint(color, index) {
      const next = amber ? AMBER_LAMP : bases[index];
      if (color.getHex() !== next) color.setHex(next);
    });
  }
  apply();
  return fidelity.subscribe(function onFidelity(_snapshot, changed) {
    if (!changed || changed.includes(LAMP_TINT_ITEM)) apply();
  });
}

// Simulator hook: the vehicle light rig (spotlights, the shared beam and the glow sprites).
export function installVehicleLampTint(rig, fidelity = getFidelity()) {
  return bindLampColors(collectColors(rig), fidelity);
}
