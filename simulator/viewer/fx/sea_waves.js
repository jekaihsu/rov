// The waves of the drawn sea, for the surface seen from above (daylight.js) and from below (surface.js).
//
// Where the scene has physical waves (world.current.wave, PROTOCOL.md "Ocean current model") the drawn sea is the
// one that moves the vehicle, the boat and the cable: same heights, same places, same moment. Where it only has
// weather for presentation, two waves show its sea state. Every wave runs at the speed its length has in water of
// that depth.
import * as THREE from 'three';

const G = 9.80665;
export const MAX_WAVES = 24;
// Presentation only: wave vectors (rad/m, three-space x and z) and heights relative to the sea state's amplitude.
const WEATHER_WAVES = [[0.46, 0.21, 1], [-0.26, 0.61, 0.36]];

/** Wave number (rad/m) of angular frequency omega (rad/s) over `depth` metres: omega^2 = g k tanh(k depth). */
export function waveNumber(omega, depth) {
  const deep = (omega * omega) / G;
  if (!(depth > 0) || deep * depth > 20) return deep;
  let k = deep / Math.sqrt(Math.tanh(deep * depth));
  for (let i = 0; i < 20; i++) {
    const t = Math.tanh(k * depth);
    k -= (G * k * t - omega * omega) / (G * t + G * k * depth * (1 - t * t));
  }
  return k;
}

function weatherAmplitude(seaState) {
  return (Math.min(9, Math.max(0, seaState ?? 0)) / 5) ** 2;
}

/**
 * {scale, waves} of a world: `scale` is the amplitude (m) of a typical high wave, each wave is
 * [kx, kz, phase at time zero, amplitude m, omega]. `physical` tells whether the host moves the vehicle with them.
 */
export function seaWaves(world) {
  const depth = world?.seabed_depth;
  const wave = world?.current?.wave;
  if (wave?.height_m > 0 && wave.period_s > 0) {
    const bearing = THREE.MathUtils.degToRad(wave.direction_deg || 0);
    const omega = (2 * Math.PI) / wave.period_s;
    const rows = Array.isArray(wave.components) && wave.components.length ? wave.components.slice(0, MAX_WAVES)
      : [[wave.height_m / 2, omega, waveNumber(omega, depth), Math.cos(bearing), Math.sin(bearing), 0]];
    return {
      physical: true,
      scale: wave.height_m / 2,
      waves: rows.map(([amplitude, w, k, north, east, phase]) => [-k * east, k * north, phase, amplitude, w])
    };
  }
  const scale = weatherAmplitude(world?.scenario?.weather?.sea_state);
  if (!(scale > 0)) return {physical: false, scale: 0, waves: []};
  return {
    physical: false,
    scale,
    waves: WEATHER_WAVES.map(function weatherWave([kx, kz, height]) {
      const k = Math.hypot(kx, kz);
      const omega = Math.sqrt(G * k * (depth > 0 ? Math.tanh(k * depth) : 1));
      return [kx, kz, -Math.PI / 2, height * scale, omega];
    })
  };
}

/** Uniforms for SEA_WAVES_GLSL. */
export function seaUniforms() {
  return {
    uSeaWaves: {value: Array.from({length: MAX_WAVES}, () => new THREE.Vector4())},
    uSeaCount: {value: 0},
    uWave: {value: 0}
  };
}

/** Write the waves at time t (s) into the uniforms; phases are wrapped here, where numbers have enough digits. */
export function setSea(uniforms, sea, t) {
  const count = sea?.waves.length ?? 0;
  uniforms.uSeaCount.value = count;
  uniforms.uWave.value = count ? sea.scale : 0;
  for (let i = 0; i < count; i++) {
    const [kx, kz, phase, amplitude, omega] = sea.waves[i];
    uniforms.uSeaWaves.value[i].set(kx, kz, (phase - omega * t) % (2 * Math.PI), amplitude);
  }
}

/** Height (m, up) of the drawn surface at three-space (x, z): the shader's sum on the CPU. */
export function seaHeight(sea, x, z, t) {
  return sea.waves.reduce((sum, [kx, kz, phase, amplitude, omega]) =>
    sum + amplitude * Math.cos(kx * x + kz * z + phase - omega * t), 0);
}

/** GLSL: `vec3 seaSurface(vec2 xz)`, the height (m) and its slope along x and z. */
export const SEA_WAVES_GLSL = /* glsl */ `
  uniform vec4 uSeaWaves[${MAX_WAVES}];
  uniform int uSeaCount;
  uniform float uWave;
  vec3 seaSurface(vec2 p) {
    vec3 surface = vec3(0.0);
    for (int i = 0; i < ${MAX_WAVES}; i++) {
      if (i >= uSeaCount) break;
      vec4 wave = uSeaWaves[i];
      float phase = dot(p, wave.xy) + wave.z;
      surface += wave.w * vec3(cos(phase), -wave.xy * sin(phase));
    }
    return surface;
  }
`;
