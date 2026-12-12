# RC8 被動遙測記錄

為後續比對實機飛行保留可校時的原始觀測。記錄器只接受兩個既有 SDK 讀取函式，不取得控制權、不連 USB、不送操控命令。

- 每次讀取分別保存單調時鐘的請求和回覆時間、狀態與導航原始資料。缺值和通訊錯誤不能當成零。
- 沙盒範例保留來源標示，只以本機模擬驗證。定深、定向比較須另有同步目標及無手動輸入的證據。
- 保留既有 SDK、物理、舊版日誌與合成資料行為。測試涵蓋錯誤、時間、資料缺口、獨立目標和本機 TCP 讀取。

在 simulator 目錄以 `python -m unittest tests.test_passive_log tests.test_sdk_field_examples tests.test_sysid` 驗證。
