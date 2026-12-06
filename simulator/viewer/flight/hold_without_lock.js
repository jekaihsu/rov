// Training station-keep that does not require DVL bottom lock.
// The real preset turns it on so a centered vehicle stays put at the start of a flight, and so a
// later loss of bottom lock does not drop the pilot back to manual thrust. Off, that loss drifts
// with the current, which is what a vehicle without a velocity reference actually does.
// The flag is optional RC metadata. It is sent only once state.assist shows the host understands it.
import { registerFidelityItem } from '../fidelity.js';
import { localize } from '../i18n/index.js';

export const HOLD_WITHOUT_LOCK = 'holdWithoutLock';

const STRINGS = localize('flight.hold_without_lock', {
  holdWithoutLock: '無底鎖仍定點',
  holdWithoutLockHelp: '訓練選項。第一次推桿前會停在原地；DVL 失去底鎖時仍保持位置。'
    + '關閉後，失去底鎖會回到手動並隨流漂移。',
});

registerFidelityItem({
  id: HOLD_WITHOUT_LOCK,
  descriptionKey: 'holdWithoutLockHelp',
  type: 'toggle',
  defaults: { real: true, assisted: true },
}, STRINGS);
