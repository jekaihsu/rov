# ROV Solution｜108 秒主題動畫製作

這是以遊戲引擎畫面、旁白和字卡講述 K1 海纜危機的宣傳片，並非 Steam 實機預告。
本目錄提供可重現腳本、審核 JPEG，以及擁有者追加要求保存的兩支低解析試算 MP4。
直接下載：[108 秒橫版](preview/theme-preview-zh-Hant.mp4)、[30 秒直式版](preview/theme-social-preview-zh-Hant.mp4)。
影片含管弦配樂與代替旁白的合成提示音，沒有實際朗讀；詳見[交付清冊與討論決策](preview/README.md)。
正式錄影、配音和成片由擁有者在有顯卡的電腦執行。
閱讀 [分鏡與畫面限制](storyboard.md)、[四語旁白](narration.md)、[錄音授權](music.md)。
剪輯時間的唯一來源為 `simulator/tools/trailer/theme_timeline.json`，共 108 秒。

## 準備

以下指令都從儲存庫根目錄執行。需 Python 3.11+、Chromium、Pillow、ffmpeg/ffprobe
（含 libx264、drawtext、sidechaincompress、loudnorm）。Windows 可用 PowerShell 執行相同 Python 指令；
多行範例請合併為一行。音訊和字型檔案只放 `output/`，不要加入 git。
Windows PowerShell 的下載指令請用 `curl.exe`，避免舊版 PowerShell 的同名別名。

```bash
python -m pip install -r simulator/requirements.txt
python -m pip install playwright Pillow numba
python -m playwright install chromium
ffmpeg -version
```

先完成一次低解析試算。錄製器使用既有 `_browser.py` 啟動 Chromium，沿用
`ROV_CHROMIUM`、`ROV_BROWSER_TIMEOUT_SCALE` 和 `ROV_BROWSER_GL`。軟體 GL 能完成試算，
但耗時不能推估實機效能；有顯卡時設定 `ROV_BROWSER_GL=gpu`，必要時用 `ROV_CHROMIUM` 指向系統 Chromium。
所有鏡頭固定 seed、0.01 秒物理步長，逐幀取樣，不以螢幕即時 fps 錄製。
三維畫面強制 `assets=generic`；不改物理、SDK、關卡或使用者遊戲設定。
需要 `telemetry` 的風場鏡頭以既有 `setSession('loadReadout', true)` 顯示實際回放張力；
這是宣傳片儀表呈現，不新增感測能力，也不寫入使用者的持久擬真設定。

## 錄製

有顯卡時先在目前終端設定環境變數：Bash 用 `export ROV_BROWSER_GL=gpu`，
PowerShell 用 `$env:ROV_BROWSER_GL='gpu'`。試算可不設定，使用預設 software。

```bash
# 全長 108 秒、640×360、10 fps；並寫每鏡 ≤200,000 bytes JPEG
python simulator/tools/trailer/capture_theme.py --draft --out output/theme-draft

# 正式素材 1920×1080、60 fps（不要把 draft 放大充當正式素材）
python simulator/tools/trailer/capture_theme.py --out output/theme-capture --lossless --preview-dir output/theme-review

# 只重錄一鏡
python simulator/tools/trailer/capture_theme.py --shots 09-flashback --out output/theme-capture --lossless --preview-dir output/theme-review
```

每鏡輸出 `output/theme-capture/<id>/<id>.mp4`、回放 `clip.json`、`hero.png`。
`manifest.json` 記錄完成鏡頭；分批錄製會更新同 id 的項目並保留其他鏡頭。
PNG 序列編碼後預設刪除，除錯時加 `--keep-frames`。單純 `--bake-only` 不能算完成錄影驗證。
錄影只取畫面，不捕捉瀏覽器音訊；遊戲內背景音樂與配音不會混進主題片。

## 配樂與字型

```bash
python simulator/tools/trailer/fetch_theme_music.py --list
python simulator/tools/trailer/fetch_theme_music.py --output-dir output/theme-music
```

下載器先核對每個錄音的 SHA-256，再裁段、淡入淡出，測量並以雙 pass EBU R128 正規化，
輸出 `music.wav` 和 `loudness.json`。校驗不符會停止，不可用新 hash 隨意取代原清單。
三首錄音都是 Musopen 已釋出的公有領域錄音，詳細來源及授權原文引句見 [music.md](music.md)。

字卡採 Noto Sans CJK 2.004 Regular（SIL OFL 1.1），依本任務明示的 OFL 字型要求使用，
這是製片字型的限定例外，不擴張 `AGENTS.md` 的遊戲資產授權白名單。
不提交字型。擁有者下載時保留授權文件；以下為繁中／拉丁字元字型（也覆蓋本片簡中與日文文字）：

```bash
python -c "from pathlib import Path; Path('output/theme-font').mkdir(parents=True, exist_ok=True)"
curl -fL -o output/theme-font/NotoSansCJKtc-Regular.otf https://raw.githubusercontent.com/notofonts/noto-cjk/Sans2.004/Sans/OTF/TraditionalChinese/NotoSansCJKtc-Regular.otf
curl -fL -o output/theme-font/LICENSE https://raw.githubusercontent.com/notofonts/noto-cjk/Sans2.004/LICENSE
python -c "import hashlib; from pathlib import Path; p=Path('output/theme-font/NotoSansCJKtc-Regular.otf'); assert hashlib.sha256(p.read_bytes()).hexdigest() == 'dce08bd4fd91aa8aa76ed8fea4b694c2dfb8550f67871e326843212ddbeb88b4'"
```

正式日文／簡中成片可選同版本 JP／SC 地區字形；需自行核對其來源與字形，傳給 `--font`。
來源與授權記於 [`CREDITS.md`](../../../simulator/viewer/models/CREDITS.md)。

## 配音

`theme_narration.json` 的 `entries` 為主片、`social_entries` 為社群專用短稿；
每段含 `id`、`language`、`text`、`start`、`end`、`tone`。兩組起訖時間各自從成片零秒起算。
語言代碼為 `zh-Hant`（繁中）、`en`、`zh-Hans`（簡中）、`ja`。
真人配音或自選配音工具皆可：每段存成 `output/theme-voice/<language>/<id>.wav`，只錄該段內容，
不要預先補整片時間的空白。主片最後兩秒留白。請依稿中的短句、停頓與情緒錄音。
真人原始錄音先檢查底噪與爆音，可逐段轉成約 −18 LUFS 後交件（以下以一段為例）：

```bash
ffmpeg -i raw-theme-01.wav -af loudnorm=I=-18:TP=-2:LRA=7 -ar 48000 -ac 1 output/theme-voice/zh-Hant/theme-01.wav
```

過輕的人聲可能低於 ducking 門檻（約 −32 dBFS）；先整理旁白音量，再聽取完整混音確認。

另附可選的既有 TTS 介面轉接器，先列出請求，再由擁有者在本機執行付費 API：

```bash
# 不連網、不需要 API key、不產生配音
python simulator/tools/trailer/synthesize_theme.py --language zh-Hant --dry-run

# 先在本機環境設定 OPENAI_API_KEY，勿寫入儲存庫或命令紀錄
python simulator/tools/trailer/synthesize_theme.py --language zh-Hant --output-dir output/theme-voice
```

其他語言各重跑一次，更換 `--language`。可用 `--model`、`--voice` 選擇服務支援的模型及內建聲音；
不模仿現實人物。此工具重用現有語音 HTTP 請求，不寫遊戲語音庫；旁白保留乾淨聲音，沒有遊戲無線電濾鏡。
每段附 request/audio hash 收據；修改稿件後需審閱再用 `--force` 重做。
生成服務不保證每次輸出相同，應留存核准 WAV 與收據於擁有者素材庫。
若採 AI 聲音，發布文案應標示「旁白為 AI 合成／AI-generated narration」。本次未呼叫配音服務。

## 剪輯與輸出

```bash
# 先驗證清單並產出四語字幕及剪輯計畫
python simulator/tools/trailer/edit_theme.py --dry-run --output-dir output/theme-edit

# 正式成片，字卡語言跟隨 --language
python simulator/tools/trailer/edit_theme.py --clips output/theme-capture --voice-dir output/theme-voice --music output/theme-music/music.wav --font output/theme-font/NotoSansCJKtc-Regular.otf --language zh-Hant --output-dir output/theme-edit/zh-Hant

# 快速測試剪輯管線（僅試算，不作正式發布）
python simulator/tools/trailer/edit_theme.py --preview --clips output/theme-draft --voice-dir output/theme-voice --music output/theme-music/music.wav --font output/theme-font/NotoSansCJKtc-Regular.otf --language zh-Hant --output-dir output/theme-edit/draft
```

每種語言各輸出一個目錄。主片為 1920×1080、60 fps H.264 MP4；社群版為 30 秒、1080×1920、60 fps，
依 `social` 指定片段及每鏡 `crop_x` 重新構圖、重新排字卡。字幕為 UTF-8 SRT，另檔提供，不燒進畫面。
配樂的 sidechain 直接取排好時間的旁白音訊；說話時降低配樂，空白時恢復，不以字卡出現時間假裝 ducking。
剪輯器會檢查素材時長和配音段長，過長須重錄或改稿，不能硬截句尾；社群版使用獨立短稿，
不從長版旁白中截半句。TTS 轉接器會一次列出／產生該語言的主片與社群段落。

最後在 100% 畫面播放檢查：字幕可讀、字卡無缺字、旁白不吞尾、音樂不蓋聲、直式主體未出框。
預覽 JPEG 只驗證構圖，不能取代有顯卡的正式畫質與有聲混音審核。
城市逐區斷電、真正海纜錨拖痕、診所電話與第一盞街燈等缺少可錄製動畫的部分，
目前採分鏡列明的遊戲背景與敘事字卡，不能宣稱已補完遊戲演出。

## 本機檢查

```bash
cd simulator
python -m unittest discover -s tests
python -m unittest discover -s tests -p 'test_theme*.py'
cd ..
node --test simulator/tests/*.mjs
```

原製作管線的實際執行結果見 [verification.md](verification.md)。
依擁有者後續要求，僅將上述兩支試算 MP4 作為審閱附件納入版本控制；
其餘錄影、獨立音檔、PNG 序列、字型及 API 金鑰仍不提交。
