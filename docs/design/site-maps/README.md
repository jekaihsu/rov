# MAP1 海纜維修船、潛點與導航圖

從同一個位置比對任務地標和載具視角。請先看[原版 39 組小地圖](catalogue-before.png)與[新版 39 組小地圖](catalogue-after.png)。也可以在本機開啟 [index.html](index.html)，拖曳分隔線、切換原版或新版。所有圖片都來自模擬器。圖集也可切換[海圖、魚群、兩種纜線、載具選裝](../cable-operations/README.md)與六位船員的待命和工作畫面。

## 先看整艘船

在儲存庫根目錄執行 `python -m http.server 8096 --bind 127.0.0.1`，開啟[船舶 3D 檢視](http://127.0.0.1:8096/docs/design/site-maps/ship.html)。可以拖曳旋轉、縮放、平移，或點選六個預設視角。這頁直接載入遊戲的船舶模型，使用獨立檢視燈光與 5 公尺格線，不含場景人物。下表的照片則由遊戲渲染。

影片逐秒畫面提供了船艉往前望的構圖（第 13 至 17 秒、110 至 115 秒）、收纜鼓與導輪（第 30 至 33 秒、51 至 59 秒）、浮球和吊架（第 66 至 74 秒），以及接續外殼和海床埋設（第 86 至 91 秒、103 至 109 秒）。畫面間的設備配置有變化。這艘船沿用原作 78 × 15 公尺的船體，把那些作業區安排在同一張甲板上。所有新造型和塗裝由程式產生，沒有匯入影片影格、商標或船名。

船尾中線的纜線從後纜槽帶出，穿過張緊器與導輪，最後固定在尾輪。兩側收纜鼓和架上的浮球是備用器材。背景人員使用既有船員骨架與工作服，沒有替故事角色另加身分。船內房間只建外觀，沒有可行走的艙內空間，吊放與收纜動態見[船尾作業紀錄](../cable-operations/README.md)。玩家尚不能直接操縱機械。原有小型工作艇繼續負責部署 ROV。

| 船舶與海床 | 原版 | 新版 |
| --- | --- | --- |
| 海纜維修船全景 | ![](ship_overview-before.jpg) | ![](ship_overview-after.jpg) |
| 維修船俯視 | ![](ship_plan-before.jpg) | ![](ship_plan-after.jpg) |
| 船首與駕駛台 | ![](ship_bow-before.jpg) | ![](ship_bow-after.jpg) |
| 沿船尾向前看 | ![](ship_deck-before.jpg) | ![](ship_deck-after.jpg) |
| 船尾與吊架 | ![](ship_stern-before.jpg) | ![](ship_stern-after.jpg) |
| 作業甲板 | ![](ship_work-before.jpg) | ![](ship_work-after.jpg) |
| 遊戲劇情畫面 | ![](ship_news-before.jpg) | ![](ship_news-after.jpg) |
| 風場 B 腿出纜口 | ![](wind_shadow-before.jpg) | ![](wind_shadow-after.jpg) |
| 單樁電力纜 | ![](monopile_current-before.jpg) | ![](monopile_current-after.jpg) |

新聞段落採用新的拍攝角度，其他對照保留相同機位。風場水下仍是電力纜，沿用既有保護管的碰撞外形和位置，不代表通訊海纜故障或新的可互動目標。

## 駕駛時怎麼讀

- 角落小圖以載具為中心，半徑維持 32 公尺。按住 `3` 查看大圖。大圖依出發點、結構和任務範圍選定比例，航行中保持不變。右下角比例尺跟隨公制或英制偏好。
- 藍綠箭頭表示自己，航向取自儀表。可切換正北朝上或機頭朝上。綠色方塊代表隊友，黃色線表示纜線，張力警告時轉紅，斷纜時改用紅色虛線。
- 橘色菱形表示當前位置目標，靠近機頭時改畫橘色外圈。空心點是後續位置，綠點是已完成位置。協作巡檢以最近的未完成站為準，自由探索隱藏訓練目標。
- 聲納搜尋與三回波搜尋都隱藏目標、干擾物和對應方框，這些物件也不參與縮放。教官端保留檢視權限。

## 實景比對

| 潛點及觀察重點 | 原版 | 新版 |
| --- | --- | --- |
| 水池移除海洋生物和礁石碰撞，加入每公尺刻度 | ![](tutorial_pool-before.jpg) | ![](tutorial_pool-after.jpg) |
| 同一組回收練習物，保留抓取中心與物理參數 | ![](pool_gear-before.jpg) | ![](pool_gear-after.jpg) |
| 珊瑚的生長紋、指狀分枝、桌形邊緣與根部底質 | ![](coral_reef-before.jpg) | ![](coral_reef-after.jpg) |
| 海草葉片彎曲、長短與草叢底部 | ![](seagrass_meadow-before.jpg) | ![](seagrass_meadow-after.jpg) |
| 淺港防波堤外的船隻與航道浮標 | ![](harbor_surface-before.jpg) | ![](harbor_surface-after.jpg) |
| 淺港管段和沉物與泥底的接觸處 | ![](harbor_shallows-before.jpg) | ![](harbor_shallows-after.jpg) |
| 繫泊重塊和躺在海床上的鏈段 | ![](open_water-before.jpg) | ![](open_water-after.jpg) |
| 導管架基座周圍的底質 | ![](jacket_inspection-before.jpg) | ![](jacket_inspection-after.jpg) |
| 箱網圖面簡化為浮框、纜繩和錨點 | ![](aquaculture_pen_net-before.jpg) | ![](aquaculture_pen_net-after.jpg) |
| 依船體水線收窄的輪廓 | ![](hull_inspection-before.jpg) | ![](hull_inspection-after.jpg) |
| 沉船主體的方位和長度 | ![](wreck_survey-before.jpg) | ![](wreck_survey-after.jpg) |
| 三回波訓練的駕駛地圖 | ![](sonar_search_echoes-before.jpg) | ![](sonar_search_echoes-after.jpg) |

## 成本與限制

靜止維修船關閉工作燈時，船體與設備的可見網格由 183 個減為 29 個，三角形由 33,154 增至 71,890。計算排除人物、尾流與場景。網格數不等於含陰影和後製的總繪製次數。劇情使用完整的船，風場水面在 275 至 380 公尺外以單網格顯示輪廓。設備比例、纜槽配置與走道寬度是美術假設，未經船廠圖紙驗證。

固定種子 42，37 個固定情境、自由沉船和一個隨機情境。每張圖以出發狀態、正北朝上、256 CSS 像素畫一次。統計 Canvas 2D 的填色、描邊和文字繪製呼叫。靜態結構依場景快取，纜線、位置、隊友與進度仍由當下狀態繪製。

| 情境 | 原版呼叫次數 | 新版呼叫次數 |
| --- | ---: | ---: |
| 箱網外側巡檢 | 751 | 19 |
| 珊瑚礁 | 257 | 18 |
| 單樁 | 193 | 17 |
| 船殼 | 187 | 25 |
| 沉船 | 70 | 23 |
| 全部 39 組合計 | 7,625 | 811 |

呼叫量減少 89.4%。幀率還取決於水下渲染、硬體及模擬負載。中高畫質的海床接觸效果使用一張 512 × 512 單通道貼圖（256 KiB），切換潛點時釋放。水池和低畫質省去這張貼圖。水下鏡頭只繪製兩倍場景能見度另加 4 公尺內的靜態生態實例，浮出水面時還原。這項優化不更動伺服器碰撞或實體編號。

船殼使用既有水線函式。兩艘沉船取自各自的碰撞距離場，沿高度投影，略去小於 20 平方公尺的離散碎片，輪廓簡化容差為 0.45 公尺。未知模型回退至有方向的範圍框。平面輪廓無法表示所有深度的淨空、破口或勾纏點。駕駛仍須依現場影像與聲納判斷。

參照[真實操作研究](../../reference/real-rov-research.md)和[自有實測資料範圍](../../reference/own/README.md)。圖示、比例、池底刻度、回收物外形、港外陳設及底質陰影是本作的訓練與美術設計。沒有把這些假設當成真機規格、海圖或實地測繪資料。

## 重現

原版基準為 `bd6be63a`。比對時在兩版各自的 `simulator` 目錄使用同一份 `tools/browser_site_maps.py`，原版需先複製此工具。分別設定 `ROV_LOOKS_TAG=before` 和 `ROV_LOOKS_TAG=after`。所有實景使用中畫質 1600 × 900。六張維修船視角使用遊戲劇情渲染器的固定機位，新聞取自實際分鏡。潛點使用真實模式、機載相機和固定姿態。港口入口使用水面上方的檢視位置。回放的纜線為固定佈置，圖集才是各情境的原始出發狀態。魚群、微粒及時鐘會隨拍攝時間改變。

```sh
cd simulator
python tools/run_browser_checks.py browser_site_maps
```

模型碰撞場有改動時，執行 `python tools/build_wreck_plans.py` 更新靜態輪廓。
