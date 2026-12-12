# Y7 本機驗證

驗證日期：2026-12-06。開始工作時先合併 `main` 的 `a92231a9`，合併提交為 `0a3e4254`。
以下結果來自這次重建後的工作樹；沒有修改 `perf_budgets.json`。

## 自評

「放在紀錄片裡，會不會一眼看出是遊戲模型？」目前仍會。衣料、皮膚與中畫質光照仍有即時 3D 質感，
不能以通過數量限制取代寫實驗收。此次修正消除了原先尖刺背心、連指手套、寬盤帽殼與人偶白眼，
請以 [同角度聯絡表](contact-sheet.jpg) 和每人的原尺寸圖審查最終美術品質。

## 指令與結果

2026-12-09 退回修正後重跑（合併 `main` `5c3707ac` 之後）。瀏覽器使用 Playwright Chromium：

```sh
export ROV_CHROMIUM=/opt/pw-browsers/chromium
export ROV_BROWSER_TIMEOUT_SCALE=3
```

完整 Python 與 Node：

```sh
cd simulator && python -m unittest discover -s tests
node --test simulator/tests/*.mjs
```

```text
Ran 672 tests in 744.391s
OK (skipped=1)
tests 525 / pass 525 / fail 0 / skipped 0
```

瀏覽器：

```sh
cd simulator
python tools/run_browser_checks.py browser_smoke browser_menu_smoke browser_crew_portraits
```

```text
browser_smoke PASS 236.1 s；browser_menu_smoke PASS 93.7 s；browser_crew_portraits PASS 42.5 s；3/3 passed
六人各 54 個動作取樣 PASS；最大救生衣邊長伸展 1.380x
實際下水流程：4 個骨架 × 8 個時間點 PASS
```

### 近景角色的載入條件

潛水時船上四人預設只用遠景蒙皮模型（`*_lod2.glb`）。近景角色只在同時符合下列條件時載入
（`crew/distance.js`、`spool_station.js`）：畫質為 medium 以上（auto 只在保留完整畫面效果時），
且鏡頭站在甲板上：在船體水平範圍內、高於甲板 0.3–3.5 m，並在角色 10 m 內。
第三人稱追蹤鏡頭在船旁水面或水下時不會載入。下水動畫（`deploy_intro.js`）不受影響，仍用近景角色。
單元測試：`node --test simulator/tests/test_crew_distance.mjs`。

### GPU 預算（`browser_gpu_bench.py --check`，本分支四次、`main` 兩次）

伺服器在空閒埠啟動，再以 `ROV_HTTP_PORT`／`ROV_WS_PORT` 執行
`python tools/browser_gpu_bench.py --check`。六次皆 `budget check: PASS`。
本分支第四次的完整量測在 [gpu-check.json](gpu-check.json)。以下為近景角色載入條件修正後的實測：

| 場景 | 本分支 draws（四次） | main draws（兩次） | 本分支 triangles | main triangles | 本分支 texture MiB | main texture MiB |
|---|---:|---:|---:|---:|---:|---:|
| open_water performance onboard | 34 / 34 / 34 / 34 | 34 / 34 | 36,162 | 36,162 | 13.2 | 13.9 |
| open_water performance third | 76 / 76 / 76 / 76 | 84 / 84 | 127,501 | 132,620 | 13.2 | 13.9 |
| open_water medium onboard | 41 / 41 / 41 / 41 | 41 / 41 | 51,270–52,022 | 51,270–52,614 | 30.9 | 31.6 |
| open_water medium third | 79 / 80 / 80 / 80 | 88 / 88 | 137,392–139,249 | 144,368 | 30.9 | 31.7 |
| harbor_inspection medium onboard | 57 / 57 / 56 / 56 | 56 / 56 | 41,700–45,508 | 45,588 | 37.6–37.7 | 38.5 |
| cold_open_jacket performance onboard | 29 / 29 / 29 / 29 | 29 / 29 | 20,866 | 20,866 | 13.2–16.5 | 13.9–17.2 |
| cold_open_jacket performance third | 65 / 65 / 65 / 65 | 65 / 65 | 101,760 | 101,760 | 13.2–16.5 | 13.9–17.2 |
| cold_open_jacket medium onboard | 36 / 35 / 35 / 35 | 35 / 35 | 47,948 | 47,948 | 36.2–41.6 | 42.3 |
| cold_open_jacket medium third | 73 / 72 / 72 / 73 | 72 / 73 | 128,698–129,410 | 128,716–129,392 | 39.6–44.9 | 45.6 |

每個場景的貼圖記憶體都不高於 `main`。cold_open_jacket 的貼圖在兩邊都會隨魚群是否進入 8 m 而變動。
open_water medium third 的 passes 在本分支與 `main` 都會在 5 與 6 之間變動
（鏡頭在水面上時多一個日光調色 pass），不是角色造成。

**harbor_inspection 的 57 draws**：前兩次是 57，後兩次是 56。為了找出來源，在同一個場景（medium、onboard、
seed=1）把 `renderer.renderBufferDirect` 包起來，記錄每個 draw 的物件路徑、材質與幾何，本分支與 `main` 各錄 12 秒
（各 10 個畫面）。每畫面平均 55.9 對 56.0 draws；兩邊唯一的差別是任務標記
（`app.js` 的 `inspect` 八面體，`MeshBasicMaterial`）在視錐邊緣隨載具起伏而時有時無（10 個畫面中 6 次對 7 次）。
港口場景中沒有任何角色或 `spool-station-boat` 的 draw，所以 57 不是角色造成，合併角色網格也不會改變這個數字。
probe 取約 5 個畫面的中位數，因此這個標記會讓結果在 56 與 57 間跳動。

另用四個完整 LOD0 骨架連同遊戲甲板量測（`browser_crew_portraits`）：88 draws / 147,359 triangles /
35.0 MiB / 1 pass，這是近景角色全部載入後的實測。沒有用立牌替代，也不是只計角色網格。
本機為軟體 GL，資源計數可檢查回歸，fps 不代表實體目標筆電的效能。

以下為 2026-12-06 的檢查，本輪未重跑：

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

本輪執行了完整 Python、Node、smoke/menu、角色檢查，以及本分支四次、`main` 兩次 GPU 預算檢查，
沒有聲稱跑過選測器的整套瀏覽器腳本。

## MAP1 甲板動作複驗

2026-12-12 在職涯、選裝、收放和載具外觀整合後，執行
`cd simulator && python tools/run_browser_checks.py browser_smoke browser_menu_smoke browser_crew_portraits`。
三項通過，時間依序為 85.5、81.5 和 38.6 秒。同一輪重拍六人的待命、工作、四人合照和下水畫面，
[原始結果](validation.json)記錄 6 人各 54 幀及 4 人各 8 個下水時刻。
背心最大邊長倍率 1.379，四人同框共 88 次繪製、147,359 個三角形，貼圖 35 MB。
[Blender 分件](../cable-operations/blender/README.md)可用於檢查骨架和衣物。角色仍適合中景。
