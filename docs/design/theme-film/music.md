# 主題動畫配樂與錄音授權

本片使用三首 Musopen 2012 Kickstarter 專案的管弦樂**錄音**。樂團為 Czech National Symphony Orchestra，
來源亦稱 Musopen Symphony。作曲、演出與來源名稱只供製作／授權文件辨識，不作劇中機構或新聞台名稱。
不取用遊戲內的鋼琴循環，也不改 `viewer/audio/` 的播放器、擬真設定或配樂開關。

## 查核鏈（2026-12-06）

已開啟 [Musopen 官方專案完成公告][project]，核對它列出的錄音曲目及它直接連出的
[The Musopen DVD][dvd]。Archive 來源頁 **Usage** 欄的授權原文是：

> Public Domain Mark 1.0

同頁描述錄音專案：

> This project raised money to purchase and release music to the public domain.

[Archive metadata][metadata] 的 `licenseurl` 亦為
`http://creativecommons.org/publicdomain/mark/1.0/`。下載來自該合輯的 ZIP 內單一 MP3，
不是另找演奏家錄音；下載 URL 與實際檔案 SHA-256 均鎖在
[`theme_music.json`](../../../simulator/tools/trailer/theme_music.json)。
檔內 ID3 標籤列演奏者與 Musopen Kickstarter 專案名稱，與來源相符。

另外逐首開啟下面的錄音頁。三頁都把 **Recording** 與 **Musical composition** 分開標示；
各頁 Recording 的短引用相同，並各自附於清單 `evidence.recording_quote`：

> This work has been released into the public domain by its author, Musopen. This applies worldwide.

| id / 曲目 | 逐首錄音頁（已開啟） | 原始來源與授權 | 檔案 SHA-256 |
|---|---|---|---|
| `morning`：Grieg，Peer Gynt Suite No. 1, Op. 46 — I. Morning | [Recording / Morning][morning] | [Musopen DVD][dvd]，**PDM 1.0** 錄音；上述 Recording 引用 | `d14bea708905e5eef51549d7565cdcde0db552530dadfc4f43f8e0a118908ea3` |
| `coriolan`：Beethoven，Coriolan Overture, Op. 62 | [Recording / Coriolan][coriolan] | [Musopen DVD][dvd]，**PDM 1.0** 錄音；上述 Recording 引用 | `c08d620fef2d9a27a292fdb57eaa8fdcf42c412fbbe28170278dee0b2dce978a` |
| `egmont`：Beethoven，Egmont Overture, Op. 84 | [Recording / Egmont][egmont] | [Musopen DVD][dvd]，**PDM 1.0** 錄音；上述 Recording 引用 | `25947c9390ff028294e2cdd8bd4c4c789e165c1c5428466ad5a89c80b54e7c28` |

這裡以來源授權原文引用留證，未提交授權頁截圖。Commons 只作逐首錄音授權交叉核對；
實際下載檔與雜湊取自 Archive 合輯，並非 Commons 的 FLAC。網頁頁尾的 CC-BY-SA 文字授權不是錄音授權，
也未將網頁內容或封面當作影片資產。一般 Musopen FAQ 的上傳者保證、曲譜公有領域、
「royalty free」或未指明演出的曲名，都不足以替代這條錄音查核鏈。

## 配樂時間表（108 秒）

| 成片時間 | 段落 | 原錄音裁段 | 剪輯與情緒 |
|---|---|---|---|
| 00:00–00:30 | 起 | Morning 00:00–00:30 | 木管和弦樂襯港口與例行工單；2 秒淡入、1.5 秒淡出。 |
| 00:30–01:00 | 承 | Coriolan 00:00–00:30 | 管弦斷奏轉入新聞與失聯；首音 0.15 秒淡入避免爆音，保留停頓。 |
| 01:00–01:26 | 高潮 | Coriolan 00:30–00:56 | 同一段錄音連續走完斷纜證據與導管架倒敘；最後 1.2 秒淡出。 |
| 01:26–01:48 | 收 | Egmont 08:38–09:00 | 管弦終段承接複查、診所回電與標題；相對增益 −4 dB，0.8 秒淡入、4 秒淡出。 |

「磅礴」來自樂團幅度與留白，旁白仍應聽清楚。這是可重建的初剪配置，
實際人聲完成後由擁有者在喇叭與耳機上確認語句、句尾和樂句的關係；沒有把未試聽的成片聲稱為最終混音。
四語共用音樂時間軸；`edit_theme.py` 依實際旁白訊號做 sidechain ducking，不能只以字幕時間硬切音量。

## 下載與重建

在儲存庫根目錄執行（Python 標準庫、ffmpeg／ffprobe；不需 npm）：

```bash
# 僅檢查清單、列印 URL 與雜湊，不連網
python simulator/tools/trailer/fetch_theme_music.py --list

# 約 51.4 MB 原始 MP3；不下載整張 DVD
python simulator/tools/trailer/fetch_theme_music.py --output-dir output/theme-film/music

# 另有已驗證的來源快取時
python simulator/tools/trailer/fetch_theme_music.py \
  --cache-dir /path/to/music-sources --output-dir output/theme-film/music
```

流程：HTTPS 下載至 `.part` → SHA-256 相符才改名 → 再次核對既有快取 → ffprobe 檢查來源長度 →
按清單精確裁段、重設時間戳、淡入淡出 → 依成片時間混合 → **兩階段 EBU R128 `loudnorm`**。
第 1 次量測完整配樂，第 2 次帶入 `measured_I/TP/LRA/thresh` 與 `offset`，要求 linear 模式。
目標為 **−23 LUFS、true peak ≤ −2 dBTP**；LRA 上限設 20 LU，保留原管弦樂動態。
ffmpeg 若因輸入峰值／動態條件改用 dynamic 模式，會如實記在 `loudness.json`。
不以 `volume` 或單階段猜測替代正規化。最終有旁白的混音由剪輯腳本再處理。

獨立來源與中間產物皆不提交：`sources/*.mp3`、`cuts/*.wav`、`music-before-r128.wav`、`music.wav`、`loudness.json`。
擁有者後續要求保存的[兩支試算 MP4](preview/README.md) 內嵌上述錄音的剪輯配樂；
其錄音授權、來源及裁段沿用本頁記錄，沒有新增第三方錄音。
成片使用 `music.wav`：108 秒、48 kHz、立體聲、24-bit PCM。SHA 不符就停止，
不可為了跑通而自行更新清單；先重新核對錄音版本與授權。

## 本機驗證

2026-12-06：三個來源實際下載並與上表 SHA-256 核對；完整裁切與兩階段正規化已在 `/tmp/theme-music/` 執行。
另以空快取跑完整下載路徑，以下命令結束碼為 0：

```bash
python simulator/tools/trailer/fetch_theme_music.py --output-dir /tmp/theme-music/full-pipeline
# Verified morning / coriolan / egmont: 三個 SHA-256 均相符
# Built /tmp/theme-music/full-pipeline/music.wav
```

ffmpeg 7.1.5 第二階段：`normalization_type=linear`、`output_i=-22.88 LUFS`、
`output_tp=-7.27 dBTP`、`output_lra=17.70 LU`；ffprobe 長度 **108.0 s**。
LUFS 與 −23 目標差 0.12 LU，保留量測回報，不把目標值冒充結果。
獨立音檔不進 git。單元測試檢查授權白名單、來源查核欄、快取污染、裁段／淡化越界及第二階段量測參數：

```bash
cd simulator
python -m unittest tests.test_theme_music -v
# Ran 6 tests ... OK
```

[project]: https://musopen.org/nl/blog/musopen-kickstarter-project-1-complete/
[dvd]: https://archive.org/details/musopen-dvd
[metadata]: https://archive.org/metadata/musopen-dvd
[morning]: https://commons.wikimedia.org/wiki/File:Grieg_-_Peer_Gynt_Suite_No._1,_Op._46_-_I._Morning_Mood_(Musopen_Symphony).flac
[coriolan]: https://commons.wikimedia.org/wiki/File:Beethoven_-_Coriolan_Overture,_Op._62_(Musopen_Symphony).flac
[egmont]: https://commons.wikimedia.org/wiki/File:Beethoven_-_Egmont_Overture,_Op._84_(Musopen_Symphony).flac
