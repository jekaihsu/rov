# T1 場景密度：開放水域、沉船、礁區、風場

日期：2026-12-10。分支 `task/T1-scene-density`（PR #134，第二輪）。範圍只限 `open_water`、`wreck_survey`、
`coral_reef`、`seagrass_meadow`、`jacket_inspection`、`monopile_current`。船殼、網箱、港區場景、全域地形與碰撞都沒有改。

每張圖左邊是 origin/main，右邊是本分支，同一情境的出生畫面：1600×900、中畫質、機載相機、`real` 擬真、燈關、
出生後 12 秒（`simulator/tools/browser_spawn_looks.py`）。用 `simulator/tools/scene_density_sheets.py` 拼成每張 300 KB 以下。

## 每個場景加了什麼（少而精）

| 場景 | 加入的元素 | 可碰撞 | 圖 |
|---|---|---|---|
| 開放水域 | 一組場址繫泊：沉錘、落底鍊、沉錘端的一段鍊、合成纜上升段、浮標下 1 m 的鍊與附生的浮標；一群在中層繞著纜的魚 | 沉錘、鍊、纜、浮標（沉錘與落底鍊可纏纜） | `open_water.jpg` |
| 沉船 | 船艏錨鍊從錨機越過右舷落到海床；右舷殘骸帶（5 片外板、吊桿、散鍊、遺失的蟹籠）；外板與船艏的附生；4 群依附沉船的魚 | 全部（可纏纜） | `wreck_survey.jpg` |
| 珊瑚礁 | 出生點前方一片密集礁丘（珊瑚 30、礁石 6、海星 8）；礁魚改用 fish_kit 模型 | 礁石與珊瑚用既有棲地膠囊 | `coral_reef.jpg` |
| 海草床 | 前方一片密集海草（320 叢，每叢 5 片帶狀葉）、礁石、海星 | 礁石 | `seagrass_meadow.jpg` |
| 導管架 | 出生點移到 A–B 面上流側 6 m、定深，樁腿與斜撐入鏡；4 群魚 | 沒有新增 | `jacket_inspection.jpg` |
| 單樁 | 出生點移到樁的下流側緩流區、定深，過渡段與靠船架入鏡；3 群魚 | 沒有新增 | `monopile_current.jpg` |

素材全部重用專案內已有的 CC0 港區 GLB（藤壺、絲狀附生、蟹籠、錨鍊環）與 fish_kit 魚種，沒有新增資產。
資產預算維持在 main 的數字以內。

開放水域的浮標與纜用不帶貼圖的材質（浮標以頂點色畫出水線上的漆與水線下的附生），魚群放在離出生點 14 m 的中層，
上升段改成「鍊—纜—鍊」：全鍊上升段在出生畫面多畫一萬個三角形，結構物材質的貼圖也會讓 `open_water` 中畫質超出
`tools/perf_budgets.json` 的貼圖上限。現在三角形與貼圖都在既有上限內（中畫質機載 31.9 / 32.0 MiB）。

## 順手修掉的 main 錯誤

`scene_models.js` 的漸進式 LOD 原本在 `onBeforeRender` 選層級，但 three.js 不會對空的 LOD 呼叫它，
所以 main 上 `wreck_survey` 的沉船模型從未載入（左圖什麼都沒有）。改在 `LOD.update` 中選層級。

## 還不夠好

- **沉船**：水深 25 m、能見度 4 m、燈關，出生點（main 原本的位置）離船殼 1.5 m，畫面仍暗。只看得出船殼輪廓與附生，
  錨鍊不明顯。暫時不適合當 Steam 截圖，需要另議出生點或開燈拍。
- **導管架**：樁腿在畫面右緣，魚群不在第一格畫面內。
- `browser_gpu_bench.py --check` 的 `cold_open_jacket` 中畫質貼圖在本分支的伺服器上時而量到 62.9 MiB（上限 53.6），
  多出的是導管架上部結構的五張 1024 掃描貼圖（`surface-set`，main 的程式）是否在取樣前上傳。本分支沒有改這個場景；
  用 main 的前端接本分支伺服器也量到過 62.9 與 36.2 兩種結果，用本分支前端接 main 伺服器兩次都是 36.2。原因未查明。
- 原任務書要求的 `qysim/inspection_finds.py` 與 `viewer/inspection_finds.js` 不在 main 上，本分支沒有加發現系統。
