# PH2　ROV、臍帶纜與工作船的共同試航

## 目標

讓駕駛從同一組物理狀態感受到露槳、船尾起伏、纜力與碰撞。實機操作語意及 SDK 介面維持相容。
依據[實機研究](../reference/real-rov-research.md)和[自有資料](../reference/own/README.md)區分已有資料與工程假設。
本階段先完成投放、自由飛行及回收，海中環境資產與生態另行檢討。

## 驗收

- [推進器](../reference/ph2-vehicle.md)按局部波面、實際槳軸及浸水區域求推力與力矩。離水後的軸速不能產生水中尾流。
- [定點](../reference/ph2-control.md)需有效定位。比較強流煞停與同時轉向的指令，保留深度與轉向的分配。
- [工作船](../reference/ph2-vessel.md)每個房間只有一艘。檢查六自由度回復力、三人同步下水、等待確認、回收、暫停與重設。
- [纜線](../reference/ph2-tether.md)以船尾為移動端，船端反力回饋工作船。測試斷纜、乾濕分段及[船殼接觸](../reference/ph2-contact.md)。
- [顯示與重播](../reference/ph2-viewer.md)遵循[協定](../../simulator/PROTOCOL.md)的選填船姿。驗證甲板走纜、濕端、延遲及舊錄影。
- [試航記錄](../reference/ph2-trials.md)提供起步、滑行、抵流、轉向、固定與移動纜端的對照，保留既有基準與門檻。

## 重現

在儲存庫根目錄執行 `python tools/run_checks.py --changed`。其餘在 `simulator/` 執行。

```sh
python -m unittest discover -s tests
python -m unittest discover -s tests -p 'test_ph2*.py'
node --test tests/test_ph2_vessel.mjs
python tools/run_browser_checks.py browser_vessel browser_smoke browser_menu_smoke
python -m tools.physics_bench.sea_trials --out output/ph2
```

這些對照用於檢查模型內部的一致性。海試需要同一時鐘上的搖桿、各槳、姿態、深度、定位、
船端與載具端張力、放纜長度、船姿及波浪。尚無足夠的同步實測可用來訂出實機誤差界限。
