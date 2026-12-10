// Install the DOM recovery surface before loading any module that can fail.
import { installRecovery, bootFailure, startupWatchdog } from './recovery.js';

const finished = startupWatchdog();
try {
  await installRecovery();
  const { steamEdition } = await import('./menu/edition.js');
  if (steamEdition) document.documentElement.dataset.edition = 'steam';
  const { installSaves } = await import('./saves/bootstrap.js');
  await installSaves();
  const query = new URLSearchParams(location.search);
  if (query.has('voicelab')) {
    const { installVoiceLab } = await import('./audio/voice_lab.js');
    installVoiceLab();
  }
  const replay = query.has('replay') || document.documentElement.dataset.replay || window.QYSIM_REPLAY;
  if (query.get('play') === '1' || replay) {
    document.documentElement.classList.add('in-game');
    await import('./app.js');
  } else {
    await import('./menu/main.js');
  }
} catch (error) {
  bootFailure(error);
} finally {
  finished();
}
