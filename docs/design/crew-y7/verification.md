# Y7 本機驗證

驗證日期：2026-12-06。開始工作時先合併 `main` 的 `a92231a9`，合併提交為 `0a3e4254`。
以下結果來自這次重建後的工作樹；沒有修改 `perf_budgets.json`。

## 自評

「放在紀錄片裡，會不會一眼看出是遊戲模型？」目前仍會。衣料、皮膚與中畫質光照仍有即時 3D 質感，
不能以通過數量限制取代寫實驗收。此次修正消除了原先尖刺背心、連指手套、寬盤帽殼與人偶白眼，
請以 [同角度聯絡表](contact-sheet.jpg) 和每人的原尺寸圖審查最終美術品質。

## 指令與結果

瀏覽器使用系統 Chromium；共用環境如下：

```sh
export ROV_CHROMIUM=/usr/bin/chromium
export ROV_BROWSER_EXTRA_ARGS='--no-sandbox --disable-dev-shm-usage'
export ROV_BROWSER_TIMEOUT_SCALE=3
```

完整 Python：

```sh
cd simulator
python ../tools/run_with_subreaper.py -- python -m unittest discover -s tests
```

```text
Ran 603 tests in 1158.865s
OK
```

容器的 PID 1 不回收孤兒程序，因此用 Linux subreaper 啟動同一個 unittest 指令；沒有改測試、
逾時或環境變數。初次完整執行暴露的兩項 SDK 範例問題已在乾淨 `main` 重現：聲納測試仍使用舊出生點，
拍照範例到位時仍有速度。修正後聲納改驗證實際目標表面，拍照收緊到位及速度條件，原有精度門檻不變。

```sh
node --test simulator/tests/*.mjs
```

```text
tests 514 / pass 514 / fail 0 / skipped 0
duration_ms 4146.890617
```

```sh
cd simulator
python tools/run_browser_checks.py browser_smoke browser_menu_smoke
python tools/run_browser_checks.py browser_smoke browser_menu_smoke
```

```text
第一輪：browser_smoke PASS 99.5 s；browser_menu_smoke PASS 93.1 s；2/2 passed
第二輪：browser_smoke PASS 117.6 s；browser_menu_smoke PASS 115.7 s；2/2 passed
```

```sh
# 已啟動本機伺服器 HTTP 3000 / WS 8765
ROV_HTTP_PORT=3000 ROV_WS_PORT=8765 python simulator/tools/browser_crew_portraits.py
ROV_HTTP_PORT=3000 ROV_WS_PORT=8765 python simulator/tools/browser_gpu_bench.py --check
```

```text
六人各54個動作取樣 PASS，共324；最大救生衣邊長伸展1.380x
實際下水流程：4個骨架 × 8個時間點 PASS，共32
browser_crew_portraits PASS
```

最終坐姿固定站立片段的0.85秒基準；六人 × 九個時間點的椅面三角形交叉為零，
臀部支撐間隙3.44–7.26mm，腳底落在甲板上。對照圖已用最終相同姿態重新拍攝。


GPU：`budget check: PASS`，10 個場景皆通過；完整量測在 [gpu-check.json](gpu-check.json)。
開放水域 performance 第三人稱為 76 draws / 127,501 triangles / 10.7 MiB；
medium 第三人稱為 79 / 137,392 / 30.9 MiB。

另用四個完整 LOD0 骨架連同遊戲甲板量測：88 draws / 147,359 triangles / 35.0 MiB / 1 pass，
低於既有對應預算 101 / 154,702 / 35.4 MiB。沒有用立牌替代，也不是只計角色網格。
本機為軟體 GL，資源計數可檢查回歸，fps 不代表實體目標筆電的效能。

```sh
python simulator/tools/i18n_extract.py --check --integrated
python simulator/tools/third_party_notices.py --check
python -m unittest discover -s tools -p 'test_*.py'
cd simulator
python -m unittest tests.test_showcase_crew_assets tests.test_crew_models tests.test_third_party_notices
```

```text
87 namespaces; 0 locale/baseline differences
OK: 43 notices; 5 outside allow-list（既有素材，不是本次新增）
選測工具：14 tests / OK
展示站資產打包、角色契約與授權：9 tests / OK
```

新增的展示站測試在完整 Python discovery 啟動後才加入，因此另外執行，檢查一般 GLB 與
JSON artifact 兩種輸出均包含六個近距離、六個遠距離模型及外部法線圖。

## 其他證據

- [實際骨架坐姿檢查](seat-validation.json)：54個時間取樣無椅面交叉；切回待命後動畫繼續。
  重現：`node --no-warnings --experimental-loader ./simulator/tools/crew_node_resolver.mjs simulator/tools/crew_rig_check.mjs`。
- [近／遠骨架 LOD](lod-validation.json)：遠景四人 4 draws / 6,817 triangles。
- [資源釋放](lifecycle-validation.json)：49 張實例骨架貼圖釋放，重建沿用共享幾何。
- [真正遊戲下水畫面](live-app-launch.jpg) 與 [量測](live-app-launch.json)。
- performance 遠景魚貼圖由 1024×640 改為 512×320，修正原先的 11.2 MiB 預算超標；
  [改前](perf-fish-before.png)／[改後](perf-fish-after.png) 同視角比較。

本輪執行了使用者指定的完整 Python、Node、兩輪 smoke/menu、角色與 GPU 檢查，沒有聲稱跑過
選測器的整套 40 支瀏覽器腳本。
