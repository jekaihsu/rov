# 無線電語音管線

無線電台詞目前以字幕播放。這條管線把「乾聲」和「無線電音色」分開：音檔只做人聲與響度，頻寬、壓縮、雜訊、按鍵喀聲在播放時才加上。同一份錄音因此可以給甲板對講，也可以給水下無線電。

不要把 API 金鑰或真實語音檔交進這個儲存庫。假語音（嗶聲）只用於本機驗證，播完即刪。

## 盤點

台詞表是 `docs/story/lines.csv`。既有欄位與 `id` 不改：

`id`、`章節`、`關卡`、`觸發時機`、`角色`、`繁中文字`、`給配音的情緒指示`、`英文`、`簡中`、`日文`

管線補上的欄位：

| 欄位 | 內容 |
|---|---|
| `強度` | `緊急` 或 `平靜`。情緒指示裡出現急、喊、厲、告警、緊張、焦、加壓、吼、警戒、爆，即為緊急 |
| `語言` | 這句有文字的語言，以分號串起：`zh-TW;en;zh-CN;ja` |
| `時長估計_繁中` 等四欄 | 秒，一位小數。英文按詞數，中日文按字數；緊急語速較快。下限 0.8 秒，上限 12 秒 |

`字卡` 與情緒指示為 `無配音` 的列留在表裡，時長估計為 `0.0`，不進錄音、不進匯入。

```bash
python simulator/tools/voice/catalog.py --write   # 補欄位並寫 catalog.json
python simulator/tools/voice/catalog.py --check   # 欄位、雜湊與 catalog 一致才通過
```

`simulator/viewer/audio/voice/catalog.json` 把「語言 + 角色 + 台詞」的 SHA-256 前 20 碼對到穩定 `id`。畫面上的句子若與台詞表相同，播放器就找得到對應音檔；檔名用 `id`，不用雜湊。

## 給真人的錄音腳本

每位要配音的角色一份 Markdown，含代號、年齡感、語速、基調、這句的章節、關卡、觸發時機、強度、情緒指示，以及四語台詞和時長估計。

```bash
python simulator/tools/voice/export_scripts.py -o /tmp/rov-scripts
python simulator/tools/voice/export_scripts.py -o /tmp/rov-scripts --character 林岑
```

請交**乾聲**：

- 48 kHz、單聲道、16-bit WAV
- 檔名 `P1-001.zh-TW.wav`，或資料夾 `zh-TW/P1-001.wav`
- 語言代碼 `zh-TW`、`en`、`zh-CN`、`ja`（`zh-Hant` 視同 `zh-TW`，`zh-Hans` 視同 `zh-CN`）
- 不要在音檔裡加壓縮、頻寬限制、雜訊或按鍵喀聲

## 匯入、響度、缺漏

```bash
python simulator/tools/voice/import_audio.py \
  --inbox /path/to/takes \
  -o simulator/viewer/audio/voice \
  --format opus
```

- 依 `id` 對上台詞表。對不上的檔名列入 `unknown`
- 響度依 EBU R128（ITU-R BS.1770）整段積分，目標 **−18 LUFS**，真峰值上限 **−1.5 dBTP**
- 台詞表裡有、資料夾裡沒有的列為 `missing`
- 實測時長超過 `max(8 秒, 估計 × 1.75)` 的列為 `too_long`，不寫出
- 有缺漏、過長或未知檔時，指令以退出碼 1 結束；合格的檔仍會寫出
- 預設寫 WAV，方便試聽。`--format opus` 只用 `libopus` 編碼，**不加**濾鏡
- `--session` 會多寫 `session.json`，給 `?voicelab=1` 試聽

試聽頁不是遊戲畫面。開啟 `http://127.0.0.1:8080/?nointro&voicelab=1`，可播放、看字幕、跳過、切換語言。

## 播放時才上的無線電

音訊設定裡的「無線電場景」：

| 場景 | 用途 |
|---|---|
| 水下無線電 | 預設。頻寬較窄、壓縮與雜訊較明顯，按鍵有喀聲 |
| 甲板對講 | 頻寬較開、雜訊較少 |
| 乾淨原音 | 不加頻寬、壓縮、雜訊與喀聲 |
| 自訂 | 拖動頻寬限制、壓縮、雜訊，或關掉按鍵喀聲時自動進入 |

這些是 Web Audio 上的即時處理，不寫回音檔。關掉語音音量或靜音後，台詞仍以字幕顯示。
三組預設的數字是播放起點，不是實測無線電響應；之後若有實測，再改 `radio_fx.js` 的 `SCENE_PRESETS`。

### 新聞廣播不走無線電

新聞快訊（`K1-N01`，說話者「播報」）不是船上通話，玩家是從岸上的收音機或電視聽到的。這類說話者在
`catalog.py` 的 `CREW` 標 `'colour': 'broadcast'`，`catalog.py --write` 把它寫進 `catalog.json` 的 `colours`。
播放時改用 `radio_fx.js` 的 `BROADCAST_COLOUR`：只輕微切低頻與高頻、廣播式壓縮，**沒有**雜訊與按鍵喀聲，
也不跟隨玩家選的無線電場景。播完後音色回到玩家的無線電設定。數字是假設的起點，不是實測。

## 用 TTS 產生正式語音

`simulator/tools/voice/synthesize.py` 讀環境變數 `OPENAI_API_KEY`，只在該次行程使用，不寫進檔案、不印出。沒有金鑰時直接結束，退出碼 2。

```bash
export OPENAI_API_KEY=...   # 不要寫進 repo、不要提交
python simulator/tools/voice/synthesize.py --chapter prologue --language zh-TW
```

它依 `voice_manifest.json` 合成乾聲，再做同樣的 −18 LUFS 正規化與 Opus 編碼，同樣**不**把無線電效果燒進去。已存在的 `id` 會略過。角色與供應商聲音的對照在 `simulator/tools/voice/characters.json`，那是給這支工具的，不要出現在玩家看得到的介面上。

換供應商或模型時，改這支工具與 `docs/store/steam/ai-disclosure.md`、`simulator/viewer/models/CREDITS.md`，不要沿用舊的揭露文字。

## 授權與 Steam 揭露

- **AI 語音**：若正式語音是 AI 合成並隨遊戲發行，Steam 商店必須揭露。問卷草稿在 `docs/store/steam/ai-disclosure.md`，來源說明在 `CREDITS.md`。揭露要寫明是預先合成、遊玩時不連線呼叫 API。送出商店頁之前，用當時的供應商條款再核對一次商用、遊戲發行與再配布是否允許；條款變更就更新揭露。
- **真人錄音**：要有書面授權，範圍至少包含遊戲本體、預告與商店試聽。不要用未經同意的真人聲音，也不要用 AI 模仿真人聲線來代替這份授權。
- **金鑰**：只放在自己的環境變數或密碼管理工具。儲存庫、PR、日誌、試聽頁都不放。
- **音檔進版**：本任務不提交任何語音。之後若要把正式乾聲放進 `simulator/viewer/audio/voice/`，在 PR 寫明是真人還是哪一家 TTS、授權依據，以及單檔是否超過 2 MB。嗶聲與 `audio/voice/lab/` 不要提交（該目錄已在 `.gitignore`）。

## 沒有金鑰時怎麼證明管線

用長度跟隨台詞的嗶聲跑完匯入與播放。這不是語音。

```bash
python simulator/tools/voice/fake_voice.py --ids P1-001,P1-019 -o /tmp/rov-beeps
python simulator/tools/voice/import_audio.py \
  --inbox /tmp/rov-beeps \
  -o simulator/viewer/audio/voice/lab \
  --ids P1-001,P1-019 --format wav --session
cd simulator && python tools/run_browser_checks.py browser_voice_smoke
```

`browser_voice_smoke.py` 會自己產生嗶聲、匯入、打開試聽頁，確認字幕在播放期間存在、音檔結束後字幕消失、跳過立刻清掉字幕，以及繁中與英文的長度不同；並在音訊設定把頻寬與場景切換，確認濾波器是即時改的。結束後刪除 `lab/`。
播放端也用音訊時鐘收尾：`<audio>` 的 `ended` 事件要等輸出管線排空，實測會比最後一個樣本晚 0.3–1 秒，
所以 `voice.js` 在音訊時鐘上排一個靜音節點標出音檔真正的結尾，字幕跟聲音一起消失。
字幕同步用音訊時鐘判斷，不用牆鐘：字幕清掉的當下，音檔位置必須已到結尾（差距 ≤ 0.15 秒），且以
`AudioContext.currentTime` 量的播放起點到字幕清掉的時間與音檔長度差距 < 0.8 秒；播放起點取「播放事件當下的音訊時鐘
減掉音檔位置」，事件晚到也不會偏移。跳過以新聞廣播那句測試，確認它用廣播音色（無雜訊、無喀聲、頻寬較開），
並確認跳過時音檔位置還沒到結尾。
