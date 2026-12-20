# 工作船與船尾纜線的顯示

[主機模型](ph2-vessel.md)計算繫泊工作船與導纜點的位置。畫面在同一個模擬時刻取樣船體、
本機與同房間其他載具的水下纜線。這樣在影像延遲、斷訊凍結、暫停或回放時，纜線仍接在船尾。

## 座標與時間

- `state.vessel.pos` 是船中設計水線的北、東、下座標。Three.js 依序取負東、負下、北。
  船體四元數 `[w, x, y, z]` 由前、右、下轉至北、東、下，映射到 Three.js 為 `(-y, -z, x, w)`。
  船員、捲筒與投放點標籤跟著同一艘船。
- [state_buffer.js](../../simulator/viewer/state_buffer.js)在兩筆完整船姿間線性內插船中位置，
  以最短弧球面內插姿態。從封包的船中與導纜點距離得出力臂長度，沿當下船身中心線向後投影。
  若直接對兩筆導纜點座標做線性內插，轉動時導纜點會切入船體。
- 在封包時刻使用主機送來的 `vessel.spool`。畫面只修正取樣副本的 `tether.nodes[0]`，
  消除節點毫米取整的縫隙。卡纜、放纜改變節點數或斷纜時仍只固定這一端。斷口和載具側殘纜沿用原來的處理。
  超過最後一筆船姿時停在該筆，避免在等待新資料時自行推演船體。
- [示範錄製](../../simulator/tools/record_demo.py)與[預告片錄製](../../simulator/tools/trailer/bake.py)
  逐幀保留主機提供的完整 `vessel` 欄位，包含未取整的船姿和導纜點座標。水下纜線節點仍取整到公分，
  回放時以 `vessel.spool` 對齊船尾。主機未提供船姿時，錄製檔也省略此欄位。
- [甲板段](../../simulator/viewer/tether/deck_lead.js)從模型的 `TetherExit` 經 `TetherFairlead`
  跨過船尾舷緣，接到第一個水下節點。模型缺件時沿用備用捲筒。低畫質下，水下粗纜每秒重建
  20 次，在兩次重建之間只移動第一圈頂點，使粗纜、細線與甲板段保持連接。

## 適用範圍

[實機研究](real-rov-research.md)及[自有資料](own/README.md)未提供工作船甲板走纜的實測。
這段路徑依專案模型及船尾淨空估算，僅供顯示，未額外計入放纜長度、摩擦或張力。下水演出期間沿用原來的
船員動作與吊放鏡頭。結束後由主機船姿接手。游泳池、封閉水槽、箱網內走道和水下固定纜盤不建立工作船。
舊主機或舊回放沒有船姿時，水面工作船沿用原有的投放位置與輕微搖動，隱藏新增的甲板段。

## 驗證

在 `simulator/` 執行以下測試。

```bash
python -m unittest tests.test_ph2_replay
node --test tests/test_ph2_vessel.mjs tests/test_state_buffer.mjs tests/test_tether_outlet.mjs tests/test_surface_set.mjs
python tools/run_browser_checks.py browser_vessel
```

Node 測試讀取交付模型的船尾與捲筒節點，驗證姿態符號、短弧內插、共用船尾、斷纜、舊版資料與固定端點。
另將航程紀錄轉成 JSON 再載入，檢查向前播放及向後跳轉時兩段纜線的連接處。
瀏覽器測試在 `jacket_inspection` 等待升沉、橫搖、縱搖都改變，分別檢查改變前後的兩幀。
粗纜首圈及甲板段末圈與細線的容許間距為 0.1 mm。船尾剛體導纜點及封包節點各自以 1 mm 驗收，
包含封包取整誤差。這些數值只檢查畫面與模擬資料的一致性。
