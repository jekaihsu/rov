# PH1 供電、推進器溫升與深水溫度

## 斷纜與輸入限流

纜供型假設電力導體隨臍帶纜一起斷開，機上無備援電池。當纜線求解器在這一步判定斷纜，
引擎會在更新槳軸前重新分配供電。母線失電，燈光熄滅，馬達停止受電，軸速仍依原有慣性衰減。
錄影中斷，不產生已完成的影片。電池型的機上電源與纜線獨立，仍受本身電池電壓限制。
斷纜和教練注入的電源跳脫各自判斷，解除教練故障無法接通斷掉的導體。

輸入側遵守 `V = E − IR` 和 `P = VI`。若附件本身超過總電流上限對應的可用功率，
本模型假設轉換器切斷全部負載。當附件需求回到預算內且電壓通過原有復歸條件才恢復。
沒有實機資料可判斷是否有分級卸載、備援電源、錄影緩衝或重啟延遲。
基本電功率關係見 [College Physics 2e §20.4](https://openstax.org/books/college-physics-2e/pages/20-4-electric-power-and-energy)。

以下以當時的暫定參數（岸端 400 V）模擬。現行值改依原廠規格書，見 [x1-parameters.md](x1-parameters.md)。
放纜 350 m，開兩盞燈、錄影，推進器指令為零。

| 工況 | 修正前 | 修正後 |
| --- | --- | --- |
| 臍帶纜已斷 | 397.272 V、0.433 A，仍耗 172 W | 0 V、0 A、0 W |
| 完好纜線，測試刻意將岸端限流降至 0.2 A | 預算約 80 W，仍耗 172 W | 斷開負載，讀到開路 400 V、0 A。關燈後 52 W 可以恢復 |

## 熱回授

沿用既有的推力指令至電功率估算。在均勻縮放指令後，各路相對電負載為
`qᵢ = |uᵢ × scale|^1.5`。分支功率加總等於供電模型實際分配給推進器的瓦數。
馬達依各自的 `qᵢ` 加熱，驅動器和電子艙採用各路平均值並保留原本的待機負載。
用 `1 − exp(−Δt / τ)` 逼近穩態目標，與[暫態集中熱容量解](https://web.mit.edu/16.unified/www/FALL/thermodynamics/notes/node129.html)一致。
馬達失電後即便槳還在轉，也不會因此持續計入電熱。空氣中通電乾轉仍會累積告警時間。

固定 5 m 深度、50 m 纜、滿前進指令、槳軸穩態，兩組都分配 2912.78 W 推進器功率。
從環境溫度開始加熱一個水中時間常數 120 s，舊模型因使用扣去水動力損失的推力，
在 0 與 2 m/s 來流下分別預測最熱馬達 56.11 與 52.31 °C。改用分配的電力後，兩者均為 56.86 °C。
這是固定輸入下的數值一致性檢查。實際繞組損失受電流、轉速、轉矩和冷卻水流影響，
目前沒有分路電流、轉速與殼溫的同步資料，沿用原有溫升與時間常數，不能據此推定實機過熱時間。

## 水溫剖面

保留表面至 20 m 原本的淺水訓練設定與壓力溫漂校準點。台灣海峽 24.5°N、120.5°E 的
1° 網格在 125 m 以下缺少有效剖面，因此取西南方較深的 21.5°N、119.5°E 年平均網格作為外海代理。
在 20 m 的 23 °C 與 100 m 的 22.12 °C 間線性過渡。自 100 m 起，選取標準深度的分析值，
四捨五入到 0.01 °C 分段線性內插。深於 1700 m 維持末值，水面以上維持表面值，甲板仍使用氣溫。
所有場景共用此簡化剖面，尚未區分淡水、季節或當日溫躍層。

| 深度 | 舊線性外推 | 新模型 |
| --- | --- | --- |
| 20 m | 23 °C | 23 °C |
| 138 m | 5.30 °C | 19.49 °C |
| 350 m | −26.50 °C | 10.96 °C |

資料提供者為 NOAA National Centers for Environmental Information，Ocean Climate Laboratory Team。
出處為 Locarnini 等（2023），[World Ocean Atlas 2023, Volume 1, Temperature](https://doi.org/10.25923/54bh-1613)。
使用 `woa23_decav_t00_01` 的 `t_an` 客觀分析年均溫度，網格平均值無法代表單次潛航現場讀數。
可查閱[海峽網格][shelf]、[外海網格][offshore]及[資料說明][metadata]。

## 驗證

在 `simulator/` 執行以下指令。斷纜整合測試將初始纜長縮短 4% 施加預載，
由求解器在第一步判定是否超過原始額定應力，並同時檢查相機、驅動與燈光。

```sh
python -m unittest tests.test_ph1_power tests.test_power tests.test_supply_thermal tests.test_thermal tests.test_instructor_faults
```

實機對照所需欄位列於[供電與熱保護量測清單](x1-measurement-checklist.md#pf-供電附件與熱保護量測)。

[shelf]: https://www.ncei.noaa.gov/thredds-ocean/dodsC/woa23/DATA/temperature/netcdf/decav/1.00/woa23_decav_t00_01.nc.ascii?t_an%5B0%5D%5B0:1:44%5D%5B114%5D%5B298:1:302%5D
[offshore]: https://www.ncei.noaa.gov/thredds-ocean/dodsC/woa23/DATA/temperature/netcdf/decav/1.00/woa23_decav_t00_01.nc.ascii?t_an%5B0%5D%5B0:1:60%5D%5B111%5D%5B299%5D
[metadata]: https://www.ncei.noaa.gov/thredds-ocean/dodsC/woa23/DATA/temperature/netcdf/decav/1.00/woa23_decav_t00_01.nc.das
