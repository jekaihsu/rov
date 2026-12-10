# X1 商店素材：V1 前後對照

左欄為 2026-11-28 的 X1 版本（6b7efcf4，V1 畫面質感之前），右欄為合併 main（V1 光學、R1b 序章、R2 第一章、R3 第二章、
R6 船殼與網箱細節、PA 載具流體、Y4 素材壓縮）後以 `simulator/tools/store_shots/generate.sh` 重新產生的結果。

- [12 張遊戲截圖](shots-before-after.jpg)
- [膠囊、背景與收藏庫圖](capsules-before-after.jpg)
- 全部成品與四語圖說：[聯絡表](../../store/steam/assets/contact-sheet.jpg)、[captions.tsv](../../store/steam/listing/captions.tsv)

```sh
bash simulator/tools/store_shots/generate.sh
python simulator/tools/store_shots/compare.py --before 6b7efcf4
```

## 每張的主體

| 欄位 | 變更 | 主體 |
| --- | --- | --- |
| 01-jacket | 鏡位不變，V1 後重拍 | 導管架腿柱與斜撐、ROV 與纜線、右側魚群 |
| 02-tether | 鏡位不變 | 纏上樁柱的纜線、纏繞環與 ROV |
| 03-piles | 攝影機移到 ROV 右後上方，朝港樁 A1 | 港水中的 ROV、燈與纜線，後方港樁 |
| 04-wreck | 改拍自由潛水碧海號船艉外脫落的螺槳 | 四葉螺槳與輪轂，後方船艉與礫石 |
| 05-pen | 鏡位不變 | 網衣網目與網外魚群 |
| 06-deck | 不變 | 作業船甲板、A 架與人員 |
| 07-menu | 不變（R8 新主選單） | 主選單與水池中的 ROV |
| 08-guide → 08-tear | 原流程的自由潛水入口已移入內部工具，清單畫面也沒有水下主體；改拍第二章網箱破洞 | 破網上緣的捲邊與網目斷端 |
| 09-results | 序章改為港灣後重飛 | 結算卡：分數、金牌、下一章 |
| 10-gamepad | 不變 | 控制設定的手把頁 |
| 11-reef | 改為海床上方的魚群 | 魚群、珊瑚與光束 |
| 12-stick | 不變 | 開場導管架與搖桿操作提示 |

膠囊（header、small、main、vertical、library-capsule）都取 01-jacket，主體為 ROV、腿柱與魚群；頁面背景取 05-pen。
收藏庫 hero 為 3840 × 1240 的同場寬幅畫面。01–03 是第三人稱鏡位；02 的紅色環與樁柱高亮是遊戲內建的纜線纏繞標示。
所有畫面都是遊戲實際繪製，沒有後製合成，沒有品牌、國旗或真實船名；碧海號與 SV-1142 是遊戲內虛構名稱。

待確認：04 的螺槳只在自由潛水碧海號出現。R8 主選單把自由潛水放在內部工具，Steam 版玩家目前從選單進不去；
上架前若仍是如此，04 應改回第一章或第二章可到達的鏡頭。
