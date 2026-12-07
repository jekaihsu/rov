# 飛行輔助：偏航鬆桿快速煞停，航向鎖在停下的位置

> 無對應任務書（需求來源：新手回報「ROV 反應遲鈍、停不下來」）。依 `AGENTS.md` 流程，標題應以任務編號開頭，
> 請審查者決定歸到 T01 後續或另開任務書。分支名稱依需求指定為 `abl2/2334f1f0`。

## 問題定位

我先量測了新手實際會碰到的兩種模式（`real` 預設 assist 0；Steam `assisted` 預設 assist 2／normal），
三種機型，推桿 2 s 後鬆開：

| 軸 | 模式 | X1 停止時間 | 結論 |
|---|---|---|---|
| 平移 | 輔助 2／normal | 0.92 s，滑行 0.58 m | 已經靈敏，T01 測試鎖住，不動 |
| 平移 | 手動（真實） | 7.65 s，滑行 2.33 m | 這是真機行為（推桿即推力），**不得改** |
| 偏航 | 手動（真實） | 0.09 s，過衝 2° | 正常 |
| 偏航 | 輔助 2／normal | **0.98 s，鬆桿後再轉 19.7°，然後彈回鬆桿時的航向** | ← 遲鈍感的來源 |

輔助模式的偏航指令以「偏航角速度上限／秒」做角加速度限制，起轉與煞停共用同一個上限，所以鬆桿要約 1 秒才停；
同時航向保持目標仍是鬆桿瞬間的航向，於是機體先衝過頭約 20°（sport 28°），再被拉回來，整段約 2 秒。
這正好是「反應慢、停不下來」，而且 Steam 新手預設就在這個模式。

## 做了什麼

只改控制輔助層（`assist >= 1`），不動物理、不動手動模式、不動協定：

1. **煞停比起轉快**：`FlightController.ramp_yaw_rate`。起轉仍是原本的「偏航角速度上限／秒」（既有測試鎖住，未改）；
   朝零減速時改用 `YAW_BRAKE[profile]` 倍：cine 2×、normal 4×、sport 5×。cine 刻意保留較柔和的收尾。
2. **航向鎖在停下的位置**：`FlightController.yaw_brake`。鬆開偏航桿後，航向保持目標跟著機體走，直到指令角速度與機體實際角速度都低於
   1°/s 才鎖定，不再拉回鬆桿時的航向。只在操作員剛鬆開偏航桿時生效；沒有推桿時航向保持對擾動的修正不受影響；
   導航給定航向（H_NAVI 等）優先，不進入煞停。
3. `YAW_BRAKE` 倍率是**假設的調校值**，不是 X1 實測值（輔助本來就超出真機能力，已在 `assistLevel` fidelity 項目標為 exceedsReal）。

## 結果（推滿偏航桿 2 s 後鬆開，`assist=2`）

| 機型／檔位 | 停止時間 前 → 後 | 鬆桿後多轉 前 → 後 | 最終相對鬆桿航向 前 → 後 |
|---|---|---|---|
| X1 cine | 0.94 → 0.48 s | 12.5° → 6.6° | −0.2°（彈回） → 6.5° |
| X1 normal | 0.98 → 0.27 s | 19.7° → 5.8° | −0.4°（彈回） → 5.8° |
| X1 sport | 0.99 → 0.23 s | 27.9° → 7.0° | −0.5°（彈回） → 7.0° |
| BlueROV2 Heavy normal | 0.96 → 0.27 s | 14.5° → 4.4° | −0.3° → 4.3° |
| Falcon normal | 0.99 → 0.36 s | 9.9° → 3.9° | −0.2° → 3.8° |

起轉時間（t90 約 0.9 s）與手動模式數字完全不變。

## 測試與驗證

新增 `tests/test_flight_assist.py::TestAssistedYawStop`（三機型 × 三檔位）：
停止時間上限、鬆桿後多轉 ≤ 8°、不回彈（< 1°）、cine 煞得比 normal／sport 柔、
每步角速度變化有界且不反向、無推桿時航向保持仍能修正擾動、手動模式不進入煞停、S 模式同樣生效。

```
cd simulator && python -m unittest tests.test_flight_assist
Ran 16 tests ... OK

cd simulator && python -m unittest discover -s tests -v
Ran 652 tests in 2115.978s
FAILED (failures=2, errors=9, skipped=8)
# 11 項全是缺套件（容器未裝 websockets、numba）：test_flow_bundle、test_geom_accel、test_multiplayer、
# test_sdk_field_examples、test_sdk_mock、test_sdk_sandbox_examples、test_server_resilience、test_sysid

pip install -r requirements.txt numba
python -m unittest tests.test_flow_bundle tests.test_geom_accel tests.test_multiplayer \
  tests.test_sdk_field_examples tests.test_sdk_mock tests.test_sdk_sandbox_examples \
  tests.test_server_resilience tests.test_sysid
Ran 60 tests in 70.295s
OK

python tools/run_checks.py --changed --base HEAD
全部項目 code 0（本機無 origin/main，故以 --base HEAD 比對工作樹）
```

### ⚠️ 需要審查者確認：`tests/legacy_sensor_controller_reference.py`

`test_sensors.py` 用凍結的感測層前控制器（main 22ece2a）做逐位元比對，驅動腳本含輔助模式偏航鬆桿，
所以任何輔助偏航行為的改變都會讓它失敗。這個測試要證明的是「理想感測器下，感測層沒有改變任何行為」。
我讓參考控制器共用新的兩個方法（`yaw_brake`、`ramp_yaw_rate`，直接引用 `qysim.controller`），其餘仍凍結；
比對仍是逐位元、門檻沒有放寬。但這確實是改了凍結參考，請審查者判斷是否可接受。
手動模式的凍結參考 `legacy_controller_reference.py` 沒有動，`test_manual_bitwise_main_regression` 照常通過。

## 未完成／疑慮

- 沒有改真實模式：手動平移滑行約 7.7 s 是真機語意（推桿即推力），新手若在 `real` 預設下仍覺得停不下來，
  應由教學引導他們反推煞停，或在設定中開輔助，而不是改物理。
- 偏航**起轉**仍約 0.9 s 到達上限。要加快需放寬 `test_heading_frame_yaw_limits_and_priority` 的角加速度上限，
  依規則不能自行放寬，未做。若產品要更快的起轉，請另開任務決定新規格。
- `YAW_BRAKE` 倍率需要實際玩家試飛確認；沒有跑瀏覽器 smoke（本次未動前端）。

## 後續

- 本機沒有 `origin/main`，`run_checks.py --changed` 預設基底會直接丟例外；可考慮在找不到基底時給出明確訊息。

🤖 Generated with [Claude Code](https://claude.com/claude-code)

https://claude.ai/code/session_01N551KtvkavyuiDuaybmgSR
