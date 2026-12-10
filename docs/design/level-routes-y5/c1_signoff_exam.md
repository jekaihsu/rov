# C1 章末複查

座標是北、東、深度，公尺。北朝上。圓點是工單目標的順序，黃線是預期路線，綠虛線是纜線沿著這條路放出的走向，三角是出生點和朝向，方塊是纜盤。
照片和量測會在目標前停住，不會開進樁或船殼裡。節奏用 1.1 m/s 估算水平飛行。超過 20 秒才算空走。這不是物理改動。

## 對照開場

|問題|改前|改後|
|---|---|---|
|目標不在視野內|`a2_crack`、`b3_spall`、`quay_chip`、`recover`|沒有|
|超過 20 秒的空走|`a2_crack`、`recover`|沒有|
|走回頭路|看完碼頭要走回港心。|A2、橫渡、B3、沿壁往南，在壁端上浮。|
|纜線容易無意間繞樁|A2 之後穿到 B3，再去頂碼頭壁。|和 Level I 同一條外側車道，目視點在水裡。|
|地標不夠，迷路|人在港心，A2 在 30 m 外。|人在 A2 外側，和 Level I 同一組導標。|

- 改前：人在 (0, 0)，A2 在 30 m 外，之後要穿樁到 B3，再頂碼頭壁。
- 改前：定點目視卡在牆邊，停不穩。
- 改後：人在 A2 外側。裂痕、橫渡、B3、沿壁往南的目視和缺角，在壁端上浮。
- 目視圈放大到 2.2 m、停 4 秒，點在水裡。
- 和 Level I 同一條外側車道，導標還在。

改前能見度 7 m，改後 14 m。
改前全程約 123 秒，改後約 78 秒（含停留，不含解鎖和結算）。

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
<polyline points="278.7,372.1 278.7,352.6 213.8,177.3 343.6,138.4 239.7,79.9 278.7,99.4 278.7,365.6" fill="none" stroke="#9fd0c8" stroke-width="1.5" stroke-dasharray="5 4"/>
<polyline points="278.7,352.6 213.8,177.3 343.6,138.4 239.7,79.9 278.7,99.4 278.7,365.6" fill="none" stroke="#f0c36a" stroke-width="2"/>
<rect x="273.7" y="367.1" width="10" height="10" fill="#9fd0c8"/>
<polygon points="278.7,338.6 282.8,359.4 274.6,359.4" fill="#f4f0e6"/>
<circle cx="213.8" cy="177.3" r="5" fill="#e07a3d"/>
<text x="220.8" y="171.3" fill="#f4f0e6" font-size="11">1</text>
<circle cx="343.6" cy="138.4" r="5" fill="#e07a3d"/>
<text x="350.6" y="132.4" fill="#f4f0e6" font-size="11">2</text>
<circle cx="239.7" cy="79.9" r="5" fill="#e07a3d"/>
<text x="246.7" y="73.9" fill="#f4f0e6" font-size="11">3</text>
<circle cx="278.7" cy="99.4" r="5" fill="#e07a3d"/>
<text x="285.7" y="93.4" fill="#f4f0e6" font-size="11">4</text>
<circle cx="278.7" cy="365.6" r="5" fill="#e07a3d"/>
<text x="285.7" y="359.6" fill="#f4f0e6" font-size="11">5</text>
</svg>

## 走線（改後）

<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 680 460" width="680" height="460" role="img">
<rect width="100%" height="100%" fill="#0e1a24"/>
<text x="16" y="22" fill="#d7e6ea" font-size="14">改後</text>
<text x="16" y="40" fill="#8aa" font-size="11">北朝上。黃線是預期路線，綠虛線是纜線沿著這條路放出的走向，方塊是纜盤。</text>
<circle cx="309.2" cy="315.1" r="4" fill="#6a7b86"/>
<circle cx="348.8" cy="315.1" r="4" fill="#6a7b86"/>
<circle cx="507.2" cy="315.1" r="4" fill="#6a7b86"/>
<circle cx="546.8" cy="315.1" r="4" fill="#6a7b86"/>
<circle cx="309.2" cy="265.6" r="4" fill="#6a7b86"/>
<circle cx="348.8" cy="265.6" r="4" fill="#6a7b86"/>
<circle cx="507.2" cy="265.6" r="4" fill="#6a7b86"/>
<circle cx="546.8" cy="265.6" r="4" fill="#6a7b86"/>
<circle cx="309.2" cy="216.1" r="4" fill="#6a7b86"/>
<circle cx="348.8" cy="216.1" r="4" fill="#6a7b86"/>
<circle cx="507.2" cy="216.1" r="4" fill="#6a7b86"/>
<circle cx="546.8" cy="216.1" r="4" fill="#6a7b86"/>
<circle cx="309.2" cy="166.6" r="4" fill="#6a7b86"/>
<circle cx="348.8" cy="166.6" r="4" fill="#6a7b86"/>
<circle cx="507.2" cy="166.6" r="4" fill="#6a7b86"/>
<circle cx="546.8" cy="166.6" r="4" fill="#6a7b86"/>
<circle cx="309.2" cy="117.1" r="4" fill="#6a7b86"/>
<circle cx="348.8" cy="117.1" r="4" fill="#6a7b86"/>
<circle cx="507.2" cy="117.1" r="4" fill="#6a7b86"/>
<circle cx="546.8" cy="117.1" r="4" fill="#6a7b86"/>
<line x1="111.2" y1="107.2" x2="705.2" y2="107.2" stroke="#4e6874" stroke-width="3"/>
<polyline points="210.2,344.8 249.8,305.2 309.2,255.7 255.7,196.3 388.4,191.3 481.5,191.3 507.2,196.3 408.2,152.7 329.0,133.9 249.8,146.8" fill="none" stroke="#9fd0c8" stroke-width="1.5" stroke-dasharray="5 4"/>
<polyline points="249.8,305.2 309.2,255.7 255.7,196.3 388.4,191.3 481.5,191.3 507.2,196.3 408.2,152.7 329.0,133.9 249.8,146.8" fill="none" stroke="#f0c36a" stroke-width="2"/>
<rect x="205.2" y="339.8" width="10" height="10" fill="#9fd0c8"/>
<polygon points="260.5,296.2 247.2,312.8 241.9,306.4" fill="#f4f0e6"/>
<circle cx="309.2" cy="255.7" r="5" fill="#e07a3d"/>
<text x="316.2" y="249.7" fill="#f4f0e6" font-size="11">1</text>
<circle cx="255.7" cy="196.3" r="5" fill="#e07a3d"/>
<text x="262.7" y="190.3" fill="#f4f0e6" font-size="11">2</text>
<circle cx="388.4" cy="191.3" r="5" fill="#e07a3d"/>
<text x="395.4" y="185.3" fill="#f4f0e6" font-size="11">3</text>
<circle cx="481.5" cy="191.3" r="5" fill="#e07a3d"/>
<text x="488.5" y="185.3" fill="#f4f0e6" font-size="11">4</text>
<circle cx="507.2" cy="196.3" r="5" fill="#e07a3d"/>
<text x="514.2" y="190.3" fill="#f4f0e6" font-size="11">5</text>
<circle cx="408.2" cy="152.7" r="5" fill="#e07a3d"/>
<text x="415.2" y="146.7" fill="#f4f0e6" font-size="11">6</text>
<circle cx="329.0" cy="133.9" r="5" fill="#e07a3d"/>
<text x="336.0" y="127.9" fill="#f4f0e6" font-size="11">7</text>
<circle cx="249.8" cy="146.8" r="5" fill="#e07a3d"/>
<text x="256.8" y="140.8" fill="#f4f0e6" font-size="11">8</text>
</svg>

## 節奏（改前）

開場無線電在第一段。每一個有對白的節拍寫在「誰說話」。收工時還有一段，表裡沒有另列。

|起點 s|做什麼|看到什麼|誰說話|空白|
|---:|---|---|---|---|
|0|A2 樁 · 水深 10 m 裂痕|目標在能見度 7 m 外|林督導：考官還是我。照片要讓下一班的人看得懂，這就是考題。|空走 26 s|
|30|B3 樁 · 水深 14 m 剝落|目標在能見度 7 m 外|這一段沒有新對白，畫面上是目標名稱|沒有|
|53|碼頭壁南段 · 水深 12 m 缺角|目標在能見度 7 m 外|這一段沒有新對白，畫面上是目標名稱|沒有|
|74|碼頭壁中段 · 定點目視 6 秒|人已經在點上，看漂移或站穩|這一段沒有新對白，畫面上是目標名稱|沒有|
|86|回投放點回收|目標在能見度 7 m 外|這一段沒有新對白，畫面上是目標名稱|空走 37 s|

## 節奏（改後）

|起點 s|做什麼|看到什麼|誰說話|空白|
|---:|---|---|---|---|
|0|A2 樁 · 水深 10 m 裂痕|下一個目標在眼前|林督導：考官還是我。照片要讓下一班的人看得懂，這就是考題。|沒有|
|11|沿外側往北|下一個目標在眼前|這一段沒有新對白，畫面上是目標名稱|沒有|
|18|從樁間橫渡|下一個目標在眼前|這一段沒有新對白，畫面上是目標名稱|沒有|
|31|B 列外側|下一個目標在眼前|這一段沒有新對白，畫面上是目標名稱|沒有|
|39|B3 樁 · 水深 12 m 剝落|下一個目標在眼前|這一段沒有新對白，畫面上是目標名稱|沒有|
|46|碼頭壁中段 · 定點目視|人已經在點上，看漂移或站穩|這一段沒有新對白，畫面上是目標名稱|沒有|
|60|碼頭壁南段 · 水深 10 m 缺角|下一個目標在眼前|這一段沒有新對白，畫面上是目標名稱|沒有|
|71|在壁端上浮|下一個目標在眼前|這一段沒有新對白，畫面上是目標名稱|沒有|

