// Plays one between-job fragment through the K2 storyboard player (story/cinematic/player.js): the work-boat
// deck in 3D with the Y7 crew, the chapter's weather, subtitles, and a phone, sheet or bulletin only where the
// story shows one. Each spoken shot cues its voice line. Esc, the skip button or holding Circle ends it at once.
import { installVoice } from '../audio/voice.js';
import { getLanguage } from '../i18n/core.js';
import { BEATS, STRINGS, beatById, markSeen } from './between_model.js';
import { betweenBoard } from './between_board.js';
import { playBoard } from './cinematic/player.js';

const VOICE_LANG = { 'zh-Hant': 'zh-TW', 'zh-Hans': 'zh-CN', en: 'en', ja: 'ja' };
const SCENES_URL = new URL('./between_scenes.json', import.meta.url);
let scenesLoading = null;
let active = null;

function loadScenes() {
  if (!scenesLoading) {
    scenesLoading = fetch(SCENES_URL).then(function parse(response) {
      if (!response.ok) throw new Error('Missing between_scenes.json');
      return response.json();
    });
    scenesLoading.catch(function retryLater() {
      scenesLoading = null;
    });
  }
  return scenesLoading;
}

function voiceLanguage() {
  return VOICE_LANG[getLanguage()] || 'zh-TW';
}

function cueVoice(voice, entry) {
  if (!voice || !entry?.lineKey || !entry.speakerKey || !entry.voiceId) {
    voice?.stop?.();
    return;
  }
  const text = STRINGS[entry.lineKey];
  const speaker = STRINGS[entry.speakerKey];
  Promise.resolve(voice.playLine({ speaker, text, language: voiceLanguage() })).catch(function ignore() {});
}

// What the shot says, on the dialog for assistive tools and the browser smoke.
function markShot(beat, index) {
  const dialog = document.getElementById('cinematicPlayer');
  const entry = beat.shots[index];
  if (!dialog || !entry) return;
  dialog.dataset.beat = beat.id;
  dialog.dataset.scene = entry.scene;
  dialog.dataset.voiceLine = entry.voiceId || '';
  dialog.dataset.voiceFilter = entry.filter || '';
  dialog.dataset.speaker = entry.speakerKey ? STRINGS[entry.speakerKey] : '';
  dialog.dataset.words = entry.lineKey ? STRINGS[entry.lineKey] : '';
}

function startFilm(beat, board, options) {
  const voice = options.voice || installVoice();
  let ended = false;
  let stop = null;
  function finished() {
    if (ended) return;
    ended = true;
    voice?.stop?.();
    if (active === stop) active = null;
    options.onEnd?.();
  }
  stop = playBoard(board.id, {
    board,
    title: STRINGS[beat.titleKey],
    onShot(index) {
      markShot(beat, index);
      cueVoice(voice, beat.shots[index]);
    },
    onEnd: finished,
  });
  active = stop;
  markShot(beat, 0);
  return stop;
}

export function playBetween(beat, options = {}) {
  if (!beat) {
    options.onEnd?.();
    return function noop() {};
  }
  if (active) active();
  let stop = null;
  let cancelled = false;
  loadScenes().then(function play(scenes) {
    if (cancelled) return;
    stop = startFilm(beat, betweenBoard(beat, scenes), options);
  }).catch(function unavailable(error) {
    console.error('[between] fragment unavailable', error);
    if (!cancelled) options.onEnd?.();
  });
  return function cancel() {
    cancelled = true;
    stop?.();
  };
}

export function playBeatId(id, options = {}) {
  const beat = beatById(id);
  if (!beat) return function noop() {};
  return playBetween(beat, {
    ...options,
    onEnd() {
      markSeen(id);
      options.onEnd?.();
    },
  });
}

if (typeof window !== 'undefined') {
  window.__between = {
    play: playBeatId,
    beats: function ids() {
      return BEATS.map(function id(beat) {
        return beat.id;
      });
    },
    skip: function skipActive() {
      active?.();
    },
  };
}
