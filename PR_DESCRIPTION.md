# Cold open smoke: make the snag step reliable on slow machines

## 做了什麼

`simulator/tools/browser_cold_open_smoke.py` 有時在 snag 步驟失敗：腳本駕駛飛到 B 腿，纜線卻沒有勾到 C 腿陽極。
只改測試腳本，物理、纜線、劇本與 SDK 都沒動。

### 原因

1. **截圖時搖桿仍在推。** 聯絡表（contact sheet）用的小截圖 `Run.frame()` 是在 `steer()`／`crab()` 的操控迴圈
   裡面拍的，拍的時候搖桿保持上一次的推量。本機（4 核、不忙）的 trace 裡，transit 期間取樣就有 12.3→15.1 s、
   15.4→18.2 s 這種約 2.8 s 的空檔，正好是每 6 s 一張截圖。慢機器上截圖更久，載具就在沒有修正的情況下
   全推衝過陽極。
2. **轉向步驟在陽極旁邊來回鋸。** 轉北時用 `crab(turn_at, settle=True)` 要求「到點且停穩」。操控迴圈一變慢，
   鍵盤的全有全無推力加上 `lead=1.5 s` 會形成極限環，載具在陽極旁南北來回最多 40 s，把已經繞過陽極的纜線
   拉直（原本註解已警告往南飛回拍照點會發生這件事）。之後再往北飛就勾不到。

### 修改

- `Run.frame(pilot)`：拍聯絡表截圖前先把搖桿回中（`pilot.stop()`），在「拍陽極」與「倒退脫困」這些迴圈中，截圖不再讓載具盲飛。
- `Run.filming`：從 `transit` 開始到勾住為止不拍聯絡表截圖。光是回中還不夠：截圖很慢時，往北的飛行會變成
  一小段一小段的走走停停，纜線從沒被拉緊拖過陽極，所以不會勾上（見下方模擬）。勾住後恢復拍攝；
  `05-snag-incident` 等節拍截圖不受影響。
- 轉北改成原地轉向 `face(run, pilot, 0, done=moved_on)`，不再在陽極旁「到點並停穩」；第一段往北的 `crab` 會順便
  側移到西面航線上。
- `ensure_unlocked(run, pilot, state)`：迴圈把剛讀到的狀態傳進去，不再每次決策多做一次 `page.evaluate`，
  慢機器上的迴圈週期因此變短。

斷言一條都沒放寬：仍要求 `beat == 'incident'`、`snags == ['J leg C anode 12m']`、且在 B 腿前 3 m 以南被勾住。

## 如何驗證

### 1. 用真實物理重現（不開瀏覽器）

我把測試的駕駛邏輯（`crab`／`face`、鍵盤全有全無 0.6 推量或手把比例推量、`lead`、死區）逐行搬到 Python，
直接驅動 `qysim.engine.Simulator('cold_open_jacket', seed=…)`。可調參數有：決策週期、每 6 s 一次的截圖停頓
（停頓時搖桿保持或回中），以及世界 seed（瀏覽器每個房間的 seed 都不同）。這只是臨時的實驗腳本，沒有提交。
以下數字是「沒勾到、飛到 B 腿」的次數：

| 條件（每格 seed × 鍵盤／手把） | 原本 | 本 PR |
|---|---|---|
| 決策 0.35 s，每 6 s 停頓 5 s（16 次） | 8/16 miss（搖桿保持） | 0/16（回中） |
| 決策 0.3／0.5 s，停頓 8 s，回中（40 次） | — | 舊轉向 1/40，新轉向 **0/40** |
| 決策 0.8 s，停頓 8 s，回中（20 次） | — | 舊轉向 6/20，新轉向 4/20 |
| 決策 1.5 s，無停頓（20 次） | 12/20 | — |
| 停頓 8–12 s 且回中，但 transit 期間照拍（32 次） | — | 30/32 miss，所以 transit 期間改成不拍 |

### 2. 瀏覽器檢查

```
cd simulator
ROV_CHROMIUM=/opt/pw-browsers/chromium python tools/run_browser_checks.py browser_cold_open_smoke
# 修改前（基線，本機不忙）：PASS in 200 s
# 修改後，另有 4 個模擬程序佔滿 4 核，ROV_BROWSER_TIMEOUT_SCALE=3：PASS in 212 s
# 修改後，另有 6 個 busy loop，ROV_BROWSER_TIMEOUT_SCALE=4：PASS 189.2 s、PASS 190.6 s
```

修改後兩個變體（鍵盤、PlayStation 手把）transit 期間的最大取樣間隔是 0.26 s／0.33 s，修改前約 2.8 s。勾住位置是 (-1.29, -7.11) 與 (-2.35, -6.91)，與修改前相同區域。

```
python tools/run_checks.py --changed --base abl2-base-r8vx
# check_matrix, agent_rules, test_encoding, test_power, test_protocol_doc, test_thermal, test_vendor_manifest, browser: 全部 code 0
```

（本機沒有 `origin/main`，所以用 `--base` 指定這個分支的基底。）

## 未完成或有疑慮

- **本機無法讓原腳本在瀏覽器裡失敗**：在同樣 6 個 busy loop 的負載下，原腳本也跑了兩次，兩次都 PASS（214.9 s、
  218.0 s）。所以原因是根據 trace 中的截圖空檔與上面的物理重現推斷出來的，不是在瀏覽器裡直接觀察到失敗。
- 決策週期本身若慢到約 0.8 s 以上（不算截圖），物理重現裡仍有約 20% 沒勾到。本機實測的週期約 0.25–0.33 s。
  如果還有更慢的機器（例如純軟體 GL、每幀數秒），可能需要讓駕駛邏輯本身對週期更穩健，這次沒做。
- 新駕駛在 transit 期間不拍聯絡表，所以聯絡表上 transit 那段會少幾張圖。

## 後續

- 可考慮把 `crab()` 改成依實測的決策間隔調整的控制器。我試過直接把間隔加進 `lead`，結果更差，所以沒放進來。

🤖 Generated with [Claude Code](https://claude.com/claude-code)

https://claude.ai/code/session_01N551Kw85mcjmTkex9WepnP
