// Amber vehicle-lamp tint as a fidelity item. A training aid: the real vehicle's lamps stay the warm white
// built in app.js, so the item exceeds the real vehicle and is off in the `real` preset. Assisted presentation
// turns it on. `?amberLamp=1` / `?amberLamp=0` overrides the preset for one session, like the other per-item flags.
// The underwater optics read the spotlight colour each frame, so tinting those lights tints the lit water too.
import {registerFidelityItem, getFidelity} from '../fidelity.js';

const STRINGS = {
  amberLamp: '琥珀燈色',
  amberLampHelp: '訓練輔助：把載具的照明燈染成琥珀色。真機的燈沒有這個顏色。',
};

export const AMBER_LAMP_ITEM = 'amberLamp';
// The warm white app.js builds the vehicle lamps with. Restoring the tint returns to the colours captured
// at hook-up, which for the spotlights and the beam is this value.
export const VEHICLE_LAMP_COLOR = 0xfff2dc;
// Same amber as the interface warning colour (--amber). Distinct from the real lamp, still a readable beam.
export const AMBER_LAMP_COLOR = 0xffb020;

function amberLampFromUrl(params) {
  if (!params.has('amberLamp')) return undefined;
  return params.get('amberLamp') === '1' || params.get('amberLamp') === 'true';
}

function isOn(value) {
  return value === true;
}

registerFidelityItem({
  id: AMBER_LAMP_ITEM,
  labelKey: AMBER_LAMP_ITEM,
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

// Hex the lamp scatter should use this frame: amber while the aid is on, otherwise the real warm white.
export function vehicleLampHex(fidelity = getFidelity()) {
  return amberLampEnabled(fidelity) ? AMBER_LAMP_COLOR : VEHICLE_LAMP_COLOR;
}

function paint(color, hex) {
  if (color && hex != null) color.setHex(hex);
}

// `lights` are the vehicle spotlights, `beams` the {glow} cones from app.js, `beamMaterial` their shared shader.
// Colours are captured once, before any tint, and put back when the aid is off. A real-preset start does not
// write the colours at all, so the built lamps stay byte-for-byte as constructed.
export function installAmberLamp({
  lights = [],
  beams = [],
  beamMaterial = null,
  fidelity = getFidelity(),
} = {}) {
  const beamColor = beamMaterial ? beamMaterial.uniforms.uColor.value : null;
  const glows = beams.map(function glowColor(beam) {
    return beam.glow.material.color;
  });
  const originals = {
    lights: lights.map(function stored(light) {
      return light.color.getHex();
    }),
    beam: beamColor ? beamColor.getHex() : null,
    glows: glows.map(function stored(color) {
      return color.getHex();
    }),
  };
  let applied = false;
  function apply() {
    const on = amberLampEnabled(fidelity);
    if (on === applied) return;
    lights.forEach(function tintLight(light, index) {
      paint(light.color, on ? AMBER_LAMP_COLOR : originals.lights[index]);
    });
    paint(beamColor, on ? AMBER_LAMP_COLOR : originals.beam);
    glows.forEach(function tintGlow(color, index) {
      paint(color, on ? AMBER_LAMP_COLOR : originals.glows[index]);
    });
    applied = on;
  }
  apply();
  const unsubscribe = fidelity.subscribe(function onFidelityChange() {
    apply();
  });
  return {apply, dispose: unsubscribe};
}
