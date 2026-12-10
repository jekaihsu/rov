# 無線電配音管線

台詞總表是 `docs/story/lines.csv`（穩定 id、角色、四語、強度、時長估計）。
音檔保持乾聲。頻寬、壓縮、雜訊和按鍵喀聲在播放時處理，同一份錄音可以給甲板對講和水下無線電用。

完整說明：`docs/audio/voice-pipeline.md`。

```bash
python simulator/tools/voice/catalog.py --check
python simulator/tools/voice/export_scripts.py -o /tmp/rov-voice-scripts
python simulator/tools/voice/fake_voice.py --ids P1-001,P1-019 -o /tmp/rov-voice-fake
python simulator/tools/voice/import_audio.py --inbox /tmp/rov-voice-fake -o /tmp/rov-voice-out \
  --ids P1-001,P1-019 --session
```

正式合成仍只從環境變數讀 `OPENAI_API_KEY`，而且不再把無線電效果烘進音檔：

```bash
python simulator/tools/voice/extract_lines.py --chapter prologue --language zh-TW
python simulator/tools/voice/synthesize.py --chapter prologue --language zh-TW
```

`extract_lines.py` 仍從劇情 JSON 抽出內容雜湊，給既有合成流程用。播放器會用雜湊對上 `catalog.json` 裡的穩定 id。
