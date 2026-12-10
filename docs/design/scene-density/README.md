# T1 場景密度：開放水域、沉船、礁區、風場

日期：2026-12-10。分支 `task/T1-scene-density`（PR #134，第二輪）。範圍只限 `open_water`、`wreck_survey`、
`coral_reef`、`seagrass_meadow`、`jacket_inspection`、`monopile_current`。船殼、網箱、港區場景、全域地形與碰撞都沒有改。

每張圖左邊是 origin/main，右邊是本分支，同一情境的出生畫面：1600×900、中畫質、機載相機、`real` 擬真、燈關、
出生後 12 秒（`simulator/tools/browser_spawn_looks.py`）。用 `simulator/tools/scene_density_sheets.py` 拼成每張 300 KB 以下。

## 每個場景加了什麼（少而精）

| 場景 | 加入的元素 | 可碰撞 | 圖 |
|---|---|---|---|
| 開放水域 | 一組場址繫泊：沉錘、落底鍊、正弦弧度的上升鍊、附生的浮標；一群繞著鍊子的魚 | 沉錘、鍊、浮標（可纏纜） | `open_water.jpg` |
| 沉船 | 船艏錨鍊從錨機越過右舷落到海床；右舷殘骸帶（5 片外板、吊桿、散鍊、遺失的蟹籠）；外板與船艏的附生；4 群依附沉船的魚 | 全部（可纏纜） | `wreck_survey.jpg` |
| 珊瑚礁 | 出生點前方一片密集礁丘（珊瑚 30、礁石 6、海星 8）；礁魚改用 fish_kit 模型 | 礁石與珊瑚用既有棲地膠囊 | `coral_reef.jpg` |
| 海草床 | 前方一片密集海草（320 叢，每叢 5 片帶狀葉）、礁石、海星 | 礁石 | `seagrass_meadow.jpg` |
| 導管架 | 出生點移到 A–B 面上流側 6 m、定深，樁腿與斜撐入鏡；4 群魚 | 沒有新增 | `jacket_inspection.jpg` |
| 單樁 | 出生點移到樁的下流側緩流區、定深，過渡段與靠船架入鏡；3 群魚 | 沒有新增 | `monopile_current.jpg` |

素材全部重用專案內已有的 CC0 港區 GLB（藤壺、絲狀附生、蟹籠、錨鍊環）與 fish_kit 魚種，沒有新增資產。
資產預算維持在 main 的數字以內。

## 順手修掉的 main 錯誤

`scene_models.js` 的漸進式 LOD 原本在 `onBeforeRender` 選層級，但 three.js 不會對空的 LOD 呼叫它，
所以 main 上 `wreck_survey` 的沉船模型從未載入（左圖什麼都沒有）。改在 `LOD.update` 中選層級。

## 還不夠好

- **沉船**：水深 25 m、能見度 4 m、燈關，出生點（main 原本的位置）離船殼 1.5 m，畫面仍暗。只看得出船殼輪廓與附生，
  錨鍊不明顯。暫時不適合當 Steam 截圖，需要另議出生點或開燈拍。
- **導管架**：樁腿在畫面右緣，魚群不在第一格畫面內。
- 原任務書要求的 `qysim/inspection_finds.py` 與 `viewer/inspection_finds.js` 不在 main 上，本分支沒有加發現系統。
