# PKG1 桌面版乾淨建置與封裝檢查

桌面版只安裝 `simulator/requirements-desktop.txt`。原本少了戰役驗證器，建立房間與收集套件授權都會失敗。
在 Python 3.11 固定驗證器與其型別支援套件版本，將授權一同放入凍結產物。離線測試比對伺服器依賴與桌面版固定版本清單。

桌面入口直接載入 `backend_start.cjs`、`diagnostics.cjs` 與 `recovery_text.cjs`。
ASAR 清單須包含這三個模組。手把範本供平台設定時匯入，留在原始碼。發行工具和未審查的設定檔不得進入封裝。

## 本機驗證

在乾淨的 Python 3.11 環境，從儲存庫根目錄執行下列 Linux 指令。

```sh
export ROV_BUILD_EDITION=steam
python -m pip install -r simulator/requirements-desktop.txt
python simulator/tools/third_party_notices.py --check
python simulator/desktop/build_backend.py
python simulator/desktop/smoke_backend.py --exe simulator/desktop/backend/rov-sim/rov-sim
(cd simulator/desktop && npm ci --ignore-scripts && node test_steam.cjs && node audit_package.cjs)
```

外殼檢查可用 `ELECTRON_ZIP_DIR` 指定已核對雜湊的執行環境壓縮檔目錄。檢查會讀回封裝中的版本設定，
比對完整檔案清單及原生程式庫位元組。Windows 實機驗證、素材審查與平台上傳另行處理。
