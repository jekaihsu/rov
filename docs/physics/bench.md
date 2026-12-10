# 100 Hz 物理操縱基準

這套測試回答兩件事：同一個操縱相較已審查版本改了多少，以及目前有哪些水池或文獻數據可供對照。第一版基準取自 main `ad62e04`；參考值與誤差帶於 2026-12-10 在 PA（#153）合併後的 main `f0d99c70` 上以 `regenerate.py` 重新產生（見「PA 換版」），同日再於 PB（#150，纜線彎曲剛度）分支上換版（見「PB 換版」）。自有資料目前只有合成示例，以下模擬數字都是暫定值。各案例使用 0.01 s 固定步長，含隨機過程的案例固定種子 1947。[資料清冊](../reference/own/README.md)

## 執行與判讀

從儲存庫根目錄執行。Numba 用於編譯正式纜線求解器，Matplotlib 僅用於離線繪圖。

```bash
python -m pip install -r simulator/requirements.txt -r simulator/tools/sysid/requirements.txt numba
python simulator/tools/physics_bench/run.py
(cd simulator && python -m unittest discover -s tests)
node --test simulator/tests/*.mjs
```

預設產物在 `simulator/tools/physics_bench/output/`，可用 `--out <目錄>` 指定位置。每個工況輸出完整逐步 CSV、PNG，另有 `summary.csv`。時間為該步積分結束時刻，coast 另含放桿瞬間。圖上點是版本庫裡的基準，實線是本次執行，四軸虛線是同級載具係數推算。`full_speed` 的俯仰與偏航上限是規格值，另有基準曲線。任一超帶時指令以非零狀態結束。單元測試逐案重新建立場景，比對兩次完整數值曲線與摘要，計時另驗預算。`full_speed` 是一般測試（PA 前曾標成預期失敗）。

## 工況與比較尺度

除拖纜、全場景與計時外，試驗從 20 m 深靜水開始，隔離纜力與環境干擾。位置使用 NED 公尺，機體速度使用 FRD，角度以 rad 表示。四軸階躍由分配器下達滿幅正向力或力矩，保留馬達延遲與六自由度耦合。

| 工況 | 量什麼、為什麼 | 目前參考（PA 後）與外部對照 |
|---|---|---|
| surge | 只積分前 4 s。末 1 s 均速，以及首次達到該均速 90% 的時間。PA 前偏航率約在 7 s 後超過 0.02 rad/s，所以只讀前 4 s；PA 後保留同一窗口以便前後比較 | 2.315 m/s、0.64 s（經銷商 4.5 節＝2.315 m/s）。同級水池 Table 4 在 85 N 為 0.72 m/s |
| sway / heave / yaw | 持續 8 s，末秒均值與首次達此值 63.2% 的時間，分辨阻尼及馬達起步改變 | 1.285 / 0.770 m/s、1.548 rad/s；0.23 / 0.14 / 0.10 s（經銷商側移 2.5 節＝1.286、垂直 1.5 節＝0.772 m/s）。同級水池 Table 4 為 0.63 / 0.71 m/s、3.6 rad/s |
| coast | 於第 4 s 鬆桿，保留剩餘馬達推力，只再積分 2 s。平均減速度是 (v0 − v2) / 2，另記 1 s 速度與 2 s 北向位移。不再使用 20 s 位移的 63.2% 時間 | 0.990 m/s²、0.632 m/s、1.617 m。舊的 20 s 滑行距離不能和這段 2 s 位移直接比較 |
| turn | A 檔定深，先 60% 偏航 8 s，再加 50% 前推 8 s。分別量原地角速率與穩定迴轉的水平速度／航向變化率 | 0.574 rad/s、2.835 m；未找到相同桿量與幾何的水池曲線 |
| depth / heading | A 檔用理想回授，分別加深 1 m、轉 45°；量正向超越百分比、末端偏差以及最後一次離開 ±5% 後的入帶時間，末段至少保持 1 s | 兩者超越 0%，穩定時間 3.80 / 1.35 s；現有研究確認控制語意，缺對應時間曲線 |
| bollard | 固定姿態、位置與速度，每步讀取實際馬達推力經配置矩陣投影的前向分量；量正前方靜態反力大小 | 288.4 N（約 29.4 kgf，經銷商稱前進最高 30 kgf）；同級機型公開前推規格 9 kgf（約 88 N），屬型錄量級 |
| cable | 放纜 6 / 10 m，各搭配 0.25 / 0.5 m/s 名義橫流與固定種子擾流。纜盤在原點，載具起點 (4,0,3)，先固定纜端沉定 2 s，再隨流自由漂移 10 s；每步把纜端力矩回饋載具，量端部張力峰值、均值和末端水平漂移 | 6 m 在兩流速的峰值為 1.45 / 19.09 N；10 m 為 0.82 / 3.11 N。文獻圖 8–9 是 15 m 纜、0.5 m/s 流、約 150 s 後約 30 N，分量／合力有讀圖歧義 |
| pile | 0.6 / 1.2 m/s 初速無動力正撞半徑 0.4 m 圓樁。依正式船體碰撞球第一次接觸與分離取樣，算反彈對地速度及動能損失比例（含接觸期間水阻、平移附加質量與轉動慣量）。仍呼叫 `World.vehicle_contact` 的懲罰力矩。PD（#151）尚未合併，合併後改走掃掠碰撞介面 | 0.330 / 0.655 m/s；損失 56.7% / 59.3%。樁材與保險桿剛度缺實測，依模擬曲線做回歸 |
| station | 定深、定點輔助，初速零，均勻 0.4 m/s 橫流 15 s。指定有效 DVL 與理想位置回授，以真值計算對初始鎖點的水平距離 | 峰值 0.0671 m、RMS 0.0302 m、末值 0.0014 m。這是控制器測試，感測器漂移、失鎖與實際定位精度另需量測 |
| stability | 從 1.5 m/s 前進做 600 s 中性浮力無動力滑行，每步檢查有限值與總動能；無外力做功時能量應單調下降 | 動能最大單步增加 3.5e-26 J（捨入），總位移 2.242 m |
| coupled_stability | 正式 open_water 場景，感測器、洋流、載具與纜線同步。解鎖定深及定點輔助，交替前後推 4 s、鬆桿 6 s，共 60,000 步。逐步檢查纜節點與剛體有限值、四元數單位長度與纜線完整性 | 動能峰值 0.138 J、均值 0.0212 J；最大水平偏移 0.604 m；張力峰值 3.91 N（7.74 s）、均值 0.396 N、RMS 0.503 N（PB 換版前 4.61 N、8.29 s）。帶動力時用這些統計量檢查發散，能量可隨馬達輸出增加。張力與動能不逐點比曲線（見「跨 CPU 與曲線穩定性」），深度與水平偏移仍逐點比 |
| full_speed | 滿推前進 60 s。俯仰振幅是期間最大絕對俯仰角，須小於 3°；偏航率是期間最大絕對偏航角速度，須小於 0.02 rad/s。上限是規格值，不放寬 | 俯仰 2.21°、偏航率 6e-15 rad/s（PA 前為 35.66°、0.746 rad/s 的已知失敗） |
| timing | 同一正式場景解鎖定點，暖機 100 步，量接著 500 個完整 Simulator.step 的呼叫執行緒 CPU 與牆鐘時間；排除 JIT、繪圖和檔案 I/O | 驗收平均單執行緒 CPU ≤2 ms。另列 p95、p99、最慢一步和超過 2 / 10 ms 的次數，方便區分平均成本和漏掉即時期限 |

**所有跨機型數字都是「類比參考、非 X1 事實」。** 四軸對照曲線使用同級實驗係數、85 / 85 / 120 N 與指定 20 N·m、0.076 s 馬達延遲；20 N·m 為比較條件。文獻極速是獨立的水池結果。滑行參考由同篇阻尼係數推算。纜長、供電、配置或起速不同時，差值無法直接當 X1 校正誤差。[von Benzon et al., JMSE 2022，Table 4、A1、Eq. 19](https://doi.org/10.3390/jmse10121898) · [T20 工況](../reference/t20-validation.md) · [拖纜來源與讀圖限制](../reference/tether-validation.md) · [型錄、閉迴路及 DVL 來源](../reference/real-rov-research.md)

## 更新參考

1. 新實測依自有資料規格保存原始資料、校正方式與條件，確認 manifest 的 synthetic 標記、軸向、量綱、纜長、供電、初速與控制模式。相同工況優先引用 X1 實測，逐筆保留來源與不確定度。[量測清單](../reference/x1-measurement-checklist.md)
2. 在改動前後各跑一次並保留不同的輸出目錄。先用舊參考判讀超帶項，再比較實測殘差。單純縮小跨機型差距，無法證明 X1 擬真度提升。
3. 需要換版時，先逐項對照 `docs/reference/real-rov-research.md` 與 `docs/reference/own/` 檢查新值是否合理（極速不超過額定、停止距離與轉向率合理、沒有和研究相反的退步）；不合理的項目不換版，改列為物理後續。全部核准後執行 `python simulator/tools/physics_bench/regenerate.py --basis "<commit、日期>"`（可先加 `--dry-run`）。它跑一次全部工況，印出每個指標的舊帶與新值並標出超出舊帶者，再用 `checkpoints(result)` 抽出前 20 步與 64 個等距原始步寫入 `curves/<case>.csv`，並依固定規則改寫 `bands.json`。這些小型數值檔是測試輸入。保留逐步輸出供審查，於本文件與 PR 說明列出超出舊帶的項目、前後值與物理理由。
4. 帶寬規則寫在 `regenerate.py`：摘要採基準值 ±5%，時間至少一個 tick；超越量 ±0.5 個百分點，末端偏差 ±0.001；`full_speed` 上限、stability 能量門檻與計時預算是固定值，不由執行結果推導。曲線以各欄基準峰值的 5% 作絕對容差，避免過零點的相對誤差失真。換版後用 `cross_kernel.py` 重做跨 CPU 檢查（下節），它套用兩條規則並在違反時以非零狀態結束：(1) 每個摘要指標從基準值到較近帶緣的距離至少是跨核心最大差距的 10 倍（`STABLE_MARGIN`；下緣為 0 的非負量只看上緣）；(2) 曲線欄位在所有核心下的完整逐步最大偏差不超過其容差的 10%（`STABLE_FRACTION`）才逐點比對，否則列入 `bands.json` 的 `statistics_only_columns`，改以有物理意義的統計量（峰值、均值、RMS、峰值時刻）加入摘要指標。再重新執行上述三組指令。CPU 與牆鐘耗時請附 CPU 型號、Python 與 Numba 版本；筆電需在目標硬體另測。
5. `full_speed` 的 3° 與 0.02 rad/s 是規格上限。不要為了讓它通過而放寬上限；若日後物理改動使它失敗，修物理，或在 `EXPECTED_FAILURES` 註明原因並開後續。

## PA 換版（2026-12-10）

基底：main `f0d99c70`（PA #153 合併），合併進本分支為 `1b2e1e96`。指令：`python simulator/tools/physics_bench/regenerate.py --basis ...`，帶寬規則同上。Intel Xeon 2.10 GHz、Python 3.13.18、NumPy 2.5.3、Numba 0.68.1。

另在 PA 前一個 main `f1f36e68` 上用舊參考跑一次：除 coupled_stability（及這台機器上邊緣的計時）外全部通過，所以下列除 coupled_stability 外的變化都來自 PA。

**與研究對照（極速是經銷商數字，見研究報告；非 X1 實測）**：前進 2.315 m/s 對 4.5 節＝2.315 m/s；側移 1.285 m/s 對 2.5 節＝1.286 m/s；垂直 0.770 m/s 對 1.5 節＝0.772 m/s；繫纜前推 288.4 N（29.4 kgf）對經銷商「前進最高 30 kgf」；全速 60 s 俯仰 2.21°、偏航率 6e-15 rad/s。沒有任何一軸超過額定，也沒有和研究方向相反的退步，所以全部換版，沒有列為 PA 後續的項目。

超出舊帶的摘要指標（舊值為舊帶中心）：

| 指標 | 舊值〔舊帶〕 | 新值 | 物理理由 |
|---|---|---|---|
| surge.t90_s | 0.60 s〔0.57, 0.63〕 | 0.64 s | PA 的推力改為轉速一階響應（0.0505 s）、T∝n\|n\|，並含前進比損失；接近極速時推力餘裕變小，最後 10% 較慢。穩態 2.315 m/s 仍在帶內，研究所述「零點幾秒達九成極速」不變 |
| coast.speed_1s | 0.575 m/s〔0.546, 0.604〕 | 0.632 m/s | PA 把前進二次阻尼改成對「扣除裝機損失後的實際推力」擬合，阻尼係數變小，滑行較長；PA 任務書明載。平均減速 0.990 m/s² 仍在帶內 |
| coast.distance_2s | 1.446 m〔1.374, 1.518〕 | 1.617 m | 同上。研究的 0.3 m 滑行是 13.5 kg 的 Heavy 從 0.72 m/s 鬆桿，不能直接套到 30 kg、2.3 m/s 的 X1；X1 滑行距離列在實測清單 |
| sway.rise63_s | 0.26 s〔0.247, 0.273〕 | 0.23 s | PA 把 X1 側移附加質量由 25 kg 改為 15 kg，等效慣量變小，起步較快；穩態 1.285 m/s＝2.5 節 |
| turn.underway_radius_m | 2.395 m〔2.275, 2.515〕 | 2.835 m | 原地轉速不變（0.574 rad/s）；邊走邊轉時水平速度幾乎不變（1.59→1.61 m/s），偏航率由 0.662 降為 0.567 rad/s。三軸附加質量相同後，前進－側移差產生的 Munk 偏航力矩消失（它原本使迴轉收緊），且轉動阻尼仍按繫樁力矩擬合。沒有對應水池資料 |
| station.rms_m | 0.0335 m〔0.0319, 0.0352〕 | 0.0302 m | PA 重新調整定點迴路（積分 0.5、阻尼項讀濾波後 DVL 速度），抗 0.4 m/s 橫流時誤差較小；峰值 0.0671 m 在帶內。研究沒有公分級定點精度數字 |
| station.final_m | 0.0088 m〔0.0084, 0.0093〕 | 0.0014 m | 同上，積分作用把穩態誤差消得更乾淨 |
| cable_10m_0.5ms.peak_N | 2.911 N〔2.766, 3.057〕 | 3.115 N | PA 的阻尼改用相對水速並含洋流加速度搬運項，載具更貼近水流漂移（4.556→4.659 m），纜形與峰值隨之改變。均值在帶內；仍遠低於文獻 15 m 纜、0.5 m/s、約 30 N 的量級 |
| stability.distance_m | 2.053 m〔1.950, 2.156〕 | 2.242 m | 與 coast 同一原因（前進二次阻尼變小）。動能每步仍不增加（最大 3.5e-26 J，捨入） |
| coupled_stability.peak_J | 0.163 J〔0.155, 0.172〕 | 0.138 J | PA 前的 main `f1f36e68` 已在帶外（0.202 J），來自 ad62e04 之後的 Y1 配平、Y3 效能與場景合併；PA 又改了定點增益。屬控制器行為，沒有研究數字 |
| coupled_stability.max_excursion_m | 0.567 m〔0.539, 0.595〕 | 0.604 m | 同上（PA 前 0.392 m）。逐段檢查：每段鬆桿後 3 s 的定點內偏移變化平均 1.1 cm、最大 3.2 cm，定點有守住；偏移成長是 60 次前後推後重新鎖點位置的累積，不是定點漂走 |
| coupled_stability.peak_N | 5.471 N〔5.198, 5.745〕 | 4.606 N | 同上（PA 前 4.208 N） |

只有曲線超出 5% 峰值容差、摘要仍在帶內的工況：heave（附加質量 30→15 kg，暫態較快）、yaw（轉動附加慣量與轉速延遲）、bollard（推力隨轉速一階上升，穩態因裝機損失 293.2→288.4 N）、cable_6m_0.5ms 與 cable_10m_0.25ms（相對水速阻尼）、pile_0.6ms 與 pile_1.2ms（接觸前後的水阻與附加質量改變接觸力時序）。

## PB 換版（2026-12-10）

基底：`task/PB-tether-physics` `e0c405d9`（已合併 main `ec6e684c`）。指令：`python simulator/tools/physics_bench/regenerate.py --basis ...`，帶寬規則不變。Intel Xeon 2.10 GHz、Python 3.13、NumPy 2.5.3、Numba 0.68.1。

逐項歸因（在記憶體中逐一關掉 PB 的新項，未提交）：甲板摩擦與浮套（預設 0 m²）對所有工況沒有影響；拖纜工況的 harness 不傳角速度，所以 ω × r 只進 coupled_stability；超帶與曲線變化全部來自離散彎曲剛度 EI = 0.004 N·m²（暫定，非 X1 實測）。把 EI 設 0、其餘 PB 改動保留時，coupled_stability 的 peak_N 為 4.614 N（8.29 s），回到舊帶內。

超出舊帶的摘要指標：

| 指標 | 舊值〔舊帶〕 | 新值 | 物理理由 |
|---|---|---|---|
| coupled_stability.peak_N | 4.606 N〔4.376, 4.837〕 | 3.913 N | 舊模型的纜線沒有彎曲剛度，鬆弛段可以折成尖角，再被一下拉直，端點出現一次「甩直」尖峰。真實纜有有限 EI，折角處帶剪力，拉直的過程較平順，所以這次尖峰變低。均值 0.396 N（+0.3%）、RMS 0.503 N（+0.3%）在帶內，代表平常的纜力沒有被改變，只有瞬間尖峰受影響。研究報告沒有這個工況的尖峰數字 |
| coupled_stability.peak_time_s | 8.29 s〔7.876, 8.705〕 | 7.74 s | 同上，最高尖峰換成同一段推進裡較早的一次 |

只有曲線超出容差、摘要仍在帶內：cable_10m_0.25ms 與 cable_10m_0.5ms 的 gland_N（10 m 纜在橫流中的鬆弛彎段近載具端，EI 帶來的剪力使端點力小幅改變；mean_N +0.9%）。cable_6m 兩組摘要變化小於 0.2%，連同 coupled_stability 一起由 `regenerate.py` 重寫曲線。

**限制，請審查者注意**：peak_N 是單一甩直事件，對 EI 不是單調的。同一工況 EI = 0／0.001／0.002／0.004／0.008 的 peak_N 為 4.61／4.42／4.37／3.91／4.46 N，0.008 時峰值換到 74.92 s。第二高的尖峰（74.93 s）是 3.836 N，只比最高值低 2%，因此參數變動時峰值時刻可能在 7.74 s 與 74.92 s 間跳動。這說明「EI 使尖峰較低」只對目前暫定值成立，不能推論成單調關係；EI 待 X1 三點彎曲試驗補上。

跨核心（同上方法，預設、Prescott、Nehalem、Sandybridge、Haswell 各 1 執行緒）：`cross_kernel.py compare` exit 0。coupled_stability 摘要最大相對差 1.0e-3（max_excursion_m），peak_N 6.4e-10，peak_time_s 0；各核心第二高尖峰同為 3.836 N（74.93 s），軌跡約 22.4 s 才開始分岔，所以 7.74 s 的峰值跨 CPU 穩定。逐點欄位：excursion_m 0.075 倍容差（< 0.1）維持逐點；gland_N 與 hull_kinetic_J 本來就列在 `statistics_only_columns`。

**10% 阻力敏感度仍抓得到**：記憶體中 `cd_normal` × 1.1 後，coupled_stability 失敗（peak_time_s 74.92 超出〔7.353, 8.127〕；excursion_m 曲線超出容差），cable_10m_0.5ms 也失敗（mean_N 1.825 N 超出〔1.629, 1.801〕；gland_N 曲線超出容差）。和 PA 換版時相比，coupled_stability 改由峰值時刻與偏移曲線抓到，peak_N 本身只變 −1.5%（3.853 N）；這更突顯上一節「以參數敏感度推導帶寬」的後續。

## PE 換版（2026-12-10）

基底：`task/PE-sensors` `7df5ba1b`（已合併 main `24ced038`）。指令：`python simulator/tools/physics_bench/regenerate.py --basis ...`，帶寬規則不變。只有用擬真感測層的 coupled_stability 變動（timing 為固定預算）；其他工況逐位元不變，曲線未改寫。

逐項歸因（在記憶體中逐一關掉 PE 的新項，未提交；全部關掉時與 main 逐位元相同：0.1376 J／0.604 m／3.913 N／7.74 s）：

| 只開啟 | peak_J | max_excursion_m | peak_N | mean_N | peak_time_s |
|---|---|---|---|---|---|
| 全關（＝main） | 0.1376 | 0.604 | 3.913 | 0.396 | 7.74 |
| 各儀表獨立亂數流 | 0.1548 | 0.733 | 3.668 | 0.397 | 120.84 |
| 加速度造成的姿態誤差（τ 10 s） | 0.1376 | 0.604 | 3.913 | 0.397 | 74.93 |
| 壓力＋垂向加速度垂速 | 0.1380 | 0.607 | 4.355 | 0.397 | 7.74 |
| 陀螺偏差進角速度迴路、溫漂 | 0.1376 | 0.604 | 3.84–3.89 | 0.396 | 7.74／74.93 |
| 全開（新參考） | 0.1590 | 0.721 | 3.766 | 0.398 | 120.84 |

超出舊帶的摘要指標：

| 指標 | 舊值〔舊帶〕 | 新值 | 物理理由 |
|---|---|---|---|
| coupled_stability.max_excursion_m | 0.604 m〔0.574, 0.634〕 | 0.721 m | 來自亂數流分開後換了一組 DVL 雜訊序列（只換亂數流就到 0.733 m）。PA 已說明此值由航位推算雜訊序列主導、對種子敏感。定深加定點量測（jacket_inspection、0.5 節、seed 3）水平最大／RMS 12.8／7.4 mm，main 31.8／20.5 mm |
| coupled_stability.peak_J | 0.138 J〔0.131, 0.144〕 | 0.159 J | 同上，新的雜訊序列讓某次重新鎖點時的修正較大；均值 0.0216 J（+1.8%）在舊帶內 |
| coupled_stability.peak_N | 3.913 N〔3.717, 4.109〕 | 3.766 N（帶內） | 帶內，但峰值換成 120.84 s 的另一次甩直 |
| coupled_stability.peak_time_s | 7.74 s〔7.353, 8.127〕 | 120.84 s | 新雜訊序列（只換亂數流即為 120.84 s） |

與研究對照：V6 宣稱定深 ±1 cm（研究報告 §模式語意）；同一定點量測的深度最大偏移 1.7 mm（main 0.8 mm），航向最大 0.23°（main 0.21°）。沒有和研究方向相反的退步。

**審查時改掉的兩個暫定值**：(1) PE 原版以壓力差分濾波估垂速，2 mm 量化階一次翻轉就讓定深阻尼項跳 0.0125 m/s，五個 BLAS 核心之間 15 s 內就分岔到毫米級（peak_J 跨核心差 7.7%、peak_N 13%）；改成垂向加速度預測、壓力修正的互補濾波（τ 0.5 s）後降到 0.2%／1.6%。(2) 姿態濾波的加速度計修正時間常數 0.7 s 讓估計值兩秒內就完全跟著視重力傾斜，每次推進都讓機體實際俯仰數度，SDK 港口逐樁範例因此在樁腳失鎖、照片偏 0.85 m（上限 0.8，main 0.45）；改成陀螺主導的 10 s。

**跨核心（預設、Prescott、Nehalem、Sandybridge、Haswell 各 1 執行緒）——未解決**：摘要相對差 peak_J 1.8e-3、mean_J 5.6e-5、max_excursion_m 9.4e-4、peak_N 1.6e-2、mean_N 1.4e-4、rms_N 2.1e-4；excursion_m 逐點 0.024 倍容差。`cross_kernel.py compare` **以 exit 1 結束**：7.77 s 的早期甩直（3.705 N，各核心相同）和 120.84 s 的晚期甩直（預設 3.766、Prescott 3.775 N）幾乎同高，Nehalem、Haswell、Sandybridge 上晚期那次較低，peak_time_s 變成 7.77 s，**在這三個核心上單元測試會失敗**。peak_N 帶緣距離 0.188 N 也小於 10 倍跨核心差距。未放寬帶寬、未改基準工況；需要審查者決定（建議的後續：coupled_stability 改比多個感測種子的統計量）。

**10% 阻力敏感度**：記憶體中 `cd_normal` × 1.1，cable_10m_0.5ms 失敗（mean_N 1.825 N 超出〔1.629, 1.801〕；gland_N 曲線超出容差），coupled_stability 也失敗（peak_time_s 7.88 s；peak_N 3.590 N）。但後者同樣是靠上述雙峰跳動抓到，不是穩定的敏感度。

## 跨 CPU 與曲線穩定性（2026-12-10）

CI 的 GitHub runner 在 coupled_stability 的 gland_N 逐點曲線上失敗（同一點本機 Prescott 核心也重現）。耦合纜線＋定點迴路約 8 s 後會把浮點運算順序的差異放大成張力尖峰出現在不同 tick，所以單一機器產生的逐點帶不適合跨 CPU 基準。量測方法：

```bash
for k in Prescott Nehalem Sandybridge Haswell SkylakeX; do for t in 1 4; do
  OPENBLAS_CORETYPE=$k OPENBLAS_NUM_THREADS=$t python simulator/tools/physics_bench/cross_kernel.py run out/${k}_$t
done; done
python simulator/tools/physics_bench/cross_kernel.py run out/default            # 本機預設核心（SkylakeX）
<NumPy 連到 netlib BLAS 的 python> simulator/tools/physics_bench/cross_kernel.py run out/refblas
python simulator/tools/physics_bench/cross_kernel.py compare out --base default
```

OpenBLAS 0.3.34；`Prescott` 在這版選到 Katmai 核心，`Zen` 會選到 Haswell 核心所以不另列。參考 BLAS 為 Debian netlib BLAS／LAPACK 3.12，NumPy 2.5.3 以 `-Dblas=blas -Dlapack=lapack` 重新編譯。每個核心的 1 與 4 執行緒逐位元相同。下表是各核心相對預設核心的最大偏差：摘要為相對差，曲線欄位為完整 100 Hz 軌跡最大偏差除以該欄逐點容差。

| 核心 | peak_J | mean_J | max_excursion_m | peak_N | mean_N | rms_N | peak_time_s | gland_N 逐點 | hull_kinetic_J 逐點 | 其他曲線欄位最大 | 其他摘要最大 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| Prescott（Katmai） | 3.9e-4 | 5.8e-5 | 1.1e-4 | 5.4e-10 | 2.0e-5 | 1.4e-5 | 0 | 22.9× | 0.16× | 0.0082×（coupled excursion_m） | 1.3e-7（cable_10m_0.25ms.mean_N） |
| Nehalem | 3.9e-4 | 1.4e-5 | 2.3e-4 | 3.5e-10 | 7.1e-5 | 1.1e-4 | 0 | 14.6× | 0.12× | 0.0065× | 2.0e-7 |
| Sandybridge | 6.8e-8 | 4.6e-5 | 5.0e-5 | 7.0e-10 | 1.0e-5 | 7.0e-5 | 0 | 8.4× | 0.14× | 0.0046× | 1.5e-7 |
| Haswell | 3.9e-4 | 2.8e-5 | 7.3e-5 | 3.3e-10 | 5.2e-7 | 8.4e-5 | 0 | 9.7× | 0.19× | 0.0087× | 2.3e-8 |
| SkylakeX | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| 參考 BLAS | 7.9e-10 | 1.1e-5 | 6.4e-5 | 7.5e-12 | 5.9e-5 | 5.5e-5 | 0 | 14.1× | 0.14× | 0.0066× | 8.4e-8 |

結論：只有 coupled_stability 的 gland_N（最多 23 倍容差）與 hull_kinetic_J（0.19 倍，超過 0.1 的穩定門檻）不適合逐點比對，列入 `statistics_only_columns`，改比張力峰值、均值、RMS、峰值時刻與動能峰值、均值。這些統計量跨核心最大相對差 3.9e-4，離 5% 帶緣超過 100 倍；張力峰值在 8.29 s，早於軌跡開始分岔的約 8.5 s，第二高的尖峰只有 4.05 N，所以峰值時刻穩定。其他所有工況的曲線欄位最大只到容差的 0.009 倍，維持逐點比對；摘要最大相對差 2e-7（近零量 heading.final_error、full_speed.yaw_rate 為捨入層級，帶寬是絕對值）。`cross_kernel.py compare` 對目前的 `bands.json` 以 exit 0 通過兩條規則。

**仍能抓到真的物理退步**：只在記憶體中把纜線法向阻力係數 `cd_normal` 乘 1.1（未提交），coupled_stability 的 `check()` 失敗：peak_N 4.129 N 超出〔4.376, 4.837〕，水平偏移曲線也超出容差。均值與 RMS 張力只變 +1.1% 與 +0.8%，在 5% 帶內；同樣的擾動在 cable_6m_0.5ms 只讓峰值 −1.9%、均值 +2.4%，該工況仍通過。也就是說 5% 帶對 10% 阻力係數的敏感度主要靠張力峰值，這是既有帶寬設計的限制，列為後續（以參數敏感度推導帶寬），本 PR 不改。

離線工具重用 #111 的一維 `scalar_response`。`glide_time` 仍留在 `reference.py`，供和文獻的整段滑行位移對照；它不再當作 coast 的通過條件，因為 20 s 位移的 63.2% 時間會跟著 8 s 滿推後的偏航相位改變。[#111 程式版本](https://github.com/jekaihsu/rov/blob/5ace3fc28f0da0836307f25f59f7367914d575f6/simulator/qysim/model_o.py) · [#112 程式版本](https://github.com/jekaihsu/rov/blob/eed103a5ca27d8fa660d377f8f43ee2698ae1781/simulator/tools/sysid/field.py)
