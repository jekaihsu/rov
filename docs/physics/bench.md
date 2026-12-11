# 100 Hz 物理操縱基準

這套測試回答兩件事：同一個操縱相較已審查版本改了多少，以及目前有哪些水池或文獻數據可供對照。第一版基準取自 main `ad62e04`；參考值與誤差帶於 2026-12-10 在 PA（#153）合併後的 main `f0d99c70` 上以 `regenerate.py` 重新產生（見「PA 換版」），同日再於 PB（#150，纜線彎曲剛度）分支上換版（見「PB 換版」）；2026-12-11 在 main `24ced038` 上把 coupled_stability 的張力統計改為良定指標（見「張力統計改版」）；PD（#151，掃掠船體碰撞）再換 pile 兩組（見「PD 換版」）。自有資料目前只有合成示例，以下模擬數字都是暫定值。各案例使用 0.01 s 固定步長，含隨機過程的案例固定種子 1947。[資料清冊](../reference/own/README.md)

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
| pile | 0.6 / 1.2 m/s 初速無動力正撞半徑 0.4 m 鋼樁，走引擎同一個掃掠碰撞介面（`HullContact`，PD #151）。接觸前一步讀入射動能，第一個脫離步讀反彈對地速度及動能損失比例（含接近途中的水阻）。contact_N 是該步法向衝量除以步長 | 0.101 / 0.207 m/s；損失 95.1% / 95.4%。到樁時法向速度 0.46 / 0.94 m/s，反彈為 0.22 倍＝暫定濕接觸鋼的恢復係數；兩舷浮筒同時受力，不產生偏航。係數缺實測（見實測清單「PD 碰撞與網衣待量測」） |
| station | 定深、定點輔助，初速零，均勻 0.4 m/s 橫流 15 s。指定有效 DVL 與理想位置回授，以真值計算對初始鎖點的水平距離 | 峰值 0.0671 m、RMS 0.0302 m、末值 0.0014 m。這是控制器測試，感測器漂移、失鎖與實際定位精度另需量測 |
| stability | 從 1.5 m/s 前進做 600 s 中性浮力無動力滑行，每步檢查有限值與總動能；無外力做功時能量應單調下降 | 動能最大單步增加 3.5e-26 J（捨入），總位移 2.242 m |
| coupled_stability | 正式 open_water 場景，感測器、洋流、載具與纜線同步。解鎖定深及定點輔助，交替前後推 4 s、鬆桿 6 s，共 60,000 步。逐步檢查纜節點與剛體有限值、四元數單位長度與纜線完整性 | 動能峰值 0.138 J、均值 0.0212 J；最大水平偏移 0.604 m；張力均值 0.396 N、RMS 0.503 N；第一次前推週期（0–10 s）甩直尖峰 3.91 N（7.74 s）、第一次後推週期（10–20 s）尖峰 3.49 N。全程張力峰值與其時刻不再比對（見「張力統計改版」）。帶動力時用這些統計量檢查發散，能量可隨馬達輸出增加。張力與動能不逐點比曲線（見「跨 CPU 與曲線穩定性」），深度與水平偏移仍逐點比 |
| full_speed | 滿推前進 60 s。俯仰振幅是期間最大絕對俯仰角，須小於 3°；偏航率是期間最大絕對偏航角速度，須小於 0.02 rad/s。上限是規格值，不放寬 | 俯仰 2.21°、偏航率 6e-15 rad/s（PA 前為 35.66°、0.746 rad/s 的已知失敗） |
| timing | 同一正式場景解鎖定點，暖機 100 步，量接著 500 個完整 Simulator.step 的呼叫執行緒 CPU 與牆鐘時間；排除 JIT、繪圖和檔案 I/O | 驗收平均單執行緒 CPU ≤2 ms。另列 p95、p99、最慢一步和超過 2 / 10 ms 的次數，方便區分平均成本和漏掉即時期限 |

**所有跨機型數字都是「類比參考、非 X1 事實」。** 四軸對照曲線使用同級實驗係數、85 / 85 / 120 N 與指定 20 N·m、0.076 s 馬達延遲；20 N·m 為比較條件。文獻極速是獨立的水池結果。滑行參考由同篇阻尼係數推算。纜長、供電、配置或起速不同時，差值無法直接當 X1 校正誤差。[von Benzon et al., JMSE 2022，Table 4、A1、Eq. 19](https://doi.org/10.3390/jmse10121898) · [T20 工況](../reference/t20-validation.md) · [拖纜來源與讀圖限制](../reference/tether-validation.md) · [型錄、閉迴路及 DVL 來源](../reference/real-rov-research.md)

## 更新參考

1. 新實測依自有資料規格保存原始資料、校正方式與條件，確認 manifest 的 synthetic 標記、軸向、量綱、纜長、供電、初速與控制模式。相同工況優先引用 X1 實測，逐筆保留來源與不確定度。[量測清單](../reference/x1-measurement-checklist.md)
2. 在改動前後各跑一次並保留不同的輸出目錄。先用舊參考判讀超帶項，再比較實測殘差。單純縮小跨機型差距，無法證明 X1 擬真度提升。
3. 需要換版時，先逐項對照 `docs/reference/real-rov-research.md` 與 `docs/reference/own/` 檢查新值是否合理（極速不超過額定、停止距離與轉向率合理、沒有和研究相反的退步）；不合理的項目不換版，改列為物理後續。全部核准後執行 `python simulator/tools/physics_bench/regenerate.py --basis "<commit、日期>"`（可先加 `--dry-run`）。它跑一次全部工況，印出每個指標的舊帶與新值並標出超出舊帶者，再用 `checkpoints(result)` 抽出前 20 步與 64 個等距原始步寫入 `curves/<case>.csv`，並依固定規則改寫 `bands.json`。這些小型數值檔是測試輸入。保留逐步輸出供審查，於本文件與 PR 說明列出超出舊帶的項目、前後值與物理理由。
4. 帶寬規則寫在 `regenerate.py`：摘要採基準值 ±5%，時間至少一個 tick；超越量 ±0.5 個百分點，末端偏差 ±0.001；`full_speed` 上限、stability 能量門檻與計時預算是固定值，不由執行結果推導。曲線以各欄基準峰值的 5% 作絕對容差，避免過零點的相對誤差失真。換版後用 `cross_kernel.py` 重做跨 CPU 檢查（下節），它套用兩條規則並在違反時以非零狀態結束：(1) 每個摘要指標從基準值到較近帶緣的距離至少是跨核心最大差距的 10 倍（`STABLE_MARGIN`；下緣為 0 的非負量只看上緣）；(2) 曲線欄位在所有核心下的完整逐步最大偏差不超過其容差的 10%（`STABLE_FRACTION`）才逐點比對，否則列入 `bands.json` 的 `statistics_only_columns`，改以有物理意義的統計量（峰值、均值、RMS）加入摘要指標。峰值與其時刻只在軌跡分岔前的窗口內取，或確認全程只有一個主導尖峰時才用；若有多個高度相近的尖峰，全程最大值會隨捨入在尖峰間跳動，不是良定指標（見「張力統計改版」）。再重新執行上述三組指令。CPU 與牆鐘耗時請附 CPU 型號、Python 與 Numba 版本；筆電需在目標硬體另測。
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

## 固定場景（2026-12-10，T1 #134）

基準工具比的是「同一組操作相對審查過的版本」，不是場景佈置。`cases.open_water()` 因此不直接用目前的 `open_water` 場景，而是由 `pinned_open_water_scenario()` 取目前場景後換上固定佈局（`PINNED_OPEN_WATER`）：沒有障礙物、四個檢查點各一群 12 條魚、投放於 (0, 0, 2) 朝北、纜長 30 m，也就是 PB 取參考值時的佈局。水流、水質等其他欄位仍跟著場景，所以那些屬於物理的改動照樣會被抓到。coupled_stability 與 timing 都用這個固定場景，PB 的 `bands.json` 與參考曲線逐位元不變，不需要重新產生。

為什麼要固定：T1 在開放水域加了一組錨碇浮標（沉塊、錨鏈、立纜、浮標）和一群魚。這些障礙物會和纜線接觸，魚群也會改變亂數抽取順序，而 coupled_stability 的纜線＋定點迴路對佈局是混沌的。這是這個工況已知的性質，不是物理退步：

- 錨碇放在 (5.8, 2.5)、加上魚群時，各 BLAS 核心（1 執行緒）的 max_excursion_m：預設／SkylakeX／Prescott／Nehalem 0.273 m，Haswell 0.419 m，Sandybridge 0.540 m；peak_J 0.121–0.178 J。單一機器重新產生的帶寬因此通不過 `cross_kernel.py compare`。
- 只加魚群時 Sandybridge 與 Haswell 都是 0.402 m（差 6e-8 m）；只加錨碇時 Sandybridge 0.714 m、Haswell 0.547 m；兩者都不加（固定佈局）時 Sandybridge 0.6045 m、Haswell 0.6047 m。大的跨核心分歧只在有錨碇時出現。
- 錨碇位置在附近移動時，max_excursion_m 在 0.29–0.63 m 間無規則跳動。帶寬若跟著場景改，就等於挑一個會過的位置，所以不採用。

實際出貨的開放水域（含錨碇）另有不設帶寬的測試 `test_live_open_water_coupled_stays_finite`：完整跑 60000 步的同一組推進與定點循環，檢查所有狀態有限、纜線未斷、姿態四元數維持單位長度。`test_bench_open_water_layout_is_pinned` 確認基準工具拿到的是固定佈局。

後續：讓 coupled_stability 本身對佈局不敏感（例如以多個佈局或多個種子的統計量比較），列為 P0 的後續工作。

## 張力統計改版（2026-12-11）

基底：main `24ced038`（PC #152 已合併）。只改 coupled_stability 的張力摘要指標，物理不變；`regenerate.py` 重跑全部工況後，所有 `curves/*.csv` 與其他工況的帶寬逐位元不變，coupled_stability 既有的動能、偏移、均值與 RMS 帶也不變（數值與 PB 換版相同）。Intel Xeon 2.10 GHz、Python 3.13、NumPy 2.5.3、Numba 0.68.1、OpenBLAS 0.3.34。

**問題**：全程張力峰值 `peak_N` 與其時刻 `peak_time_s` 不是良定指標。整段 600 s 有好幾次高度相近的甩直尖峰（main 上 7.74 s 的 3.913 N 與 74.93 s 的 3.836 N 只差 2%），而約 22 s 後（PE 的感測器回授版約 10 s 後）各 BLAS 核心的軌跡已分岔，後段尖峰高度跟著捨入變。全程最大值因此會在尖峰間跳動：PE（#147）分支上 Nehalem／Haswell／Sandybridge 的峰值在 7.77 s（3.705 N），預設核心與 Prescott 在 120.84 s（3.766／3.775 N）。另外 `cd_normal` × 1.1 時 PB 換版的檢查只因峰值時刻跳到 74.92 s 才失敗，峰值本身只變 −1.5%，等於靠時序混沌抓到。

**新指標**：前推、後推第一個週期各取一個窗口峰值。兩個窗口都在軌跡分岔前結束，且窗口內只有一個主導尖峰（main 上前推窗口次高 0.83 N、後推窗口次高 2.39 N；PE 為 0.53 / 2.50 N），所以峰值對參數連續、跨核心穩定。

- `snap_fwd_N`：0–10 s（第一次前推 4 s＋定點 6 s）的最大張力；`snap_fwd_time_s`：其時刻。
- `snap_rev_N`：10–20 s（第一次後推＋定點）的最大張力。後推窗口的時刻不列入：`cd_normal` × 0.9 時最高尖峰由 13.77 s 換到 12.32 s 的另一個尖峰，時刻不連續。
- 均值、RMS 張力與動能、偏移統計照舊。`peak_N` 與 `peak_time_s` 從帶寬中移除，理由如上；`snap_fwd_N` 在 main 上與舊 `peak_N` 同值（同一尖峰），但不會被後段尖峰取代。

也評估過全程時間加權百分位與超越量，因不夠靈敏或仍受混沌影響而不採用：p99 跨核心 7e-4、`cd_normal` × 1.1 只變 +0.2%；p99.9 在預設核心 × 1.1 變 −3.6%，在 Haswell 核心同一擾動卻是 +0.4%（後段混沌）；60 個週期峰值的平均在 PE 跨核心 3.8e-3、× 1.1 只變 −1.5%；超過 2 N 的平均超越量在 PE 跨核心差 6%。

**跨核心**（預設 SkylakeX、Prescott、Nehalem、Sandybridge、Haswell 1 執行緒，Haswell 4 執行緒，netlib 參考 BLAS；方法同下節）：`cross_kernel.py compare` exit 0。表中為相對預設核心的最大相對差，「餘裕倍數」是較近帶緣距離除以該差距，規則要求 ≥ 10（`STABLE_MARGIN`）。帶寬照 `regenerate.py` 的固定規則（±5%，時間至少一個 tick），沒有另外放寬。PE 欄是 `origin/task/PE-sensors` `7f702a2b` 的 coupled_stability，以同規則在 PE 自己的基準值上算帶寬（PE 須在自己的分支上重新產生參考，這裡只評估，未推送）。

| 指標 | main 值 | main 跨核心 | main 餘裕倍數 | PE 值 | PE 跨核心 | PE 餘裕倍數 |
|---|---|---|---|---|---|---|
| peak_N（改版前） | 3.913 N | 6.4e-10 | 7.9e7 | 3.766 N | 1.6e-2 | 3.1（違反） |
| peak_time_s（改版前） | 7.74 s | 0 | — | 120.84 s | 0.94 | 0.05（違反） |
| snap_fwd_N | 3.913 N | 6.4e-10 | 7.9e7 | 3.705 N | 2.0e-10 | 2.6e8 |
| snap_fwd_time_s | 7.74 s | 0 | — | 7.77 s | 0 | — |
| snap_rev_N | 3.495 N | 8.9e-11 | 5.6e8 | 2.859 N | 9.2e-10 | 5.4e7 |
| mean_N | 0.396 N | 1.9e-4 | 259 | 0.398 N | 1.4e-4 | 366 |
| rms_N | 0.503 N | 3.3e-4 | 151 | 0.506 N | 2.1e-4 | 236 |
| peak_J | 0.138 J | 6.8e-5 | 732 | 0.159 J | 1.8e-3 | 27 |
| max_excursion_m | 0.604 m | 1.0e-3 | 48 | 0.721 m | 9.4e-4 | 53 |

PE 的其他工況與曲線欄位沿用 PE 先前的跨核心量測（只有 coupled_stability 的 peak_N 與 peak_time_s 違反規則），所以 PE 在新指標下重新產生參考後可通過兩條規則。PE 的 snap_fwd_N 3.705 N 比 main 帶下緣 3.717 N 低 0.3%，用 main 的參考跑 PE 仍會失敗，這是 PE 的物理改變，不是跨核心問題。

**敏感度**（只在記憶體中縮放 `TetherParams.cd_normal`，未提交；main 預設核心；相對 main 基準）：

| `cd_normal` 倍率 | snap_fwd_N | snap_fwd_time_s | snap_rev_N | mean_N | rms_N | 舊 peak_N | 舊 peak_time_s |
|---|---|---|---|---|---|---|---|
| 0.9 | +7.3% | 7.62 s | −23.6% | −0.9% | −0.8% | +7.3% | 7.62 s |
| 1.02 | +5.7% | 7.76 s | −10.2% | +0.1% | +0.1% | +5.7% | 7.76 s |
| 1.05 | −12.0% | 7.79 s | −24.1% | +0.6% | +0.4% | −1.1% | 74.92 s |
| 1.1 | −17.4% | 7.83 s | −23.9% | +1.1% | +0.7% | −1.5% | 74.92 s |

× 1.1 時 coupled_stability 的 `check()` 失敗於 snap_fwd_N 3.231 N〔3.717, 4.109〕、snap_rev_N 2.660 N〔3.320, 3.670〕與 excursion_m 曲線；Haswell 核心上同一擾動的兩個尖峰值逐位數相同（3.2310839 / 2.6599309 N），所以抓到的是物理改變而非捨入。cable_10m_0.5ms 也仍失敗（mean_N 1.825 N 超出〔1.629, 1.801〕，gland_N 曲線超出容差）；cable_6m_0.5ms 照舊通過（峰值 18.73 N、均值 5.20 N 都在帶內）。

**限制**：兩個尖峰都是單一甩直事件，對阻力係數不是單調的（× 1.02 升、× 1.05 降），和 PB 換版記錄的 EI 情況相同。帶寬只能判斷「有沒有改變」，不能從尖峰變化量反推參數變了多少；均值與 RMS 對 10% 阻力仍只變約 1%，以參數敏感度推導帶寬的後續照舊。若日後的物理改動讓軌跡在 20 s 前就分岔，或使窗口內出現第二個相近的尖峰，換版時 `cross_kernel.py` 會以規則違反報出來，屆時需重新選窗口。

## PD 換版（2026-12-10，2026-12-11 在 main `ff631db8` 上重做）

基底：`task/PD-contact`（已合併 main `ff631db8`，含 T1 #134 的固定 open_water 佈局與 #181 的 coupled_stability 窗口指標）。指令：`python simulator/tools/physics_bench/regenerate.py --basis ...`。
本機 4 核、Python 3.13、NumPy 2.5.3、Numba 0.68.1。只有 pile 兩組換版；其餘工況的曲線檔逐位元不變，摘要都在舊帶內。

pile 改走引擎的掃掠碰撞（P0 註明「樁撞等 PD」）。舊工況呼叫 `World.vehicle_contact` 的懲罰彈簧（k、c 是數值剛度，
沒有文獻或實測依據），撞樁時接觸持續數步，等效恢復係數約 0.55。新工況與實際駕駛同一條路徑：有效質量用 PA 的 6×6
剛體加附加質量（含附加質量中心偏移的耦合），兩舷浮筒同時接觸時以小型互補問題一起求衝量，摩擦一起求並縮放到庫侖上限。

| 指標 | 舊值〔舊帶〕 | 新值〔新帶〕 | 物理理由 |
|---|---|---|---|
| pile_0.6ms.rebound_m_s | 0.330 m/s〔0.314, 0.347〕 | 0.101 m/s〔0.096, 0.106〕 | 到樁法向速度 0.46 m/s × 暫定濕接觸鋼恢復係數 0.22。舊值來自數值懲罰彈簧，不是材料係數 |
| pile_0.6ms.loss_fraction | 0.567〔0.539, 0.596〕 | 0.951〔0.903, 0.998〕 | 1 − 0.22² ≈ 0.95；另含接近途中的水阻 |
| pile_1.2ms.rebound_m_s | 0.655 m/s〔0.622, 0.687〕 | 0.207 m/s〔0.197, 0.218〕 | 到樁 0.94 m/s × 0.22 |
| pile_1.2ms.loss_fraction | 0.593〔0.563, 0.623〕 | 0.954〔0.906, 1.001〕 | 同上 |

研究報告與自有資料都沒有 ROV 撞樁的恢復係數，兩個版本都只是模擬假設；新值至少與引擎實際使用的接觸一致，係數集中在
`hull_contact.MATERIALS` 並標為暫定。撞後偏航率 < 1e-6 rad/s（舊懲罰力的兩球不同步時會留下偏航）。

`regenerate.py` 的帶寬規則修正一處：`rebound_m_s` 是速度，不是時間，不再套「至少一個 tick」的時間下限（否則 0.101 m/s
的帶會從 ±5% 放寬到 ±10%）。其他指標不受影響。

跨核心（2026-12-11 在合併 `ff631db8` 後重跑全部工況；預設、Prescott、Nehalem、Sandybridge、Haswell、SkylakeX 各 1 執行緒，
Haswell 4 執行緒）：`cross_kernel.py compare` exit 0。pile 兩組摘要相對差 0，曲線欄位最大 4.7e-16 倍容差，維持逐點比對；
其他工況的跨核心差與 main 相同。

**10% 阻力敏感度仍抓得到**：記憶體中 `cd_normal` × 1.1 後，cable_6m_0.25ms（peak_N 1.557、mean_N 0.878 超帶、gland_N 曲線）、
cable_10m_0.25ms（peak_N、mean_N、gland_N）、cable_10m_0.5ms（mean_N 1.825、gland_N）與 coupled_stability（snap_fwd_N 3.231、snap_rev_N 2.660、
excursion_m 曲線）失敗，與 main 的張力統計改版相同；本次沒有動到這些帶。

## PE 換版（2026-12-11，在 main `c0199e48` 上）

基底：`task/PE-sensors` 合併 main `c0199e48`（PD #151、#181 張力統計、T1 #134 固定場景）。指令：`python simulator/tools/physics_bench/regenerate.py --basis ...`，帶寬規則不變。只有用擬真感測層的 coupled_stability 變動；其他工況與曲線逐位元不變（timing 為固定預算）。

逐項歸因（在記憶體中逐一關掉 PE 的新項、固定場景照舊；全部關掉時與 main 逐位元相同）：

| 只開啟 | peak_J | max_excursion_m | snap_fwd_N | snap_rev_N | mean_N |
|---|---|---|---|---|---|
| 全關（＝main） | 0.1376 | 0.604 | 3.913 | 3.495 | 0.396 |
| 各儀表獨立亂數流 | 0.1548 | 0.733 | 3.617 | 2.663 | 0.397 |
| 加速度造成的姿態誤差（τ 10 s） | 0.1376 | 0.604 | 3.752 | 3.576 | 0.397 |
| 壓力＋垂向加速度垂速 | 0.1380 | 0.607 | 4.355 | 3.482 | 0.397 |
| 全開（新參考） | 0.1590 | 0.721 | 3.705 | 2.860 | 0.398 |

超出舊帶的摘要指標與理由：

| 指標 | 舊值〔舊帶〕 | 新值 | 理由 |
|---|---|---|---|
| snap_fwd_N | 3.913 N〔3.717, 4.109〕 | 3.705 N（−5.3%） | 甩直尖峰的高度取決於鬆桿後機體在纜線拉直那一刻的速度。三項疊加：姿態估計在前推時看起來略為抬頭，控制器把實際機體壓低一點，鬆桿後回衝較緩（單獨 −4%）；新的 DVL 雜訊序列讓定點參考與阻尼速度不同（單獨 −7.6%）；垂速改成濾波估計後，前推時定深阻尼稍晚，機體略有起伏（單獨 +11%）。時刻 7.77 s 在帶內 |
| snap_rev_N | 3.495 N〔3.320, 3.670〕 | 2.860 N（−18%） | 主要是亂數流分開後第一個後推週期的 DVL 雜訊序列不同（單獨 −24%）：後推鬆桿時航位推算的參考點不同，定點拉回的距離較短，纜線拉直時速度較低。姿態誤差單獨 +2%、垂速單獨 −0.4% |
| max_excursion_m | 0.604 m〔0.574, 0.634〕 | 0.721 m | 由航位推算雜訊序列主導、對種子敏感（PA 已說明）；只換亂數流即 0.733 m。定深加定點量測（jacket_inspection、0.5 節）水平最大／RMS 12.8／7.4 mm，main 31.8／20.5 mm |
| peak_J | 0.138 J〔0.131, 0.144〕 | 0.159 J | 同上，某次重新鎖點時的修正較大；mean_J +1.8% 在帶內 |

雜訊序列造成的移動不是物理改變，是同一雜訊模型的另一個實現；本換版沒有挑種子。

**跨核心**（預設 SkylakeX、Prescott、Nehalem、Sandybridge、Haswell 各 1 執行緒，netlib 參考 BLAS）：`cross_kernel.py compare` **exit 0**。coupled_stability 相對差 peak_J 1.8e-3、mean_J 5.6e-5、max_excursion_m 9.4e-4、mean_N 1.4e-4、rms_N 2.1e-4、snap_fwd_N 2.2e-10、snap_fwd_time_s 0、snap_rev_N 9.2e-10；excursion_m 逐點 0.024 倍容差。

**10% 阻力敏感度**：記憶體中 `cd_normal` × 1.1，coupled_stability 失敗於 snap_rev_N（3.338 N，+17%，超出〔2.717, 3.002〕；snap_fwd_N 3.590 N，−3.1%，帶內），cable_10m_0.5ms 失敗於 mean_N（1.825 N 超出〔1.629, 1.801〕）與 gland_N 曲線。兩者都是跨核心穩定的統計量，不是靠時序混沌。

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
