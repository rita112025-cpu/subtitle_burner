# 影片字幕燒錄工具（本地 GUI 桌面版）

這是 `add_subtitles_change.ipynb`（Google Colab 筆記本）功能的本地端桌面程式版本。
原本在 Colab 分成 6 個步驟依序執行的 cell，這裡改成一個 Tkinter GUI 程式，
用分頁對應原本的步驟。

## 功能對應表

| 分頁 | 對應原 notebook 步驟 |
|---|---|
| 1. 影片與字幕來源 | 第2步（上傳影片）＋ 第4步（選字幕來源：上傳檔案 或 Whisper 自動辨識） |
| 2. 字幕樣式 | 第3步（字型、大小、顏色、外框、位置、邊距等 FORCE_STYLE 設定） |
| 3. 字幕校對 | 第4步中的逐句校對元件（點時間或📸截圖對照畫面，修改文字後儲存） |
| 4. 燒錄與輸出 | 第5步（用 ffmpeg 燒錄字幕）＋ 第6步（原本是下載，這裡改成「另存新檔」到指定路徑） |

第1步（環境設置：安裝 ffmpeg / whisper / 字型）在 Colab 是用 `apt-get` 對 Colab 的
Linux 容器做一次性安裝；桌面程式因為要跨 Windows / macOS / Linux 執行，
無法比照辦理，改成「啟動時檢查系統是否已有 ffmpeg，沒有的話跳出提示」，
其餘環境需求請見下方〈事前準備〉。

## 事前準備

1. **Python 3.10+**
2. **ffmpeg**：本程式透過呼叫外部 `ffmpeg` 執行檔完成截圖與燒錄字幕，必須先安裝並確認在系統 PATH 中。
   - macOS：`brew install ffmpeg`
   - Ubuntu/Debian：`sudo apt install ffmpeg`
   - Windows：至 ffmpeg 官網下載並將 `ffmpeg.exe` 所在路徑加入 PATH
3. **tkinter**：Python 標準函式庫的一部分，多數發行版隨附；
   若執行時出現 `ModuleNotFoundError: No module named 'tkinter'`：
   - Ubuntu/Debian：`sudo apt install python3-tk`
4. **中文字型**：燒錄結果要正確顯示中文字幕，系統必須已安裝對應字型（例如思源黑體 Noto Sans CJK）。
   「字幕樣式」分頁的字型下拉選單只會列出**目前系統已安裝**的字型，
   若清單中沒有想要的字型，需自行安裝後重新啟動程式。
5. （只有選擇「Whisper 自動辨識」才需要）安裝 Whisper：
   ```bash
   pip install openai-whisper
   ```
   Whisper 執行時還會另外下載對應的模型檔案（tiny/base/small/medium/large），需要網路連線。

## 安裝與執行

```bash
cd subtitle-burner
pip install -r requirements.txt   # 如果不需要 Whisper 自動辨識，可以跳過這行
python run.py
```

## 已知限制（與原 notebook 相同的限制，並非本次新增的問題）

- **字幕校對分頁不支援 `.ass` 檔案**：原 notebook 的逐句校對元件（cell 12 的 `parse_srt`）
  只認得 SRT 的時間格式（`HH:MM:SS,mmm --> HH:MM:SS,mmm`），`.ass` 檔案的時間格式不同，
  無法用同一個解析器處理。若字幕來源是 `.ass`，本程式會提示直接跳到「燒錄與輸出」分頁。
- **輸出音訊採用 `-c:a copy`（直接複製原始音訊軌）**：若來源影片的音訊編碼格式與 MP4
  容器不相容（例如某些 `.webm` 檔案的 Opus/Vorbis 音訊），燒錄步驟可能會失敗。
  這是原 notebook cell 14 的既有行為，本程式忠實對應，未額外處理轉碼。
- 字幕顏色設定使用 ASS 的 `&H00BBGGRR&` 格式（BGR 順序），與原 notebook cell 6 註解說明一致；
  GUI 的「選色」對話框會自動幫你做 RGB → BGR 的轉換。

## 測試狀態

以下項目已在開發環境中**實際執行並確認可運作**：
- `srt_utils.py` 的 SRT 解析／寫回、`media_utils.py` 的 `capture_screenshot()` 與
  `burn_subtitles()`：用 ffmpeg 產生的合成測試影片（`testsrc`）與一份手動建立的 `.srt` 檔實際跑過一次完整流程（截圖 → 燒錄 → 產生輸出影片），確認指令可正確執行並產生檔案。
- GUI（`app.py`）：在 headless（Xvfb 虛擬顯示）環境下成功建立視窗與所有元件，
  未偵測到啟動時的例外或匯入錯誤。

以下項目**尚未實際測試**，原因是開發環境沒有可用的真實影片素材、GPU，
且 Whisper 模型下載所需的網域不在此開發環境的允許清單中：
- 使用真實影片檔案的完整校對流程（截圖是否對應正確畫面、大量字幕列的捲動效能）
- Whisper 自動辨識的完整流程（模型下載、多語言辨識準確度）
- 在真正的 Windows / macOS 桌面環境、由使用者實際操作滑鼠與鍵盤的互動測試

建議實際使用前，先用一段短影片＋簡單字幕跑過一次完整流程再正式使用。

## 專案結構

```
subtitle-burner/
├── run.py                       # 執行入口
├── requirements.txt
├── README.md
└── subtitle_burner/
    ├── __init__.py
    ├── app.py                   # Tkinter GUI 主程式
    ├── srt_utils.py             # SRT 解析／寫回
    ├── media_utils.py           # ffmpeg 截圖／燒錄、字幕樣式
    └── asr_utils.py             # Whisper 語音辨識
```
