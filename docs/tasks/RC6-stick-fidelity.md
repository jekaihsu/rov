# RC6 手把斷線與安全回中

**目標**　操作員使用手把訓練時，重接後應先回中才自動恢復。指派給學員的手把拔除後，
另一支手把的動作不得接管。保留原有飛行曲線、SDK、實體控制器橋接與心跳時序。

## 驗收條件

- 兩支搖桿各依目前設定的徑向死區判斷，未知裝置須檢查遮蔽前的讀值。綁到飛行軸的類比扳機或額外軸也須回中。
- 設定頁選定裝置時，同時比對瀏覽器槽位與裝置 ID。熱插拔後保留選擇。只有自動選擇可跟隨最近移動的裝置。
- 相容原有 `?pad=0` 指定槽位與 `?pad=keyboard`。同槽位且 ID 相同的兩支裝置，瀏覽器無法區分。
  若重新插入後槽位改變，須重新選取。

## 改前與改後

比較基準為 `bd6be63a`，沿用 `real` 預設、`ROV_USA` 與標準手把映射。

| 輸入 | 改前 | 改後 |
| --- | --- | --- |
| 重接時右桿 Y = −0.14 | 每軸小於 0.15，錯誤恢復 | 超出徑向死區 0.08，維持暫停 |
| 右桿回中 | 恢復 | 恢復，飛行通道 1500 PWM |
| 指定槽位 0 拔除，槽位 1 正在推桿 | 選到槽位 1 | 無手把指令 |

在飛行時以瀏覽器送入右桿 Y = −0.14，伺服器回報 1533 PWM，鬆桿後為 1500 PWM。
以 `qysim.rc.pilot_command` 預設曲線換算的前進指令分別是 +0.03249 和 0。
這些數值只描述模擬器輸入。測試注入合成 Gamepad API 報告，未量測實機推力、速度或手把延遲。

## 本機驗證

在 `simulator/` 執行下列檢查。

- `PYTHONPATH=tests python -m unittest test_qirc test_controller_frames` 通過 18/18。
- `node --test tests/{input_layer,test_gamepads,test_bindings,test_playstation_pad,test_rc_scheduler,test_fidelity}.mjs` 通過 79/79。
- `ROV_CHROMIUM=/usr/bin/chromium python tools/run_browser_checks.py browser_controllers_smoke`
  通過 13/13 組裝置配置，另以 1600×900 重測標準手把的雙裝置插拔、回中、斜推與輕壓扳機。
