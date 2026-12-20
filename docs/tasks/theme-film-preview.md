# Theme film｜試算動畫與討論決策交付

擁有者在原製作任務後追加：「把我們討論的這些內容以及你做出來的這些動畫推上去當成一個 PR」。
原製作管線已由 [PR #174](https://github.com/jekaihsu/rov/pull/174) 合併，因此從最新 main
`864f9cad09da7f754593215ac9c78f4060fd6fa4` 開 `task/theme-film-preview` 作獨立補充 draft PR。

交付兩支已完成的低解析混剪：108 秒橫版與 30 秒直式版、來源版本／SHA-256 清冊、
討論決策及尚未完成事項。影片使用實際遊戲畫面、已查核公有領域管弦配樂與合成提示音；沒有實際旁白。
既有分鏡、四語稿件、錄製與剪輯腳本沿用原 PR，不複製另一套規格。

這是擁有者對原「不提交影片」範圍的明示追加，僅限兩支命名 MP4。
依 AGENTS.md 規則 6 在 PR 說明保留錄影／超過 2 MB 二進位的理由，並使用既有 allowlist
對這兩個確切路徑各記錄例外。不加入獨立音檔、原始逐鏡素材、PNG 序列或字型。
不改遊戲物理、SDK、關卡或製片程式。

前端差異檢查 `simulator/tools/check_changed_js.py` 另行執行 2 MiB 上限。
它會比對 Git 物件的完整路徑、位元組數與固定 SHA-256，僅豁免本次兩支成片。
校驗值與 [影片清冊](../design/theme-film/preview/videos.json) 相同，獨立存於檢查程式。
改名、替換內容或單獨修改清冊均無法取得例外。其他新增檔案維持原有大小限制。
在 `simulator` 執行 `python -m unittest tests.test_theme_preview_contract tests.test_diff_contract`
可驗證兩支原片、改名複本、相同長度但改動一個位元的版本、截斷到小於 2 MiB 的檔案及既有差異檢查。

交付入口與驗證：[preview/README.md](../design/theme-film/preview/README.md)。
