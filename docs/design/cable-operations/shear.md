# 斷口從哪裡來

在「故事」頁重看「修纜船出港」。先看第 38 秒班組討論的拖行，再看第 58.5 秒開始的水下剪切演練。
前者解釋海床上的泥痕和不整齊的斷端。後者用一段標記試樣，讓人看見受壓、剪切和釋放的先後。
兩段畫面都沒有指認事故原因或責任人。玩家操控的觀測型 ROV 維持原有器材與任務。

## 八秒近景

[八格聯絡表](shear.jpg)取自遊戲過場播放器。下表採用鏡頭內時間，點開每格可看 1600 × 900 原圖。

| 0.79 秒對準 | 1.80 秒壓緊 | 2.88 秒切入 | 3.75 秒最後連接處 |
| --- | --- | --- | --- |
| [![外皮仍連續](approach.jpg)](approach.jpg) | [![外皮壓扁](pinch.jpg)](pinch.jpg) | [![刀口下移](slice.jpg)](slice.jpg) | [![刀刃抵達底層](through.jpg)](through.jpg) |

| 3.97 秒分離 | 4.31 秒回彈 | 5.86 秒退出 | 7.49 秒斷面 |
| --- | --- | --- | --- |
| [![兩端分離](free.jpg)](free.jpg) | [![兩側位移不同](recoil.jpg)](recoil.jpg) | [![開口退出](clear.jpg)](clear.jpg) | [![鎧絲、絕緣和芯束](section.jpg)](section.jpg) |

外被的斜紋跟著表面移動。兩側各有八個網格，刀刃經過之前共用接縫位置。
1.22 秒開始接觸，底面保持在承砧上。剪切前緣沿刀刃移動，每一層隨局部高度分開。
3.76 秒最後一段釋放，兩側回彈不同，停下後保留局部壓扁和鎧絲長短差。
攝影機在退刀後繞向左端。液壓、接觸、纜股與水流聲各走既有混音設定。真實模式預設不播放合成水下音效。

## 同一機位的拖斷比較

[前後聯絡表](compare.jpg)上排為上一版，下排為本版。舊片在甲板作業結束後就返回選單，沒有可比對的剪切近景。

| 畫面 | 上一版 | 本版 |
| --- | --- | --- |
| 海床勘查 | ![原勘查](survey-before.jpg) | ![短斷端](survey.jpg) |
| 鉤口與纜身 | ![原拖行](drag-before.jpg) | ![連續彎曲](drag.jpg) |
| 受力解除 | ![放射狀長絲](parted-before.jpg) | ![失效後兩段獨立落底](parted.jpg) |
| 玩家機載相機 | ![原任務](cable_survey-before.jpg) | ![與過場同一斷端形態](cable_survey-after.jpg) |

拖行兩側各自以 480 Hz 積分，在 120 Hz 記錄間保留釋放瞬間的取樣，按位置及速度插值。
示意片在第 40.815 秒鬆開，掛點兩側承接當時的速度，在不同床面阻力下回落。破口的尺寸固定，沿第一圈網格朝向定位。
鋼絲和纜芯合併為每端一個網格，正常操駕仍使用原主機的纜線、碰撞、張力和回放資料。

## 實物觀察與限制

- 提供的逐秒圖可核對水下照明、夾具在纜上的位置及回收鏡頭。幀間缺少連續刀口動作。
- [光纜實物分層樣本](https://commons.wikimedia.org/wiki/File:Submarine_Optical_Cables.jpg)可見黑色外被、灰色螺旋鎧絲、淺色絕緣和銅層。
  [館藏歷史切面](https://commons.wikimedia.org/wiki/File:Mus%C3%A9e_des_Arts_et_M%C3%A9tiers_-_C%C3%A2bles_sous-marins_%2837545950582%29.jpg)僅用來觀察金屬端面的色差。
- 實拍水下工具與工作室參考件開口形式不同。遊戲採用開口式液壓剪，從正面看得見刀口。機架、油路和接頭是原創組合。
  沒有匯入第三方圖片、錄音或機械模型。
- 近景以外被半徑為單位，工具行程、纜股變形、回彈時序及聲音均為演出估算。沒有試驗材料曲線或水聽器錄音。
  把畫面停在最後仍看得出規則的鎧絲排列和均勻的工作燈。現場泥污、壓潰、絞扭及手持鏡頭變化尚未完整重現。

## 重建與驗證

在儲存庫根目錄執行以下指令。工具可在 [Blender 原檔](../../../cad/repair_shear.blend)中分件選取。
建置 GLB 會用到專案既有的幾何量化工具。取樣和合成動畫不需要重新匯出工具。

```sh
blender -b --factory-startup --python-exit-code 1 -P cad/build_repair_shear.py
node cad/sample_shear.mjs
blender -b --factory-startup --python-exit-code 1 -P cad/build_shear_animation.py
blender -b --factory-startup --python-exit-code 1 -P cad/build_shear_animation.py -- --check
```

輸出在 `simulator/output/blender/shear_animation.blend`，0 至 192 幀，24 fps。
同目錄的 `shear_animation.csv` 列出 158 個零件識別碼、材質、用途、父件與局部樞軸，座標採用外被半徑單位，獨立於船舶公尺清單。
重開驗證會比對每幀的工具、滑塊、鏡位、視角和 16 個網格全部頂點。燈光和材質使用兩個引擎各自的著色方式。
遊戲中的懸浮顆粒和合成音效只隨播放器和影片輸出。

從 `simulator/` 執行下列命令。兩支截圖工具及影片匯出需要先啟動主機。MP4 以遊戲的鏡頭與合成音效輸出，略去字幕與黑邊。

```sh
node --test tests/test_shear_insert.mjs tests/test_shear_audio.mjs tests/test_drag_motion.mjs
python tools/browser_cable_operations.py
python tools/browser_cable_operations.py --shear-film output/shear.mp4
ROV_LOOKS_OUT=../docs/design/cable-operations ROV_LOOKS_ONLY=cable_survey python tools/browser_site_maps.py
```
