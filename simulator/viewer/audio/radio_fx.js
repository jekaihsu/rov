// Live radio colour for a dry voice take: bandwidth, compression, noise and key clicks.
// The same recording can play as deck intercom or underwater radio. Nothing here is baked into the file.
export const SCENE_PRESETS = {
  underwater: {radioBandwidth: 0.72, radioCompression: 0.55, radioNoise: 0.22, radioClicks: true},
  deck: {radioBandwidth: 0.38, radioCompression: 0.28, radioNoise: 0.06, radioClicks: true},
  dry: {radioBandwidth: 0, radioCompression: 0, radioNoise: 0, radioClicks: false},
};

export const RADIO_DEFAULTS = {
  radioScene: 'underwater',
  radioBandwidth: SCENE_PRESETS.underwater.radioBandwidth,
  radioCompression: SCENE_PRESETS.underwater.radioCompression,
  radioNoise: SCENE_PRESETS.underwater.radioNoise,
  radioClicks: SCENE_PRESETS.underwater.radioClicks,
};

function clamp01(value) {
  const number = Number(value);
  if (!Number.isFinite(number)) return 0;
  return Math.min(1, Math.max(0, number));
}

function expLerp(from, to, amount) {
  const t = clamp01(amount);
  return from * Math.pow(to / from, t);
}

export function bandwidthCorners(amount) {
  const t = clamp01(amount);
  return {
    highpass: expLerp(80, 450, t),
    lowpass: expLerp(12000, 2200, t),
  };
}

export function compressionParameters(amount) {
  const t = clamp01(amount);
  return {
    threshold: -8 - t * 22,
    ratio: 1 + t * 7,
    knee: 12,
    attack: 0.004,
    release: 0.12,
  };
}

export function noiseLevel(amount) {
  return clamp01(amount) * 0.045;
}

export function radioPreset(scene) {
  const preset = SCENE_PRESETS[scene];
  if (!preset) return null;
  return {
    radioScene: scene,
    radioBandwidth: preset.radioBandwidth,
    radioCompression: preset.radioCompression,
    radioNoise: preset.radioNoise,
    radioClicks: preset.radioClicks,
  };
}

export function matchRadioScene(settings) {
  for (const [name, preset] of Object.entries(SCENE_PRESETS)) {
    const bandwidth = Math.abs((settings.radioBandwidth ?? -1) - preset.radioBandwidth) < 0.001;
    const compression = Math.abs((settings.radioCompression ?? -1) - preset.radioCompression) < 0.001;
    const noise = Math.abs((settings.radioNoise ?? -1) - preset.radioNoise) < 0.001;
    const clicks = !!settings.radioClicks === !!preset.radioClicks;
    if (bandwidth && compression && noise && clicks) return name;
  }
  return 'custom';
}

function clickBuffer(ctx, seconds, amplitude) {
  const length = Math.max(2, Math.floor(ctx.sampleRate * seconds));
  const buffer = ctx.createBuffer(1, length, ctx.sampleRate);
  const samples = buffer.getChannelData(0);
  for (let i = 0; i < length; i++) {
    const envelope = Math.sin((i / (length - 1)) * Math.PI);
    samples[i] = (Math.random() * 2 - 1) * envelope * amplitude;
  }
  return buffer;
}

export function createRadioProcessor(ctx) {
  const input = ctx.createGain();
  const highpass = ctx.createBiquadFilter();
  highpass.type = 'highpass';
  const lowpass = ctx.createBiquadFilter();
  lowpass.type = 'lowpass';
  const compressor = ctx.createDynamicsCompressor();
  const voiceGain = ctx.createGain();
  const output = ctx.createGain();
  input.connect(highpass);
  highpass.connect(lowpass);
  lowpass.connect(compressor);
  compressor.connect(voiceGain);
  voiceGain.connect(output);

  const noiseBuffer = ctx.createBuffer(1, ctx.sampleRate * 2, ctx.sampleRate);
  const noiseData = noiseBuffer.getChannelData(0);
  for (let i = 0; i < noiseData.length; i++) {
    noiseData[i] = Math.random() * 2 - 1;
  }
  const noise = ctx.createBufferSource();
  noise.buffer = noiseBuffer;
  noise.loop = true;
  const noiseFilter = ctx.createBiquadFilter();
  noiseFilter.type = 'bandpass';
  noiseFilter.frequency.value = 1400;
  noiseFilter.Q.value = 0.7;
  const noiseGain = ctx.createGain();
  noiseGain.gain.value = 0;
  noise.connect(noiseFilter);
  noiseFilter.connect(noiseGain);
  noiseGain.connect(output);
  noise.start();

  let noiseAmount = 0;
  let talking = false;
  let clicks = true;

  function apply(settings = {}) {
    const merged = {...RADIO_DEFAULTS, ...settings};
    const corners = bandwidthCorners(merged.radioBandwidth);
    const compression = compressionParameters(merged.radioCompression);
    highpass.frequency.value = corners.highpass;
    lowpass.frequency.value = corners.lowpass;
    compressor.threshold.value = compression.threshold;
    compressor.ratio.value = compression.ratio;
    compressor.knee.value = compression.knee;
    compressor.attack.value = compression.attack;
    compressor.release.value = compression.release;
    noiseAmount = noiseLevel(merged.radioNoise);
    noiseGain.gain.value = talking ? noiseAmount : 0;
    clicks = merged.radioClicks !== false;
  }

  function setTalking(next) {
    talking = !!next;
    noiseGain.gain.value = talking ? noiseAmount : 0;
  }

  function click(kind) {
    if (!clicks || ctx.state === 'closed') return;
    const source = ctx.createBufferSource();
    const close = kind === 'close';
    source.buffer = clickBuffer(ctx, close ? 0.03 : 0.045, close ? 0.45 : 0.6);
    source.connect(input);
    source.start();
    source.onended = function disconnectClick() {
      source.disconnect();
    };
  }

  function snapshot() {
    return {
      highpass: highpass.frequency.value,
      lowpass: lowpass.frequency.value,
      ratio: compressor.ratio.value,
      noise: noiseGain.gain.value,
      clicks,
      talking,
    };
  }

  apply(RADIO_DEFAULTS);
  return {input, output, apply, setTalking, click, snapshot};
}
