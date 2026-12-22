# X1 暫定參數

唯一數值來源：`simulator/qysim/vehicles.py` 的 `X1_PARAMETERS`、`X1_SHEET`、`X1_TETHER_PARAMETERS`、`X1_TRIM_PARAMETERS`、`HYDRO_FITS`，以及 `simulator/qysim/motion_fits.py`。
實測後只改該表，再執行 `python docs/reference/export_x1_parameters.py`。
目前沒有 measured。official 是廠商宣稱，reseller 是單一經銷商，published 是公開文獻採為模型預設（不是 X1 實測），estimated 是假設。
`sheet.*` 是原廠規格書的宣稱值（原單位），阻力與推力分配由它反推。
`trim.*` 全部是暫定值，不是 X1 實測。
`wobble.*`（小幅晃動）、`waterline.*`（浮在水面）、`loops.*`（姿態與深度迴路）見 `real-flight.md`。

| 參數 | 值（SI） | 等級 | 依據 |
|---|---|---|---|
| mass | `30.0` | official | real-rov-research.md: X1 官方 ≤30 kg（此處取上限） |
| net_buoyancy | `2.943` | estimated | 暫定工程估算；非 X1 實測，見 real-rov-research.md 對齊清單 |
| gm | `0.12` | estimated | 暫定：縱向槳在重心下 68 mm，全速來流使抵消俯仰的向量槳不平衡，殘矩約 1 N·m；0.12 m 讓 4.5 kn 配平俯仰小於 3°。待濕重與回復力矩實測 |
| added_mass | `(15.0, 15.0, 15.0)` | estimated | 暫定三軸同值。先前 (15, 25, 30) 的勢流 Munk 力矩在 4.5 kn 約 80 N·m/rad，大於暫定復原力矩，開迴路俯仰發散並卷入偏航；開架分離流未支持該細長體各向異性。待脈衝實測 |
| inertia | `(1.1, 1.6, 1.8)` | estimated | 暫定工程估算；非 X1 實測，見 real-rov-research.md 對齊清單 |
| thruster_max | `148.0` | estimated | 暫定：兩具縱向推進器各約 148 N，合計對應官方前進 30 kgf。向量推進器較小，比例見 hydro.rating。非 X1 實測 |
| motor_tau | `0.05047196008277468` | estimated | 暫定：沿用原繫樁推力上升時間 0.08 s，以 T ∝ n² 換算槳軸時間常數；待同步記錄轉速／推力 |
| vmax | `(2.314998, 1.28611, 0.771666)` | reseller | real-rov-research.md: 經銷商分軸速度；官方規格書（2026-03-17）三軸同值 |
| wmax | `(1.4748032179352084, 1.1082840750163994, 1.5707963267948966)` | estimated | 暫定：機身轉動阻尼沿用先前估算（約 20／48／24 N·m·s²）。向量推進器推力減半後，同一阻尼對應的橫滾、俯仰最大角速度由 120／90 降為 84.5／63.5 °/s。非 X1 實測 |
| quadratic_drag | `None` | estimated | 暫定工程估算；非 X1 實測，見 real-rov-research.md 對齊清單 |
| reverse_ratio | `1.0` | estimated | 暫定中性值。此欄削弱「負指令」；X1 的縱向推進器負指令才是前進，官方後退 24 kgf 因此改由 hydro.reach 限制後退推力。各推進器正反推差異待 x1-measurement-checklist.md 實測 |
| thrust_asymmetry | `True` | estimated | 暫定工程估算；非 X1 實測，見 real-rov-research.md 對齊清單 |
| linear_drag | `(8.0, 12.0, 15.0, 1.0, 1.0, 1.0)` | estimated | 暫定工程估算；非 X1 實測，見 real-rov-research.md 對齊清單 |
| thrusters | `(('T1 PORT_FRONT', (0.25, -0.193, 0.032), (0.32, -0.54, -0.78)), ('T2 STBD_FRONT', (0.25, 0.193, 0.032), (0.32, 0.54, -0.78)), ('T3 PORT_AFT', (-0.251, -0.171, -0.035), (-0.28, -0.48, 0.83)), ('T4 STBD_AFT', (-0.251, 0.171, -0.035), (-0.28, 0.48, 0.83)), ('T5 PORT_LONG', (-0.061, -0.205, 0.068), (-1.0, 0.0, 0.0)), ('T6 STBD_LONG', (-0.061, 0.205, 0.068), (-1.0, 0.0, 0.0)))` | estimated | Blender 重建／工程假設，非實測；見 real-rov-research.md 幾何缺口 |
| hull_centres | `((-0.25, 0.0, 0.0), (0.0, 0.0, 0.0), (0.25, 0.0, 0.0))` | estimated | Blender 重建／工程假設，非實測；見 real-rov-research.md 幾何缺口 |
| hull_radius | `0.22` | estimated | Blender 重建／工程假設，非實測；見 real-rov-research.md 幾何缺口 |
| gland_body | `(0.02, 0.0, -0.2)` | estimated | 暫定：由廠商影片（水槽與外海布放）目測，承力夾在甲板中線、車身長度中點，纜線在車身中心上方約 0.20 m 離開。讀圖誤差約 ±0.02 m，非 X1 實測 |
| camera_body | `(0.39, 0.0, -0.03)` | estimated | Blender 重建／工程假設，非實測；見 real-rov-research.md 幾何缺口 |
| lamp_body | `((0.36, -0.12, 0.02), (0.36, 0.12, 0.02))` | estimated | Blender 重建／工程假設，非實測；見 real-rov-research.md 幾何缺口 |
| arm_mount_body | `(0.27, 0.0, 0.16)` | estimated | Blender 重建／工程假設，非實測；見 real-rov-research.md 幾何缺口 |
| hull_extra | `()` | estimated | Blender 重建／工程假設，非實測；見 real-rov-research.md 幾何缺口 |
| capabilities | `('surge', 'sway', 'heave', 'roll', 'pitch', 'yaw')` | estimated | Blender 重建／工程假設，非實測；見 real-rov-research.md 幾何缺口 |
| sheet.thrust_ahead_kgf | `30.0` | official | 官方規格書（2026-03-17）。廠商宣稱，未附測試條件，非實測 |
| sheet.thrust_astern_kgf | `24.0` | official | 官方規格書（2026-03-17）。廠商宣稱，未附測試條件，非實測 |
| sheet.thrust_lateral_kgf | `15.0` | official | 官方規格書（2026-03-17）。廠商宣稱，未附測試條件，非實測 |
| sheet.thrust_vertical_kgf | `21.0` | official | 官方規格書（2026-03-17）。廠商宣稱，未附測試條件，非實測 |
| sheet.speed_ahead_kn | `4.5` | official | 官方規格書（2026-03-17）。廠商宣稱，未附測試條件，非實測 |
| sheet.speed_astern_kn | `3.5` | official | 官方規格書（2026-03-17）。廠商宣稱，未附測試條件，非實測 |
| sheet.speed_lateral_kn | `2.5` | official | 官方規格書（2026-03-17）。廠商宣稱，未附測試條件，非實測 |
| sheet.speed_vertical_kn | `1.5` | official | 官方規格書（2026-03-17）。廠商宣稱，未附測試條件，非實測 |
| sheet.current_hold_kn | `4.0` | official | 官方規格書（2026-03-17）。廠商宣稱，未附測試條件，非實測；前進方向 |
| sheet.subsea_power_w | `1800.0` | official | 官方規格書（2026-03-17）。廠商宣稱，未附測試條件，非實測；水下端最大總功率，含燈與電子負載 |
| sheet.topside_power_w | `2200.0` | official | 官方規格書（2026-03-17）。廠商宣稱，未附測試條件，非實測；岸端最大功率 |
| sheet.cable_voltage_v | `(700.0, 800.0)` | official | 官方規格書（2026-03-17）。廠商宣稱，未附測試條件，非實測；水下端直流輸入範圍 |
| tether.segments | `40` | estimated | 初始分段數；數值求解設定，非物理量；見 tether_solver.py |
| tether.max_segments | `64` | estimated | 放纜後的分段上限，超過時合併纜盤側分段；數值求解設定，非物理量；見 tether_solver.py |
| tether.fine_segments | `8` | estimated | ROV 端保持原長、不合併的分段數；數值求解設定，非物理量；見 tether_solver.py |
| tether.min_segment_m | `0.5` | estimated | 初始分段最短長度；數值求解設定，非物理量；見 tether_solver.py |
| tether.contact_sample_m | `0.35` | estimated | 長分段接觸取樣間距，小於最細斜撐直徑（0.4 m）避免穿樁；數值求解設定，非物理量；見 tether_solver.py |
| tether.diameter | `0.0095` | reseller | real-rov-research.md: 經銷商頁 350 m × 9.5 mm × 300 kgf。X1 實纜暫定，非實測 |
| tether.density | `1000.0` | estimated | tether-parameters.md：公開「中性」多指淡水中性、海水微浮。X1 浮力等級未公開，暫定 |
| tether.added_mass_normal | `1.0` | published | tether-parameters.md：圓柱位勢流法向 Ca=1、切向 0（Palm & Eskilsson 2020）。非 X1 實測 |
| tether.ea | `120000.0` | estimated | tether-parameters.md：300 kgf ÷ 芳綸紗斷裂應變 2.4% ≈ 1.2e5 N。含結構伸長會更軟。X1 暫定 |
| tether.damping_ratio | `1.0` | estimated | CD §2/§6: MoorDyn troubleshooting 建議分段阻尼接近臨界 ζ≈1，BA = ζ(L/N)√(EA·w) |
| tether.cd_normal | `1.25` | published | tether-parameters.md：Buckham 2003 小型纜擬合 1.25（d·l）。光滑圓柱約 1.2；渦振可到 2–3。非 X1 實測 |
| tether.cd_tangent | `0.02` | published | tether-parameters.md：Driscoll 1999、Palm & Eskilsson 2020，d·l 定義下 0.02（濕面積約 0.0064）。非 X1 實測 |
| tether.max_length | `350.0` | reseller | real-rov-research.md: 經銷商頁 350 m × 9.5 mm × 300 kgf。X1 實纜暫定，非實測 |
| tether.breaking_n | `2943.0` | reseller | real-rov-research.md: 經銷商頁 350 m × 9.5 mm × 300 kgf。X1 實纜暫定，非實測 |
| tether.termination_ratio | `0.3022222222222222` | estimated | TP §2: VideoRay 應力釋放 136 kg ÷ 纜 450 kg；X1 接頭強度未公開 |
| tether.working_load_ratio | `0.5` | estimated | TP §2: VideoRay「工作負載不得超過斷裂強度一半」；Fathom 為 23% |
| tether.float_area | `0.0` | estimated | 暫定：均布浮套每米增加的排水體積，預設裸纜 (m²) |
| tether.float_density | `300.0` | estimated | 暫定：浮套材料模型假設 (kg/m³)，待量測 |
| tether.ei | `0.03` | estimated | 暫定：公開纜線按直徑四次方換算到 9.5 mm 為 0.016–0.11 N·m²（Buckham 2003 的 13.6 mm 纜 0.124 換算得 0.030，Zand 2009 的 14 mm 纜 0.54 換算得 0.11）；7.6 mm 纜的水池紀錄支持 0.01–0.07；待 X1 三點彎曲試驗 |
| tether.set_radius_m | `1.0` | estimated | 暫定：纜盤留下的彎曲半徑，決定鬆弛段開始抵抗壓縮的快慢。Zand 2009 表 B-2：0.5 m 跨距的 14 mm 纜彎到約 0.3 m 半徑後，卸載仍留 35 mm 撓度，約合 1 m 半徑；待 X1 纜平放量測 |
| tether.bend_damping_ratio | `0.15` | estimated | 暫定：由 Zand 2009 表 B-2 自行換算：14 mm 纜加載做功 375 mJ、卸載只還 100 mJ，等效阻尼比 0.12–0.18；待 X1 三點彎曲試驗的卸載段 |
| tether.deck_drag_n | `1.0` | estimated | 暫定：甲板平放段的滑動阻力；待 X1 導纜路線拉力量測 |
| tether.reel_drum_mass_kg | `5.0` | estimated | SH §1：無公開纜盤慣量；空盤等效線慣量假設，捲上纜線另以 ρA×未放出長度計 |
| tether.reel_free_drag_n | `20.0` | estimated | SH §1 Gaps：無公開纜盤阻力；自由轉動軸承與滑環阻力假設 |
| tether.reel_brake_hold_n | `1471.5` | estimated | SH §2/§3：Imenco 離合器防過拉；取纜線工作負載，煞住的纜盤在纜線過載前打滑 |
| tether.reel_feed_rate | `0.5` | estimated | SH §5：手放纜速率無公開值；VideoRay「慢慢放」 |
| tether.reel_feed_force_n | `50.0` | estimated | SH §5：助手手拉纜力假設 |
| tether.reel_haul_rate | `0.42` | reseller | SH §1: QYSEA 電動纜盤（W6）300 m／12 min 慢檔 ≈ 0.42 m/s（快檔 0.63）；非 X1 纜盤 |
| tether.reel_pull_cap_n | `300.0` | estimated | SH §3: 收纜拉力須低於纜線強度（IMCA SF 13/14、Imenco 150 kgf 先例）；低於接頭強度 |
| tether.reel_servo_tau | `0.3` | estimated | 收放纜速度響應時間常數假設 |
| tether.auto_setpoint_n | `20.0` | estimated | TP §4: Zand 模擬傳統纜線管理保持水面張力約 20 N |
| tether.auto_deadband_n | `10.0` | estimated | SH §3 推論的恆張力控制器（綜合，非廠商演算法） |
| tether.auto_gain | `0.05` | estimated | SH §3 推論的恆張力控制器（綜合，非廠商演算法）：放纜速率 = 增益 × 超出張力 |
| tether.auto_slack_rate | `0.15` | estimated | SH §3 推論：鬆弛時慢速收纜 |
| tether.stall_speed | `0.02` | estimated | SH §1: Deep Trekker PoweredReel stalled 旗標；門檻假設 |
| tether.stall_time | `1.5` | estimated | SH §1: Deep Trekker PoweredReel stalled 旗標；門檻假設 |
| tether.gj | `0.1` | estimated | CD §2 / TP §2: Buckham 19 mm 纜 GJ 0.11、Zand 14 mm 纜 0.5 N·m² 按 d⁴ 縮至 9.5 mm ≈ 0.1 |
| tether.node_radius | `0.03` | estimated | 接觸半徑；數值求解設定，非物理量；見 tether_solver.py |
| tether.mu_static | `0.6` | estimated | CD §5: 無 ROV 纜摩擦實測；沿用舊值 0.6 |
| tether.mu_kinetic | `0.45` | estimated | CD §5: 靜/動摩擦比假設（MoorDyn StatDynFricScale 概念） |
| tether.stribeck_v | `0.05` | estimated | 靜摩擦衰減速度假設 |
| tether.friction_regular_v | `0.01` | estimated | CD §5: Palm & Eskilsson 2020 eq. 16 tanh 正則化 Coulomb；門檻速度未公開 |
| tether.chafe_limit_j | `20000.0` | estimated | TP §5: IMCA SF 02/23 纜線磨斷；無公開磨耗量，僅供訓練顯示 |
| tether.chafe_failure | `False` | estimated | 磨耗不致斷纜（無資料），只回報磨耗比例 |
| tether.snag_hook_tension_n | `3.0` | estimated | tether_snag.py：訓練用假設（暫定）。以 1 m/s 拖著鬆纜擦過網箱時，觸網處的平穩拉力為 3–5 N；原值 8 N 只有舊求解器的瞬間假峰值達得到，見 tether-improvement.md |
| tether.snag_hook_speed | `0.05` | estimated | tether_snag.py：訓練用假設 |
| tether.snag_hook_angle_deg | `25.0` | estimated | tether_snag.py：訓練用假設 |
| tether.snag_release_angle_deg | `10.0` | estimated | tether_snag.py：訓練用假設 |
| tether.snag_release_s | `0.5` | estimated | tether_snag.py：訓練用假設 |
| tether.snag_tighten_fraction | `0.4` | estimated | operations_tether_sonar.md §7 B：拉扯使卡纏收緊；比例為假設 |
| tether.snag_tighten_rate | `0.3` | estimated | tether_snag.py：訓練用假設 |
| tether.snag_tighten_max | `3.0` | estimated | tether_snag.py：訓練用假設 |
| tether.snag_pin_stiffness | `3000.0` | estimated | 卡點約束彈簧；數值求解設定，非物理量；見 tether_solver.py |
| tether.snag_pin_damping | `30.0` | estimated | 卡點約束阻尼；數值求解設定，非物理量；見 tether_solver.py |
| tether.snag_cooldown_s | `3.0` | estimated | tether_snag.py：訓練用假設 |
| tether.end_segment_m | `0.25` | estimated | ROV 端第一段的長度；鬆纜都在這裡動。收斂比較見 tether-improvement.md；數值求解設定，非物理量；見 tether_solver.py |
| tether.hull_segment_rad | `0.7` | estimated | 纜線靠在自己機身上時，每段最多跨過機身圓角的弧度；段長一致，承力夾的拉力才符合絞盤公式；數值求解設定，非物理量；見 tether_solver.py |
| tether.hull_shelter_m | `0.17` | estimated | 暫定：貼著機身的水跟著機身走，纜線離機身這麼遠才受到完整水流；取機身圓角半徑，無實測 |
| tether.mesh_growth | `0.2` | estimated | 分段長度隨離 ROV 距離的增加率（每米）；收斂比較見 tether-improvement.md；數值求解設定，非物理量；見 tether_solver.py |
| tether.mesh_segments | `48` | estimated | 漸變網格的基本分段數；數值求解設定，非物理量；見 tether_solver.py |
| tether.mesh_max_segments | `72` | estimated | 含接觸點與急彎加密後的分段上限；數值求解設定，非物理量；見 tether_solver.py |
| tether.contact_segment_m | `0.15` | estimated | 繞過障礙處可加節點的最短間距，約為樁徑 1 m 的 0.3 rad；數值求解設定，非物理量；見 tether_solver.py |
| tether.strum_even | `0.5` | estimated | 暫定：流速沿纜一致時的弦振均方根振幅 ÷ 直徑。Vandiver 潮流實驗（非 X1 實測）阻力係數 2.4–3.2，見 tether-improvement.md |
| tether.strum_uneven | `0.055` | estimated | 暫定：流速沿纜不一致時，產生相同阻力的等效振幅 ÷ 直徑。由 Kim、Vandiver、Holler 1985 長纜阻力係數約 1.5 對靜止圓柱 1.2 反算；非 X1 實測 |
| tether.strum_even_shear | `0.2` | estimated | 暫定：兩倍的沿纜流速標準差 ÷ 最大流速，低於一半視為一致、高於一倍半視為不一致。Vandiver 報告流速差約 20%（相當於 0.12）仍見鎖定，紊流 10–20%（0.2–0.4）則不鎖定；非 X1 實測 |
| tether.strum_taut_low | `5.0` | estimated | 暫定：橫波速 ÷ 橫向流速，低於此值視為鬆纜，不加弦振阻力。鬆纜阻尼約大十倍（Ramberg、Griffin 1977） |
| tether.strum_taut_high | `20.0` | estimated | 暫定：同上，高於此值視為繃緊；無公開門檻 |
| tether.strum_cycles | `10.0` | estimated | 暫定：弦振建立與消退約需的渦脫週期數；無公開值 |
| tether.substeps | `10` | estimated | 數值求解設定，非物理量；見 tether_solver.py |
| tether.contact_cache_m | `0.01` | estimated | 數值求解設定，非物理量；見 tether_solver.py |
| tether.accelerated | `True` | estimated | 數值求解設定，非物理量；見 tether_solver.py |
| trim.rho_ref | `1025.0` | estimated | 暫定。既有模型 RHO（physics.py）；表層海水常用 1025 kg/m³。net_buoyancy 定義在此密度 |
| trim.rho_fresh | `997.0` | estimated | 暫定。sensors.WATER_DENSITY 淡水；純水約 25°C 為 997 kg/m³。非現場水樣 |
| trim.foam_density | `200.0` | estimated | 暫定。非 X1 實測；見 x1-measurement-checklist.md 配平項。閉孔浮力塊遠輕於水，取 200 kg/m³ 作量級 |
| trim.lead_density | `11340.0` | estimated | 鉛的標準密度。配重塊體積很小，只修正浮心；不是 X1 配重的實測 |
| trim.foam_pos | `(0.0, 0.0, -0.16)` | estimated | 暫定。非 X1 實測；見 x1-measurement-checklist.md 配平項。車頂中線，FRD 公尺，相對基準重心 |
| trim.lead_pos | `(-0.12, 0.0, 0.14)` | estimated | 暫定。非 X1 實測；見 x1-measurement-checklist.md 配平項。龍骨、略偏後；左右由求解放到重的另一側 |
| trim.gripper_mass | `0.8` | estimated | 暫定。非 X1 實測；見 x1-measurement-checklist.md 配平項。小型夾爪量級，約 1 kg 以內 |
| trim.gripper_volume | `0.00012` | estimated | 暫定。非 X1 實測；見 x1-measurement-checklist.md 配平項。金屬夾爪排水量遠小於質量 |
| trim.gripper_pos | `(0.27, 0.0, 0.16)` | estimated | 暫定。與 arm_mount_body 相同，Blender 重建，非實測 |
| trim.camera_mass | `0.45` | estimated | 暫定。非 X1 實測；見 x1-measurement-checklist.md 配平項。加裝相機，不含已在基準質量裡的機上相機 |
| trim.camera_volume | `0.00018` | estimated | 暫定。非 X1 實測；見 x1-measurement-checklist.md 配平項。加裝相機排水量假設 |
| trim.camera_pos | `(0.39, 0.0, -0.03)` | estimated | 暫定。與 camera_body 相同，Blender 重建，非實測 |
| trim.lamp_mass | `0.35` | estimated | 暫定。非 X1 實測；見 x1-measurement-checklist.md 配平項。加裝燈，不含已在基準質量裡的兩盞燈 |
| trim.lamp_volume | `8e-05` | estimated | 暫定。非 X1 實測；見 x1-measurement-checklist.md 配平項。加裝燈排水量假設 |
| trim.lamp_pos | `(0.36, 0.12, 0.02)` | estimated | 暫定。與 lamp_body 右舷燈相同，Blender 重建，非實測 |
| wobble.strouhal | `0.2` | published | 鈍體尾流脫落的無因次頻率約 0.2；次臨界圓球 0.195（Constantinescu & Squires 2003，doi 10.1023/B:APPL.0000004937.34078.71） |
| wobble.breadth | `1.0` | estimated | 暫定。公開水池紀錄（Khanmeh 2025，doi 10.1038/s41597-025-06347-0）的晃動在 0.25–2.5 Hz 之間沒有單一尖峰，故取寬頻 |
| wobble.wake_lengths | `4.0` | estimated | 暫定。尾流建立所需航程，以脫落單元高度計；停船後以同一長度衰減 |
| wobble.mismatch | `0.02` | estimated | 暫定。同一機體各馬達的推力差。Proctor 2014（116 kg 觀測型，含掛架，維多利亞大學論文）：無轉速控制的推進器在同一指令下轉速可差 50 rad/s 以上；此處取保守值 |
| wobble.flicker | `0.007` | estimated | 暫定。由公開水池紀錄（Khanmeh 2025，doi 10.1038/s41597-025-06347-0）直行時的偏航晃動反推的上限；2 % 會使晃動大兩到三倍 |
| wobble.flicker_s | `0.08` | estimated | 暫定。推力起伏的相關時間，約數個槳葉通過週期 |
| wobble.delay_s | `0.03` | published | Proctor 2014（116 kg 觀測型，含掛架，維多利亞大學論文）：指令到推進器反應 30–50 ms，取下限。X1 未公開，暫定 |
| wobble.stall | `0.0025` | estimated | 假設，約小型推進器門檻的三分之一。若沿用 0.78 %，定深時負責抵消斜向推力的後方兩具會停轉，機體在靜水中自行以約 0.07 m/s 倒退，沒有紀錄支持這種行為。待測最小可維持推力 |
| wobble.frontal_area | `0.17` | estimated | 暫定。原廠外形 560×400 mm 的迎風面扣除圓角與開口，約 76 % |
| wobble.length | `0.35` | estimated | 暫定。脫落單元高度，約機身高度 |
| wobble.force | `(0.01, 0.02, 0.02)` | estimated | 假設：外殼較封閉、較流線，取開架機身的三分之一。大小沒有 X1 依據，待靜水直行紀錄 |
| wobble.moment | `(0.007, 0.004, 0.007)` | estimated | 假設：同上，取開架機身的三分之一。結果是懸停落在原廠宣稱的 ±0.1° 內、航行中介於宣稱值與公開海上紀錄之間；待 X1 姿態紀錄 |
| waterline.length | `0.77` | official | 原廠規格書外形 770×560×400 mm |
| waterline.beam | `0.56` | official | 原廠規格書外形 770×560×400 mm |
| waterline.top | `-0.2` | estimated | 原廠機高 400 mm 的一半；重心在半高處是假設，待吊掛試驗 |
| waterline.bottom | `0.2` | estimated | 原廠機高 400 mm 的一半；重心在半高處是假設，待吊掛試驗 |
| waterline.buoyant | `0.12` | estimated | 暫定。浮材集中在上層的厚度；兩層的比例由浮心高度算出，不另外假設。原廠影片：馬達停止時背部與水面齊平、前後水平 |
| loops.outer_ratio | `3.0` | estimated | 暫定。外環比內環慢的倍數；內環增益 1/(2T)（magnitude optimum），T 是最後剩下的延遲。取 3 時各軸敏感度峰值不超過 1.9，取 2 時會到 2.1 以上。對照：小型觀測型因此為航向每弧度 0.48、每 rad/s 0.12 滿推力；由公開水池紀錄（Khanmeh 2025，doi 10.1038/s41597-025-06347-0）的馬達訊號反推為 0.65–0.80 與 0.06–0.13 滿訊號，橫搖大角度時每弧度 1.3–1.9 |
| loops.reset_ratio | `3.0` | estimated | 暫定。積分比外環慢的倍數，與上一項一起由敏感度峰值決定 |
| loops.gyro_filter_s | `0.013` | published | 開源水下自駕儀預設值（ArduPilot master，2026-12 查閱）：陀螺儀低通 20 Hz（8.0 ms）加橫搖、俯仰角速度濾波 30 Hz（5.3 ms）。非 X1 韌體值，暫定 |
| loops.turn_ease_s | `0.17` | estimated | 暫定。公開水池紀錄（Khanmeh 2025，doi 10.1038/s41597-025-06347-0）的 51 次停轉：放桿後多轉的角度除以放桿時角速度，25–40 °/s 時為 0.17 s，等於一階響應的時間常數 |
| loops.turn_accel_deg | `200.0` | estimated | 暫定，單位 °/s²。同上：該比值在 50–60 °/s 為 0.20 s、60–90 °/s 為 0.27 s，隨角速度增加，故另設加速度上限。開源水下自駕儀的預設是 1100，等於不限 |
| loops.climb_accel | `1.0` | published | 開源水下自駕儀預設值（ArduPilot master，2026-12 查閱）：定深時的垂直加速度 1.0 m/s²（ArduSub/config.h）。非 X1 韌體值，暫定 |
| loops.thrust_floor | `0.5` | estimated | 暫定。推力不夠分時先保姿態與深度，操作員的推力至少留這個比例；分配順序是本專案的選擇 |
| loops.turn_still_deg | `2.0` | estimated | 暫定。放開搖桿後轉速低於此值才鎖定航向，單位 °/s；「先煞停、再鎖定」是本專案的選擇 |
| loops.climb_still | `0.03` | estimated | 暫定。放開升降後垂直速度低於此值才鎖定深度，單位 m/s |
| loops.stick_yaw_rate_deg | `70.0` | estimated | 暫定，沿用舊值。X1 滿桿轉速未公開，待滿桿原地旋轉錄影 |
| hydro.added_centre_z | `-0.015` | estimated | 暫定：流體慣性中心取 CG 上方半個 GM |
| hydro.rotary_added | `(0.275, 0.4, 0.45)` | estimated | 暫定：原有效轉動慣量的四分之一歸於附加慣量 |
| hydro.diameter | `0.11` | estimated | 暫定：縱向推進器的槳徑，依重建導管外形估算，m（官方影片可見約 105–115 mm） |
| hydro.rated_rps | `65.0` | estimated | 暫定：縱向推進器設計工作點轉速假設，rev/s，待光學轉速計校正；向量推進器依相同推力係數換算 |
| hydro.kt_slope | `0.3` | estimated | 暫定：以線性開水域近似，一單位前進比損失三成靜推力 |
| hydro.hull_loss | `0.015` | estimated | 暫定：機身裝機遮蔽造成的靜推力損失比例 |
| hydro.wake_loss | `0.12` | estimated | 暫定：同軸近距離雙槳損失比例上界，再依軸距與橫距衰減 |
| hydro.dry_depth_d | `-0.5` | estimated | 暫定：槳心高於水面半個槳徑時全槳離水 |
| hydro.wet_depth_d | `1.0` | estimated | 暫定：槳心在水面下一個槳徑時吸氣消失 |
| hydro.oblique | `1.0` | estimated | 由公開水池紀錄反推，非 X1 實測：同框架小型載具斜向移動時，二次阻力跟著合成速率而不是各軸自己的速率。可在 0 到 1 之間自由擬合時得 0.97；沒參與擬合的資料中，最斜的一成片段橫移誤差少 26 %（95 % 區間 19–32 %）。單軸運動不受影響 |
| hydro.munk | `0.0` | estimated | 暫定：開架機身後方水流分離，勢流的 Munk 俯仰力矩不成立。公開水池紀錄七段迴歸得 −2.3（−3.4 到 −1.4）1/m²，勢流要 +33.8。X1 三軸附加質量目前取同值，此項對它沒有作用 |
| hydro.rating | `(0.5, 0.5, 0.5, 0.5, 1.0, 1.0)` | estimated | 推論：官方側視圖（±5 %）可見縱向推進器較大，馬達筒徑約 1.4 倍、導管約 1.3 倍；向量取縱向的 0.5 倍是為了同時符合官方前進 30、橫移 15、垂直 21 kgf，六具等大做不到。待單具繫樁推力 |
| hydro.bore | `(0.775, 0.775, 0.775, 0.775, 1.0, 1.0)` | estimated | 官方側視圖量得向量導管外徑約 118 mm、縱向約 153 mm（±5 %），槳徑比假設相同；轉速與馬達延遲依此以同一系列螺旋槳換算 |
| hydro.reach | `((-1.0, 1.0), (-1.0, 1.0), (-1.0, 1.0), (-1.0, 1.0), (-1.0, 0.8), (-1.0, 0.8))` | official | 官方後退 24 kgf／前進 30 kgf＝0.8，記為縱向推進器正指令（後退）的推力上限；向量推進器正反差異未公布 |
| hydro.astern_speed | `1.800554` | official | 官方後退 3.5 kn。後退推力與極速反推的二次阻力約為前進的 1.35 倍，待拖曳或滑行試驗 |
