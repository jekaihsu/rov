# 輔助煞停：鬆桿後停得更短、更俐落（cine／normal）

> 本變更沒有對應的任務書。需求是「新玩家覺得 ROV 反應遲鈍、停不下來」。依 AGENTS.md，只改**控制輔助層**；
> 物理、手動模式（`assist: 0`）、協定欄位與 SDK 語意都沒有動。

## 先量測：「停不下來」來自哪裡

用既有的 `tests/flight_assist_metrics.py`（靜水，全桿 10 s 後鬆開）量測修改前的數據：

| 模式 | X1 煞停 | X1 煞停距離 |
|---|---|---|
| 手動（`assist: 0`，真實模式預設） | 7.66 s | 2.33 m |
| 輔助 normal（Steam 版預設 `assist: 2` + `normal`） | 0.93 s | 0.58 m |

- 手動模式滑行最久，但「推桿即推力、鬆桿靠阻力滑停」是真機語意，也是驗收基準，**不能為了手感改**（見下方「疑慮」）。
- Steam 版新玩家預設就在輔助 normal。這一層可以調，所以本 PR 只改這裡。
- 輔助層停得慢的原因有兩個：
  1. 參考軌跡的減速度上限和起步加速度共用一個值（normal 為推進能力的 0.35）。
  2. 速度迴路沒有加速度前饋，載具一直落後參考軌跡大約一個推進器時間常數。只把煞車調硬沒有用：
     推進器較慢的 Falcon（τ = 0.18 s）會越過零點倒退，超出既有驗收的 3 cm 上限。

## 做了什麼

`simulator/qysim/controller.py`（只動 `assist_force` 的速度參考與推力計算）：

- 新增 `BRAKE` 表：`profile → (減速度比例, 前饋比例)`。只有參考速度正在**變慢**時才生效
  （鬆桿、收桿、反向推桿；逐軸判斷）。
  - `cine`：(0.10, 0.5)，減速度上限不變，只加前饋。
  - `normal`：(0.45, 0.5)，減速度上限 0.35 → 0.45，並加前饋。
  - `sport`：(0.90, 0.0)，**完全不變**。sport 的煞車已經是 0.9 倍推進能力；實測加前饋只會讓配置器更常飽和，
    BlueROV 還會慢 0.02 s。
- 前饋項是 `M · (a_ref + τ_motor · jerk_ref)`：用推進器一階時間常數做超前補償，讓推力準時到位，載具才不會落後後越過零點。
  前饋大小再夾在當下的參考加速度上限內，避免靜水中出現假的「推力飽和」。
- 減速度上限切回起步上限時，每步最多縮一個 jerk 步長，加速度曲線保持連續。
- `dt = 0` 時 jerk 項取 0，避免除以零產生 NaN 推力（有呼叫端會以 `dt = 0` 呼叫）。

**沒有改的**：起步（rise 時間、峰值、最大推力逐位相同）、`sport`、手動 `assist: 0`（既有逐位元回歸測試仍通過）、
`physics.py`、協定欄位、`state.assist` 結構、前端。`PROTOCOL.md` 只補了一段控制器說明，沒有欄位變動。

## 結果（修改前 → 修改後，靜水）

指令：`cd simulator && PYTHONPATH=. python tests/flight_assist_metrics.py`

| 機型 | 模式 | 推桿 | 起步 rise_s | 煞停 stop_s | 煞停距離 stop_m | 倒退 reverse_m | 最大推力 |
|---|---|---|---|---|---|---|---|
| x1 | manual | 10 s | 0.6 | 7.66 | 2.3275 | 0.1836 | 1.0 |
| x1 | cine | 10 s | 1.22 | 1.32 → **1.21** | 0.5336 → **0.4648** | 0.0064 → **0.0071** | 0.171244 |
| x1 | normal | 10 s | 0.74 | 0.93 → **0.79** | 0.5789 → **0.4255** | 0.005 → **0.0057** | 0.493706 |
| x1 | sport | 10 s | 0.54 | 0.77 | 0.5685 | 0.0045 | 0.900439 |
| bluerov2_heavy | manual | 10 s | 0.45 | 3.52 | 0.9741 | 0.1195 | 1.0 |
| bluerov2_heavy | cine | 10 s | 0.86 | 0.89 → **0.82** | 0.2532 → **0.2164** | 0.0049 → **0.0055** | 0.170588 |
| bluerov2_heavy | normal | 10 s | 0.58 | 0.69 → **0.65** | 0.3021 → **0.2472** | 0.0053 → **0.0042** | 0.461662 |
| bluerov2_heavy | sport | 10 s | 0.47 | 0.62 | 0.3295 | 0.0073 | 0.756604 |
| falcon | manual | 10 s | 3.59 | 0.6 | 0.0787 | 0.0939 | 1.0 |
| falcon | cine | 10 s | 1.23 | 1.24 → **1.15** | 0.3581 → **0.3151** | 0.0069 → **0.0058** | 0.179548 |
| falcon | normal | 10 s | 0.77 | 0.85 → **0.77** | 0.4076 → **0.324** | 0.0233 → **0.0232** | 0.569055 |
| falcon | sport | 10 s | 0.59 | 0.69 | 0.421 | 0.1473 | 1.0 |
| x1 | manual（assist 0） | 2 s | 0.6 | 7.66 | 2.3275 | 0.1836 | 1.0 |
| x1 | normal（assist 2） | 2 s | 0.74 | 0.93 → **0.79** | 0.5796 → **0.4261** | 0.0055 | 0.493706 |
| bluerov2_heavy | manual（assist 0） | 2 s | 0.45 | 3.52 | 0.9741 | 0.1195 | 1.0 |
| bluerov2_heavy | normal（assist 2） | 2 s | 0.58 | 0.69 → **0.65** | 0.302 → **0.2471** | 0.0058 → **0.0046** | 0.461662 |
| falcon | manual（assist 0） | 2 s | 0.59 | 1.19 | 0.2427 | 0.1549 | 1.0 |
| falcon | normal（assist 2） | 2 s | 0.77 | 0.85 → **0.77** | 0.4097 → **0.3267** | 0.0199 → **0.0153** | 0.569055 |

重點：Steam 預設（normal，`assist: 2`）的煞停距離，X1 少 27%（0.58 → 0.43 m）、BlueROV 少 18%、Falcon 少 20%，
煞停時間也縮短。倒退量全部低於 3 cm。起步欄位、sport 與手動全部不變，cine > normal > sport 的檔位順序維持。

## 新增測試（`simulator/tests/test_flight_assist.py::TestAssistBrake`）

- `test_normal_stops_shorter_than_before`：三種機型的 normal 煞停距離 ≤ 修改前的 85%、煞停 ≤ 1.0 s、倒退 < 3 cm。
- `test_start_up_unchanged_by_brake`：把 `BRAKE` 設回「等於起步上限、無前饋」，起步 3 s 的推進指令與新版相同（1e-9）。
- `test_no_saturation_warning_in_still_water`：X1／BlueROV 的三個檔位在靜水推桿再鬆桿時，`limited` 從不為 true，最後進入定點。

既有驗收測試一項都沒有放寬。

## 如何驗證

```bash
cd simulator
python -m unittest tests.test_flight_assist        # Ran 14 tests ... OK
python -m unittest discover -s tests               # 結果見下
PYTHONPATH=. python tests/flight_assist_metrics.py # 上表數據來源
```

完整單元測試：安裝 `requirements.txt` 與 `numba` 後，85 個 `test_*.py` 逐模組執行
（`python -m unittest discover -s tests -p <模組>`，3 個平行）→ **85/85 OK，共 668 項**。
（依賴尚未安裝的第一輪中，websockets／scipy／numba 相關模組失敗，與本變更無關。）

### 需要審查者特別注意：凍結參考檔的同步修改

`tests/test_sensors.py::test_ideal_sensors_match_frozen_engine_bitwise` 會把引擎逐位元比對
`tests/legacy_sensor_controller_reference.py`（凍結的控制器副本，**含輔助層**），用來證明理想感測層不改變行為。
本 PR 刻意改了輔助煞停，所以這個比對會失敗（已確認在基底版本通過、套用本變更後失敗）。
處理方式是把同一段 `BRAKE` 邏輯同步加進凍結副本：比對仍是逐位元，測試沒有放寬，目的（隔離感測層）也不變。
這是修改既有測試夾具，請審查者確認接受；若不接受，替代做法是另立一份新基準。

## 未完成／疑慮

- **需求來源未經確認**：「新玩家覺得遲鈍」沒有附操作紀錄，不知道他們用的是哪個擬真預設、哪個機型。
  如果抱怨來自**真實模式（手動）**，本 PR 不會改善體驗，而且依規範也不該改；要讓新玩家在 Steam 版留在輔助模式，
  或在首次飛行時提示可以開啟輔助。
- 參數（0.45、0.5）是在三種機型的靜水模擬上調出來的**假設值**，不是 X1 實測。normal 的煞停時間被既有的
  「cine > normal > sport」驗收順序限制（X1 normal 0.79 s 對上 sport 0.77 s，餘裕很小），所以沒有調得更硬。
- 只在靜水量測。有洋流與纜線負載時，只做了既有定點／飽和測試的回歸檢查。
- 沒有瀏覽器手感實測與截圖（純後端變更，前端未動）。

## 後續

- **X1 手動滑行與研究報告不符**：研究報告寫真實 ROV 鬆桿後約 0.3 m 內停住
  （`docs/reference/real-rov-research.md` 開頭與「加減速與滑行」一列），但目前 X1 模型手動全速鬆桿要滑行 2.33 m、7.66 s
  （BlueROV2 Heavy 0.97 m）。這比較像是 X1 暫定水動力參數的問題，而不是手感問題，應由
  `docs/reference/x1-measurement-checklist.md`／H5 系統識別的實測來修正，本 PR 刻意不動物理。
- 新玩家引導：首次啟動時偵測到手動模式就提示「定點輔助」的開關位置（前端，另開任務）。

🤖 Generated with [Claude Code](https://claude.com/claude-code)

https://claude.ai/code/session_01N551KwXzByREBaVW6XGUHp
