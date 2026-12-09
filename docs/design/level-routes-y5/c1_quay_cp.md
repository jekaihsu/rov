# C1 碼頭電位

座標是北、東、深度，公尺。北朝上。圓點是工單目標的順序，黃線是預期路線，綠虛線是纜線沿著這條路放出的走向，三角是出生點和朝向，方塊是纜盤。
照片和量測會在目標前停住，不會開進樁或船殼裡。節奏用 1.1 m/s 估算水平飛行。超過 20 秒才算空走。這不是物理改動。

## 對照開場

|問題|改前|改後|
|---|---|---|
|目標不在視野內|`cp_west`、`cp_mid`、`cp_east`、`recover`|沒有|
|超過 20 秒的空走|`cp_west`、`recover`|沒有|
|走回頭路|三點量完走回港心的投放點。|沿壁往北，在北端上浮。|
|纜線容易無意間繞樁|三個點寫在碼頭壁裡，車會頂著牆走，纜線貼著壁面。|三點都在壁前的水裡，沿壁往北，北端上浮。|
|地標不夠，迷路|人在港心，40 m 外才是碼頭壁。|人在壁的南端朝北，牆一直在左側。|

- 改前：人在 (0, 0)，三個點在 40 m 外的牆面上，直線還會撞牆。
- 改前：探針點寫在牆裡，腳本頂不上去。
- 改後：人在壁的南端朝北，三點都在壁前的水裡，北端上浮，不走回頭。
- 每段約 12 m。
- 碼頭壁本身就是地標。

改前能見度 7 m，改後 14 m。
改前全程約 124 秒，改後約 53 秒（含停留，不含解鎖和結算）。

## 走線（改前）

<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 680 460" width="680" height="460" role="img">
<rect width="100%" height="100%" fill="#0e1a24"/>
<text x="16" y="22" fill="#d7e6ea" font-size="14">改前</text>
<text x="16" y="40" fill="#8aa" font-size="11">北朝上。黃線是預期路線，綠虛線是纜線沿著這條路放出的走向，方塊是纜盤。</text>
<circle cx="213.8" cy="216.3" r="4" fill="#6a7b86"/>
<circle cx="239.7" cy="216.3" r="4" fill="#6a7b86"/>
<circle cx="343.6" cy="216.3" r="4" fill="#6a7b86"/>
<circle cx="369.6" cy="216.3" r="4" fill="#6a7b86"/>
<circle cx="213.8" cy="183.8" r="4" fill="#6a7b86"/>
<circle cx="239.7" cy="183.8" r="4" fill="#6a7b86"/>
<circle cx="343.6" cy="183.8" r="4" fill="#6a7b86"/>
<circle cx="369.6" cy="183.8" r="4" fill="#6a7b86"/>
<circle cx="213.8" cy="151.3" r="4" fill="#6a7b86"/>
<circle cx="239.7" cy="151.3" r="4" fill="#6a7b86"/>
<circle cx="343.6" cy="151.3" r="4" fill="#6a7b86"/>
<circle cx="369.6" cy="151.3" r="4" fill="#6a7b86"/>
<circle cx="213.8" cy="118.9" r="4" fill="#6a7b86"/>
<circle cx="239.7" cy="118.9" r="4" fill="#6a7b86"/>
<circle cx="343.6" cy="118.9" r="4" fill="#6a7b86"/>
<circle cx="369.6" cy="118.9" r="4" fill="#6a7b86"/>
<circle cx="213.8" cy="86.4" r="4" fill="#6a7b86"/>
<circle cx="239.7" cy="86.4" r="4" fill="#6a7b86"/>
<circle cx="343.6" cy="86.4" r="4" fill="#6a7b86"/>
<circle cx="369.6" cy="86.4" r="4" fill="#6a7b86"/>
<line x1="83.9" y1="79.9" x2="473.4" y2="79.9" stroke="#4e6874" stroke-width="3"/>
<polyline points="278.7,372.1 278.7,352.6 200.8,79.9 278.7,79.9 356.6,79.9 278.7,365.6" fill="none" stroke="#9fd0c8" stroke-width="1.5" stroke-dasharray="5 4"/>
<polyline points="278.7,352.6 200.8,79.9 278.7,79.9 356.6,79.9 278.7,365.6" fill="none" stroke="#f0c36a" stroke-width="2"/>
<rect x="273.7" y="367.1" width="10" height="10" fill="#9fd0c8"/>
<polygon points="278.7,338.6 282.8,359.4 274.6,359.4" fill="#f4f0e6"/>
<circle cx="200.8" cy="79.9" r="5" fill="#e07a3d"/>
<text x="207.8" y="73.9" fill="#f4f0e6" font-size="11">1</text>
<circle cx="278.7" cy="79.9" r="5" fill="#e07a3d"/>
<text x="285.7" y="73.9" fill="#f4f0e6" font-size="11">2</text>
<circle cx="356.6" cy="79.9" r="5" fill="#e07a3d"/>
<text x="363.6" y="73.9" fill="#f4f0e6" font-size="11">3</text>
<circle cx="278.7" cy="365.6" r="5" fill="#e07a3d"/>
<text x="285.7" y="359.6" fill="#f4f0e6" font-size="11">4</text>
</svg>

## 走線（改後）

<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 680 460" width="680" height="460" role="img">
<rect width="100%" height="100%" fill="#0e1a24"/>
<text x="16" y="22" fill="#d7e6ea" font-size="14">改後</text>
<text x="16" y="40" fill="#8aa" font-size="11">北朝上。黃線是預期路線，綠虛線是纜線沿著這條路放出的走向，方塊是纜盤。</text>
<circle cx="308.5" cy="345.0" r="4" fill="#6a7b86"/>
<circle cx="348.0" cy="345.0" r="4" fill="#6a7b86"/>
<circle cx="506.0" cy="345.0" r="4" fill="#6a7b86"/>
<circle cx="545.5" cy="345.0" r="4" fill="#6a7b86"/>
<circle cx="308.5" cy="295.6" r="4" fill="#6a7b86"/>
<circle cx="348.0" cy="295.6" r="4" fill="#6a7b86"/>
<circle cx="506.0" cy="295.6" r="4" fill="#6a7b86"/>
<circle cx="545.5" cy="295.6" r="4" fill="#6a7b86"/>
<circle cx="308.5" cy="246.2" r="4" fill="#6a7b86"/>
<circle cx="348.0" cy="246.2" r="4" fill="#6a7b86"/>
<circle cx="506.0" cy="246.2" r="4" fill="#6a7b86"/>
<circle cx="545.5" cy="246.2" r="4" fill="#6a7b86"/>
<circle cx="308.5" cy="196.9" r="4" fill="#6a7b86"/>
<circle cx="348.0" cy="196.9" r="4" fill="#6a7b86"/>
<circle cx="506.0" cy="196.9" r="4" fill="#6a7b86"/>
<circle cx="545.5" cy="196.9" r="4" fill="#6a7b86"/>
<circle cx="308.5" cy="147.5" r="4" fill="#6a7b86"/>
<circle cx="348.0" cy="147.5" r="4" fill="#6a7b86"/>
<circle cx="506.0" cy="147.5" r="4" fill="#6a7b86"/>
<circle cx="545.5" cy="147.5" r="4" fill="#6a7b86"/>
<line x1="111.0" y1="137.6" x2="703.5" y2="137.6" stroke="#4e6874" stroke-width="3"/>
<polyline points="180.1,216.6 209.8,177.1 288.8,164.3 407.2,164.3 525.8,164.3 585.0,196.9" fill="none" stroke="#9fd0c8" stroke-width="1.5" stroke-dasharray="5 4"/>
<polyline points="209.8,177.1 288.8,164.3 407.2,164.3 525.8,164.3 585.0,196.9" fill="none" stroke="#f0c36a" stroke-width="2"/>
<rect x="175.1" y="211.6" width="10" height="10" fill="#9fd0c8"/>
<polygon points="223.6,174.9 203.6,182.3 202.3,174.1" fill="#f4f0e6"/>
<circle cx="288.8" cy="164.3" r="5" fill="#e07a3d"/>
<text x="295.8" y="158.3" fill="#f4f0e6" font-size="11">1</text>
<circle cx="407.2" cy="164.3" r="5" fill="#e07a3d"/>
<text x="414.2" y="158.3" fill="#f4f0e6" font-size="11">2</text>
<circle cx="525.8" cy="164.3" r="5" fill="#e07a3d"/>
<text x="532.8" y="158.3" fill="#f4f0e6" font-size="11">3</text>
<circle cx="585.0" cy="196.9" r="5" fill="#e07a3d"/>
<text x="592.0" y="190.9" fill="#f4f0e6" font-size="11">4</text>
</svg>

## 節奏（改前）

開場無線電在第一段。每一個有對白的節拍寫在「誰說話」。收工時還有一段，表裡沒有另列。

|起點 s|做什麼|看到什麼|誰說話|空白|
|---:|---|---|---|---|
|0|碼頭壁 南段 · 水深 6 m|目標在能見度 7 m 外|林督導：這次是要你碰它，但要溫柔地碰。|空走 40 s|
|47|碼頭壁 中段 · 水深 10 m|目標在能見度 7 m 外|這一段沒有新對白，畫面上是目標名稱|沒有|
|65|碼頭壁 北段 · 水深 6 m|目標在能見度 7 m 外|這一段沒有新對白，畫面上是目標名稱|沒有|
|83|回投放點回收|目標在能見度 7 m 外|這一段沒有新對白，畫面上是目標名稱|空走 41 s|

## 節奏（改後）

|起點 s|做什麼|看到什麼|誰說話|空白|
|---:|---|---|---|---|
|0|碼頭壁 南段 · 水深 6 m|人已經在點上，看漂移或站穩|林督導：這次是要你碰它，但要溫柔地碰。|沒有|
|13|碼頭壁 中段 · 水深 8 m|人已經在點上，看漂移或站穩|這一段沒有新對白，畫面上是目標名稱|沒有|
|30|碼頭壁 北段 · 水深 6 m|人已經在點上，看漂移或站穩|這一段沒有新對白，畫面上是目標名稱|沒有|
|47|在北端上浮|下一個目標在眼前|這一段沒有新對白，畫面上是目標名稱|沒有|

