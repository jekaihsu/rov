// Radio dialogue: play a dry clip when a line appears, colour it live, and duck music.
// Speakers listed in catalog.json `colours` (the news broadcast) skip the radio colour for a broadcast one.
// Playback timing is reported on the audio clock (AudioContext.currentTime and the clip position), not wall time.
// Missing clips stay text-only (plus a short noise burst once any clip has been indexed).
// OS speechSynthesis is a separate fidelity toggle and stays off by default.
import {createHash} from './voice_hash.js';
import {colourSettings, createRadioProcessor} from './radio_fx.js';
import {getFidelity} from '../fidelity.js';
import '../story/feel_settings.js';

export const VOICE_BASE = new URL('./voice/', import.meta.url).href;

const STRINGS = {
  missing: 'voice clip missing',
};

const LANGUAGE_ALIASES = {
  'zh-Hant': ['zh-Hant', 'zh-TW'],
  'zh-TW': ['zh-TW', 'zh-Hant'],
  'zh-Hans': ['zh-Hans', 'zh-CN'],
  'zh-CN': ['zh-CN', 'zh-Hans'],
};

// A clip counts as finished this close to its end on the audio clock.
const END_SLACK_S = 0.15;

let sharedVoice;
let indexCache = null;
let indexPromise = null;
let catalogCache = null;
let catalogPromise = null;

export function lineId(language, speaker, text) {
  return createHash(`${language}\0${speaker}\0${text}`).slice(0, 20);
}

export function speakerColour(catalog, speaker) {
  const colour = catalog?.colours?.[speaker];
  return colour === 'broadcast' ? 'broadcast' : 'radio';
}

export function languageCandidates(language) {
  return LANGUAGE_ALIASES[language] || [language];
}

export function clipExtension(index, language) {
  const ext = index?.ext?.[language];
  if (ext === 'wav' || ext === 'opus') return ext;
  return 'opus';
}

export function clipUrl(language, id, base = VOICE_BASE, extension = 'opus') {
  const folder = encodeURIComponent(language);
  const name = encodeURIComponent(id);
  return `${base}${folder}/${name}.${extension}`;
}

function listed(index, language, id) {
  const list = index?.[language];
  return Array.isArray(list) && list.includes(id);
}

function clipHit(index, folder, id, base) {
  if (!listed(index, folder, id)) return null;
  const extension = clipExtension(index, folder);
  return {id, url: clipUrl(folder, id, base, extension), missing: false, language: folder};
}

// Known ids in index.json win. A catalog hash maps the on-screen sentence onto the stable line id.
// Unknown ids are missing and are not fetched.
export function resolveClip(index, language, speaker, text, editorialId = '', base = VOICE_BASE, catalog = null) {
  const folders = languageCandidates(language);
  if (editorialId) {
    for (const folder of folders) {
      const hit = clipHit(index, folder, editorialId, base);
      if (hit) return hit;
    }
  }
  if (!language || !speaker || !text) {
    if (editorialId) return {id: editorialId, url: null, missing: true, reason: STRINGS.missing};
    return null;
  }
  for (const folder of folders) {
    const hash = lineId(folder, speaker, text);
    const mapped = catalog?.byHash?.[folder]?.[hash];
    if (mapped) {
      const named = clipHit(index, folder, mapped, base);
      if (named) return named;
    }
    const hashed = clipHit(index, folder, hash, base);
    if (hashed) return hashed;
  }
  return {id: lineId(language, speaker, text), url: null, missing: true, reason: STRINGS.missing};
}

function fetchJson(url) {
  return fetch(url, {cache: 'no-cache'})
    .then(function parse(response) {
      if (!response.ok) return {};
      return response.json();
    })
    .catch(function empty() {
      return {};
    });
}

async function loadIndex(base) {
  if (indexCache && indexCache.base === base) return indexCache.data;
  if (indexPromise && indexPromise.base === base) return indexPromise.promise;
  const promise = fetchJson(new URL('index.json', base).href).then(function store(data) {
    const payload = data && typeof data === 'object' ? data : {};
    indexCache = {base, data: payload};
    return payload;
  });
  indexPromise = {base, promise};
  return promise;
}

async function loadCatalog() {
  if (catalogCache) return catalogCache;
  if (catalogPromise) return catalogPromise;
  catalogPromise = fetchJson(new URL('./voice/catalog.json', import.meta.url).href).then(function store(data) {
    catalogCache = data && typeof data === 'object' ? data : {};
    return catalogCache;
  });
  return catalogPromise;
}

function playStaticFallback(engine) {
  if (!engine?.ctx || engine.ctx.state !== 'running' || !engine.buses?.voice) return;
  const at = engine.ctx.currentTime;
  const source = engine.ctx.createBufferSource();
  const length = Math.floor(engine.ctx.sampleRate * 0.08);
  const buffer = engine.ctx.createBuffer(1, length, engine.ctx.sampleRate);
  const samples = buffer.getChannelData(0);
  for (let i = 0; i < length; i++) {
    samples[i] = (Math.random() * 2 - 1) * (1 - i / length) * 0.2;
  }
  source.buffer = buffer;
  const filter = engine.ctx.createBiquadFilter();
  filter.type = 'bandpass';
  filter.frequency.value = 1200;
  filter.Q.value = 0.7;
  const gain = engine.ctx.createGain();
  gain.gain.setValueAtTime(0.0001, at);
  gain.gain.linearRampToValueAtTime(0.12, at + 0.01);
  gain.gain.exponentialRampToValueAtTime(0.0001, at + 0.08);
  source.connect(filter);
  filter.connect(gain);
  gain.connect(engine.buses.voice);
  source.start(at);
  source.stop(at + 0.1);
  source.onended = function disconnect() {
    source.disconnect();
    filter.disconnect();
    gain.disconnect();
  };
}

function createController() {
  let engine = null;
  let music = null;
  let base = VOICE_BASE;
  let element = null;
  let sourceNode = null;
  let gainNode = null;
  let radio = null;
  let currentKey = '';
  let revision = 0;
  let utterance = null;
  let muteWatch = null;
  let live = false;
  let opened = false;
  let endWaiter = null;
  let colour = 'radio';
  let startedAt = null;
  let endMarker = null;
  let lastFinish = null;
  const boundEngines = new WeakSet();

  function audioNow() {
    const time = engine?.ctx?.currentTime;
    return Number.isFinite(time) ? time : null;
  }

  function applyColour() {
    radio?.apply(colourSettings(colour, engine?.settings || {}));
  }

  // Audio-clock time of clip position 0: the position is subtracted, so a late event does not shift it.
  // Refreshed on every time update, so a stall while buffering moves the start instead of counting as lag.
  function markStart() {
    const now = audioNow();
    if (!live || !element || now === null || element.ended || element.paused) return;
    if (!Number.isFinite(element.currentTime)) return;
    startedAt = now - element.currentTime;
    armEnd();
  }

  function disarmEnd() {
    if (!endMarker) return;
    endMarker.onended = null;
    try {
      endMarker.stop();
    } catch {
      // Already stopped.
    }
    endMarker.disconnect();
    endMarker.silent.disconnect();
    endMarker = null;
  }

  // The media element reports 'ended' only after its output pipeline drains, which can be most of a second
  // after the last sample is heard. A silent node scheduled on the audio clock marks the real end instead,
  // so the caption clears with the sound. A stall moves the projected end; the marker then re-arms.
  function armEnd() {
    const duration = element?.duration;
    if (!live || startedAt === null || !Number.isFinite(duration) || !engine?.ctx?.createConstantSource) return;
    const endAt = startedAt + duration;
    if (endMarker && Math.abs(endMarker.endAt - endAt) < END_SLACK_S) return;
    disarmEnd();
    const marker = engine.ctx.createConstantSource();
    const silent = engine.ctx.createGain();
    silent.gain.value = 0;
    marker.connect(silent);
    silent.connect(engine.ctx.destination);
    marker.endAt = endAt;
    marker.silent = silent;
    marker.onended = function clipEndOnAudioClock() {
      silent.disconnect();
      if (endMarker !== marker) return;
      endMarker = null;
      if (!live || !element) return;
      if (element.ended || element.currentTime >= element.duration - END_SLACK_S) {
        finish('ended');
        element.pause();
      } else {
        markStart();
      }
    };
    marker.start();
    marker.stop(Math.max(engine.ctx.currentTime + END_SLACK_S / 3, endAt));
    endMarker = marker;
  }

  function voiceLevel() {
    if (!engine?.ctx || engine.ctx.state !== 'running' || engine.settings.mute || engine.forcedMute ||
        document.hidden || engine.isPaused()) return 0;
    return engine.settings.master * engine.settings.voice;
  }

  function finish(reason) {
    if (!live) return;
    live = false;
    const now = audioNow();
    const position = element && Number.isFinite(element.currentTime) ? element.currentTime : null;
    lastFinish = {
      reason,
      position,
      audioElapsed: startedAt !== null && now !== null ? now - startedAt : null,
    };
    disarmEnd();
    radio?.setTalking(false);
    if (opened) {
      opened = false;
      radio?.click('close');
    }
    if (colour !== 'radio') {
      colour = 'radio';
      applyColour();
    }
    const resolve = endWaiter;
    endWaiter = null;
    if (resolve) resolve(reason);
  }

  function speakLocal(text, language, rate) {
    if (!getFidelity().get('osVoice')) return false;
    const synth = globalThis.speechSynthesis;
    const volume = voiceLevel();
    if (!volume || !synth || !globalThis.SpeechSynthesisUtterance) return false;
    const voices = synth.getVoices().filter(voice => voice.localService);
    const voice = voices.find(entry => entry.lang === language) ||
      voices.find(entry => entry.lang.split('-')[0] === language.split('-')[0]);
    if (!voice) return false;
    const line = new SpeechSynthesisUtterance(text);
    line.voice = voice;
    line.lang = language;
    line.rate = rate;
    line.volume = volume;
    utterance = line;
    function ended() {
      if (utterance !== line) return;
      clearInterval(muteWatch);
      utterance = null;
    }
    line.onend = ended;
    line.onerror = ended;
    muteWatch = setInterval(function checkMixer() {
      if (!voiceLevel()) stop();
    }, 100);
    synth.speak(line);
    return true;
  }

  function bind(options = {}) {
    if (options.engine) {
      engine = options.engine;
      if (!engine.settingListeners) engine.settingListeners = [];
      if (!boundEngines.has(engine)) {
        boundEngines.add(engine);
        engine.settingListeners.push(function onAudioSettings() {
          applyColour();
        });
      }
    }
    if (options.music) music = options.music;
    if (options.base) {
      base = options.base;
      indexCache = null;
      indexPromise = null;
    }
  }

  function ensureGraph() {
    if (!engine?.ctx || !engine.buses?.voice) return null;
    if (element) return element;
    element = new Audio();
    element.preload = 'auto';
    sourceNode = engine.ctx.createMediaElementSource(element);
    gainNode = engine.ctx.createGain();
    gainNode.gain.value = 1;
    radio = createRadioProcessor(engine.ctx);
    applyColour();
    sourceNode.connect(radio.input);
    radio.output.connect(gainNode);
    gainNode.connect(engine.buses.voice);
    element.onended = function clipEnded() {
      finish('ended');
    };
    element.onplaying = markStart;
    element.ontimeupdate = markStart;
    return element;
  }

  function stop() {
    revision++;
    finish('stopped');
    if (utterance) {
      clearInterval(muteWatch);
      utterance = null;
      globalThis.speechSynthesis.cancel();
    }
    if (!element) {
      currentKey = '';
      return;
    }
    element.pause();
    element.removeAttribute('src');
    element.load();
    currentKey = '';
  }

  async function playLine({speaker, text, language = 'zh-TW', localRate = null, id = ''} = {}) {
    const key = `${language}|${id}|${speaker}|${text}`;
    if (!id && (!speaker || !text)) {
      stop();
      return {played: false, missing: true};
    }
    if (key === currentKey && element && !element.paused) {
      return {
        played: true,
        missing: false,
        reused: true,
        id: id || lineId(language, speaker, text),
        duration: element.duration,
      };
    }
    const request = ++revision;
    const index = indexCache?.base === base ? indexCache.data : await loadIndex(base);
    const catalog = catalogCache || await loadCatalog();
    if (request !== revision) return {played: false, superseded: true};
    const resolved = resolveClip(index, language, speaker, text, id, base, catalog);
    stop();
    currentKey = key;
    if (!resolved || resolved.missing || !resolved.url) {
      if (localRate && speakLocal(text, language, localRate)) return {played: true, local: true};
      if (Object.keys(index || {}).some(name => name !== 'ext' && Array.isArray(index[name]) && index[name].length)) {
        playStaticFallback(engine);
      }
      return {played: false, missing: true, id: resolved?.id};
    }
    const audio = ensureGraph();
    if (!audio) {
      playStaticFallback(engine);
      return {played: false, missing: true, id: resolved.id, reason: 'no-audio-context'};
    }
    audio.src = resolved.url;
    colour = speakerColour(catalog, speaker);
    startedAt = null;
    lastFinish = null;
    applyColour();
    radio?.setTalking(true);
    radio?.click('open');
    opened = true;
    live = true;
    const ended = new Promise(function settle(resolve) {
      endWaiter = resolve;
    });
    music?.duck?.(4);
    try {
      await audio.play();
      const duration = Number.isFinite(audio.duration) ? audio.duration : null;
      return {played: true, missing: false, id: resolved.id, duration, ended};
    } catch {
      finish('error');
      playStaticFallback(engine);
      return {played: false, missing: true, id: resolved.id};
    }
  }

  async function warm() {
    await loadIndex(base);
    await loadCatalog();
  }

  // Audio-clock view of the current or last clip, for caption sync checks.
  function clock() {
    const now = audioNow();
    return {
      audioTime: now,
      startedAt,
      position: element && Number.isFinite(element.currentTime) ? element.currentTime : null,
      last: lastFinish ? {...lastFinish} : null,
    };
  }

  return {
    bind,
    playLine,
    stop,
    warm,
    clock,
    resolveClip,
    lineId,
    async debug() {
      const index = await loadIndex(base);
      return {
        currentKey,
        paused: !element || element.paused,
        languages: Object.keys(index).filter(name => name !== 'ext'),
        counts: Object.fromEntries(Object.entries(index)
          .filter(([name, ids]) => name !== 'ext' && Array.isArray(ids))
          .map(([lang, ids]) => [lang, ids.length])),
        radio: radio ? radio.snapshot() : null,
        colour,
        duration: element && Number.isFinite(element.duration) ? element.duration : null,
      };
    },
  };
}

// Safe to call before the audio engine exists; later calls bind engine/music onto the same singleton.
export function installVoice(options = {}) {
  if (!sharedVoice) sharedVoice = createController();
  sharedVoice.bind(options);
  return sharedVoice;
}

export function _resetVoiceForTests() {
  sharedVoice = undefined;
  indexCache = null;
  indexPromise = null;
  catalogCache = null;
  catalogPromise = null;
}
