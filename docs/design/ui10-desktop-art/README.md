# ROV Solution　桌面選單與儀表

左欄為改前，右欄為改後。點選連結可檢視 1600 × 900 原圖。

![七組畫面對照](contact-sheet.jpg)

| 操作 | 改前 | 改後 | 檢查重點 |
|---|---|---|---|
| 啟動 | [標題](before/title.jpg) | [標題](after/title.jpg) | 從正前側看到鏡頭、燈和推進器，標題與開始鍵留在左側 |
| 回到工作 | [主選單](before/main.jpg) | [主選單](after/main.jpg) | 下一張工單、進度、機型和手把焦點，水池底不再擺甲板工具 |
| 讀工單 | [劇情](before/story.jpg) | [劇情](after/story.jpg) | 已開放任務有場址圖，鎖定任務有鎖頭與解鎖條件 |
| 選短單 | [有薪實練](before/shifts.jpg) | [有薪實練](after/shifts.jpg) | 報酬和資格排在固定位置 |
| 練故障處置 | [訓練](before/training.jpg) | [訓練](after/training.jpg) | 事故名稱與說明可一起讀完 |
| 調整操作 | [設定](before/settings.jpg) | [設定](after/settings.jpg) | 目前預設、每列說明與右側控制項對齊 |
| 駕駛 | [機載儀表](before/hud.jpg) | [機載儀表](after/hud.jpg) | 溫度、功率與鏈路狀態都可見 |

另見[接案簡報](after/contract.jpg)、[暫停](after/pause.jpg)、[水下音量設定](after/audio.jpg)及[實際通關結算](after/results.jpg)。

### 不同載具的構圖

- [Model O](after/model-o.jpg) 轉向前方，讓兩塊浮材之間的臍帶纜接頭露出來。
- [Model V](after/model-v.jpg) 保留伸臂與底部操作提示的間距。展示用纜線從模型的護簧頂部起算。
- [觀測型 Model R](after/observation.jpg) 使用 `?assets=generic` 的既有開放框架載具。畫面右下顯示目前選擇。

## 如何重現

- 前六組是相同存檔狀態與同一機型的遊戲選單，改前使用 `bf246f59`。用本機伺服器開啟 `/?quality=medium&fidelity=real&lang=zh-Hant`，視窗 1600 × 900，偏好減少動態效果。先看標題，再依序選擇首頁、劇情、有薪實練、訓練的事故演練與設定。主選單和標題刻意換了取景，兩邊都使用遊戲的 3D 舞台。
- 最後一組用 `tutorial_pool` 的 `shift_pool_trim` 工單，機載、真實模式、中畫質、種子 42，載具馬達保持上鎖。對照時固定同一張實際渲染的水下畫面，在開發工具切換 `hud/console_instruments.css`，以隔離樣式差異。此組拍於模擬約 20 秒，兩邊的動態資料仍持續更新。
- 結算截圖出自 `browser_results_smoke` 的序章鍵盤通關。這張使用效能畫質。測試也驗證進入第一章，回到選單後獎牌與分數仍存在。
- 量測工單上緣減去系統列下緣。1280 × 720 由重疊約 47 px 改為留白 14 px，1600 × 900 由重疊 24 px 改為留白 14 px。
- `browser_desktop_menu` 用安全模式檢查四語在四種寬高的焦點、可點範圍和音訊逐列移動。3D 舞台、跳轉至實際潛航、手把與暫停另外使用一般模式測試。一般版和內部版使用模擬手把，實體手把與目標筆電仍須實測。

在 `simulator/` 下使用專案瀏覽器測試工具重現。

```sh
python tools/run_browser_checks.py browser_desktop_menu browser_main_menu_r8
python tools/run_browser_checks.py browser_menu_smoke browser_menu_gamepad_smoke browser_hud_smoke
ROV_GPU_BENCH_ARGS=--check python tools/run_browser_checks.py browser_gpu_bench
```

中畫質標題的實測繪製呼叫為 38 次、81,310 個三角形，低於既有上限 54 次和 103,054 個三角形。攝影機移近後，初稿仍送出霧後的結構，達到 110,270 個三角形。現在展示機型時僅載入必要的物件，進入工單或選擇場址後才建立水下環境。軟體 WebGL 的結果僅供核對場景成本，不能用來推算硬體幀率。
