# ROV Solution

駕駛遙控潛水器，在離岸風場、港口和海底設施之間接手水下工程任務。支援鍵盤和手把，也能用來訓練操作員。

[試玩指南](docs/playtest/README.md) · [操控對照](simulator/README.md#操控) · [如何回報問題](docs/playtest/README.md#怎麼回報問題) · [建置試玩包](docs/playtest/build.md)

## 先玩一趟

[下載可啟動的完整原始碼 ZIP](https://github.com/jekaihsu/rov/archive/refs/heads/main.zip) · 目前主線版本，需要 Python 3.11 以上。已收到 Windows 免安裝包的玩家可直接用手上的 ZIP。

| 手上有什麼 | 怎麼開始 |
| --- | --- |
| **Windows x64 試玩包** `ROV-Solution-Windows-x64.zip` | 全部解壓縮，雙擊 **`PLAY.cmd`**。內含執行環境，可離線玩。 |
| **精簡原始碼包** `ROV-Solution-Source.zip` 或 GitHub 的 **Code → Download ZIP** | 解壓後在最上層執行 **`PLAY.cmd`**（Windows）或 **`sh PLAY.command`**（macOS、Linux）。需要 Python 3.11 以上及 venv，首次啟動需連網。 |

啟動後保留命令視窗，在自動開啟的電腦瀏覽器按 **Enter**。第一次會直接進入海上任務。
若分頁沒有開啟，確認啟動視窗已顯示網址，再開 [本機遊戲](http://127.0.0.1:18780/)。

**F8** 儲存問題回報，**F9** 設定手把。離開時關閉分頁，回啟動視窗按 **Ctrl+C**。
存檔留在同一個瀏覽器的本機資料中，請避開無痕模式。

## 開發與整合

目前版本 0.3.0，以 [VERSION](VERSION) 為準。操作員訓練、SDK／AI 整合沙盒和桌面版共用同一套物理與協定。

### 啟動完整模擬服務

```sh
python -m venv .venv
# macOS / Linux
. .venv/bin/activate
# Windows cmd 改用 .venv\Scripts\activate.bat
cd simulator
python -m pip install -r requirements.txt
python -m pip install -r requirements-fast.txt   # 選用，多機房間建議安裝
python -m qysim.server
```

沒裝 `requirements-fast.txt` 也能執行，只是纜線走較慢的 NumPy 路徑；啟動時的
`[qysim] tether solver: ...` 一行會說明目前走哪條路徑。

開啟 http://127.0.0.1:8080/；回放使用 `http://127.0.0.1:8080/?replay=demo_recording.json`；模型預覽為 `/model-preview.html`。

### 測試與建置

```sh
cd simulator
python -m unittest discover -s tests
node --test tests/*.mjs
python tools/vendor_manifest.py --check
python tools/sync_version.py --check
python tools/build_showcase.py
```

瀏覽器測試需安裝 `playwright` 與 Chromium／Chrome。`python tools/run_browser_checks.py` 會自行在空閒埠啟動伺服器、
依序執行 smoke 腳本並列出通過／失敗表（可指定腳本名稱，例如 `python tools/run_browser_checks.py browser_smoke browser_menu_smoke`；
`--list` 列出全部）。也可手動啟動 `python -m qysim.server --http-port 8092 --ws-port 8792` 後單獨執行 `python tools/browser_smoke.py`。
環境變數：`ROV_CHROMIUM`（瀏覽器執行檔絕對路徑）、`ROV_HTTP_PORT`／`ROV_WS_PORT`（伺服器埠）、
`ROV_BROWSER_TIMEOUT_SCALE`（慢機器放大逾時倍數），詳見 `tools/_browser.py`。
桌面版請見[建置說明](simulator/desktop/README.md#rebuild)。

3D 場景改動後，在儲存庫根目錄執行 `python simulator/tools/check_render.py`。它會同時跑基準版本與工作樹，
逐站輸出像素差異圖及三輪效能比較。詳見[無頭檢查說明](simulator/tools/render_check/README.md)。

### 目錄

- `simulator/qysim/`：權威物理後端。
- `simulator/viewer/`：原生 ES modules 前端與精簡 three.js。
- `simulator/sdk_mock/`：SDK 整合沙盒。
- `simulator/desktop/`：Electron 桌面版。
- `simulator/tests/`、`simulator/tools/`：測試與建置工具。
- `docs/tasks/`：任務書；[代理工作規範](AGENTS.md)。
- [舊硬體設計文件](docs/hardware/README.md)。

`docs/showcase/` 為忽略的產生物；main 更新時由 Actions 建置並部署 Pages。

### 更新前端相依套件

從儲存庫根目錄執行下列指令。

```sh
(cd simulator/desktop && npm ci)
# 在 viewer 新增 import 後，自動從固定版本 three@0.160.0 還原所需檔案。
python simulator/tools/vendor_manifest.py --prune
python simulator/tools/vendor_manifest.py --check
```

提交更新後的 `vendor-manifest.json` 與 vendor 檔案。`--check` 只做檢查，失敗時會列出修復指令。
透過 URL 載入的解碼器、WASM 或 worker 不在 import 清單中。
請將相對於 `vendor/three/` 的檔案路徑加入清單的 `runtime` 陣列。
產生器會從同版本 npm 套件還原這些檔案，`--prune` 會保留它們，桌面版與展示頁也會複製。
更新版本時修改 `VERSION`，執行 `python simulator/tools/sync_version.py` 並提交產生的版本資訊。
授權狀態見 [LICENSING.md](LICENSING.md)。
