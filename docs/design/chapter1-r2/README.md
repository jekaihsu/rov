# R2：第一章（港口）四關，以冷開場為水準

每關一張聯絡表，第一格是冷開場的開場鏡頭（`docs/design/cold-open/02-establish-1366x768-playstation.jpg`），
其後依序是：開場定場鏡頭（地點字卡）、物理轉折、作業報告卡、結算畫面；C1-4 另有甲板兩項檢查、K1 複寫聯三拍與章末卡。
全部由 `simulator/tools/browser_chapter1_smoke.py` 以鍵盤實際飛完一關時拍下（1280×720，performance，真實模式）：

```bash
cd simulator
python tools/browser_chapter1_smoke.py --deck --docs ../docs/design/chapter1-r2 \
  --cold ../docs/design/cold-open/02-establish-1366x768-playstation.jpg
```

| 關卡 | 聯絡表 | 看得見的轉折 |
|---|---|---|
| C1-1 `c1_pier_level2` | `c1_pier_level2-contact-sheet.jpg` | 下到 12 m 能見度掉到約 1.5 m，A3 樁在雷射點後面才浮出來 |
| C1-2 `c1_hull_fouling` | `c1_hull_fouling-contact-sheet.jpg` | 船尾水流把機體帶向螺槳（漂移表），等甲板 LOTO 才准靠近 |
| C1-3 `c1_dropped_object` | `c1_dropped_object-contact-sheet.jpg` | 聲納上三個回波，只有一個是測量儀 |
| C1-4 `c1_signoff_exam` | `c1_signoff_exam-contact-sheet.jpg` | 趕著橫渡，纜線勾到 A3 樁；後退解開，改走 A2、A3 中間 |

## R0 八項

| # | 項目 | 第一章做法 |
|---|---|---|
| 1 | 30 秒內有事做 | 開場約 11 秒（黑幕 3.2 s＋定場 8 s，期間世界暫停，機體停在鏡頭裡的位置），交接後第一個提示就是下一個交付項 |
| 2 | 一次一個提示，用玩家自己的按鍵 | 提示只有一列，鍵帽來自目前的按鍵設定；被上鎖時改為「解鎖推進器」 |
| 3 | 指令從無線電來 | 林岑、周楷、方晴的台詞（`docs/story/lines.csv`），字幕列與語音同步 |
| 4 | 物理轉折 | 上表；都是既有物理（濁度、洋流、纜線勾樁），不改物理與 SDK 語意 |
| 5 | 20 秒提醒、120 秒上限 | 20 秒沒動靜再提醒一次；120 秒沒有進度由甲板收回（提早交件，照既有計分） |
| 6 | 只有玩家不在操控時才演 | 黑幕、定場、報告卡、K1 複寫聯、章末卡；轉折期間玩家一直在操控，只把輔助圖層收起 |
| 7 | HUD 漸進 | 雷射、聲納、張力表、漂移表只在對應轉折打開 |
| 8 | 收尾 | 報告卡（照片、讀數、獎章、角色評語）；C1-4 再接 K1 伏筆（K1-H01、複寫聯、港口電信斷線）與章末卡 |
