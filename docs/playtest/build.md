# 建置可分享的試玩包

玩家只需要收到一份 ZIP。啟動方式請見[試玩指南](README.md)。這套流程使用電腦上的瀏覽器顯示遊戲。
需要測試獨立桌面視窗、雲端存檔或平台整合時，請用[桌面版建置](../../simulator/desktop/README.md#rebuild)。

## 在乾淨的工作樹建置

確認檢出的版本正確，先執行 `git status --short`，以免把未提交的遊戲變更交給測試者。
在儲存庫根目錄執行下列指令。建置需要 Git、Python 3.11 以上和 pip，可在 Linux 上製作 Windows 包。

```sh
python simulator/tools/vendor_manifest.py --check
python simulator/tools/sync_version.py --check
python tools/build_playtest.py
```

預設輸出到 `output/playtest/`，可用 `--output` 更改。建置器不會提交或上傳檔案。

| 選用參數 | 產物 | 測試者需要 |
| --- | --- | --- |
| `--target windows` | `ROV-Solution-Windows-x64.zip` | x64 Windows、支援 WebGL 2 的瀏覽器 |
| `--target source` | `ROV-Solution-Source.zip` | Python 3.11 以上、venv、首次啟動連網、支援 WebGL 2 的瀏覽器 |

預設兩份都建置。每份 ZIP 都有一個同名 `.sha256`。打包器會檢查壓縮檔的 CRC，完整產出後才替換舊檔。
Windows 包的建置機須連網下載嵌入式執行環境與套件。精簡原始碼包可以離線建置。
測試版採用伺服器的基本依賴及標準纜線求解路徑，適合本機單人試玩，沒有啟動 SDK RPC 服務。

## 交付前確認

1. 記錄 `git rev-parse HEAD`，在空資料夾解壓。用一般使用者帳號執行啟動檔。
2. 在沒有額外安裝 Python 的 Windows x64 電腦測試 `PLAY.cmd`。原始碼包則驗證首次安裝後可離線重開。
3. 使用乾淨的瀏覽器設定檔，從標題按 Enter，確認風場任務的模型和儀表有更新。
4. 試一趟自由探索，按 F8 儲存回報，在下載的 ZIP 檢查 `report.json` 和 `screenshot.png`。
5. 關閉分頁，回啟動視窗按 Ctrl+C，再次執行。確認原本瀏覽器設定仍在，並記錄作業系統和任何限制。
6. 分享 ZIP 時附版本、變更摘要和同名校驗檔。不要把測試者的回報或建置資料夾提交到儲存庫。

在下載資料夾驗證檔案。Windows PowerShell 可執行下列指令，比對兩個雜湊。

```powershell
Get-FileHash .\ROV-Solution-Windows-x64.zip -Algorithm SHA256
Get-Content .\ROV-Solution-Windows-x64.zip.sha256
```

Linux 可執行 `sha256sum -c ROV-Solution-Source.zip.sha256`。

## 更新執行環境

若變更 [伺服器相依套件](../../simulator/requirements-server.txt)，同步檢查
[Windows 套件鎖檔](../../tools/playtest/requirements-win.txt) 的版本、目標平台、間接依賴、授權與下載雜湊。
更新 [嵌入式執行環境](../../tools/playtest_runtime.py) 時，須核對官方下載檔雜湊及套件 ABI。
包內保留 `runtime/LICENSE.txt`、`runtime/NOTICE.txt`、各套件的 `.dist-info` 及遊戲素材署名。
專案自身的授權狀態見 [LICENSING.md](../../LICENSING.md)。
