// Harness for the voice pipeline (?voicelab=1). Plays dry stand-in clips through the live radio
// chain, holds the caption until the clip ends, and can skip or switch language. Not a player screen.
// Caption timing is measured on the audio clock (AudioContext.currentTime and the clip position), so a busy
// main thread or a slow test runner does not change the result.
import {installAudio} from './engine.js';
import {installVoice} from './voice.js';
import {localize} from '../i18n/index.js';

const STRINGS = localize('audio.voice_lab', {
  title: '語音試聽',
  play: '播放',
  skip: '跳過',
  zhTW: '繁中',
  en: '英文',
  zhCN: '簡中',
  ja: '日文',
});

const LANGUAGES = [
  ['zh-TW', 'zhTW'],
  ['en', 'en'],
  ['zh-CN', 'zhCN'],
  ['ja', 'ja'],
];

function element(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text) node.textContent = text;
  return node;
}

export function installVoiceLab() {
  const params = new URLSearchParams(globalThis.location?.search || '');
  if (!params.has('voicelab')) return null;
  const voice = installVoice({
    base: new URL('./voice/lab/', import.meta.url).href,
  });
  const root = element('section', 'voice-lab');
  root.id = 'voiceLab';
  root.dataset.phase = 'loading';
  const title = element('strong', '', STRINGS.title);
  const caption = element('p', '');
  caption.id = 'voiceLabText';
  const play = element('button', '', STRINGS.play);
  play.id = 'voiceLabPlay';
  play.type = 'button';
  const skip = element('button', '', STRINGS.skip);
  skip.id = 'voiceLabSkip';
  skip.type = 'button';
  const languages = element('div', 'voice-lab-languages');
  root.append(title, caption, play, skip, languages);
  for (const [code, key] of LANGUAGES) {
    const button = element('button', '', STRINGS[key]);
    button.type = 'button';
    button.dataset.lang = code;
    button.addEventListener('click', function chooseLanguage() {
      language = code;
      playCurrent();
    });
    languages.append(button);
  }
  const style = element('style');
  style.textContent = `
    .voice-lab{position:fixed;left:16px;bottom:16px;z-index:var(--z-toast);width:min(420px,92vw);
      padding:12px 14px;background:rgba(8,18,26,.92);color:#e8f1f5;border:1px solid #4fd1e0}
    .voice-lab p{min-height:1.4em;margin:8px 0}
    .voice-lab button{margin-right:8px}
  `;
  document.head.append(style);
  document.body.append(root);

  let session = {lines: []};
  let language = 'zh-TW';
  let index = 0;
  let generation = 0;
  let captionClock = null;

  // Where the clip was, on the audio clock, at the moment the caption was cleared.
  function markCaptionCleared() {
    const clock = voice.clock();
    const elapsed = clock.startedAt !== null && clock.audioTime !== null ? clock.audioTime - clock.startedAt : null;
    captionClock = {
      elapsed,
      position: clock.last?.position ?? null,
    };
  }

  function currentLine() {
    return session.lines[index] || null;
  }

  async function playCurrent() {
    const ticket = ++generation;
    const line = currentLine();
    if (!line) {
      root.dataset.phase = 'idle';
      root.dataset.reason = 'no-session';
      return;
    }
    const text = line.texts[language] || '';
    caption.textContent = text;
    root.dataset.lang = language;
    root.dataset.id = line.id;
    root.dataset.estimate = String(line.durations?.[language] ?? '');
    const engine = installAudio();
    engine.start();
    voice.bind({engine});
    const result = await voice.playLine({
      id: line.id,
      speaker: line.speaker,
      text,
      language,
    });
    if (ticket !== generation) return;
    if (!result?.played) {
      root.dataset.phase = 'idle';
      root.dataset.reason = result?.reason || 'missing';
      caption.textContent = '';
      return;
    }
    captionClock = null;
    root.dataset.phase = 'playing';
    root.dataset.colour = (await voice.debug()).colour || '';
    if (ticket !== generation) return;
    root.dataset.duration = Number.isFinite(result.duration) ? String(result.duration) : '';
    const reason = await result.ended;
    if (ticket !== generation) return;
    caption.textContent = '';
    markCaptionCleared();
    root.dataset.phase = reason === 'stopped' ? 'skipped' : 'idle';
    root.dataset.reason = reason || '';
  }

  function skipLine() {
    generation += 1;
    voice.stop();
    caption.textContent = '';
    markCaptionCleared();
    root.dataset.phase = 'skipped';
    root.dataset.reason = 'stopped';
  }

  play.addEventListener('click', function onPlay() {
    installAudio().start();
    playCurrent();
  });
  skip.addEventListener('click', skipLine);

  window.__voiceLab = {
    play: playCurrent,
    skip: skipLine,
    select(id) {
      const found = session.lines.findIndex(function match(line) {
        return line.id === id;
      });
      if (found >= 0) index = found;
      return found;
    },
    setLanguage(next) {
      language = next;
      return playCurrent();
    },
    debug() {
      return {
        phase: root.dataset.phase,
        text: caption.textContent,
        lang: root.dataset.lang || language,
        id: root.dataset.id || '',
        duration: Number(root.dataset.duration),
        estimate: Number(root.dataset.estimate),
        elapsed: captionClock?.elapsed ?? null,
        position: captionClock?.position ?? null,
        colour: root.dataset.colour || '',
        reason: root.dataset.reason || '',
      };
    },
  };

  fetch(new URL('./voice/lab/session.json', import.meta.url).href)
    .then(function read(response) {
      if (!response.ok) throw new Error('session');
      return response.json();
    })
    .then(function ready(payload) {
      session = payload;
      return voice.warm();
    })
    .then(function idle() {
      root.dataset.phase = 'idle';
    })
    .catch(function failed() {
      root.dataset.phase = 'idle';
      root.dataset.reason = 'no-session';
    });
  return root;
}
