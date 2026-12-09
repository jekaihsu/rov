# 港口樁身與遺落物近景

遊戲內使用種子 42、真實模式、中畫質、機載鏡頭與一級燈光。每張原圖均為 1600 × 900。左右使用相同回放姿態，樁身三張均對準 Harbor pile A 朝港外的一面，瞄準點位於水下 2.6 m。距離從鏡頭光心量至樁面或指定道具瞄準點。回放清除了瞬移造成的纜繞圈數，避免纏繞警示把樁染紅（main 與本分支同樣處理）。

[左右並排總表（main｜本分支）](contact-sheet.jpg)

| 距離與目標 | 修改前（main 5c3707ac） | 修改後 |
|---|---|---|
| 樁身 1 m | [![樁身 1 m](./before/pile-1m.jpg)](./before/pile-1m.jpg) | [![樁身 1 m](./after/pile-1m.jpg)](./after/pile-1m.jpg) |
| 樁身 3 m | [![樁身 3 m](./before/pile-3m.jpg)](./before/pile-3m.jpg) | [![樁身 3 m](./after/pile-3m.jpg)](./after/pile-3m.jpg) |
| 樁身 6 m | [![樁身 6 m](./before/pile-6m.jpg)](./before/pile-6m.jpg) | [![樁身 6 m](./after/pile-6m.jpg)](./after/pile-6m.jpg) |
| 蟹籠 1 m | [![蟹籠 1 m](./before/crab-pot.jpg)](./before/crab-pot.jpg) | [![蟹籠 1 m](./after/crab-pot.jpg)](./after/crab-pot.jpg) |
| 卸扣 1 m | [![卸扣 1 m](./before/shackle.jpg)](./before/shackle.jpg) | [![卸扣 1 m](./after/shackle.jpg)](./after/shackle.jpg) |
| 輪胎 1 m | [![輪胎 1 m](./before/tyre.jpg)](./before/tyre.jpg) | [![輪胎 1 m](./after/tyre.jpg)](./after/tyre.jpg) |

## 分帶與輪廓

混凝土樁共用沿深度展開的外殼。色圖、法線、高度及粗糙度取樣同一批程序殼體。水線處以藤壺為主，向下過渡至貽貝床、絲藻與海鞘，再到海床附近較稀疏的混合附著。為了在 3–6 m 的港水中仍看得出分帶，底色依分帶調整：藤壺帶偏淡、貽貝帶近黑且下緣有垂下的貽貝團、其下為橄欖色草皮與裸露的灰色混凝土。輪廓模型依「每個片段到鏡頭的距離」以抖動漸變：0–3.5 m、3.5–5.5 m、5.5–7.5 m 三層，各層邊緣在 1 m 內交錯淡入淡出，相鄰模組同時變化，不會出現成塊跳出的矩形。整根樁最遠一層合併為一次繪製；錨鏈每條吊鏈的遠層也合併為一次繪製。在能見度 7 m 的港水中，6 m 處黑色目標只剩約 3–4% 對比，樁只能看到淡淡的明暗分帶。分帶與個體尺寸是美術設定。

[分帶棚拍](pile-bands.jpg) · [色圖](../../../simulator/viewer/models/harbor/pile-color.webp) · [法線](../../../simulator/viewer/models/harbor/pile-normal.jpg) · [高度](../../../simulator/viewer/models/harbor/pile-height.webp)

## 模型規格

| 模型棚拍 | LOD0 三角形 | LOD1 | LOD2 | GLB 位元組 |
|---|---:|---:|---:|---:|
| [barnacles-100](barnacles-100.jpg) | 2998 | 998 | 298 | 190,824 |
| [barnacles-30](barnacles-30.jpg) | 2997 | 998 | 298 | 190,896 |
| [barnacles-60](barnacles-60.jpg) | 2998 | 998 | 298 | 190,676 |
| [chain-links](chain-links.jpg) | 2230 | 858 | 256 | 143,104 |
| [crab-pot](crab-pot.jpg) | 2998 | 996 | 298 | 207,064 |
| [discarded-tyre](discarded-tyre.jpg) | 2998 | 997 | 298 | 196,932 |
| [filaments-ascidians](filaments-ascidians.jpg) | 2997 | 997 | 297 | 231,212 |
| [mussels-100](mussels-100.jpg) | 2998 | 998 | 298 | 185,552 |
| [mussels-30](mussels-30.jpg) | 2998 | 998 | 298 | 185,620 |
| [mussels-60](mussels-60.jpg) | 2998 | 997 | 298 | 185,456 |
| [parted-hawser](parted-hawser.jpg) | 2784 | 960 | 234 | 159,052 |
| [shackle-chain](shackle-chain.jpg) | 2494 | 982 | 298 | 161,236 |

錨鏈為封閉的跑道形鏈環（無縫、每環 UV 起點隨機，相鄰鏈段交替轉半圈），表面為鏽褐色水合鏽層、橙褐色剝落斑、褐色淤泥膜與零星藤壺；鍛件截面只取樣圖集槽位中段，遠距離的 mip 層不會混入相鄰網線槽的橄欖色。每條吊鏈中段的弓形卸扣有加寬的弓身、兩側鍛造耳孔、圓頭螺銷與方螺帽，所有管端皆封口；鏈段轉四分之一圈，讓弓身面向吊鏈旁的駕駛。蟹籠改用鐵件圖集：鏽蝕框架、褪色且有淤泥的網線、低反照率且整顆覆有褐色藻膜的浮球，框架與浮球上有藤壺與藻簇。藤壺為灰黃褐色（sRGB 約 0.33），底部有一圈接觸陰影；輪胎上的藤壺較小，聚成三小群。

兩版的拍攝程序見 [capture_harbor_props.py](../../../simulator/tools/capture_harbor_props.py)。[第一輪審查紀錄](https://github.com/jekaihsu/rov/tree/a6a6053a3dff9cea1b4f7d81f02346749e5f9433/docs/design/harbor-props-v2)。
