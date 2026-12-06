// Training hold: keep station when the Doppler velocity log has no bottom lock.
// The real preset turns this on so a first flight stays still. A real vehicle drifts
// once bottom lock is gone; turning the item off restores that. The viewer sends
// hold_without_dvl only after state.assist advertises the key (input/actions.js).
import {registerFidelityItem} from '../fidelity.js';
import {localize} from '../i18n/index.js';

const STRINGS = localize('assist.hold_without_dvl', {
  holdWithoutDvl: '無底鎖仍定點',
  holdWithoutDvlHelp: '訓練選項：DVL 沒有底鎖時，鬆桿仍保持位置。真機會隨流漂移。真實模式預設開啟，讓第一次飛行停在原地。',
});

export const HOLD_WITHOUT_DVL = 'holdWithoutDvl';

function isOn(value) {
  return value === true;
}

registerFidelityItem({
  id: HOLD_WITHOUT_DVL,
  descriptionKey: 'holdWithoutDvlHelp',
  type: 'toggle',
  defaults: {real: true, assisted: true},
  exceedsReal: true,
  exceeds: isOn,
  permitRealDefault: true,
}, STRINGS);
