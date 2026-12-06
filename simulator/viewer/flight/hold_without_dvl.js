// Training station-keep that still holds when the DVL has no bottom lock.
// The real-vehicle preset turns it on so a first flight stays put. The server
// honours it only when an RC packet includes hold_without_dvl; omitting the
// field keeps the old behaviour and the vehicle drifts without a lock.
import {registerFidelityItem, getFidelity} from '../fidelity.js';
import {localize} from '../i18n/index.js';

export const HOLD_WITHOUT_DVL = 'holdWithoutDvl';

const STRINGS = localize('flight.hold_without_dvl', {
  holdWithoutDvl: '無底鎖仍定點',
  holdWithoutDvlHelp: 'DVL 失去底鎖時仍保持位置，鬆桿後停在原地。真實模式預設開啟，'
    + '第一次飛行不會被流走；關閉後失去底鎖會回到手動並隨流漂移。',
});

registerFidelityItem({
  id: HOLD_WITHOUT_DVL,
  labelKey: HOLD_WITHOUT_DVL,
  descriptionKey: 'holdWithoutDvlHelp',
  type: 'toggle',
  defaults: {real: true, assisted: true},
}, STRINGS);

// Capability is advertised by telemetry, the same gate as assist and profile.
export function holdWithoutDvlField(state) {
  const assist = state?.assist;
  if (!assist || typeof assist !== 'object' || Array.isArray(assist)) return {};
  if (getFidelity().get(HOLD_WITHOUT_DVL) !== true) return {};
  return {hold_without_dvl: 1};
}
