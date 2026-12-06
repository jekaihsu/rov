// Training hold for a first flight. The real preset turns it on so the vehicle stays put
// before the pilot flies, and position keeping continues when the Doppler log has no bottom lock.
// Off, loss of bottom lock falls back to manual thrust and the vehicle drifts.
import {getFidelity, registerFidelityItem} from '../fidelity.js';
import {localize} from '../i18n/index.js';

const STRINGS = localize('training.hold_without_lock', {
  holdWithoutLock: '無底鎖仍定點',
  holdWithoutLockHelp: '訓練選項。解鎖後、移動前會停在原地；DVL 沒有底鎖時也保持位置。關閉後，失去底鎖會隨流漂移。',
});

export const HOLD_WITHOUT_LOCK = 'holdWithoutLock';

registerFidelityItem({
  id: HOLD_WITHOUT_LOCK,
  descriptionKey: 'holdWithoutLockHelp',
  type: 'toggle',
  defaults: {real: true, assisted: true},
}, STRINGS);

// Send the flag only once the server has advertised flight assistance. A number is ignored by older hosts.
export function holdWithoutLockField(state, fidelity = getFidelity()) {
  const assist = state?.assist;
  if (!assist || typeof assist !== 'object' || Array.isArray(assist)) return {};
  return {hold_without_dvl: fidelity?.get(HOLD_WITHOUT_LOCK) ? 1 : 0};
}
