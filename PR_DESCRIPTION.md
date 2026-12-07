# 開場冷開 smoke：B 腿航段改在陽極下緣飛，慢機器上纜線也一定勾住

> **進行中**：13 m 在 PlayStation 版勾到陽極下方束帶，正在調整航段深度；本描述會在驗證完成後更新。

（本工作沒有對應的任務書編號；標題請審查者依慣例補上。）

## 問題

`simulator/tools/browser_cold_open_smoke.py` 在慢機器上偶爾在勾纏步驟失敗：腳本駕駛飛到 B 腿，
纜線卻沒有勾在 C 腿 12 m 陽極上（`assert state['beat'] == 'incident'` 失敗）。

## 原因

不是駕駛的航線，而是**等待時間加上深度**：

- C 腿 12 m 陽極的範圍約為 11.1–12.8 m。
- 纜線在載具等待時會慢慢上浮（餘纜離開下方）。開場的接近與 payoff 拖得越久（慢主機、駕駛迴圈遲鈍），
  纜線就越是從**陽極上方**接到 C 腿。
- 腳本的 `hold_depth` 目標 12 m，但死區 0.6 m，所以載具實際停在出生深度 11.5 m 就不再修正。
  以 11.5 m 往北飛時，纜線被拖過陽極頂端，不會勾住，載具一路飛過 B 腿（纜長足夠直達 B 腿）。

伺服器物理的無頭重現（`Simulator('cold_open_jacket')`，以與 `tests/test_cold_open.py` 相同的 RC 通道駕駛；
「等待」指在陽極旁定點或在出發點晚出發的秒數，之後往北飛）：

| 航段深度 | 等 0 s | 晚出發 40 s | 等 60 s | 晚出發 75 s | 等 120 s | 等 150 s | 等 200 s |
|---|---|---|---|---|---|---|---|
| 11.5 m（舊腳本實際深度） | 勾住 | 種子 1 未勾、種子 2 勾住 | **未勾**（種子 1、2） | **未勾**（種子 1、2） | 未勾 | 未勾 | 未勾 |
| 12.0 m | 勾住 | – | 勾住 | – | 勾住 | **未勾**（種子 1、2） | 未勾 |
| 12.5 m | 勾住 | – | 勾住 | – | 勾住 | 種子 1 勾住、種子 2 **未勾** | 未勾 |
| 12.8 m | 勾住 | – | – | – | – | 勾住（種子 1、2） | – |
| 13.0 m | 勾住（種子 1–3） | 勾住 | 勾住 | 勾住（種子 1、2） | 勾住（種子 1–3） | 勾住（種子 1–3） | 勾住 |
| 13.5 m | 勾住 | – | – | – | – | 勾住（種子 1、3） | – |

故事本身把接近段上限定在 110 s（`cold_open_model.js` 的 `approachLimit`），所以實際最長的等待大約是 110–120 s；
12 m 在這個範圍的邊緣，13 m 有充足餘裕。

## 做了什麼

只改 `simulator/tools/browser_cold_open_smoke.py`（測試駕駛），不動物理、場景、故事或協定：

- 新增 `TRANSIT_DEPTH = 13.0`、`TRANSIT_BAND = 0.25`（貼在陽極下緣下方 0.2 m，容許 12.75–13.25 m，
  上表中這整個範圍都勾得住），並在常數旁註明原因與量測依據。
- `Pilot.hold_depth` 與 `crab` 增加 `depth`／`band` 參數（預設值與原本相同：12 m、0.6 m），
  照片與 payoff 段的行為不變。
- 新增 `level()`：轉向北方後，先把深度修到 13 m ± 0.25 m 再出發（過了時限仍未到位會直接斷言失敗，訊息寫明深度）。
- 往 B 腿的各段、以及勾纏後的倒退（沿原路，也在同一深度）都保持在 13 m。
- 未勾住時的斷言訊息加上「no snag on the way to leg B」，並提示看 `trace-*.jsonl`。

## 如何驗證

本機（4 核心容器，Chromium 軟體繪圖）：

```bash
cd simulator && python -m unittest tests.test_cold_open
# Ran 7 tests in 49.754s  OK

cd .. && python tools/run_checks.py --changed --base HEAD
# check_matrix / agent_rules / test_encoding / test_power / test_protocol_doc / test_thermal /
# test_vendor_manifest / browser：全部 code 0
```

慢機器的確定性重現：在腳本副本裡，`photo()` 開始前先手離桿等待 75 s（模擬慢主機上拖長的接近段，
仍在 110 s 上限內），其餘完全相同，鍵盤版：

```text
舊腳本：AssertionError: {'pos': [12.753, -6.717, 11.482], ..., 'snags': [], 'beat': 'transit', ...}
        → 深度 11.48 m，飛過 B 腿（北 12.75 m），沒有勾纏 —— 正是回報的失敗
新腳本：Cold open browser check passed: none
        → 13.1 m 處、陽極北方約 4 m 勾住 J leg C anode 12m，倒退後脫開，接到序章
```

另外先前也試過把 Chromium CPU 節流 6 倍（`Emulation.setCPUThrottlingRate`），舊腳本仍會通過，
所以單純的 CPU 節流不足以重現；決定因素是開場拖長的時間。

未修改的腳本，正常執行（鍵盤 + PlayStation 手把兩個版本）：

```bash
cd simulator && python tools/run_browser_checks.py browser_cold_open_smoke
```

FINAL_RESULT

## 未完成或有疑慮

- 13 m 比故事台詞裡的「12 m 陽極」深 1 m。這只是測試駕駛選的航段深度（貼著陽極下緣），玩家不受影響。
- 只驗證到種子 1–3 與最長 200 s 的等待；如果之後調整纜線浮力或陽極幾何，`TRANSIT_DEPTH` 可能需要重新量。
- 我把晚出發 75 s 的重現放在腳本副本裡，沒有加進正式腳本（會讓檢查多花 75 s）。

## 後續（不在本 PR 範圍）

- **遊戲本身**：玩家如果在接近段磨蹭超過約 1 分鐘，再以 11.5 m 左右往北飛，同樣不會勾纏，故事會走
  「沒勾到」的結尾（`transitLimit` 之後）。這是否符合設計，請故事負責人決定（例如讓腳本台詞提示深度，或檢查纜線上浮速率）。
- 在一次實驗中，駕駛在陽極旁定點 90 s 期間，纜線在**接近段**就勾上陽極，之後倒退到陽極旁也一直沒脫開
  （`released: False`，張力約 118 N 卡住到 `incidentLimit`）。正常流程不會這樣飛，但玩家可能會；值得另開任務看釋放條件。
- `browser_cold_open_smoke.py` 第 48 行原本就超過 120 字元（不是本 PR 新增）。

🤖 Generated with [Claude Code](https://claude.com/claude-code)

https://claude.ai/code/session_01N551KtEbbqf23PJu3xZE4g
