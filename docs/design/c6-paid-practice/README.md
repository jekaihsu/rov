# 有薪實練與林岑的原件

[任務規格](../../tasks/C6-paid-practice.md)　·　[聯絡表](contact-sheet.jpg)

| 看板改前 | 看板改後 |
|---|---|
| [![原版](before.jpg)](before.jpg) | [![實練入口](board.jpg)](board.jpg) |
| 工單近景調整前 | 工單近景調整後 |
| [![近景植被穿過機身](before-order.jpg)](before-order.jpg) | [![保留工作區](case-order.jpg)](case-order.jpg) |

上排以 #183 的 `b90ebd92` 為起點。下排兩張均有新增的信封，下排左圖用來重現本次調整預覽布景前的遮擋。只在工單預覽排除與機身重疊的布景類別，實際潛航的模型、碰撞與動力學沿用原場景。

## 操作路線

1. 一般玩家從[劇情頁](journal.jpg)用肩鍵切到有薪實練。這張截圖使用已做過一次水池工單的臨時存檔，第一張顯示重接報酬。公司版也能從[看板](board.jpg)直接跳到[短工單](shifts.jpg)。
2. [決定接案](brief.jpg)後在池內[穩住五秒](trim.jpg)，回收[查看薪資](paid.jpg)，再回[同一張工單](repeat.jpg)核對上次實領和下一趟基本報酬。此段以輔助模式配合鍵盤和伺服器即時模擬拍攝。只在截取懸停畫面時暫停，不寫入位置或速度。
3. 十月打開[林岑的信封](case-copy.jpg)，再[對照風場原件](case-original.jpg)。故事驗收採可重現的測試存檔，11.9 m 和 4,160 元來自該檔內的測試交件記錄。讀取不改變報酬或存檔。

## 重現

在儲存庫根目錄執行下列指令，影像產生於 `simulator/output/paid-practice` 和 `simulator/output/case-notes`，不覆蓋此處選片。全部為 1600×900 遊戲介面截圖，使用效能畫質與軟體 WebGL。此組介面證據無法推定硬體幀率或實機反應。

```sh
python simulator/tools/run_browser_checks.py browser_shift_journal browser_paid_practice browser_career_case_notes
node --test simulator/tests/test_career*.mjs
```
