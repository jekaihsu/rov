"""Regenerate the evidence inventory from canonical vehicle definitions."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'simulator'))
from qysim.motion_fits import CONTROL_LOOPS, STICK_YAW_RATE, WATERLINE, WOBBLE, WOBBLE_SHARED
from qysim.vehicles import (HYDRO_FITS, X1_HYDRO_OFFICIAL, X1_HYDRO_SOURCES, X1_PARAMETERS, X1_SHEET,
                            X1_TETHER_PARAMETERS, X1_TRIM_PARAMETERS)


def main():
    lines = ['# X1 暫定參數', '',
             '唯一數值來源：`simulator/qysim/vehicles.py` 的 `X1_PARAMETERS`、`X1_SHEET`、`X1_TETHER_PARAMETERS`、'
             '`X1_TRIM_PARAMETERS`、`HYDRO_FITS`，以及 `simulator/qysim/motion_fits.py`。',
             '實測後只改該表，再執行 `python docs/reference/export_x1_parameters.py`。',
             '目前沒有 measured。official 是廠商宣稱，reseller 是單一經銷商，'
             'published 是公開文獻採為模型預設（不是 X1 實測），estimated 是假設。',
             '`sheet.*` 是原廠規格書的宣稱值（原單位），阻力與推力分配由它反推。',
             '`trim.*` 全部是暫定值，不是 X1 實測。',
             '`wobble.*`（小幅晃動）、`waterline.*`（浮在水面）、`loops.*`（姿態與深度迴路）見 `real-flight.md`。', '',
             '| 參數 | 值（SI） | 等級 | 依據 |', '|---|---|---|---|']
    tables = {**X1_PARAMETERS,
              **{f'sheet.{key}': item for key, item in X1_SHEET.items()},
              **{f'tether.{key}': item for key, item in X1_TETHER_PARAMETERS.items()},
              **{f'trim.{key}': item for key, item in X1_TRIM_PARAMETERS.items()},
              **{f'wobble.{key}': item for key, item in {**WOBBLE_SHARED, **WOBBLE['x1']}.items()},
              **{f'waterline.{key}': item for key, item in WATERLINE['x1'].items()},
              **{f'loops.{key}': item for key, item in CONTROL_LOOPS.items()},
              'loops.stick_yaw_rate_deg': STICK_YAW_RATE['x1']}
    for key, item in tables.items():
        lines.append(f'| {key} | `{item["value"]}` | {item["level"]} | {item["source"]} |')
    for key, source in X1_HYDRO_SOURCES.items():
        value = getattr(HYDRO_FITS['x1'], key)
        level = 'official' if key in X1_HYDRO_OFFICIAL else 'estimated'
        lines.append(f'| hydro.{key} | `{value}` | {level} | {source} |')
    Path(__file__).with_name('x1-parameters.md').write_text('\n'.join(lines) + '\n')


if __name__ == '__main__':
    main()
