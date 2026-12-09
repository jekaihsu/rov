# K2 過場引擎與審查畫面

過場以遊戲本身的 3D 場景為主：港口、海峽海面、修纜船與水下都由 `story/cinematic/stage3d.js` 用遊戲的天空、海面、
太陽、水下光學與 `cutscene_look.js`（光束、焦散、暗角）繪製，與開場同一套。2D 只用於疊圖：新聞框、地圖、字卡、
班簿紙頁、原檔時間與字幕（`frame.js`、`chart.js`）。

劇情與教學選單提供兩支：

- 《修纜船出港》（示範，38 秒）：外港錨地 → 海峽海面＋汐頁台新聞 → 航圖 → 落底複查。
- 《第三章 外海也報障》（正式，34 秒）：依 `docs/story/cinematics.md` 三 1–3。班簿、地圖報障單、次晨甲板與 K1-W01。
  班簿紙夾依倒敘結果顯示實拍頁或「未查」欄（`variant`：`photo`／`unchecked`）。

每支三個關鍵影格，原圖 1600 × 900。聯絡表第一格是開場的建立鏡頭，作為品質基準。

![開場建立鏡頭與六個關鍵影格](contact-sheet.jpg)

| 片 | 影格一 | 影格二 | 影格三 |
| --- | --- | --- | --- |
| 修纜船出港 | [外港錨地](harbor-port.jpg) | [海峽新聞](harbor-news.jpg) | [落底複查](harbor-seabed.jpg) |
| 第三章 | [班簿](ch3-logbook.jpg) | [地圖](ch3-chart.jpg) | [甲板](ch3-deck.jpg) |

改版前後（同一個外港鏡頭）：

![左：2D 向量示範；右：3D 場景](before-after.jpg)

所有地名、國名、電視台與船名皆為虛構（見 `docs/story/content-safety.md`）。修纜船是程序生成的無標誌船型
（`cable_ship_hull.js` 船殼：舷弧、外飄、舷牆、水線帶、鏽痕與艏浪尾跡；`cable_ship.js` 上層建築、艏纜輪、纜艙、桅燈）。
海底電纜（`seabed_cable.js`）半埋於沉積物並有覆土堤，斷頭的鎧裝鋼線散開；錨拖痕是海床上的淺溝與兩側堆土。

## 接到章節

第三章已接上：`wind_return` 的 `end` 節拍之後接 `film`（`storyboard: "ch3"`），播完送出
`campaign_advance` 進到 `done`。

在 campaign JSON 的 `beats` 加入獨立節拍，將前一節拍的 `next` 指向它。播完或跳過後接到 `next`。
`limit` 沿用 beat schema 的必填格式，過場的實際長度由分鏡決定。

```json
{"id":"film","storyboard":"ch3","next":"done","limit":34,"hud":[]}
```

序章播放器會依最近一筆 `campaign.results[].outcome` 選班簿頁：`aborted` 顯示未查欄，其餘顯示實拍頁。

## 分鏡格式

每支片放在 `simulator/viewer/story/cinematic/<id>.json`。時間單位為秒；`camera.path` 每鏡重新起算，
場景中演員的 `path` 使用整支片的時間，換鏡時動作連續。座標是 three.js 世界座標（公尺，y 向上）。

| 欄位 | 用法 |
| --- | --- |
| sets | 場景表。`world` 取 `scene_previews.json` 的場景鍵；`sky` 選 `morning`（片用天空，不影響遊戲）；水下可給 `visibility`、`waterType`。 |
| actors | `cableShip`、`workBoat`（`crew` 給 `id` 時用 Y7 人員模型與 `action`：idle、cable、screen、point、radio、grab；否則用 `pose`：stand、rail、phone、tablet）、`vehicle`（`tetherTo` 拉出纜線）、`seabedCable`（`route` 為 x、z 折線，`burial` 0–1 埋深、`radius`、`broken`：start／end）、`scar`（`from`、`to`、`width`、`bank` 錨拖痕）。固定位置用 `position`、`heading`，移動用 `path`。 |
| shots | `set`、`duration`、`camera.path`（t、position、target、fov）。`focus` 以畫面座標做景深；`warmth` 加暖光洗色。 |
| card、news、map、logbook、files、subtitle | 2D 疊圖，文字一律是 `story.cinematic` 的 i18n 鍵，四語齊備。 |
| snapshots | 片頭先渲染的靜態照（班簿照片），由 `logbook.photo` 引用。 |
| keyframes | 審查用的三個影格（整支片時間）。 |
| bars、fade、cue、ambient | 黑邊像素、淡入淡出秒數、music.js 過場 cue、環境噪聲低通截止頻率。 |

播放時空白鍵或按鈕暫停，Esc、跳過按鈕或按住 ○ 約 0.8 秒結束。畫質沿用遊戲設定（`?quality=` 或 `rov.quality`，
自動時用 medium）；沒有 WebGL 時只播疊圖。

## 錄製

在儲存庫根目錄執行 `python simulator/tools/trailer/cinematic.py`，以固定 24 fps 產生畫面並混入配樂與環境聲，
輸出 `output/trailer/harbor.mp4` 與 `ch3.mp4`。`--stills-only` 只更新本資料夾的關鍵影格與聯絡表，
`--variant unchecked` 產生未查版，`--lang en` 換語言，`--quality` 選 performance／medium／high。
