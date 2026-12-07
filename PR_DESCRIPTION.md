# 飛行輔助：normal 檔起步與煞停更俐落

## 背景

新玩家反映 ROV「反應遲鈍、停不下來」。新玩家（Steam 版預設 `assisted`）飛的是輔助等級 2、`normal` 檔。
量測後發現瓶頸不在參考軌跡，而在速度 PI 的追隨落後：S 曲線參考本身已經煞停，但速度迴路只前饋水阻、
不前饋慣性，實際速度要再落後約 0.25 s；加上推進器的啟動延遲（`motor_tau`），煞停尾段拖長。
單純調高 `PROFILES` 的加速度只能改善約 5–8%，且 falcon 的反向倒退會先超過 3 cm 的驗收上限。

## 做了什麼

只動**控制輔助層**（`simulator/qysim/controller.py`），不動物理、不動手動模式：

1. 速度迴路新增參考前饋（`FEEDFORWARD`，依檔位）：
   - 慣性項：等效質量 × 參考加速度，讓機體貼著 S 曲線走，而不是落後一個 PI 時間常數。
   - 推進器延遲補償：`motor_tau` × 參考加加速度。`motor_tau` 取自機型參數，不寫死單一機型。
   - 增益（慣性, 補償）：cine 1.0, 0.6；normal 0.8, 0.5；sport 0.55, 0。sport 的加加速度很陡，補償項會變成
     突兀的推力階躍（實際加速度相鄰步差超過 0.5 m/s² 的既有上限），所以只用較輕的慣性項。
2. `normal` 檔搖桿曲線指數 1.5 → 1.3：半桿時的速度指令從上限的 35% 提高到 41%，手把小幅推桿不再「推了沒反應」。
   全桿速度上限、加速度、加加速度、偏航上限都不變。
3. `PROTOCOL.md` 同步更新檔位表與前饋說明。

不受影響：
- `assist` 0（手動、`real` 預設、內部訓練版）：輸出逐位元不變，`test_manual_bitwise_main_regression` 照舊通過。
  手動模式下鬆桿靠水阻滑行約 7.6 s（X1）是物理行為，本 PR 不改。
- 協定欄位、`sdk_mock` 行為、`state.assist` 結構不變（`speed_limit`、`yaw_rate_limit` 數值也不變）。
- 推力需求仍限制在每軸 authority 內（`max_force ≤ 1` 測試照舊通過），輔助不會讓推進器超出能力。

## 數據（靜水、全桿推 15 s 後鬆開，`tests/flight_assist_metrics.measure`）

normal 檔，前 → 後：

| 機型 | 達 90% 速度 (s) | 煞停到 <0.05 m/s (s) | 煞停距離 (m) | 反向倒退 (m) | 過衝 |
|---|---|---|---|---|---|
| x1 | 0.74 → 0.58 | 0.93 → 0.67 | 0.58 → 0.40 | 0.005 → 0.003 | 0.2% → 0.1% |
| bluerov2_heavy | 0.58 → 0.46 | 0.69 → 0.53 | 0.30 → 0.20 | 0.005 → 0.005 | 1.3% → 0.5% |
| falcon | 0.77 → 0.64 | 0.85 → 0.69 | 0.41 → 0.29 | 0.023 → 0.021 | 3.6% → 2.3% |

煞停時間縮短約 20–28%，煞停距離縮短約 30%，過衝與倒退沒有變差。
檔位順序維持 cine 慢於 normal 慢於 sport（`test_profile_order_and_ten_second_step`）。
cine 與 sport 也一起變俐落（例如 x1 cine 煞停 1.31 → 1.02 s、sport 0.76 → 0.55 s），都在原驗收上限內。

## 測試

- 新增 `test_normal_profile_responsive_start_and_stop`：三種機型 normal 檔達 90% ≤ 0.7 s、煞停 ≤ 0.8 s、
  煞停距離 ≤ 0.45 m、倒退 < 3 cm、過衝 ≤ 5%。舊參數下此測試會失敗（x1 煞停 0.93 s）。
- `tests/legacy_sensor_controller_reference.py` **同步了同樣的前饋與 normal 曲線**。這份凍結參考的用途是驗證
  「理想感測器路徑 = 物理真值路徑」（`test_sensors.SensorRegressionTests`），比較時會跑到 assist 1/2 與三個檔位。
  輔助調校不屬於感測器管線，若不同步，該測試比較的會是新舊兩套調校而非感測器層。斷言本身沒有放寬，
  請審查者確認這個同步是否符合該參考檔的用意。

本機執行：

```
python tools/run_checks.py --changed --base HEAD   # 105 項檢查全部 code 0

cd simulator && python -m unittest tests.test_flight_assist
Ran 12 tests in 17.568s
OK

cd simulator && python -m unittest discover -s tests
# 本機單一行程跑超過 28 分鐘，改為 85 個模組 4 路平行逐一執行（等同 discover 的範圍）：
#   85 個模組全部通過，共 663 tests，OK（skipped=1，test_gpu_bench_stats 原本就會跳過）。
#   test_campaign、test_wind_watch 需由 discover -s tests 載入（會 import 同目錄模組），
#   以 python -m unittest discover -s tests -p "test_campaign.py" 等方式單獨重跑：18 與 5 tests OK。
```

## 未完成／疑慮

- 調校值都是模擬器輔助層的手感參數，不是 X1 實測規格；X1 的 `motor_tau` 本身仍是暫定估算
  （見 `docs/reference/x1-measurement-checklist.md`）。實測補齊後，lead 補償的效果會跟著變。
- 未做瀏覽器實機手感測試（本 PR 未改前端）；建議找幾位新玩家用手把試飛 normal 檔確認主觀感受。
- 未建立對應的任務書；此 PR 依需求直接提出，分支名稱也依指示使用 `abl2/6415b9a3`，非 `task/<編號>-<短名>`。

## 後續

- 若新玩家仍覺得手動（`real`）模式滑行太久，應由教學／HUD 說明真機會滑行並提示開啟輔助，而不是改物理。
- falcon sport 檔鬆桿反向倒退約 17 cm（改動前即有，0.164 → 0.169 m），sport 檔沒有倒退上限，可另開任務處理。

🤖 Generated with [Claude Code](https://claude.com/claude-code)

https://claude.ai/code/session_01N551KxCuWBJ6cMDf1A6BJ2
