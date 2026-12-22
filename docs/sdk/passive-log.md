# 被動記錄與校時

在 `simulator` 啟動 `python -m qysim.server --no-http`，另一個終端機也在該目錄執行

```sh
python sdk_mock/examples/passive_log.py capture.jsonl --seconds 5 --period 0.1
python sdk_mock/examples/dive_log.py replay capture.jsonl --speed 2
```

範例只連 SDK 沙盒，寫入新檔，來源為 `sandbox`。先檢查兩個原始回覆的 `status`。連線失敗也會留下記錄。
範例不接手遙控器。它只能驗證記錄流程，無法驗證實機手感。

## 在既有採集程式內記錄

從 `simulator` 匯入下列標準庫工具。把已連線的狀態和導航物件傳入，保留原本的連線生命週期。
依據實際來源填寫 `run_id`，用專用執行緒或獨立程序收集，先確認 SDK 允許同時讀取，避免阻塞操控迴圈。

```python
from tools.sysid.passive import record

def observe(status_api, navigation, run_id, output):
    def read_data():
        return navigation.get_rov_data(['rov', 'dvl'])

    return record(status_api.get_rov_status, read_data, output, source=run_id, seconds=30)
```

- `status` 和 `get_rov_data` 保留原始 JSON 回覆。`state` 只解析鎖定、定深和操作模式。未辨識的狀態保留 null。
  發生連線、逾時或回覆格式錯誤時，回覆留 null，`timing` 內記錄錯誤類型。
  數值為 NaN 或無限大時存成 null，並在該次 `timing` 標示 `nonfinite: true`。前後資料另分段，勿跨缺口插值。
- `timing.origin_s`、兩次讀取各自的 `request_s` 與 `response_s` 同用本機單調時鐘。
  `time_s` 是導航回覆距起始點的秒數。它不代表感測器取樣時間，輪詢週期也不保證感測器更新率。
- DVL 失鎖時的零速不能證明載具靜止。保留原始有效旗標。實體搖桿軸值、控制器參考目標和影片時間需另行同步。
  原始記錄可能含座標，保留在授權的內部空間。

## 定深定向比較

只選取同一次作業中 A 模式、已解鎖、定深、無手動輸入且有獨立目標紀錄的連續片段。
使用 `tools.sysid.import_data.telemetry_control(path, target_lookup=lookup)`，由 `lookup(start_s, end_s)`
依同一單調時鐘查出整段時間持續生效的指令。先查每次狀態請求到導航回覆，再查每兩次導航回覆之間的
完整回放區間，確認全程維持前一筆目標。回傳字典須含實際來源 `source`、公尺 `depth_m`、
角度 `yaw_deg` 及 `manual_input=False`。無法確認、跨越目標變更或資料缺口時回傳 None，轉換將拒絕該段。
查詢函式負責校時與確認指令來源。缺少獨立指令記錄時只保留觀測，不能拿回報的深度與航向代填目標。

既有合成日誌仍可直接轉換。資料分段、影像尺標與定深定向模型限制見[實測規格](../reference/own/README.md)。
