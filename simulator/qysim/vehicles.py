"""Vehicle catalogue. FRD metres about CG.

X1 hydrodynamics are provisional. The heavy catalogue entry uses the published
coefficients in ``model_o.py``. The remaining entry is still an engineering
estimate. These models are visual reconstructions, not certified digital twins.
"""
from dataclasses import asdict, dataclass, replace

import math

from .model_o import (
    ADDED_INERTIA, COMBINED_INERTIA, MEASURED_RATE, MEASURED_SPEED, MOTOR_TAU, NET_BUOYANCY_N, NOMINAL_FORWARD_N,
)

def shaft_time_constant(force_tau):
    """Match the original bollard-force 63.2% step time with T proportional to n²."""
    return -force_tau / math.log1p(-math.sqrt(-math.expm1(-1.0)))


def thrust_rise_time(shaft_tau):
    """Time for a bollard thrust step to reach 63.2 %, the inverse of ``shaft_time_constant``."""
    return -shaft_tau * math.log1p(-math.sqrt(-math.expm1(-1.0)))


# Keys are the VehicleParams fields this entry overrides. Every value is traced in the calibration note.
MODEL_O_ASSIST_GAIN = 3.0  # Reference-filter stiffness scale at full acceleration fraction.
MODEL_O_PARAMS = {
    "mass": 13.5,
    "net_buoyancy": NET_BUOYANCY_N,
    "gm": 0.01,
    "added_mass": (6.36, 7.12, 18.68),
    "inertia": COMBINED_INERTIA,
    "thruster_max": NOMINAL_FORWARD_N,
    "motor_tau": shaft_time_constant(MOTOR_TAU),
    "vmax": MEASURED_SPEED,
    "wmax": MEASURED_RATE,
    "linear_drag": (13.7, 0.0, 33.0, 0.0, 0.8, 0.0),
    "quadratic_drag": (141.0, 217.0, 190.0, 1.19, 0.47, 1.5),
}

# Level is "published": the number is taken from a public paper or the public bollard sheet,
# including values that paper itself marks as CAD or an empirical estimate.
MODEL_O_SOURCES = {
    "mass": "von Benzon 2022 Table A1，實驗，13.5 kg。DOI 10.3390/jmse10121898",
    "displaced_volume": "同表，實驗排水量 0.0134 m³。淨浮力改以本模擬器海水密度 1025 kg/m³、g=9.81 計算",
    "gm": "同表，CAD 浮心 (0, 0, −0.01) m，重心在原點，故 GM 0.01 m",
    "added_mass": "同表，Eidsvik／DNV 經驗式。平移不確定度 10–20%，旋轉 30–100%（第 4.3 節）",
    "inertia": "剛體慣量 CAD (0.26, 0.23, 0.37) 加附加慣量 (0.189, 0.135, 0.222)，模擬器的慣性欄是兩者之和",
    "linear_drag": "同表，水池開迴路實驗：(13.7, 0, 33, 0, 0.8, 0)",
    "quadratic_drag": "同表，水池開迴路實驗：(141, 217, 190, 1.19, 0.47, 1.5)",
    "thruster_max": "2019 公開繫樁表 16 V、1900 µs 正向推力，已換算為牛頓（g=9.81）",
    "motor_tau": "Eq. 19 轉移函數的實極點，推力時間常數約 0.076 s；由 T ∝ n² 換算相同 63.2% 推力上升時間的轉速極點",
    "vmax": "Table 4 實測 0.72／0.63／0.71 m/s（85 N、85 N、120 N）。16 V 滿推會更高，輔助速度上限用此實測",
    "wmax": "Table 4 的 5.2／4.9／3.6。表頭印 m/s，與力矩單位不合，依 rad/s 採用",
    "thrust_curve": "2019 公開繫樁表，PWM 1100–1900 µs，電壓 10–20 V，線性內插。死區已在資料裡",
}




# The maker's X1 data sheet (linked from the product page, dated 2026-03-17). These are claims without a test
# condition or tolerance. They outrank reseller listings and our estimates; none is a measurement.
_SHEET = '官方規格書（2026-03-17）。廠商宣稱，未附測試條件，非實測'
X1_SHEET = {
 'thrust_ahead_kgf': {'value': 30.0, 'level': 'official', 'source': _SHEET},
 'thrust_astern_kgf': {'value': 24.0, 'level': 'official', 'source': _SHEET},
 'thrust_lateral_kgf': {'value': 15.0, 'level': 'official', 'source': _SHEET},
 'thrust_vertical_kgf': {'value': 21.0, 'level': 'official', 'source': _SHEET},
 'speed_ahead_kn': {'value': 4.5, 'level': 'official', 'source': _SHEET},
 'speed_astern_kn': {'value': 3.5, 'level': 'official', 'source': _SHEET},
 'speed_lateral_kn': {'value': 2.5, 'level': 'official', 'source': _SHEET},
 'speed_vertical_kn': {'value': 1.5, 'level': 'official', 'source': _SHEET},
 'current_hold_kn': {'value': 4.0, 'level': 'official', 'source': _SHEET + '；前進方向'},
 'subsea_power_w': {'value': 1800.0, 'level': 'official', 'source': _SHEET + '；水下端最大總功率，含燈與電子負載'},
 'topside_power_w': {'value': 2200.0, 'level': 'official', 'source': _SHEET + '；岸端最大功率'},
 'cable_voltage_v': {'value': (700.0, 800.0), 'level': 'official', 'source': _SHEET + '；水下端直流輸入範圍'},
}
_KNOT = 0.514444

# Canonical provisional X1 values and evidence levels; no measured data yet.
X1_PARAMETERS = {'mass': {'value': 30.0, 'level': 'official', 'source': 'real-rov-research.md: X1 官方 ≤30 kg（此處取上限）'},
 'net_buoyancy': {'value': 2.943,
                  'level': 'estimated',
                  'source': '暫定工程估算；非 X1 實測，見 real-rov-research.md 對齊清單'},
 'gm': {'value': 0.12, 'level': 'estimated',
        'source': '暫定：縱向槳在重心下 68 mm，全速來流使抵消俯仰的向量槳不平衡，殘矩約 1 N·m；'
                  '0.12 m 讓 4.5 kn 配平俯仰小於 3°。待濕重與回復力矩實測'},
 'added_mass': {'value': (15.0, 15.0, 15.0),
                'level': 'estimated',
                'source': '暫定三軸同值。先前 (15, 25, 30) 的勢流 Munk 力矩在 4.5 kn 約 80 N·m/rad，'
                          '大於暫定復原力矩，開迴路俯仰發散並卷入偏航；開架分離流未支持該細長體各向異性。待脈衝實測'},
 'inertia': {'value': (1.1, 1.6, 1.8),
             'level': 'estimated',
             'source': '暫定工程估算；非 X1 實測，見 real-rov-research.md 對齊清單'},
 'thruster_max': {'value': 148.0,
                  'level': 'estimated',
                  'source': '暫定：兩具縱向推進器各約 148 N，合計對應官方前進 30 kgf。向量推進器較小，比例見 hydro.rating。'
                            '非 X1 實測'},
 'motor_tau': {'value': shaft_time_constant(.08), 'level': 'estimated',
               'source': '暫定：沿用原繫樁推力上升時間 0.08 s，以 T ∝ n² 換算槳軸時間常數；待同步記錄轉速／推力'},
 'vmax': {'value': (2.314998, 1.28611, 0.771666),
          'level': 'reseller',
          'source': 'real-rov-research.md: 經銷商分軸速度；官方規格書（2026-03-17）三軸同值'},
 'wmax': {'value': (math.radians(84.5), math.radians(63.5), math.radians(90.0)),
          'level': 'estimated',
          'source': '暫定：機身轉動阻尼沿用先前估算（約 20／48／24 N·m·s²）。向量推進器推力減半後，'
                    '同一阻尼對應的橫滾、俯仰最大角速度由 120／90 降為 84.5／63.5 °/s。非 X1 實測'},
 'quadratic_drag': {'value': None,
                    'level': 'estimated',
                    'source': '暫定工程估算；非 X1 實測，見 real-rov-research.md 對齊清單'},
 'reverse_ratio': {'value': 1.0,
                   'level': 'estimated',
                   'source': '暫定中性值。此欄削弱「負指令」；X1 的縱向推進器負指令才是前進，官方後退 24 kgf 因此改由 '
                             'hydro.reach 限制後退推力。各推進器正反推差異待 x1-measurement-checklist.md 實測'},
 'thrust_asymmetry': {'value': True,
                      'level': 'estimated',
                      'source': '暫定工程估算；非 X1 實測，見 real-rov-research.md 對齊清單'},
 'linear_drag': {'value': (8.0, 12.0, 15.0, 1.0, 1.0, 1.0),
                 'level': 'estimated',
                 'source': '暫定工程估算；非 X1 實測，見 real-rov-research.md 對齊清單'},
 'thrusters': {'value': (('T1 PORT_FRONT', (0.25, -0.193, 0.032), (0.32, -0.54, -0.78)),
                         ('T2 STBD_FRONT', (0.25, 0.193, 0.032), (0.32, 0.54, -0.78)),
                         ('T3 PORT_AFT', (-0.251, -0.171, -0.035), (-0.28, -0.48, 0.83)),
                         ('T4 STBD_AFT', (-0.251, 0.171, -0.035), (-0.28, 0.48, 0.83)),
                         ('T5 PORT_LONG', (-0.061, -0.205, 0.068), (-1.0, 0.0, 0.0)),
                         ('T6 STBD_LONG', (-0.061, 0.205, 0.068), (-1.0, 0.0, 0.0))),
               'level': 'estimated',
               'source': 'Blender 重建／工程假設，非實測；見 real-rov-research.md 幾何缺口'},
 'hull_centres': {'value': ((-0.25, 0.0, 0.0), (0.0, 0.0, 0.0), (0.25, 0.0, 0.0)),
                  'level': 'estimated',
                  'source': 'Blender 重建／工程假設，非實測；見 real-rov-research.md 幾何缺口'},
 'hull_radius': {'value': 0.22,
                 'level': 'estimated',
                 'source': 'Blender 重建／工程假設，非實測；見 real-rov-research.md 幾何缺口'},
 'gland_body': {'value': (0.02, 0.0, -0.20),
                'level': 'estimated',
                'source': '暫定：由廠商影片（水槽與外海布放）目測，承力夾在甲板中線、車身長度中點，'
                          '纜線在車身中心上方約 0.20 m 離開。讀圖誤差約 ±0.02 m，非 X1 實測'},
 'camera_body': {'value': (0.39, 0.0, -0.03),
                 'level': 'estimated',
                 'source': 'Blender 重建／工程假設，非實測；見 real-rov-research.md 幾何缺口'},
 'lamp_body': {'value': ((0.36, -0.12, 0.02), (0.36, 0.12, 0.02)),
               'level': 'estimated',
               'source': 'Blender 重建／工程假設，非實測；見 real-rov-research.md 幾何缺口'},
 'arm_mount_body': {'value': (0.27, 0.0, 0.16),
                    'level': 'estimated',
                    'source': 'Blender 重建／工程假設，非實測；見 real-rov-research.md 幾何缺口'},
 'hull_extra': {'value': (),
                'level': 'estimated',
                'source': 'Blender 重建／工程假設，非實測；見 real-rov-research.md 幾何缺口'},
 'capabilities': {'value': ('surge', 'sway', 'heave', 'roll', 'pitch', 'yaw'),
                  'level': 'estimated',
                  'source': 'Blender 重建／工程假設，非實測；見 real-rov-research.md 幾何缺口'}}


# Provisional X1 tether and reel values. Every entry names its evidence level and source; none is an
# X1 measurement (docs/reference/x1-measurement-checklist.md). Research notes cited here live in
# research_notes/臍帶纜物理與收放文獻/ (TP = tether_properties.md, CD = cable_dynamics_models.md,
# SH = shipboard_handling.md, SC = simulators_and_current_model.md).
_NUMERIC = '數值求解設定，非物理量；見 tether_solver.py'
X1_TETHER_PARAMETERS = {
 'segments': {'value': 40, 'level': 'estimated', 'source': '初始分段數；' + _NUMERIC},
 'max_segments': {'value': 64, 'level': 'estimated', 'source': '放纜後的分段上限，超過時合併纜盤側分段；' + _NUMERIC},
 'fine_segments': {'value': 8, 'level': 'estimated', 'source': 'ROV 端保持原長、不合併的分段數；' + _NUMERIC},
 'min_segment_m': {'value': 0.5, 'level': 'estimated', 'source': '初始分段最短長度；' + _NUMERIC},
 'contact_sample_m': {'value': 0.35, 'level': 'estimated',
                      'source': '長分段接觸取樣間距，小於最細斜撐直徑（0.4 m）避免穿樁；' + _NUMERIC},
 'diameter': {'value': 0.0095, 'level': 'reseller',
              'source': 'real-rov-research.md: 經銷商頁 350 m × 9.5 mm × 300 kgf。X1 實纜暫定，非實測'},
 'density': {'value': 1000.0, 'level': 'estimated',
             'source': 'tether-parameters.md：公開「中性」多指淡水中性、海水微浮。X1 浮力等級未公開，暫定'},
 'added_mass_normal': {'value': 1.0, 'level': 'published',
                       'source': 'tether-parameters.md：圓柱位勢流法向 Ca=1、切向 0（Palm & Eskilsson 2020）。非 X1 實測'},
 'ea': {'value': 1.2e5, 'level': 'estimated',
        'source': 'tether-parameters.md：300 kgf ÷ 芳綸紗斷裂應變 2.4% ≈ 1.2e5 N。含結構伸長會更軟。X1 暫定'},
 'damping_ratio': {'value': 1.0, 'level': 'estimated',
                   'source': 'CD §2/§6: MoorDyn troubleshooting 建議分段阻尼接近臨界 ζ≈1，BA = ζ(L/N)√(EA·w)'},
 'cd_normal': {'value': 1.25, 'level': 'published',
               'source': 'tether-parameters.md：Buckham 2003 小型纜擬合 1.25（d·l）。光滑圓柱約 1.2；渦振可到 2–3。非 X1 實測'},
 'cd_tangent': {'value': 0.02, 'level': 'published',
                'source': 'tether-parameters.md：Driscoll 1999、Palm & Eskilsson 2020，d·l 定義下 0.02（濕面積約 0.0064）。非 X1 實測'},
 'max_length': {'value': 350.0, 'level': 'reseller',
                'source': 'real-rov-research.md: 經銷商頁 350 m × 9.5 mm × 300 kgf。X1 實纜暫定，非實測'},
 'breaking_n': {'value': 2943.0, 'level': 'reseller',
                'source': 'real-rov-research.md: 經銷商頁 350 m × 9.5 mm × 300 kgf。X1 實纜暫定，非實測'},
 'termination_ratio': {'value': 136.0 / 450.0, 'level': 'estimated',
                       'source': 'TP §2: VideoRay 應力釋放 136 kg ÷ 纜 450 kg；X1 接頭強度未公開'},
 'working_load_ratio': {'value': 0.5, 'level': 'estimated',
                        'source': 'TP §2: VideoRay「工作負載不得超過斷裂強度一半」；Fathom 為 23%'},
 'float_area': {'value': 0.0, 'level': 'estimated', 'source': '暫定：均布浮套每米增加的排水體積，預設裸纜 (m²)'},
 'float_density': {'value': 300.0, 'level': 'estimated', 'source': '暫定：浮套材料模型假設 (kg/m³)，待量測'},
 'ei': {'value': 0.03, 'level': 'estimated',
        'source': '暫定：公開纜線按直徑四次方換算到 9.5 mm 為 0.016–0.11 N·m²（Buckham 2003 的 13.6 mm 纜 0.124 換算得 0.030，'
                  'Zand 2009 的 14 mm 纜 0.54 換算得 0.11）；7.6 mm 纜的水池紀錄支持 0.01–0.07；待 X1 三點彎曲試驗'},
 'set_radius_m': {'value': 1.0, 'level': 'estimated',
                  'source': '暫定：纜盤留下的彎曲半徑，決定鬆弛段開始抵抗壓縮的快慢。Zand 2009 表 B-2：0.5 m 跨距的 14 mm 纜'
                            '彎到約 0.3 m 半徑後，卸載仍留 35 mm 撓度，約合 1 m 半徑；待 X1 纜平放量測'},
 'bend_damping_ratio': {'value': 0.15, 'level': 'estimated',
                        'source': '暫定：由 Zand 2009 表 B-2 自行換算：14 mm 纜加載做功 375 mJ、卸載只還 100 mJ，等效阻尼比 0.12–0.18；'
                                  '待 X1 三點彎曲試驗的卸載段'},
 'deck_drag_n': {'value': 1.0, 'level': 'estimated',
                 'source': '暫定：甲板平放段的滑動阻力；待 X1 導纜路線拉力量測'},
 'reel_drum_mass_kg': {'value': 5.0, 'level': 'estimated',
                       'source': 'SH §1：無公開纜盤慣量；空盤等效線慣量假設，捲上纜線另以 ρA×未放出長度計'},
 'reel_free_drag_n': {'value': 20.0, 'level': 'estimated', 'source': 'SH §1 Gaps：無公開纜盤阻力；自由轉動軸承與滑環阻力假設'},
 'reel_brake_hold_n': {'value': 1471.5, 'level': 'estimated',
                       'source': 'SH §2/§3：Imenco 離合器防過拉；取纜線工作負載，煞住的纜盤在纜線過載前打滑'},
 'reel_feed_rate': {'value': 0.5, 'level': 'estimated', 'source': 'SH §5：手放纜速率無公開值；VideoRay「慢慢放」'},
 'reel_feed_force_n': {'value': 50.0, 'level': 'estimated', 'source': 'SH §5：助手手拉纜力假設'},
 'reel_haul_rate': {'value': 0.42, 'level': 'reseller',
                    'source': 'SH §1: QYSEA 電動纜盤（W6）300 m／12 min 慢檔 ≈ 0.42 m/s（快檔 0.63）；非 X1 纜盤'},
 'reel_pull_cap_n': {'value': 300.0, 'level': 'estimated',
                     'source': 'SH §3: 收纜拉力須低於纜線強度（IMCA SF 13/14、Imenco 150 kgf 先例）；低於接頭強度'},
 'reel_servo_tau': {'value': 0.3, 'level': 'estimated', 'source': '收放纜速度響應時間常數假設'},
 'auto_setpoint_n': {'value': 20.0, 'level': 'estimated',
                     'source': 'TP §4: Zand 模擬傳統纜線管理保持水面張力約 20 N'},
 'auto_deadband_n': {'value': 10.0, 'level': 'estimated', 'source': 'SH §3 推論的恆張力控制器（綜合，非廠商演算法）'},
 'auto_gain': {'value': 0.05, 'level': 'estimated', 'source': 'SH §3 推論的恆張力控制器（綜合，非廠商演算法）：放纜速率 = 增益 × 超出張力'},
 'auto_slack_rate': {'value': 0.15, 'level': 'estimated', 'source': 'SH §3 推論：鬆弛時慢速收纜'},
 'stall_speed': {'value': 0.02, 'level': 'estimated', 'source': 'SH §1: Deep Trekker PoweredReel stalled 旗標；門檻假設'},
 'stall_time': {'value': 1.5, 'level': 'estimated', 'source': 'SH §1: Deep Trekker PoweredReel stalled 旗標；門檻假設'},
 'gj': {'value': 0.1, 'level': 'estimated',
        'source': 'CD §2 / TP §2: Buckham 19 mm 纜 GJ 0.11、Zand 14 mm 纜 0.5 N·m² 按 d⁴ 縮至 9.5 mm ≈ 0.1'},
 'node_radius': {'value': 0.03, 'level': 'estimated', 'source': '接觸半徑；' + _NUMERIC},
 'mu_static': {'value': 0.6, 'level': 'estimated', 'source': 'CD §5: 無 ROV 纜摩擦實測；沿用舊值 0.6'},
 'mu_kinetic': {'value': 0.45, 'level': 'estimated', 'source': 'CD §5: 靜/動摩擦比假設（MoorDyn StatDynFricScale 概念）'},
 'stribeck_v': {'value': 0.05, 'level': 'estimated', 'source': '靜摩擦衰減速度假設'},
 'friction_regular_v': {'value': 0.01, 'level': 'estimated',
                        'source': 'CD §5: Palm & Eskilsson 2020 eq. 16 tanh 正則化 Coulomb；門檻速度未公開'},
 'chafe_limit_j': {'value': 20000.0, 'level': 'estimated',
                   'source': 'TP §5: IMCA SF 02/23 纜線磨斷；無公開磨耗量，僅供訓練顯示'},
 'chafe_failure': {'value': False, 'level': 'estimated', 'source': '磨耗不致斷纜（無資料），只回報磨耗比例'},
 'snag_hook_tension_n': {'value': 3.0, 'level': 'estimated',
                         'source': 'tether_snag.py：訓練用假設（暫定）。以 1 m/s 拖著鬆纜擦過網箱時，觸網處的平穩拉力為 3–5 N；'
                                   '原值 8 N 只有舊求解器的瞬間假峰值達得到，見 tether-improvement.md'},
 'snag_hook_speed': {'value': 0.05, 'level': 'estimated', 'source': 'tether_snag.py：訓練用假設'},
 'snag_hook_angle_deg': {'value': 25.0, 'level': 'estimated', 'source': 'tether_snag.py：訓練用假設'},
 'snag_release_angle_deg': {'value': 10.0, 'level': 'estimated', 'source': 'tether_snag.py：訓練用假設'},
 'snag_release_s': {'value': 0.5, 'level': 'estimated', 'source': 'tether_snag.py：訓練用假設'},
 'snag_tighten_fraction': {'value': 0.4, 'level': 'estimated',
                           'source': 'operations_tether_sonar.md §7 B：拉扯使卡纏收緊；比例為假設'},
 'snag_tighten_rate': {'value': 0.3, 'level': 'estimated', 'source': 'tether_snag.py：訓練用假設'},
 'snag_tighten_max': {'value': 3.0, 'level': 'estimated', 'source': 'tether_snag.py：訓練用假設'},
 'snag_pin_stiffness': {'value': 3000.0, 'level': 'estimated', 'source': '卡點約束彈簧；' + _NUMERIC},
 'snag_pin_damping': {'value': 30.0, 'level': 'estimated', 'source': '卡點約束阻尼；' + _NUMERIC},
 'snag_cooldown_s': {'value': 3.0, 'level': 'estimated', 'source': 'tether_snag.py：訓練用假設'},
 'end_segment_m': {'value': 0.25, 'level': 'estimated',
                   'source': 'ROV 端第一段的長度；鬆纜都在這裡動。收斂比較見 tether-improvement.md；' + _NUMERIC},
 'hull_segment_rad': {'value': 0.7, 'level': 'estimated',
                      'source': '纜線靠在自己機身上時，每段最多跨過機身圓角的弧度；段長一致，承力夾的拉力才符合絞盤公式；' + _NUMERIC},
 'hull_shelter_m': {'value': 0.17, 'level': 'estimated',
                    'source': '暫定：貼著機身的水跟著機身走，纜線離機身這麼遠才受到完整水流；取機身圓角半徑，無實測'},
 'mesh_growth': {'value': 0.2, 'level': 'estimated',
                 'source': '分段長度隨離 ROV 距離的增加率（每米）；收斂比較見 tether-improvement.md；' + _NUMERIC},
 'mesh_segments': {'value': 48, 'level': 'estimated', 'source': '漸變網格的基本分段數；' + _NUMERIC},
 'mesh_max_segments': {'value': 72, 'level': 'estimated',
                       'source': '含接觸點與急彎加密後的分段上限；' + _NUMERIC},
 'contact_segment_m': {'value': 0.15, 'level': 'estimated',
                       'source': '繞過障礙處可加節點的最短間距，約為樁徑 1 m 的 0.3 rad；' + _NUMERIC},
 'strum_even': {'value': 0.5, 'level': 'estimated',
                'source': '暫定：流速沿纜一致時的弦振均方根振幅 ÷ 直徑。Vandiver 潮流實驗（非 X1 實測）阻力係數 2.4–3.2，'
                          '見 tether-improvement.md'},
 'strum_uneven': {'value': 0.055, 'level': 'estimated',
                  'source': '暫定：流速沿纜不一致時，產生相同阻力的等效振幅 ÷ 直徑。由 Kim、Vandiver、Holler 1985 '
                            '長纜阻力係數約 1.5 對靜止圓柱 1.2 反算；非 X1 實測'},
 'strum_even_shear': {'value': 0.2, 'level': 'estimated',
                      'source': '暫定：兩倍的沿纜流速標準差 ÷ 最大流速，低於一半視為一致、高於一倍半視為不一致。'
                                'Vandiver 報告流速差約 20%（相當於 0.12）仍見鎖定，紊流 10–20%（0.2–0.4）則不鎖定；非 X1 實測'},
 'strum_taut_low': {'value': 5.0, 'level': 'estimated',
                    'source': '暫定：橫波速 ÷ 橫向流速，低於此值視為鬆纜，不加弦振阻力。鬆纜阻尼約大十倍（Ramberg、Griffin 1977）'},
 'strum_taut_high': {'value': 20.0, 'level': 'estimated', 'source': '暫定：同上，高於此值視為繃緊；無公開門檻'},
 'strum_cycles': {'value': 10.0, 'level': 'estimated', 'source': '暫定：弦振建立與消退約需的渦脫週期數；無公開值'},
 'substeps': {'value': 10, 'level': 'estimated', 'source': _NUMERIC},
 'contact_cache_m': {'value': 0.01, 'level': 'estimated', 'source': _NUMERIC},
 'accelerated': {'value': True, 'level': 'estimated', 'source': _NUMERIC}}

# 暫定工程估算。Added-fluid principal axes parallel FRD; vertical offset is half
# the nominal CB elevation for estimated hulls. Added rotary inertia is allocated
# from the existing wet inertia (one quarter), or Table A1 for the published hull.
@dataclass(frozen=True)
class HydroFit:
    added_centre_z: float
    rotary_added: tuple
    diameter: float       # estimated duct bore [m] from reconstructed frame scale
    rated_rps: float      # assumed unloaded operating point [rev/s]
    kt_slope: float       # fractional bollard loss per unit positive advance ratio
    hull_loss: float      # estimated blocked fraction of disk thrust
    wake_loss: float      # additional fraction for unit coincident downstream disk
    dry_depth_d: float = -.5   # hub half a diameter above the surface: even the lowest blade is dry
    wet_depth_d: float = 1.    # assumed immersion for ventilation-free operation, in diameters
    rating: tuple | None = None        # full thrust of each thruster over ``thruster_max``; None: all equal
    bore: tuple | None = None          # propeller diameter of each thruster over ``diameter``; None: all equal
    reach: tuple | None = None         # (lowest, highest) force fraction each thruster settles at; None: ±1
    astern_speed: float | None = None  # published top speed astern [m/s]; None: same drag both ways
    oblique: float = 1.                # quadratic drag of an axis goes with 0: its own speed, 1: the whole speed
    munk: float = 0.                   # share of the potential-flow Munk moment a hull with separated flow develops
    drag_height: tuple | None = None   # z of the line on which (surge, sway) drag acts [m]; None: through the CG
    rotary_drag: tuple | None = None   # quadratic (roll, pitch, yaw) drag [N m s^2]; None: fitted to ``wmax``
    coast: tuple | None = None         # propeller slowed only by (water: time to half speed [s], friction: torque
                                       # over full-speed water torque); None: the driver brakes it
    reaction: tuple | None = None      # propeller torque of each thruster over (bollard thrust x diameter), signed
                                       # about its axis; None: the propellers turn in pairs that cancel


HYDRO_FITS = {
    "x1": HydroFit(-.015, (.275, .4, .45), .11, 65., .30, .015, .12,
                   rating=(.5, .5, .5, .5, 1., 1.),
                   bore=(.775, .775, .775, .775, 1., 1.),
                   reach=((-1., 1.),) * 4 + ((-1., .8),) * 2,
                   astern_speed=X1_SHEET["speed_astern_kn"]["value"] * _KNOT),
    "falcon": HydroFit(-.0475, (1., 1.75, 2.), .14, 50., .30, .015, .12,
                       drag_height=(.069, .069), rotary_drag=(34., 20., 26.), coast=(.09, .008),
                       reaction=(0., 0., 0., 0., .12)),
    # Table A1 uses coincident principal axes. Published in-water coefficients
    # already include installation effects; allow only residual losses on this fit.
    "bluerov2_heavy": HydroFit(0., ADDED_INERTIA, .076, 65., .08, .002, .03),
}

# All catalogue fit values for X1 are provisional; evidence inventory export reads
# the actual HydroFit so corrections need only be made in one place.
X1_HYDRO_SOURCES = {
    "added_centre_z": "暫定：流體慣性中心取 CG 上方半個 GM",
    "rotary_added": "暫定：原有效轉動慣量的四分之一歸於附加慣量",
    "diameter": "暫定：縱向推進器的槳徑，依重建導管外形估算，m（官方影片可見約 105–115 mm）",
    "rated_rps": "暫定：縱向推進器設計工作點轉速假設，rev/s，待光學轉速計校正；向量推進器依相同推力係數換算",
    "kt_slope": "暫定：以線性開水域近似，一單位前進比損失三成靜推力",
    "hull_loss": "暫定：機身裝機遮蔽造成的靜推力損失比例",
    "wake_loss": "暫定：同軸近距離雙槳損失比例上界，再依軸距與橫距衰減",
    "dry_depth_d": "暫定：槳心高於水面半個槳徑時全槳離水",
    "wet_depth_d": "暫定：槳心在水面下一個槳徑時吸氣消失",
    "oblique": "由公開水池紀錄反推，非 X1 實測：同框架小型載具斜向移動時，二次阻力跟著合成速率而不是各軸自己的速率。"
               "可在 0 到 1 之間自由擬合時得 0.97；沒參與擬合的資料中，最斜的一成片段橫移誤差少 26 %（95 % 區間 19–32 %）。"
               "單軸運動不受影響",
    "munk": "暫定：開架機身後方水流分離，勢流的 Munk 俯仰力矩不成立。公開水池紀錄七段迴歸得 −2.3（−3.4 到 −1.4）1/m²，"
            "勢流要 +33.8。X1 三軸附加質量目前取同值，此項對它沒有作用",
    "rating": "推論：官方側視圖（±5 %）可見縱向推進器較大，馬達筒徑約 1.4 倍、導管約 1.3 倍；向量取縱向的 0.5 倍"
              "是為了同時符合官方前進 30、橫移 15、垂直 21 kgf，六具等大做不到。待單具繫樁推力",
    "bore": "官方側視圖量得向量導管外徑約 118 mm、縱向約 153 mm（±5 %），槳徑比假設相同；"
            "轉速與馬達延遲依此以同一系列螺旋槳換算",
    "reach": "官方後退 24 kgf／前進 30 kgf＝0.8，記為縱向推進器正指令（後退）的推力上限；向量推進器正反差異未公布",
    "astern_speed": "官方後退 3.5 kn。後退推力與極速反推的二次阻力約為前進的 1.35 倍，待拖曳或滑行試驗",
}

# The two entries above that restate the maker's sheet. All others are estimates.
X1_HYDRO_OFFICIAL = ("reach", "astern_speed")

X1_THRUSTERS = X1_PARAMETERS["thrusters"]["value"]


# Hull and shaft values of the larger vehicle that go beyond an estimate from its frame. They come from the one
# published identification of its class: Proctor 2014 (University of Victoria), 116 kg with a sled underneath.
FALCON_HYDRO_SOURCES = {
    "drag_height": "同級公開值換算：Proctor 2014 表 3.1、3.12 的前進阻力作用線在推進器軸線上方 6 mm，照此取在推力線上方；"
                   "橫移作用線受其掛架影響不能沿用，暫設與前進相同",
    "rotary_drag": "同級公開值換算：Proctor 2014 表 3.12 橫搖 101.6、俯仰 59.9、偏航 76.9 N·m·s²，"
                   "依排水體積比 (60/116)^(5/3) 縮小，暫定",
    "coast": "同級公開值換算：Proctor 2014 圖 3.3，無轉速控制的推進器由 100 % 降到 0 約 1 s，靠水阻與摩擦減速；"
             "此組使轉速 0.4 s 剩兩成、1.5 s 停止，摩擦取最小可維持推力的比例，暫定",
    "reaction": "Proctor 2014 第 3.3.4 節：槳的反作用力矩以垂直推進器使機體偏航最明顯，但未給數值。0.12 由滿推力所需軸功率估算"
                "（約 0.10–0.2），旋向是假設；四具水平推進器假設成對抵消。暫定",
}

# Trim inputs. Every value is provisional: none is an X1 measurement. The published vehicle
# (mass, net_buoyancy, gm) is the seawater baseline with the camera and lamps already inside it.
# Optional tools, foam and lead are added on top of that baseline. See trim.py.
_TRIM = '暫定。非 X1 實測；見 x1-measurement-checklist.md 配平項'
X1_TRIM_PARAMETERS = {
 'rho_ref': {'value': 1025.0, 'level': 'estimated',
             'source': '暫定。既有模型 RHO（physics.py）；表層海水常用 1025 kg/m³。net_buoyancy 定義在此密度'},
 'rho_fresh': {'value': 997.0, 'level': 'estimated',
               'source': '暫定。sensors.WATER_DENSITY 淡水；純水約 25°C 為 997 kg/m³。非現場水樣'},
 'foam_density': {'value': 200.0, 'level': 'estimated',
                  'source': _TRIM + '。閉孔浮力塊遠輕於水，取 200 kg/m³ 作量級'},
 'lead_density': {'value': 11340.0, 'level': 'estimated',
                  'source': '鉛的標準密度。配重塊體積很小，只修正浮心；不是 X1 配重的實測'},
 'foam_pos': {'value': (0.0, 0.0, -0.16), 'level': 'estimated',
              'source': _TRIM + '。車頂中線，FRD 公尺，相對基準重心'},
 'lead_pos': {'value': (-0.12, 0.0, 0.14), 'level': 'estimated',
              'source': _TRIM + '。龍骨、略偏後；左右由求解放到重的另一側'},
 'gripper_mass': {'value': 0.8, 'level': 'estimated', 'source': _TRIM + '。小型夾爪量級，約 1 kg 以內'},
 'gripper_volume': {'value': 0.00012, 'level': 'estimated', 'source': _TRIM + '。金屬夾爪排水量遠小於質量'},
 'gripper_pos': {'value': X1_PARAMETERS['arm_mount_body']['value'], 'level': 'estimated',
                 'source': '暫定。與 arm_mount_body 相同，Blender 重建，非實測'},
 'camera_mass': {'value': 0.45, 'level': 'estimated', 'source': _TRIM + '。加裝相機，不含已在基準質量裡的機上相機'},
 'camera_volume': {'value': 0.00018, 'level': 'estimated', 'source': _TRIM + '。加裝相機排水量假設'},
 'camera_pos': {'value': X1_PARAMETERS['camera_body']['value'], 'level': 'estimated',
                'source': '暫定。與 camera_body 相同，Blender 重建，非實測'},
 'lamp_mass': {'value': 0.35, 'level': 'estimated', 'source': _TRIM + '。加裝燈，不含已在基準質量裡的兩盞燈'},
 'lamp_volume': {'value': 0.00008, 'level': 'estimated', 'source': _TRIM + '。加裝燈排水量假設'},
 'lamp_pos': {'value': X1_PARAMETERS['lamp_body']['value'][1], 'level': 'estimated',
              'source': '暫定。與 lamp_body 右舷燈相同，Blender 重建，非實測'}}

def vectored(length, width):
    return tuple((f"T{i+1} HORIZONTAL", (x*length, y*width, 0.),
                  (.70710678, -x*y*.70710678, 0.))
                 for i, (x, y) in enumerate(((1, -1), (1, 1), (-1, -1), (-1, 1))))


@dataclass(frozen=True)
class VehicleDefinition:
    id: str
    name: str
    model: str
    params: dict
    thrusters: tuple
    hull_centres: tuple
    hull_radius: float
    gland_body: tuple
    camera_body: tuple
    lamp_body: tuple
    arm_mount_body: tuple
    capabilities: tuple = ("surge", "sway", "heave", "roll", "pitch", "yaw")
    hull_extra: tuple = ()

    @property
    def hull_spheres(self):
        return tuple((c, self.hull_radius) for c in self.hull_centres) + self.hull_extra

    def public(self):
        value = asdict(self)
        value["thrusters"] = [{"name": n, "pos": list(p), "axis": list(a)} for n, p, a in self.thrusters]
        value["estimated"] = True
        return value


X1_PHYSICS_KEYS = ('mass',
 'net_buoyancy',
 'gm',
 'added_mass',
 'inertia',
 'thruster_max',
 'motor_tau',
 'vmax',
 'wmax',
 'quadratic_drag',
 'reverse_ratio',
 'thrust_asymmetry',
 'linear_drag')


VEHICLE_DEFINITIONS = {
    "x1": VehicleDefinition(
        "x1", "X1", "models/rov.glb",
        params={key: item["value"] for key, item in X1_PARAMETERS.items()
                if key in X1_PHYSICS_KEYS},
        **{key: item["value"] for key, item in X1_PARAMETERS.items()
           if key not in X1_PHYSICS_KEYS}),
    "bluerov2_heavy": VehicleDefinition("bluerov2_heavy", "BlueROV2 Heavy", "models/bluerov2_heavy.glb",
        dict(MODEL_O_PARAMS),
        vectored(.18, .20) + tuple((f"T{i+5} VERTICAL", (x*.13, y*.24, -.11), (0., 0., -1.))
                                  for i, (x, y) in enumerate(((1, -1), (1, 1), (-1, -1), (-1, 1)))),
        ((-.17, 0., 0.), (.17, 0., 0.)), .24,
        (-.20, 0., -.15), (.245, 0., -.015), ((.24, -.18, -.09), (.24, .18, -.09)), (.18, 0., .15)),
    "falcon": VehicleDefinition("falcon", "Falcon", "models/falcon.glb",
        dict(mass=60., net_buoyancy=5., gm=.095, added_mass=(30., 45., 55.),
             inertia=(4., 7., 8.), thruster_max=110., motor_tau=shaft_time_constant(.18),
             vmax=(1.5, 1., .6), wmax=(.5, .5, .8), linear_drag=(18., 28., 35., 3., 4., 4.)),
        tuple((f"T{i+1} HORIZONTAL", (x*.29, y*.16, .075), (.86, -x*y*.51, 0.))
              for i, (x,y) in enumerate(((1,-1),(1,1),(-1,-1),(-1,1))))
        + (("T5 VERTICAL", (0., 0., .02), (0., 0., -1.)),),
        ((-.32, 0., 0.), (0., 0., 0.), (.32, 0., 0.)), .30,
        (-.25, 0., -.27), (.485, 0., -.175), ((.418, -.225, .025), (.418, .225, .025)), (.30, -.12, .40),
        ("surge", "sway", "heave", "yaw"),
        (((-.25, 0., .33), .17), ((.25, 0., .33), .17))),
}


def get_vehicle_definition(model_id="x1"):
    try:
        return VEHICLE_DEFINITIONS[model_id]
    except KeyError:
        raise ValueError(f"Unknown vehicle model: {model_id}") from None


def vehicle_catalogue():
    return [definition.public() for definition in VEHICLE_DEFINITIONS.values()]


# Offline reference profile, deliberately excluded from the operator catalogue.
# Source: von Benzon 2022 Appendix A (see docs/rov-dynamics-research.md).
# Motor axis signs are paired, unlike the visually reoriented legacy geometry.
# Must stay a distinct object: only the catalogue instance uses the published PWM map.
_heavy = VEHICLE_DEFINITIONS["bluerov2_heavy"]
BENCHMARK_HEAVY = replace(
    _heavy,
    params=dict(mass=13.5, net_buoyancy=-.982, gm=.01,
                added_mass=(6.36, 7.12, 18.68), inertia=(.449, .365, .592),
                thruster_max=5.25 * 9.81, reverse_ratio=4.1 / 5.25, motor_tau=.076,
                linear_drag=(13.7, 0., 33., 0., .8, 0.),
                quadratic_drag=(141., 217., 190., 1.19, .47, 1.5)),
    thrusters=tuple((name, pos, tuple(c * (-1 if i % 2 else 1) for c in axis))
                    for i, (name, pos, axis) in enumerate(_heavy.thrusters)),
)

from .evidence import validate_catalog

validate_catalog('X1_SHEET', X1_SHEET)
validate_catalog('X1_PARAMETERS', X1_PARAMETERS)
validate_catalog('X1_TETHER_PARAMETERS', X1_TETHER_PARAMETERS)
