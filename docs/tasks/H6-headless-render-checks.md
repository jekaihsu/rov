# H6 無頭場景回歸檢查

在不修改模擬邏輯的前提下，讓開發者能重現每個場景的畫面與繪圖負載。

- 透過既有回放介面載入所有登錄情境、隨機場景和沉船自由潛航。每站固定相機、亂數種子及模擬時間。
- 保存基準圖和擷取設定。重跑時輸出像素差異圖、數值差異表、逐格紀錄及主控台和圖形 API 錯誤。
- 同時執行指定的 Git 版本與工作樹。每站每版至少量三輪，列出三角形數、draw call 及每格繪圖時間的中位數。
- 在儲存庫根目錄執行 `python simulator/tools/check_render.py` 驗證整套基準。加上 `--watch` 可在存檔後自動重跑。

基準存放在 `simulator/tests/render_baselines/`。安裝方式、判定規則與報告格式見[操作說明](../../simulator/tools/render_check/README.md)。
