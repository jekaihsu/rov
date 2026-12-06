// Training option: keep the vehicle in place when the DVL has no bottom lock.
// The real preset is the default real-vehicle mode. The option is on there (and in assisted)
// so a first flight stays still. Turning it off restores the real-vehicle fallback:
// loss of bottom lock returns to manual thrust and the current can carry the vehicle.
// It is not marked as exceeding the real vehicle: the real preset itself includes the hold,
// and an exam that forces that preset must not be voided for it.
import { registerFidelityItem } from '../fidelity.js';
import { localize } from '../i18n/index.js';

export const HOLD_WITHOUT_LOCK = 'holdWithoutLock';

const STRINGS = localize('training.hold_without_lock', {
  holdWithoutLock: '無底鎖仍定點',
  holdWithoutLockHelp: '訓練選項：DVL 沒有底鎖時仍保持位置，第一次飛行停在原處。'
    + '關閉後與真機相同，失鎖就回到手動推力。',
});

function fromUrl(params) {
  if (!params.has('holdWithoutLock')) return undefined;
  const value = params.get('holdWithoutLock');
  if (value === '1' || value === 'true') return true;
  if (value === '0' || value === 'false') return false;
  return undefined;
}

registerFidelityItem({
  id: HOLD_WITHOUT_LOCK,
  labelKey: HOLD_WITHOUT_LOCK,
  descriptionKey: 'holdWithoutLockHelp',
  type: 'toggle',
  defaults: { real: true, assisted: true },
  urlValue: fromUrl,
}, STRINGS);
