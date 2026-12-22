"""Evidence catalogue for the small motions, the floating hull and the control loops of every vehicle.

Each coefficient is an evidence record (value, level, source), and the tables the physics reads are built from
those records, so a value has one home. None is an X1 measurement; an entry that says 暫定 waits for one.
Readers: unsteady.py (WOBBLE), waterline.py (WATERLINE), stabiliser.py (CONTROL_LOOPS, STICK_YAW_RATE).
Method, literature and the comparison with recorded flights: docs/reference/real-flight.md.
"""
from __future__ import annotations

from dataclasses import dataclass

from .evidence import validate_catalog


def record(value, level, source):
    return {'value': value, 'level': level, 'source': source}


def values(records):
    return {name: item['value'] for name, item in records.items()}


# ── small motions ────────────────────────────────────────────────────────────
@dataclass(frozen=True)
class UnsteadyFit:
    """Wake shedding on the hull and motors that are not quite even."""

    frontal_area: float         # m^2, reference area of the load coefficients
    length: float               # m, height of a shedding cell
    force: tuple                # rms surge, sway and heave load over 1/2 rho U^2 A
    moment: tuple               # rms roll, pitch and yaw moment over 1/2 rho U^2 A L
    strouhal: float
    breadth: float              # spectral width: decay per radian of shedding phase
    wake_lengths: float         # cell heights of travel for the wake to build up; also sets how fast it fades
    mismatch: float             # one-sigma spread of thrust between the motors of one vehicle
    flicker: float              # rms thrust fluctuation over the thrust itself
    flicker_s: float            # its correlation time
    delay_s: float              # sensor to motor driver
    stall: float                # smallest force fraction a motor can hold; below it the propeller stops


_POOL = '公開水池紀錄（Khanmeh 2025，doi 10.1038/s41597-025-06347-0）'
_THESIS = 'Proctor 2014（116 kg 觀測型，含掛架，維多利亞大學論文）'
WOBBLE_SHARED = {
 'strouhal': record(.2, 'published', '鈍體尾流脫落的無因次頻率約 0.2；次臨界圓球 0.195'
                    '（Constantinescu & Squires 2003，doi 10.1023/B:APPL.0000004937.34078.71）'),
 'breadth': record(1., 'estimated', f'暫定。{_POOL}的晃動在 0.25–2.5 Hz 之間沒有單一尖峰，故取寬頻'),
 'wake_lengths': record(4., 'estimated', '暫定。尾流建立所需航程，以脫落單元高度計；停船後以同一長度衰減'),
 'mismatch': record(.02, 'estimated', f'暫定。同一機體各馬達的推力差。{_THESIS}：無轉速控制的推進器在同一指令下'
                    '轉速可差 50 rad/s 以上；此處取保守值'),
 'flicker': record(.007, 'estimated', f'暫定。由{_POOL}直行時的偏航晃動反推的上限；2 % 會使晃動大兩到三倍'),
 'flicker_s': record(.08, 'estimated', '暫定。推力起伏的相關時間，約數個槳葉通過週期'),
 'delay_s': record(.03, 'published', f'{_THESIS}：指令到推進器反應 30–50 ms，取下限。X1 未公開，暫定'),
 'stall': record(.008, 'published', '小型推進器公開推力表（16 V）：最小可維持推力 0.40 N，約滿推力的 0.78 %'),
}
_FRAME_FORCE = '開架機身的鈍體係數，量級取圓球側力 rms 約 0.06（Willmarth & Enlow 1969，JFM 36:417）'
WOBBLE = {
 'x1': {
  'frontal_area': record(.17, 'estimated', '暫定。原廠外形 560×400 mm 的迎風面扣除圓角與開口，約 76 %'),
  'length': record(.35, 'estimated', '暫定。脫落單元高度，約機身高度'),
  'force': record((.01, .02, .02), 'estimated', '假設：外殼較封閉、較流線，取開架機身的三分之一。大小沒有 X1 依據，待靜水直行紀錄'),
  'moment': record((.007, .004, .007), 'estimated', '假設：同上，取開架機身的三分之一。結果是懸停落在原廠宣稱的 ±0.1° 內、'
                   '航行中介於宣稱值與公開海上紀錄之間；待 X1 姿態紀錄'),
  'stall': record(.0025, 'estimated', '假設，約小型推進器門檻的三分之一。若沿用 0.78 %，定深時負責抵消斜向推力的後方兩具會停轉，'
                  '機體在靜水中自行以約 0.07 m/s 倒退，沒有紀錄支持這種行為。待測最小可維持推力'),
 },
 'falcon': {
  'frontal_area': record(.25, 'estimated', '暫定。公開外形 600×500 mm 的迎風面扣除開口'),
  'length': record(.30, 'estimated', '暫定。脫落單元高度，取浮體與框架開口的高度'),
  'force': record((.03, .06, .06), 'estimated', f'暫定。{_FRAME_FORCE}'),
  'moment': record((.022, .012, .021), 'estimated', '暫定。與小型開架機身相同的無因次係數'),
 },
 'bluerov2_heavy': {
  'frontal_area': record(.09, 'published', '公開外形 457×575×254 mm 的迎風面扣除開口'),
  'length': record(.25, 'estimated', f'機身高度 254 mm。由{_POOL}反推的力矩，0.25–1 Hz 與 1–2.5 Hz 之比 1.4–1.6 與此相符'),
  'force': record((.03, .06, .06), 'estimated', f'暫定。{_FRAME_FORCE}'),
  'moment': record((.022, .012, .021), 'estimated', f'由{_POOL}直行 0.64 m/s 的 16 段反推：慣量乘角加速度、加阻尼與回正、'
                   '減馬達力矩（馬達訊號經公開推力表換算）。四分位範圍約為中位數的 0.4–1.7 倍（橫搖）與 0.7–1.3 倍（偏航）'),
 },
}
# A vehicle's own record replaces the shared one.
UNSTEADY_FITS = {model: UnsteadyFit(**values({**WOBBLE_SHARED, **own})) for model, own in WOBBLE.items()}


# ── floating ─────────────────────────────────────────────────────────────────
@dataclass(frozen=True)
class WaterlineFit:
    """Upright box of the hull for flotation, FRD metres about the centre of gravity."""

    length: float
    beam: float
    top: float                  # negative: above the centre of gravity
    bottom: float
    buoyant: float              # thickness of the upper layer that carries most of the displaced volume


_FLOATS = '暫定。浮材集中在上層的厚度；兩層的比例由浮心高度算出，不另外假設'
WATERLINE = {
 'x1': {
  'length': record(.77, 'official', '原廠規格書外形 770×560×400 mm'),
  'beam': record(.56, 'official', '原廠規格書外形 770×560×400 mm'),
  'top': record(-.20, 'estimated', '原廠機高 400 mm 的一半；重心在半高處是假設，待吊掛試驗'),
  'bottom': record(.20, 'estimated', '原廠機高 400 mm 的一半；重心在半高處是假設，待吊掛試驗'),
  'buoyant': record(.12, 'estimated', _FLOATS + '。原廠影片：馬達停止時背部與水面齊平、前後水平'),
 },
 'falcon': {
  'length': record(1.0, 'published', '公開型錄外形 1000×600×500 mm'),
  'beam': record(.60, 'published', '公開型錄外形 1000×600×500 mm'),
  'top': record(-.25, 'estimated', '型錄機高的一半；重心在半高處是假設'),
  'bottom': record(.25, 'estimated', '型錄機高的一半；重心在半高處是假設'),
  'buoyant': record(.15, 'estimated', _FLOATS),
 },
 'bluerov2_heavy': {
  'length': record(.457, 'published', '公開型錄外形 457×575×254 mm'),
  'beam': record(.575, 'published', '公開型錄外形 457×575×254 mm'),
  'top': record(-.127, 'estimated', '型錄機高的一半；重心在半高處是假設'),
  'bottom': record(.127, 'estimated', '型錄機高的一半；重心在半高處是假設'),
  'buoyant': record(.10, 'estimated', _FLOATS),
 },
}
WATERLINE_FITS = {model: WaterlineFit(**values(own)) for model, own in WATERLINE.items()}


# ── control loops ────────────────────────────────────────────────────────────
# Used by every vehicle that flies on its sensors. None is an X1 firmware value.
# The lead on the measured turn rate is not listed: it equals the motor lag of the vehicle. For comparison, the same
# autopilot leads roll and pitch by 27 ms (D / P) and yaw by nothing.
_AUTOPILOT = '開源水下自駕儀預設值（ArduPilot master，2026-12 查閱）'
CONTROL_LOOPS = {
 'outer_ratio': record(3.0, 'estimated',
                       '暫定。外環比內環慢的倍數；內環增益 1/(2T)（magnitude optimum），T 是最後剩下的延遲。'
                       '取 3 時各軸敏感度峰值不超過 1.9，取 2 時會到 2.1 以上。'
                       f'對照：小型觀測型因此為航向每弧度 0.48、每 rad/s 0.12 滿推力；由{_POOL}的馬達訊號反推為 '
                       '0.65–0.80 與 0.06–0.13 滿訊號，橫搖大角度時每弧度 1.3–1.9'),
 'reset_ratio': record(3.0, 'estimated', '暫定。積分比外環慢的倍數，與上一項一起由敏感度峰值決定'),
 'gyro_filter_s': record(.013, 'published',
                         f'{_AUTOPILOT}：陀螺儀低通 20 Hz（8.0 ms）加橫搖、俯仰角速度濾波 30 Hz（5.3 ms）。'
                         '非 X1 韌體值，暫定'),
 'turn_ease_s': record(.17, 'estimated',
                       f'暫定。{_POOL}的 51 次停轉：放桿後多轉的角度除以放桿時角速度，25–40 °/s 時為 0.17 s，'
                       '等於一階響應的時間常數'),
 'turn_accel_deg': record(200.0, 'estimated',
                          '暫定，單位 °/s²。同上：該比值在 50–60 °/s 為 0.20 s、60–90 °/s 為 0.27 s，隨角速度增加，'
                          '故另設加速度上限。開源水下自駕儀的預設是 1100，等於不限'),
 'climb_accel': record(1.0, 'published',
                       f'{_AUTOPILOT}：定深時的垂直加速度 1.0 m/s²（ArduSub/config.h）。非 X1 韌體值，暫定'),
 'thrust_floor': record(0.5, 'estimated',
                        '暫定。推力不夠分時先保姿態與深度，操作員的推力至少留這個比例；分配順序是本專案的選擇'),
 'turn_still_deg': record(2.0, 'estimated',
                          '暫定。放開搖桿後轉速低於此值才鎖定航向，單位 °/s；「先煞停、再鎖定」是本專案的選擇'),
 'climb_still': record(0.03, 'estimated', '暫定。放開升降後垂直速度低於此值才鎖定深度，單位 m/s'),
}
# Turn rate at full yaw stick, in degrees per second.
STICK_YAW_RATE = {
 'x1': record(70.0, 'estimated', '暫定，沿用舊值。X1 滿桿轉速未公開，待滿桿原地旋轉錄影'),
 'falcon': record(70.0, 'estimated', '暫定，沿用舊值'),
 'bluerov2_heavy': record(110.0, 'published', f'{_POOL}：同框架六推進器半桿 52–61 °/s，按線性搖桿外推到滿桿'),
}

for _model in WOBBLE:
    validate_catalog(f'WOBBLE.{_model}', WOBBLE[_model])
    validate_catalog(f'WATERLINE.{_model}', WATERLINE[_model])
validate_catalog('WOBBLE_SHARED', WOBBLE_SHARED)
validate_catalog('CONTROL_LOOPS', CONTROL_LOOPS)
validate_catalog('STICK_YAW_RATE', STICK_YAW_RATE)
