# 主題動畫｜影片下載與討論決策

這兩支是已完成的實際遊戲畫面試算動畫，可直接下載播放，不需先執行製片工具。
它們是 10 fps、software GL 的低解析審閱版，含管弦配樂與代替旁白的合成提示音，**沒有實際朗讀**。
繁中代碼指畫面字卡；不是正式高清成片，也不是 Steam 實機預告。
GitHub 若只顯示二進位檔資訊，使用檔案頁的 **Download raw file** 下載後播放。

| 影片 | 時長 | 畫面 | 編碼 | 檔案大小 |
|---|---:|---|---|---:|
| [108 秒橫版](theme-preview-zh-Hant.mp4) | 108.000 秒 | 640×360、10 fps、1080 幀 | H.264 / AAC | 10,891,189 bytes |
| [30 秒直式版](theme-social-preview-zh-Hant.mp4) | 30.000 秒 | 360×640、10 fps、300 幀 | H.264 / AAC | 3,234,776 bytes |

檔案校驗值、來源版本及音軌狀態記於 [videos.json](videos.json)。兩支合計 14,125,965 bytes。
它們保存本次討論中已產生的版本，未重新編碼或冒稱由後續 main 重新錄製。

## 討論已確定的內容

- 主片 108 秒、12 鏡，另有重新構圖的 30 秒直式版。故事走向為港口清晨、例行作業、
  虛構新聞與地圖、通訊中斷與停電消息、海床搜尋、風場勾纏倒敘、修復後複查與診所回電，最後為標題。
- 受害國為 Wuting／霧汀邦，新聞台為汐頁台；使用虛構名稱，不加入真實國旗、軍徽、船名或品牌。
- 敘事採資深 ROV 駕駛員的克制口吻，四語稿件為繁中、英文、簡中、日文；這次沒有錄製或合成語音。
- 使用既有引擎鏡頭和明示後製字卡／原創示意圖；不改物理、SDK 或關卡。
- 配樂為已查核錄音授權的三首 Musopen 公有領域錄音；字卡以外部 OFL 字型光柵化，字型檔不入庫。
- 擁有者追加要求將做好的動畫放進 PR，所以保存上述兩支 MP4，並對兩個確切路徑記錄二進位例外。
  其餘原始錄影、音檔、PNG 序列及字型仍留在本機輸出目錄。

原始設計及操作說明：[分鏡](../storyboard.md)、[四語旁白](../narration.md)、[配樂授權](../music.md)、
[完整製片指令](../README.md)、[原製作管線驗證](../verification.md)。

## 還沒有完成的演出與正式交付

城市逐區熄燈／第一盞街燈亮起、海纜斷端與錨拖痕、修纜接續和診所電話動畫，
在這版均以分鏡所述遊戲背景與字卡承接，不能當成已拍到該演出的證據。
風場張力取自真實模擬回放，16 秒鏡頭結束時仍在退回，沒有宣稱解纏完成。
通訊中斷與街區停電不宣稱直接因果；ROV 負責紀錄與複查，接續交修纜班、岸端另測。

正式 1920×1080／60 fps 與 1080×1920／60 fps 版本仍需擁有者重新錄製、完成四語配音並驗收混音。
不要把這兩支低解析影片放大作正式素材。合成提示音只驗證音軌／ducking 管線，不能用來評估語句清晰度。
既有 12 張 JPEG 為逐鏡構圖預覽，仍各不超過 200 KB。

## 來源與驗證

錄製與剪輯來源版本：`28141792fc01c8d467e6f107d9901880856bc746`（原 PR #174 的製作提交）。
此補充 PR 基底：`864f9cad09da7f754593215ac9c78f4060fd6fa4`。
原實際命令與結果保留於 [verification.md](../verification.md)，重製正式素材請依上層 README。
軟體版本、語音輸入和來源素材變動會影響成片位元組，清冊 SHA-256 用於辨識這次保存的影片。

來源錄音、裁段與授權見 [music.md](../music.md) 及
[CREDITS.md](../../../../simulator/viewer/models/CREDITS.md)；影片內嵌的配樂沿用相同來源。
沒有混入遊戲內背景音樂、語音庫或新增第三方資產。

已逐支用 `ffprobe` 核對上表資訊，並以以下命令完整解碼音畫，兩支均 exit 0、無錯誤輸出：

```bash
ffmpeg -v error -xerror -i docs/design/theme-film/preview/theme-preview-zh-Hant.mp4 -f null -
ffmpeg -v error -xerror -i docs/design/theme-film/preview/theme-social-preview-zh-Hant.mp4 -f null -
```

SHA-256 校驗（從儲存庫根目錄執行）：

```bash
python - <<'PY'
import hashlib
import json
from pathlib import Path
root = Path('docs/design/theme-film/preview')
for video in json.loads((root / 'videos.json').read_text(encoding='utf-8'))['videos']:
    path = root / video['file']
    assert path.stat().st_size == video['bytes'], path
    assert hashlib.sha256(path.read_bytes()).hexdigest() == video['sha256'], path
    print(path.name, 'PASS')
PY
```

本次僅整理文件、保存已產生的影片與命名檔案例外；原完整 Python／Node 測試結果是原 PR 的歷史紀錄，
不將它們改寫成此次 main 的重測結果。補充 PR 描述會列出此次推送前檢查的實際結果。
