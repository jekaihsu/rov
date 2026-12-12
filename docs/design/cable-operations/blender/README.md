# 拆開修纜船和 ROV

[修纜船](../../../../cad/cable_ship.blend)的時間軸從甲板制動開始。按空白鍵看伸缸和收纜，也可以停在第 147 幀，
選取 `ram-starboard.piston` 檢查外露桿長。根物件 `Cable ship` 的自訂屬性會隨時間顯示左右缸壓力、
收纜量和吊索張力。船首朝 +Y，水線在 Z = 0，尺度為公尺。

![Blender 全船，從右舷船尾看工作甲板、雙纜槽和船艏導輪](cable_ship.jpg)

## 先看被退回的缸底

同一個遊戲分鏡場景、同一組攝影機參數、片中 50.7 秒，分別從左、右舷走道看向固定銷。這個檢查機位不改變正式運鏡。

| 上一版 | 重做後 |
| --- | --- |
| ![左舷未重做的紅缸](clevis-before.jpg) | ![左舷已裝上雙耳、銷和固定座](../clevis.jpg) |
| ![大圓環和塊狀支座，兩條軟管懸空](hinge-before.jpg) | ![雙耳、中心耳板、銷頭、加勁板和接到甲板的軟管](../hinge.jpg) |

- **缸底。** 對照同一系列大型雙作用缸在廠房內的正面與斜側照片。先按缸筒外徑比對雙耳、端蓋和孔徑，
  在 Blender 畫剖面並旋轉成形，叉耳另建通孔、襯套和倒角。端蓋外圈有 26 支帶凹槽的螺栓。拆銷狀態可看穿兩片耳板。
- **座與銷。** 再核對海上收放架的作業、折收和底座側視照片。固定銷穿過兩耳和中間的立板，兩側各有加勁板。
  油管一端接甲板上的固定接頭，一端接缸筒。抬架時只讓中段彎曲。136 個時刻分別檢查兩側的耳板、立板和四條管線，
  管口中心與接頭的誤差須在 0.1 mm 內。這是檢查數位模型接合的誤差。
- **可觀測範圍。** 原參考影片有作業全景，沒有這組零件的工程尺度。影像也看不到全部螺栓和內部油道。
  目前沿用遊戲的缸徑 200 mm、桿徑 140 mm、固定鉸點和行程，估算外徑 308 mm、銷徑 104 mm。
  數量、孔距、配合間隙與底座結構是為既有船體配作的尺寸。未進行實物量測、應力計算或壓力試驗。

| Blender 拆銷檢查 | 上船後的承力座 |
| --- | --- |
| ![端蓋、兩片耳板和襯套](fork.jpg) | ![右舷油缸與甲板上的接頭](hydraulics.jpg) |

### 作動與效能

[遊戲內收纜八個時刻](../contact-sheet.jpg) · [Blender 船尾總成](working_deck.jpg) · [壓力、擺動與供油測試](../README.md)

製作時保留 30 個集合。遊戲按材質合併固定件，活動件在各自旋轉中心下合併。靜船關燈時為 29 個可見網格、
71,890 個三角形。工作船關燈時為 72 個可見網格、89,338 個三角形，包含滾輪實例。數字不含角色、水面或陰影重畫。
收纜鼓只畫露在鋼筒外的繞線。載纜直段減少切分，導輪與尾輪處加密。實際管面與原曲線各取 18,001 個位置，
工作纜夾持區中心線偏差最多 0.597 mm，尾輪 0.891 mm，其他位置最多 2.200 mm。

Blender 以 24 fps 記錄 13.5 秒。重開比對 6,738 筆局部姿態、軟管形態鍵及甲板運動。
`Deck pin`、`Inboard bearing`、`Deck watch` 為船上機位，`Aft quarter` 查看全船。
遊戲使用 100 Hz 的運動模型。拖曳時間軸可檢視該次演出，改變流量或負載後需要重新求解。

## 三種機體最容易露餡的地方

| 專案內檢查鏡位 | 原來 | 調整後 |
| --- | --- | --- |
| 訓練 R 正面 | ![原本白色實心燈罩](front-R-before.png) | ![能看到鏡片、反光碗和發光芯](front-R-verified.png) |
| 八推 O 前側 | ![直立柱進入導管](quarter-O-before.png) | ![側框繞過槳盤，保留原固定點](quarter-O-verified.png) |

R 的實物正面有透明視窗和兩盞反光碗。原先轉檔把玻璃當成不透明金屬，現恢復透明表面並把鏡片移入保護板 1.5 mm。
O 的參照是開孔側框與有螺距的槳葉。四角原立柱穿入馬達，現在側框中段轉折、導管對準原本旋轉中心，
24 片葉片保留相位。三層細節各轉 128 個角度檢查。遠景導管內接半徑 40.21 mm，槳尖半徑 39.30 mm。
近景三角形從 37,644 降為 36,300，繪製次數維持 142。[看導管和槳葉](rotor-O-verified.png)。

V 的黃纜原本從防折護套根部提早出線，近看有兩條。現在從實際網格的端蓋接出，相差約 250.6 mm。
本機、同場其他載具和斷裂後的車端殘纜共用這個出口，仍在原接頭位置計算受力。剛性護套受側拉時仍可見轉折。

![V 出線局部檢查，左為舊版、右為修正後](outlet.jpg)

## Blender 來源與回寫方向

下表列出存放在 `cad/` 的七個檔。物件數包含空物件、軸心與骨架，不含燈光與攝影機。合計 2,180 筆，
同一件裝備出現在不同組裝檔時各有一筆。部分資料是從遊戲取回的編輯副本，重建前請另存手動變更。

| 開啟原檔 | 物件 | 可調整的內容 | 與遊戲的關係 |
| --- | ---: | --- | --- |
| [修纜船](../../../../cad/cable_ship.blend) | 1,314 | 1,274 個網格、分組、活動軸、軟管、色漆和壓力曲線 | 216 個液壓件由 Blender 腳本送入遊戲。整船由遊戲未合併場景回建。 |
| [原創觀測機](../../../../cad/observation_rov.blend) | 359 | 21 組、9 個旋轉中心，五個 View Layers 各顯示空載或一種掛具 | 取自遊戲模型合併和烘焙前的設計。發行版使用原創 R，訓練版保留訓練 R。 |
| [八推機](../../../../cad/compact_rov.blend) | 154 | 側框、導管、槳葉、掛點與機體 | 經修正的分件副本，遊戲在載入各層模型時套入相同外觀修正。 |
| [選裝工具](../../../../cad/inspection_tools.blend) | 192 | 160 件實體零件、插座和基準。五種工具、四種安裝架 | 支援由 Blender 直接匯回遊戲。裝配後每套 944–1,300 個三角形，增加一次繪製。 |
| [周楷](../../../../cad/crew_zhou_kai.blend) | 12 | 救生衣、反光帶、手套、帽帶等 11 個網格及 31 骨骨架 | 由遊戲蒙皮網格和六段動作重建。完整六人可由腳本輸出，保留角色內嵌貼圖，另共用的表面貼圖在遊戲載入。 |
| [沿岸魚群](../../../../cad/coastal_fish.blend) | 30 | 鯔魚、馬夫魚、金梭魚的身軀和 24 片獨立魚鰭 | 由遊戲近景網格與原貼圖重建。[尺寸及鰭根驗證](../fish/README.md) |
| [風機與交通艇](../../../../cad/wind_service.blend) | 119 | 三片葉片共用網格，轉子、升沉和防撞墊可檢查 | 遊戲提供 37 件近景，另 77 件造型研究放在第 05 集合。水面下 4 m 截止，未含海床碰撞。 |

| 原創觀測機 | 工具組 | 海上靠泊研究 |
| --- | --- | --- |
| ![觀測機與尺度標記器](observation_rov.jpg) | ![分件工具](inspection_tools.jpg) | ![交通艇和單樁](wind_service_boat.jpg) |

## 如何用零件表規劃下一版

本輪使用 Blender 4.3.2。從儲存庫根目錄執行第一行，會重開七個檔，檢查重複編號、父子關係和公尺尺度，
再寫出 `simulator/output/blender/parts.csv`。用檔名與 `part_id` 一起查找。物件自訂屬性有 `assembly`、
`function`、`material`、`connected_to`，以及建置時相對父件原點的 `pivot_m`。手動複製零件後要給它新編號。
改動裝配時也要更新記錄的軸心。物件中心不一定是實際軸承，轉動要選對應的父件。

```sh
blender -b -t 2 --factory-startup --python-exit-code 1 -P cad/part_catalog.py
blender -b -t 2 --factory-startup --python-exit-code 1 -P cad/build_cable_ship.py -- --check
blender -b cad/observation_rov.blend -t 2 --python-exit-code 1 -P cad/build_rov_workshop.py -- --verify
blender -b -t 2 --factory-startup --python-exit-code 1 -P cad/build_wind_service.py -- --check
```

下列重建指令會覆寫對應的編輯檔或遊戲網格。船體和魚類沿用專案的本機繪圖程式。需有 Node、
Python、Playwright 和可用的 Chromium。人員建置另需支援現有角色檔的匯入器。油缸要先於整船，工具要先於觀測機。

```sh
blender -b -t 2 --factory-startup --python-exit-code 1 -P cad/build_recovery_details.py -- --bench
blender -b -t 2 --factory-startup --python-exit-code 1 -P cad/build_cable_ship.py -- --preview
blender -b -t 2 --factory-startup --python-exit-code 1 -P cad/build_inspection_tools.py -- --build --render
blender -b -t 2 --factory-startup --python-exit-code 1 -P cad/build_rov_workshop.py -- --build
blender -b -t 2 --factory-startup --python-exit-code 1 -P cad/build_crew_workshop.py
blender -b -t 2 --factory-startup --python-exit-code 1 -P cad/build_coastal_fish.py -- --render
blender -b -t 2 --factory-startup --python-exit-code 1 -P cad/build_wind_service.py -- --preview
```

在 Blender 調整工具時，移動插座下方的零件，再存檔並執行下行。已實際將聲納面板移動 1 mm 做隔離測試，
只有該套網格發生變化。裝備的重量、排水量與阻力仍待實測。

```sh
blender -b cad/inspection_tools.blend -t 2 --python-exit-code 1 -P cad/build_inspection_tools.py -- --export
```
