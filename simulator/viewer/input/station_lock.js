// The preference requests a horizontal hold. Only server telemetry can confirm that it engaged.
import { localize } from '../i18n/core.js';

export const STRINGS = localize('input.station_lock', {
  stationLock: 'DVL 水平定點',
  stationLockHelp: '手動模式下，前進與橫移回中時自動煞停並定點。仍可調整深度與航向。DVL 失鎖時須手動控位。',
  stationStatus: {
    off: 'DVL 定點關閉',
    waiting: '等待 DVL 更新 · 手動控位',
    pilot: '手動推進 · 回中定點',
    holding: 'DVL 定位控制中',
    limited: 'DVL 定點 · 推力不足',
    lost: 'DVL 失鎖 · 已轉手動',
    unsupported: '伺服器不支援 DVL 定點',
    remote: 'SDK 控制中 · 定點停用',
    locked: '解鎖後啟用 DVL 定點',
  },
});

const TONES = {off: 'pending', waiting: 'warn', pilot: 'ok', holding: 'ok', limited: 'warn', lost: 'warn'};

export function stationLockStatus(state, requested) {
  const report = state?.assist;
  const words = STRINGS.stationStatus;
  if (report?.station_lock_supported !== true) {
    return requested ? {status: words.unsupported, tone: 'warn'} : null;
  }
  const actual = report.station_lock;
  if (state.remote_control) return requested ? {status: words.remote, tone: 'pending'} : null;
  if (state.locked) return requested ? {status: words.locked, tone: 'pending'} : null;
  if (!Object.hasOwn(TONES, actual)) return requested ? {status: words.off, tone: 'warn'} : null;
  if (actual === 'off' && !requested) return null;
  return {status: words[actual], tone: TONES[actual]};
}

export function stationMoveHint(state) {
  if (state?.assist?.station_lock_supported !== true || state.remote_control || state.locked) return null;
  const mode = state.assist.station_lock;
  if (mode === 'waiting' || mode === 'lost') return STRINGS.stationStatus[mode];
  if (mode === 'pilot' || mode === 'holding' || mode === 'limited') return STRINGS.stationLockHelp;
  return null;
}
