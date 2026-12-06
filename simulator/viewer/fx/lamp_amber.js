// Amber tint for the piloted vehicle's lamps. A training aid so the lamp reach is easy to pick out.
// A real vehicle's lamps are not this colour, so the item exceeds the real vehicle and is off in `real`.
// `?lampAmber=1` / `?lampAmber=0` overrides the preset for one session, like the other per-item URL flags.
// Untinted lamps keep the colour they were built with. The amber itself is the interface amber, not a
// measured lamp colour.
import {registerFidelityItem, getFidelity} from '../fidelity.js';
import {localize} from '../i18n/index.js';

const STRINGS = localize('fx.lamp_amber', {
  lampAmber: '燈光琥珀染色',
  lampAmberHelp: '訓練輔助：把載具燈光染成琥珀色，方便辨認燈光範圍。'
    + '真機沒有這個顏色。',
});

export const LAMP_AMBER_ID = 'lampAmber';
// The flight lamps are built at this warm white. Silt backscatter uses the same untinted colour.
export const UNTINTED_LAMP_COLOUR = 0xfff2dc;
// style.css --amber. Training tint only.
export const AMBER_LAMP_COLOUR = 0xffb020;

function lampAmberFromUrl(params) {
  if (!params.has('lampAmber')) return undefined;
  const value = params.get('lampAmber');
  return value === '1' || value === 'true';
}

function isOn(value) {
  return value === true;
}

registerFidelityItem({
  id: LAMP_AMBER_ID,
  descriptionKey: 'lampAmberHelp',
  type: 'toggle',
  defaults: {real: false, assisted: true},
  exceedsReal: true,
  exceeds: isOn,
  urlValue: lampAmberFromUrl,
}, STRINGS);

export function lampAmberEnabled(fidelity = getFidelity()) {
  return fidelity.get(LAMP_AMBER_ID) === true;
}

// Hex the lamp-scatter approximation should use. Flight spotlights are painted separately and keep
// their own untinted colour when this is off.
export function presentedLampColour(fidelity = getFidelity()) {
  if (lampAmberEnabled(fidelity)) return AMBER_LAMP_COLOUR;
  return UNTINTED_LAMP_COLOUR;
}

function materialColour(object) {
  const material = object?.material;
  if (!material || Array.isArray(material)) return null;
  if (!material.color?.getHex) return null;
  return material.color;
}

function collectLampColours(rig) {
  const colours = [];
  const beam = rig.beamMaterial?.uniforms?.uColor?.value;
  if (beam?.getHex) colours.push(beam);
  for (const light of rig.lights || []) {
    if (light?.color?.getHex) colours.push(light.color);
  }
  for (const entry of rig.beams || []) {
    const glow = entry?.glow?.material?.color;
    if (glow?.getHex) colours.push(glow);
  }
  if (rig.root?.traverse) {
    rig.root.traverse(function visit(object) {
      if (object?.isLight && object.color?.getHex) {
        colours.push(object.color);
        return;
      }
      const colour = materialColour(object);
      if (colour) colours.push(colour);
    });
  }
  return colours;
}

// Paints the colours the caller owns and restores them when the aid is off. Returns an unsubscribe.
export function installLampTint(rig, fidelity = getFidelity()) {
  const colours = collectLampColours(rig);
  const originals = [];
  for (const colour of colours) originals.push(colour.getHex());
  function apply() {
    const hex = lampAmberEnabled(fidelity) ? AMBER_LAMP_COLOUR : null;
    for (let index = 0; index < colours.length; index += 1) {
      colours[index].setHex(hex === null ? originals[index] : hex);
    }
  }
  apply();
  return fidelity.subscribe(function onFidelity(_snapshot, changed) {
    if (!changed || changed.includes(LAMP_AMBER_ID)) apply();
  });
}
