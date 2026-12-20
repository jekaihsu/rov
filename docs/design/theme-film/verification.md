# Theme film｜本機驗證紀錄

本頁保留 [PR #174](https://github.com/jekaihsu/rov/pull/174) 製作時的驗證紀錄；該 PR 已合併。
它不是最新 main 的重測報告。後續依擁有者要求提交兩支混剪試算影片，
交付狀態及新增驗證見 [preview/README.md](preview/README.md)。

日期：2026-12-06。基底 `main`：`5ae32c5b0f054aa85a1e5b6e6809de962e1369d3`。
環境：Linux、Python 3.12.14、Node v24.22.3、ffmpeg 7.1.5、numba 0.68.1、Chromium software GL。
正式 1080p／60 fps、真人或合成旁白與發布成片仍由擁有者在有顯卡的電腦完成；本次未呼叫配音 API。

## 逐鏡完整試算

使用 `capture_theme.py --draft`，所有鏡頭完整逐幀錄製，沒有以 hero-only 代替。
實際執行分批與補錄指令如下（均從儲存庫根目錄；最後將補錄鏡頭合併至 theme-draft）：

```bash
python simulator/tools/trailer/capture_theme.py --draft --out output/theme-draft --shots 01-harbor-dawn,02-piles,03-pen,04-wreck,05-news,06-outage,07-search,08-evidence,10-reinspection,11-call,12-title
python simulator/tools/trailer/capture_theme.py --draft --out output/theme-extra --shots 02-piles,09-flashback
```

第一次 09 錄製發現真實模式預設隱藏張力儀表，中止該版並以 session 呈現設定重錄；
第一次 02／04／07／10 構圖不足，改鏡位後完整重錄。只有下表最後成功版本計入驗收。
補錄命令的輸出目錄與完整結果保留於本機捕捉紀錄；擁有者可直接用下列單一指令重現最終全部鏡頭：

```bash
python simulator/tools/trailer/capture_theme.py --draft --out output/theme-draft
```

每支都經 ffprobe 核對為 **H.264、640×360、10/1 fps**；幀數和時長等於分鏡。
回放的 scenario、seed、camera、HUD、能見度和洋流欄位皆與最終 JSON 相符。
總計 **12 鏡、1080 幀、108 秒**。JPEG 原尺寸 640×360，每張 ≤200,000 bytes。

| 鏡頭／預覽 | 幀數 | 秒數 | JPEG bytes |
|---|---:|---:|---:|
| [01-harbor-dawn](preview/01-harbor-dawn.jpg) | 100 | 10 | 39,776 |
| [02-piles](preview/02-piles.jpg) | 80 | 8 | 10,277 |
| [03-pen](preview/03-pen.jpg) | 80 | 8 | 28,464 |
| [04-wreck](preview/04-wreck.jpg) | 80 | 8 | 10,921 |
| [05-news](preview/05-news.jpg) | 100 | 10 | 37,474 |
| [06-outage](preview/06-outage.jpg) | 80 | 8 | 36,908 |
| [07-search](preview/07-search.jpg) | 100 | 10 | 7,988 |
| [08-evidence](preview/08-evidence.jpg) | 80 | 8 | 4,058 |
| [09-flashback](preview/09-flashback.jpg) | 160 | 16 | 31,036 |
| [10-reinspection](preview/10-reinspection.jpg) | 80 | 8 | 9,500 |
| [11-call](preview/11-call.jpg) | 80 | 8 | 36,866 |
| [12-title](preview/12-title.jpg) | 60 | 6 | 36,540 |

原始逐鏡與補錄 MP4／PNG／回放均在忽略的 `output/`，不提交；後續保存的兩支混剪影片另列於交付清冊。
資料表是實際影片探測結果，
不代表正式顯卡畫質／效能驗收。08 是敘事字卡的濁水底片，不宣稱其中存在電信斷端或錨拖痕。

09 的實際回放：8.4 s 首次 `tether.snags`，`tension_rov` 峰值 323.3 N，
9.2 s 原值 208.9 N；代表畫面 HUD 顯示 223 N，屬既有 HUD 的平滑值。
全程 `broken=false`，16 s 仍在退回，因此不宣稱已經解纏。所有數字是模擬情境結果，不是實測規格。

## 剪輯、字幕、聲音

實際遊戲素材＋公有領域音樂＋合成測試音（不是配音）的整合指令：

```bash
python simulator/tools/trailer/edit_theme.py --preview --clips output/theme-draft --voice-dir /tmp/theme-smoke/voice --music /tmp/theme-music/full-pipeline/music.wav --font /tmp/theme-font/NotoSansCJKtc-Regular.otf --language zh-Hant --output-dir /tmp/theme-actual-edit
```

exit 0：橫式 H.264／AAC、640×360、10 fps、108.000 s；直式 H.264／AAC、360×640、10 fps、30.000 s。
四語主片 SRT 各 11 段、社群各 3 段。已目視抽查兩版 09：字卡沒有遮住張力；
兩版片尾置中可讀，直式小艇完整；07／10 的 ROV 在字卡下方可辨。
主片末句跨 11／12 鏡保留，社群使用獨立短稿，沒有切半句。
音訊合成測試：音樂 120 Hz 分量 RMS 無旁白 0.062453、有旁白 0.011745，降低 **14.514 dB**。
這驗證 sidechain 功能，不代替擁有者對正式配音的聽感混音驗收。

```bash
python simulator/tools/trailer/fetch_theme_music.py --output-dir /tmp/theme-music/full-pipeline
python simulator/tools/trailer/edit_theme.py --dry-run --output-dir /tmp/theme-final-plan
python simulator/tools/trailer/synthesize_theme.py --dry-run
```

均 exit 0。配樂實際下載 3 首、SHA-256 全符合；裁切、淡化、兩 pass EBU R128 成功，
108.000 s、−22.88 LUFS、−7.27 dBTP；詳見 [music.md](music.md)。TTS dry-run 列出 14 段繁中請求，不呼叫服務。
原 PR #174 的生成物皆在 `/tmp` 或 `output/`，當時沒有影片、音檔、字型或 PNG 序列加入提交。
後續另存兩支混剪 MP4，沒有將獨立音檔、字型或 PNG 序列加入版本控制。

## 工具與 Node 測試

```text
cd simulator && python -m unittest discover -s tests -p 'test_theme*.py'
Ran 21 tests in 0.076s
OK

node --test simulator/tests/*.mjs
 tests 471
 pass 471
 fail 0
 skipped 0
 duration_ms 2871.016599
```

工具測試包含分鏡／時序／四語字幕驗證、跨鏡旁白、直式裁切、ducking 參數、
低解析素材不得冒充正式輸出、TTS dry-run、錄音授權拒絕、SHA-256 不符與裁段越界。
首次完整測試抓到新配音工具的隱含編碼讀檔，已改為明示 UTF-8；
`python -m unittest tests.test_encoding tests.test_theme_film tests.test_theme_music`：23 tests、OK。

## main 對照與未通過項目

完整原指定命令確實跑至結束（exit 1）：

```text
cd simulator && python -m unittest discover -s tests
Ran 638 tests in 817.214s
FAILED (failures=3)
```

635 項通過，3 項未通過，沒有刪除、跳過或放寬任何既有測試。

本次未修改任何既有測試、SDK 或遊戲邏輯。以 `git archive origin/main` 建立
`/tmp/theme-main-baseline`（同一基底 SHA），獨立重跑以下三項，均重現相同失敗：

```bash
cd /tmp/theme-main-baseline/simulator
python -m unittest -v tests.test_sdk_field_examples.FieldClientTest.test_sonar_finds_charted_target tests.test_sdk_field_examples.SurveyTest.test_each_pile_has_a_distinct_nearby_photo
python -m unittest -v tests.test_sdk_sandbox_examples.ExampleServerStopTest.test_kill_reaps_a_child_when_signals_are_ignored
```

| 既有測試 | main 實際結果／歸因 |
|---|---|
| `test_sonar_finds_charted_target` | main 為 `8.195 != 18 ± 1.5`；本分支全套為 `8.267 != 18 ± 1.5`。目前場景起點到目標約 8 m，既有測試仍期待 18 m。 |
| `test_each_pile_has_a_distinct_nearby_photo` | `0.8871877105386122 not less than 0.8`，main 與本分支相同；DVL 控制停止位置與真正照片位置不一致。 |
| `test_kill_reaps_a_child_when_signals_are_ignored` | 子程序收到 SIGKILL 後為 zombie，`PPid=1`；本容器 PID 1 為 `tail -f /dev/null`，未回收孤兒。 |

對照第一條命令 `Ran 2 tests in 21.885s / FAILED (failures=2)`；第二條命令
`Ran 1 test in 2.432s / FAILED (failures=1)`。沒有用重試宣稱它們通過。
額外用外部 subreaper（`PR_SET_CHILD_SUBREAPER` + `waitpid`，沒有更動 SDK／測試）驗證：
main 的 `ExampleServerStopTest` 四項全部通過（0.789 s），證實第三項的容器回收問題。
一般製作容器應以正常 init／`--init` 執行；這也不會修正前兩項既有測試落差。

提交當時 PR 保留 draft；上述結果不能寫成全套全過。PR #174 後來已由維護者合併，
此處不對後續 main 的測試狀態作推斷。
