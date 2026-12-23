# 3D 無頭回歸檢查

從儲存庫根目錄執行。先依專案說明安裝 Python 環境，建議使用 Python 3.11 以上與 numba。
首次安裝可用以下指令。若已有 Chromium，可省略第二行，必要時以 `ROV_CHROMIUM` 指定執行檔。

```sh
python -m pip install -r simulator/requirements-fast.txt playwright
python -m playwright install chromium
```

每次改動後執行同一個指令。腳本自行啟動兩個本機 HTTP 服務與兩個無頭 Chromium，結束後關閉。

```sh
python simulator/tools/check_render.py
```

- A 端預設取自 [基準清單](../../tests/render_baselines/manifest.json) 的 Git 提交，B 端使用目前工作樹，含未提交修改。
  A 端透過 `git archive` 解出，須在本機保有該提交。淺層複製請補齊歷史或指定有保留的版本。
- 如果只想量某次改動，可用 `python simulator/tools/check_render.py --before HEAD~1 --only tutorial_pool wreck_survey`。
  `--before` 只改 A 端，仍然保留 B 對已核准截圖的比較。請只使用信任的版本，腳本會執行該版本的 Python 和網頁程式。
- 開發時可執行 `python simulator/tools/check_render.py --watch`，按 Ctrl+C 停止。先跑一次，之後每兩秒檢查
  `simulator/viewer/`、`simulator/qysim/` 和 `simulator/campaign/` 的檔案變化，排除 Git 忽略的檔案。
  執行期間的多次存檔會合併成下一輪。請以最後一輪結果為準。可搭配 `--only`，不可搭配 `--record`。
- 預設每版每站各 3 輪，每輪量 1 格。較精細的量測可用 `--runs 5 --frames 5`，最少 3 輪。
  大場景與軟體渲染耗時較久。每站結束後會寫入報告，方便追蹤進度。慢機器可設定 `ROV_BROWSER_TIMEOUT_SCALE`。
- 只有確定要接受整套新基準時才執行 `python simulator/tools/check_render.py --record`。
  先提交 viewer、qysim、campaign 的預期變更。這個指令會用 HEAD 和工作樹跑全套，
  兩端均無錯誤且畫面通過差異檢查才更新 `simulator/tests/render_baselines/`。請連同清單一起檢閱與提交。

## 如何重現同一格

[checkpoints.json](checkpoints.json) 收錄所有登錄情境，另含 `random` 和 `free_dive_wreck`。
每一列是相機位置和注視點，單位為公尺，座標依序是北、東、下。鏡位參考既有場景檢視工具與任務目標，
用途是重複檢查渲染結果。每站只取一張水下 3D 主畫布，不含 DOM、HUD 疊層或整段任務操作。

1. 從各版本呼叫原有 Simulator，種子 42，推進 25 個 0.01 秒步長，以 0.25 秒的實際狀態製作單格回放。
   相同後端來源共用離線輸入，減少初始化時間。快取位於 `simulator/output/render-check/cache/`，
   刪除此目錄可重建。畫面和效能每次重新量測。
2. 每站開新分頁，沿用 viewer 的 replay、capture 與逐格介面，使用 real、medium、70° 垂直視角、512×288、
   像素比 1。注入的固定亂數與時間僅作用於檢查頁。等待模型、魚群及相機距離對應的細節層級載入，先暖機兩格。
3. 同輪並行啟動兩版，等兩版完成才進入下一輪。以原始高精度時鐘量測每格
   `renderer.render` 到 WebGL 讀回一個像素為止的耗時，包含後製及 GPU 同步，排除 PNG 編碼、載入與物理計算。
   每格只清零一次 three.js 計數器，合計所有渲染階段的三角形和 draw call。
   目前 viewer 使用 WebGL，亦監聽頁面建立的 WebGPU 裝置未捕捉錯誤與異常遺失。
4. 使用同一瀏覽器、驅動與機器重跑。兩版並行會爭用 CPU 和 GPU，軟體渲染數字只適合同次配對比較。
   這是固定場景的繪圖耗時，無法直接換算實機遊玩 FPS。看效能趨勢時應關閉其他高負載程式。

## 讀取輸出

每次執行建立 `simulator/output/render-check/<UTC 時間>/`。終端機會印出完整路徑。

| 檔案或目錄 | 內容 |
|---|---|
| `before/`、`after/` | 兩版同輪實際擷取的 PNG |
| `diff/` | 存檔基準與 B 的差異，檢查新版 |
| `pair/` | A 與 B 的差異，檢查本次改動 |
| `drift/` | 存檔基準與 A 的差異，協助辨認執行環境或指定版本的差異 |
| `summary.csv` | 每站的差異像素數、比例、通道最大差、平均絕對差，繪圖指標的前後值與差值、錯誤數 |
| `report.json` | 版本、相機設定、實際繪圖裝置、每輪每格數值、主控台與頁面錯誤、繪圖錯誤 |

差異圖是 RGB 各通道絕對差放大 8 倍，超過 255 截斷。黑色表示相同。表格使用放大前的原始差值，
任一通道不同即計一個像素。每項數值先取輪內中位數，再取各輪中位數。差值為 B 減 A，時間正值表示變慢。

同版本試跑時觀察到軟體渲染偶爾有微小差異。預設若 `diff` 或 `pair` 的差異像素超過 0.01%，
或任一通道差值超過 8，就標示 `visual_change`。加上 `--strict` 則任一像素有差異就標示。
這個容許範圍只影響結束狀態與基準更新，兩種模式都會完整保留數值和差異圖。

檢查通過回傳 0，偵測到畫面變化回傳 1，記錄到瀏覽器錯誤回傳 2。
啟動失敗、缺少基準或回放失敗等也會以非零結束。效能只列出差值，不用單次耗時判定失敗。
