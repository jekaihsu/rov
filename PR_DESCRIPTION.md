# 飛行輔助：鬆開偏航桿後立即停住，不再回彈

## 問題

新玩家反映 ROV「反應遲鈍、停不下來」。量測後發現，平移的煞停已在 T01 規格內（normal 約 0.9 s），
真正的問題在**飛行輔助開啟時的偏航**。Steam 版預設就是這個模式（`assisted` 預設組，`assistLevel = 2`）。

1. 偏航桿放開的那一刻，航向保持目標被鎖在「放開時的航向」。
2. 但輔助的偏航角速度參考值要花約 1 s 才會減速到 0，這段時間 ROV 繼續轉，衝過頭 10–28°。
3. 參考值歸零後，航向保持開始作用，把 ROV **整段轉回**放開時的航向。

放開偏航桿後，要 2.1–2.4 s 才穩定在 ±1° 內，而且中途會回彈一次。手動模式只要 0.2–0.6 s。
這看起來就是「拖泥帶水、停不住」。

## 做了什麼

只改了控制輔助層（`simulator/qysim/controller.py`），而且只在 `assist >= 1` 時生效：

- **航向在停住的地方鎖定**：偏航桿放開後，參考值還在減速時，航向保持目標會持續跟著目前航向。
  參考值低於 `YAW_BRAKE_DONE`（0.01 rad/s）後才鎖定。A／C 模式鎖定航向，S 模式鎖定整個姿態。
  用 `yaw_braking` 旗標區分這種減速和一般的外力干擾。只有放開偏航桿後的減速階段會重新擷取目標；
  定向時被洋流或碰撞推偏，仍會轉回原本的航向。
- **煞車比起步快**：偏航參考值朝 0 減速時，角加速度上限放寬為 `YAW_BRAKE_GAIN`（2.5）倍，而且這一步不會越過 0。
  起步加速、越過 0 之後的反向加速，都還是原本各檔位的角加速度限制，T01 的「偏航角加速度受限」維持不變。
  實際減速仍比手動模式（真機推力直接煞停）溫和，沒有超出載具能力。

沒有動到的部分：物理（`physics.py`）、平移輔助、檔位參數（`PROFILES`）、協定欄位與 `sdk_mock`。
`assist = 0`（真實模式）的輸出與修改前逐位元相同，既有的 `test_manual_bitwise_main_regression` 照常通過。
SDK 取得遠端控制或導航模式時輔助本來就停用，行為不變。

## 前後對比

情境：靜水中滿桿偏航 3 s 後放開（`assist=1`，A 模式）。
「衝過頭」指放開後最遠轉到的角度減去放開時的航向；「回彈」指從最遠點轉回的角度；
「穩定」指之後一直保持在最終航向 ±1° 內所需的時間。

| 機型 | 檔位 | 衝過頭 前 → 後 | 回彈 前 → 後 | 穩定 前 → 後 |
|---|---|---|---|---|
| x1 | cine | 12.5° → 5.4° | 12.7° → 0.0° | 2.14 s → 0.24 s |
| x1 | normal | 19.7° → 8.5° | 20.0° → 0.1° | 2.22 s → 0.28 s |
| x1 | sport | 27.9° → 12.1° | 28.4° → 0.1° | 2.35 s → 0.30 s |
| bluerov2_heavy | normal | 14.5° → 6.3° | 14.7° → 0.0° | 2.21 s → 0.26 s |
| falcon | normal | 9.9° → 5.0° | 10.1° → 0.4° | 2.21 s → 0.26 s |
| （參考）x1 手動 | — | 2.3°（不變） | 2.8°（不變） | 0.22 s（不變） |

平移煞停（`tests/flight_assist_metrics.py`）的數字沒有變。

## 如何驗證

```bash
cd simulator
python -m unittest tests.test_assist_yaw_release tests.test_flight_assist
# Ran 16 tests ... OK
python -m unittest tests.test_sensors tests.test_assist_yaw_release tests.test_flight_assist
# Ran 37 tests ... OK
python -m unittest discover -s tests
# 本分支：Ran 652 tests, FAILED (failures=2, errors=11, skipped=8)
# main 基底（同一台機器、同時執行）：Ran 647 tests, FAILED (failures=2, errors=11, skipped=8)
cd ..
python tools/run_checks.py --changed --base HEAD
# 全部項目 code 0
```

（`--changed` 預設的 `origin/main` 在這個工作副本不存在，所以改用 `--base HEAD`。）

完整單元測試：13 項失敗在基底提交上一模一樣，與本變更無關，屬於這台機器的環境問題。包括：
WebSocket／SDK 連線類測試（setUpClass 與 live 範例）、`test_geom_accel`（numba 加速核心不可用）、
`test_flow_bundle`、`test_sysid` 匯入失敗。本變更沒有新增任何失敗。

`test_sensors.test_ideal_sensors_match_frozen_engine_bitwise` 會用輔助模式飛行，比對感測層與凍結的
`tests/legacy_sensor_controller_reference.py`。所以我把同一段偏航放開邏輯照抄進那份凍結參考。比對仍是逐位元，
沒有放寬；那份參考檔的用途是驗證「理想感測器 = 讀真值」，不是凍結輔助手感。

新測試 `simulator/tests/test_assist_yaw_release.py`：

- 三種機型 × 三個檔位 × A／S 模式：放開後回彈小於 1°，0.5 s 內穩定在 ±1°。
- 起步階段每步角速度變化不超過原檔位上限；減速階段不超過上限的 `YAW_BRAKE_GAIN` 倍。
- 反向推桿越過 0 之後，仍使用原本的起步角加速度。
- 沒有推偏航桿時，外力造成的偏航擾動仍會轉回原本的保持航向（不會被誤判為減速而改掉目標）。
- 手動模式不會觸發這個機制。

## 未完成／疑慮

- `YAW_BRAKE_GAIN = 2.5` 與 `YAW_BRAKE_DONE` 是手感調整值（假設），沒有真機依據。X1 的實際偏航煞停特性
  有待 `docs/reference/x1-measurement-checklist.md` 實測補齊。
- 真實模式（手動）本身就比較慢停：X1 平移從全速滑行到停止約 7.7 s，這是物理阻力，依規範不改。
  內部訓練版預設真實模式，如果新學員的抱怨來自那裡，比較適合從教學引導處理，例如介紹輔助開關，
  而不是動手感。

## 後續

- 可以考慮讓 HUD 顯示「偏航減速中」，讓玩家看得出輔助正在煞車。
- 平移輔助的煞車與起步共用同一個加速度上限。如果之後仍有「停太慢」的回饋，可以比照偏航評估非對稱煞車，
  但那會改到 T01 加加速度測試所依據的參數，需要另開任務書。

🤖 Generated with [Claude Code](https://claude.com/claude-code)

https://claude.ai/code/session_01N551Kty6Di215HAr3dfFkx
