// Scenario weather in linear light. Relative intensities and colours are presentation assumptions.
const TIMES = {
  dawn: {angle: 7, direct: 0.55, tint: [1, 0.59, 0.39], sky: 0.35},
  morning: {angle: 38, direct: 0.93, tint: [1, 0.94, 0.84], sky: 0.93},
  dusk: {angle: 3, direct: 0.38, tint: [1, 0.35, 0.15], sky: 0.18},
  night: {angle: -18, direct: 0, tint: [0.45, 0.61, 1], sky: 0.008}
};

export function weatherPreset(presets, name, weather) {
  const base = presets[name];
  if (!weather) return base;
  const cover = weather.cloud_cover;
  const time = Object.hasOwn(TIMES, weather.time_of_day) ? TIMES[weather.time_of_day] : null;
  const preset = {...base};
  if (Number.isFinite(cover)) {
    const t = Math.max(0, Math.min(1, cover));
    for (const key of Object.keys(base)) {
      const a = presets.clear[key];
      const b = presets.overcast[key];
      preset[key] = Array.isArray(a) ? a.map((v, i) => v + (b[i] - v) * t) : a + (b - a) * t;
    }
    preset.cloudCover = t;
  }
  if (time) {
    preset.sunElevationDeg = time.angle;
    preset.sun *= time.direct;
    preset.sunColour = preset.sunColour.map((v, i) => v * time.tint[i]);
    for (const key of ['skyLight', 'groundLight', 'zenith', 'cloudShade', 'cloudLit', 'horizon']) {
      const horizon = key === 'horizon' || key === 'cloudLit';
      preset[key] = preset[key].map((v, i) => time.sky * (horizon
        ? v * time.tint[i] + (1 - time.sky) * time.tint[i] ** 3 : v));
    }
    preset.exposure = Math.min(3, preset.exposure / Math.sqrt(time.sky));
  }
  const rain = Math.max(0, Math.min(1, weather.rain ?? 0));
  preset.hazeDistance /= 1 + 4 * rain;
  return preset;
}

// Natural light under water.
// Relative to the calibrated underwater rig (fx/daylight.js UNDERWATER_DAYLIGHT: hemisphere 0.85 + sun
// 2.25), which stands for a clear morning (sun 38 degrees up, cloud cover 0.15). Worlds without weather keep
// that rig exactly (underwaterWeather -> null).
// Sources (all presentation assumptions, docs/design/weather-u5/README.md):
// - direct sun: sin(elevation) and the Fresnel transmission of the surface, an atmospheric factor per time of day
//   (low sun through more air), cloud cover (1 - c)^1.6, rain scattering it into the diffuse part;
// - sky light: per time of day, brightest under broken cloud and about 0.9x clear sky under full overcast;
// - depth: the refracted sun path is 1 / cos(theta_w) long per metre of depth, so a low sun loses more of each
//   channel than the calibrated morning sun (extra exp(-Kd z (1/cos - 1/cos45))); diffuse light likewise with a
//   mean cosine of 0.78 instead of the calibrated morning beam's;
// - sea state: whitecap cover after Monahan (W = 3.84e-6 U^3.41, wind U from the sea state) reflects light and
//   injects a bubble layer whose scattering decays with depth (e-folding 1 + 0.15 U metres);
// - wave focusing: flicker strongest under a clear sky in shallow water and moderate seas, washed out by cloud,
//   rain and depth.
// tint: the low sun's colour; skyTint: the sky overhead, which turns deep blue as the sun sets.
const UNDER_TIMES = {
  dawn: {elevation: 7, air: 0.6, sky: 0.35, tint: [1, 0.72, 0.52], skyTint: [0.8, 0.88, 1]},
  morning: {elevation: 38, air: 1, sky: 1, tint: [1, 1, 1], skyTint: [1, 1, 1]},
  day: {elevation: 55, air: 1.05, sky: 1.08, tint: [1, 1, 1], skyTint: [1, 1, 1]},
  dusk: {elevation: 3, air: 0.42, sky: 0.16, tint: [1, 0.55, 0.35], skyTint: [0.58, 0.74, 1]},
  night: {elevation: -18, air: 0, sky: 0, tint: [0, 0, 0], skyTint: [0, 0, 0]}
};
const WIND_BY_SEA_STATE = [0, 1.5, 4, 6, 8.5, 11, 14, 17, 21, 25];
const FOCUSING_BY_SEA_STATE = [0.35, 0.8, 1, 1, 0.8, 0.6, 0.45, 0.35, 0.25, 0.2];
const REFERENCE = {elevation: 38, cloud: 0.15};
const WATER_INDEX = 1.34;
const DIFFUSE_COSINE = 0.78;

function clamp01(value) {
  return Math.max(0, Math.min(1, value));
}

function finiteOr(value, fallback) {
  return Number.isFinite(value) ? value : fallback;
}

// Fresnel transmission of unpolarised light into water at a solar elevation in degrees.
export function surfaceTransmission(elevationDeg) {
  const incidence = (90 - Math.max(0.5, elevationDeg)) * Math.PI / 180;
  const refracted = Math.asin(Math.sin(incidence) / WATER_INDEX);
  if (incidence < 1e-4) return 1 - ((WATER_INDEX - 1) / (WATER_INDEX + 1)) ** 2;
  const s = (Math.sin(incidence - refracted) / Math.sin(incidence + refracted)) ** 2;
  const p = (Math.tan(incidence - refracted) / Math.tan(incidence + refracted)) ** 2;
  return 1 - (s + p) / 2;
}

// Cosine of the refracted sun's zenith angle in water.
export function refractedCosine(elevationDeg) {
  const sinZenithWater = Math.cos(Math.max(0, elevationDeg) * Math.PI / 180) / WATER_INDEX;
  return Math.sqrt(1 - sinZenithWater * sinZenithWater);
}

export function whitecapCover(seaState) {
  const wind = WIND_BY_SEA_STATE[Math.round(Math.max(0, Math.min(9, seaState)))];
  return Math.min(0.3, 3.84e-6 * wind ** 3.41);
}

function skyShape(cloud) {
  return 1 + 0.5 * cloud - 0.6 * cloud * cloud;
}

function directAtSurface(time, cloud, rain) {
  if (time.elevation <= 0) return 0;
  const geometry = Math.sin(time.elevation * Math.PI / 180) / Math.sin(REFERENCE.elevation * Math.PI / 180);
  const fresnel = surfaceTransmission(time.elevation) / surfaceTransmission(REFERENCE.elevation);
  const clouds = (1 - cloud) ** 1.6 / (1 - REFERENCE.cloud) ** 1.6;
  return time.air * geometry * fresnel * clouds * (1 - 0.6 * rain);
}

/**
 * Natural light at depth `depth` (m) under `weather`, relative to the calibrated rig, for water with diffuse
 * attenuation `kd` ([r, g, b] 1/m). Returns null without weather (keep the calibration). Otherwise
 * {direct, diffuse, total: [r, g, b] factors for the rig's sun, sky and the scattered daylight;
 *  focusing: 0..1 flicker/caustic contrast at this depth (focusingSurface just below the surface, fading over
 *  focusingDepth m); window: Snell's window sky radiance relative to the calibration; flickerRate: Hz;
 *  sunShare: direct sun relative to the calibration, at the surface; rain;
 *  bubbles: bubble scattering at this depth (1/m), bubbleSurface just below the surface, bubbleLayer: its
 *  e-folding depth (m); refracted: cosine of
 *  the sun's path in water; night: bool}.
 */
export function underwaterWeather(weather, depth, kd = [0.4, 0.15, 0.13]) {
  if (!weather) return null;
  const time = UNDER_TIMES[weather.time_of_day] || UNDER_TIMES.morning;
  const cloud = clamp01(finiteOr(weather.cloud_cover, REFERENCE.cloud));
  const rain = clamp01(finiteOr(weather.rain, 0));
  const seaState = Math.max(0, Math.min(9, finiteOr(weather.sea_state, 1)));
  const z = Math.max(0, finiteOr(depth, 0));
  const whitecaps = whitecapCover(seaState);
  const surfaceLoss = 1 - 0.5 * whitecaps;
  const wind = WIND_BY_SEA_STATE[Math.round(seaState)];
  const bubbleLayer = 1 + 0.15 * wind;
  const bubbleSurface = 12 * whitecaps;
  // Bubbles mostly scatter forward; a fifth of their scattering counts as loss on the way down.
  const bubbleLoss = Math.exp(-0.2 * bubbleSurface * bubbleLayer * (1 - Math.exp(-z / bubbleLayer)));
  const directSurface = directAtSurface(time, cloud, rain);
  const rainScatter = time.elevation > 0 ? 0.25 * rain * directSurface / Math.max(1 - 0.6 * rain, 0.4) : 0;
  const skySurface = time.sky * skyShape(cloud) / skyShape(REFERENCE.cloud) * (1 - 0.35 * rain) + rainScatter;
  const cosine = refractedCosine(time.elevation);
  const referenceCosine = refractedCosine(REFERENCE.elevation);
  const direct = [];
  const diffuse = [];
  const total = [];
  for (let i = 0; i < 3; i++) {
    const k = Math.max(0, finiteOr(kd[i], 0.15));
    const sunPath = Math.exp(-k * z * (1 / cosine - 1 / referenceCosine));
    const skyPath = Math.exp(-k * z * (1 / DIFFUSE_COSINE - 1 / referenceCosine));
    const skyTint = time.skyTint[i];
    direct[i] = directSurface * time.tint[i] * sunPath * surfaceLoss * bubbleLoss;
    diffuse[i] = skySurface * skyTint * skyPath * surfaceLoss * bubbleLoss;
    // Weights of the rig's sun and sky in the calibrated scattered daylight (2.25 and 0.85 of 3.1).
    total[i] = (2.25 * direct[i] + 0.85 * diffuse[i]) / 3.1;
  }
  const clearSky = directSurface > 0 ? Math.min(1, directSurface) : 0;
  const focusingSurface = 1.4 * clearSky * FOCUSING_BY_SEA_STATE[Math.round(seaState)] * (1 - 0.85 * rain);
  const focusingDepth = 3 + 5 * clearSky;
  // Snell's window: sky radiance follows the diffuse light, not the total. A clear sky is a darker blue than its
  // sun-lit water (0.45 of the calibrated window at a clear morning), an overcast one a bright even grey.
  const skyColour = [0.72, 0.87, 1.15].map(function blend(value, i) {
    // Towards the low sun the window glows in its colour; elsewhere it shows the sky overhead.
    return (value + (1 - value) * cloud) * (time.skyTint[i] * 0.7 + time.tint[i] * 0.3);
  });
  const window = skyColour.map(function radiance(colour, i) {
    return 0.45 * colour * diffuse[i] / Math.max(total[i], 1e-4);
  });
  const sunShare = Math.min(1.5, directSurface * surfaceLoss);
  return {
    direct, diffuse, total, window, focusingSurface, focusingDepth, whitecaps,
    focusing: focusingSurface * Math.exp(-z / focusingDepth),
    flickerRate: 0.6 + 0.12 * wind, sunShare, rain,
    bubbles: bubbleSurface * Math.exp(-z / bubbleLayer), bubbleSurface, bubbleLayer, refracted: cosine,
    night: time.elevation <= 0
  };
}
