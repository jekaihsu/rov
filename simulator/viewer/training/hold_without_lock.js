// Training option: hold position when the Doppler velocity log has no bottom lock.
// The real fidelity preset turns it on so a centred first flight stays still.
// Off restores the real vehicle: loss of lock drops assistance to manual thrust.
import {registerFidelityItem} from '../fidelity.js';
import {localize} from '../i18n/index.js';

const STRINGS = localize('training.hold_without_lock', {
  holdWithoutBottomLock: '失鎖仍定點',
  holdWithoutBottomLockHelp: '多普勒速度儀沒有底鎖時仍保持位置，搖桿回中也停在原地，所以第一次飛行不會被流走。'
    + '關閉後與真機相同：沒有底鎖就回到手動，鬆桿會漂。',
});

export const HOLD_WITHOUT_LOCK = 'holdWithoutBottomLock';

function urlFlag(params) {
  if (!params.has(HOLD_WITHOUT_LOCK)) return undefined;
  const value = params.get(HOLD_WITHOUT_LOCK);
  if (value === '1' || value === 'true') return true;
  if (value === '0' || value === 'false') return false;
  return undefined;
}

registerFidelityItem({
  id: HOLD_WITHOUT_LOCK,
  descriptionKey: 'holdWithoutBottomLockHelp',
  type: 'toggle',
  defaults: {real: true, assisted: true},
  urlValue: urlFlag,
}, STRINGS);
