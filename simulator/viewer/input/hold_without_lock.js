// Training position hold that stays up when the DVL has no bottom lock.
// On in the real preset so a centred first flight does not drift off with the current.
// The server applies it only when an RC packet opts in; omitting the field keeps the old fallback.
import {registerFidelityItem} from '../fidelity.js';
import {localize} from '../i18n/index.js';

const STRINGS = localize('input.hold_without_lock', {
  holdWithoutLock: '無底鎖仍定點',
  holdWithoutLockHelp: '訓練選項。鬆桿後保持位置，DVL 沒有底鎖時也一樣，讓第一次飛行停在原地。'
    + '關閉後，失去底鎖會回到手動並隨流漂移。',
});

export const HOLD_WITHOUT_LOCK = 'holdWithoutLock';

registerFidelityItem({
  id: HOLD_WITHOUT_LOCK,
  descriptionKey: 'holdWithoutLockHelp',
  type: 'toggle',
  defaults: {real: true, assisted: true},
}, STRINGS);
