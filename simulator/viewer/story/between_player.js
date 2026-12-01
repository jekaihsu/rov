// Plays one between-job fragment on the documentary stage: a painted deck, a phone or a log
// sheet, subtitles, and a voice slot. Esc or the skip button ends it at once. If a beat carries
// boardId and a K2 engine is registered, between_engine.js hands it over; this file stays the fallback.
import { createBeatStage, element, presentStage } from './beat_stage.js';
import { installVoice } from '../audio/voice.js';
import { getLanguage } from '../i18n/core.js';
import { BEATS, STRINGS, beatById, markSeen } from './between_model.js';
import { runEngine } from './between_engine.js';

const VOICE_LANG = { 'zh-Hant': 'zh-TW', 'zh-Hans': 'zh-CN', en: 'en', ja: 'ja' };
let active = null;
let styleNode = null;

function ensureStyle() {
  if (styleNode) return;
  styleNode = document.createElement('link');
  styleNode.rel = 'stylesheet';
  styleNode.href = new URL('./between.css', import.meta.url).href;
  document.head.append(styleNode);
}

function voiceLanguage() {
  return VOICE_LANG[getLanguage()] || 'zh-TW';
}

function cueVoice(voice, shot) {
  if (!voice || !shot.lineKey || !shot.speakerKey || !shot.voiceId) {
    voice?.stop?.();
    return;
  }
  const text = STRINGS[shot.lineKey];
  const speaker = STRINGS[shot.speakerKey];
  Promise.resolve(voice.playLine({ speaker, text, language: voiceLanguage() })).catch(function ignore() {});
}

function showShot(stage, beat, shot) {
  stage.root.dataset.scene = shot.scene;
  stage.root.dataset.overlay = shot.overlay;
  stage.root.dataset.voiceFilter = shot.filter || '';
  const placeKey = {
    deck: 'placeDeck', phone: 'placePhone', log: 'placeLog', ais: 'placeAis', news: 'placeNews',
    card: 'placeCard', photo: 'placeDeck',
  }[shot.scene] || 'placeDeck';
  stage.place.textContent = STRINGS[placeKey];
  stage.kicker.textContent = STRINGS[beat.titleKey];
  const line = shot.lineKey ? STRINGS[shot.lineKey] : '';
  const note = shot.noteKey ? STRINGS[shot.noteKey] : '';
  const speaker = shot.speakerKey ? STRINGS[shot.speakerKey] : '';
  stage.speaker.textContent = speaker;
  stage.words.textContent = line;
  const deck = shot.filter === 'deck' && !!line;
  stage.radio.classList.toggle('cold-open-radio', deck);
  stage.radio.classList.toggle('between-caption', !deck);
  stage.radio.classList.toggle('speaking', !!line);
  stage.radio.hidden = !line;
  stage.radio.dataset.voiceLine = shot.voiceId || '';
  stage.radio.dataset.voiceFilter = shot.filter || '';
  const deckPaper = (shot.scene === 'deck' || shot.scene === 'photo') && line && note;
  if (shot.scene === 'ais') {
    stage.formSeen.textContent = STRINGS.aisSeen;
    stage.formLabel.textContent = STRINGS.aisLabel;
    stage.formValue.textContent = STRINGS.aisBlank;
    stage.note.textContent = line;
  } else if (deckPaper) {
    stage.formSeen.textContent = '';
    stage.formLabel.textContent = '';
    stage.formValue.textContent = '';
    stage.note.textContent = note;
  } else {
    stage.formSeen.textContent = line && note ? note : '';
    stage.formLabel.textContent = '';
    stage.formValue.textContent = '';
    stage.note.textContent = line || note;
  }
  stage.station.textContent = shot.scene === 'news' ? STRINGS.station : '';
  stage.bulletin.textContent = shot.scene === 'news' ? STRINGS.newsKicker : '';
  stage.newsLine.textContent = shot.scene === 'news' ? (line || note) : '';
  cueVoice(stage.voice, shot);
}

function cleanup(stage, timer, onKey) {
  clearTimeout(timer.id);
  window.removeEventListener('keydown', onKey, true);
  stage.voice?.stop?.();
  stage.root.remove();
  document.body.classList.remove('cold-open', 'cold-open-cinematic');
  delete document.body.dataset.coldReveal;
  if (stage.link) stage.link.remove();
}

function playOnStage(beat, options) {
  ensureStyle();
  if (active) active();
  const voice = options.voice || installVoice();
  const stage = createBeatStage('betweenMission', [STRINGS.placeDeck, STRINGS[beat.titleKey]], '');
  stage.voice = voice;
  stage.link = stage.style;
  stage.root.classList.add('between-layer');
  stage.root.style.position = 'fixed';
  stage.root.style.inset = '0';
  stage.root.dataset.beat = beat.id;
  stage.root.setAttribute('role', 'dialog');
  stage.root.setAttribute('aria-modal', 'true');
  stage.root.setAttribute('aria-label', STRINGS[beat.titleKey]);
  const art = element('div', 'between-art');
  art.append(element('div', 'between-sky'), element('div', 'between-sea'), element('div', 'between-hull'));
  const deck = element('div', 'between-deck');
  deck.append(element('i', 'between-canopy'), element('i', 'between-spool'));
  const prop = element('div', 'between-prop');
  stage.formSeen = element('p', 'between-form-seen');
  stage.note = element('p', 'between-note');
  const formRow = element('p', 'between-form-row');
  stage.formLabel = element('span', 'between-form-label');
  stage.formValue = element('span', 'between-form-value');
  formRow.append(stage.formLabel, stage.formValue);
  const phoneBar = element('i', 'between-phone-bar');
  prop.append(phoneBar, stage.formSeen, stage.note, formRow);
  const news = element('div', 'between-news');
  stage.station = element('b', 'between-station');
  stage.bulletin = element('span', 'between-bulletin');
  const islands = element('div', 'between-islands');
  islands.append(element('i'), element('i'));
  stage.newsLine = element('p', 'between-news-line');
  news.append(stage.station, stage.bulletin, islands, stage.newsLine);
  art.append(deck, prop, news);
  stage.place = stage.superCard.querySelector('strong');
  stage.kicker = stage.superCard.querySelector('span');
  stage.black.after(art);
  const skip = element('button', 'between-skip', STRINGS.skip);
  skip.type = 'button';
  skip.id = 'betweenSkip';
  stage.root.append(skip);
  presentStage(stage, { black: 0, letterbox: true, cinematic: true, location: true, reveal: [] });
  const timer = { id: 0 };
  let index = 0;
  function finish() {
    if (active !== finish) return;
    active = null;
    cleanup(stage, timer, onKey);
    options.onEnd?.();
  }
  function onKey(event) {
    if (event.code !== 'Escape') return;
    event.preventDefault();
    event.stopImmediatePropagation();
    finish();
  }
  function frame() {
    const shot = beat.shots[index];
    showShot(stage, beat, shot);
    stage.root.dataset.shot = String(index);
    timer.id = setTimeout(function advance() {
      index += 1;
      if (index >= beat.shots.length) finish();
      else frame();
    }, shot.seconds * 1000);
  }
  skip.addEventListener('click', finish);
  window.addEventListener('keydown', onKey, true);
  active = finish;
  try {
    frame();
  } catch (error) {
    console.error(error);
    finish();
  }
  return finish;
}

export function playBetween(beat, options = {}) {
  if (!beat) {
    options.onEnd?.();
    return function noop() {};
  }
  const handed = runEngine(beat, options);
  if (handed !== false) return typeof handed === 'function' ? handed : function noop() {};
  return playOnStage(beat, options);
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
