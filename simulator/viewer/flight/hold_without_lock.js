// Training station-keep that does not require Doppler bottom lock.
// The real vehicle's loss-of-lock policy is unpublished; without this option the simulator falls back to
// manual thrust and the vehicle drifts. The option is on in the real preset, which is the default, so a
// first flight stays still. It is also on in the assisted preset. Turn it off to practise the drift.
// It is not marked exceedsReal: that flag rejects a real-preset default that the check treats as beyond
// the real vehicle, and this default is the one a first flight uses.
import {registerFidelityItem} from '../fidelity.js';
import {localize} from '../i18n/index.js';

export const HOLD_WITHOUT_LOCK = 'holdWithoutLock';

const STRINGS = localize('flight.hold_without_lock', {
  holdWithoutLock: '失鎖仍定點',
  holdWithoutLockHelp: 'DVL 失去底鎖時仍保持位置，讓第一次飛行停在原地。關閉後回到手動推力，載具會隨流漂移。',
});

registerFidelityItem({
  id: HOLD_WITHOUT_LOCK,
  labelKey: HOLD_WITHOUT_LOCK,
  descriptionKey: 'holdWithoutLockHelp',
  type: 'toggle',
  defaults: {real: true, assisted: true},
}, STRINGS);
