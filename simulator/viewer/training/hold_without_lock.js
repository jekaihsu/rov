// Training station-keep. Centred sticks hold position, including when the Doppler velocity log
// has no bottom lock. The real-vehicle preset is the default and leaves this on, so a first
// flight stays still. A deflected stick is thrust again. The viewer sends the flag only after
// state.assist shows the server understands assistance.
import {registerFidelityItem} from '../fidelity.js';
import {localize} from '../i18n/index.js';

const STRINGS = localize('training.hold_without_lock', {
  holdWithoutLock: '失鎖仍定點',
  holdWithoutLockHelp: '鬆桿時保持位置。DVL 沒有底鎖時仍定點，不隨流漂移。'
    + '真實模式預設開啟，讓第一次飛行停在原地。',
});

registerFidelityItem({
  id: 'holdWithoutLock',
  descriptionKey: 'holdWithoutLockHelp',
  type: 'toggle',
  defaults: {real: true, assisted: true},
}, STRINGS);

// RC value for the fidelity toggle: 1 holds, 0 is the historical drift.
export function holdWithoutLockValue(fidelity) {
  return fidelity.get('holdWithoutLock') ? 1 : 0;
}
