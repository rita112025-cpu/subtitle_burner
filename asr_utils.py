# -*- coding: utf-8 -*-
"""
使用 openai-whisper 進行語音辨識並輸出 SRT 字幕。

對應原本 Colab notebook 的 cell 11（選項 B：Whisper 自動產生字幕）。

刻意將 `import whisper` 放在函式內部（而非檔案最上方）：
openai-whisper 屬於較重的相依套件（含 torch），如果使用者只打算走
「上傳字幕檔」路線，就不需要安裝它。這與原 cell 11 本身作為獨立、
可選執行的 cell 邏輯相同（原本也是選項 A 或 B 二擇一執行）。
"""

from __future__ import annotations

from .srt_utils import whisper_segments_to_srt

# 對應原 cell 11 註解：「可換：tiny / base / small / medium / large」
AVAILABLE_MODEL_SIZES = ["tiny", "base", "small", "medium", "large"]


class WhisperNotInstalledError(RuntimeError):
    pass


def transcribe_to_srt(video_path: str, model_size: str = "medium",
                       status_callback=None) -> tuple[str, str]:
    """
    對 video_path 進行語音辨識，回傳 (srt文字內容, 偵測到的語言代碼)。
    （對應原 cell 11 的完整邏輯：載入模型 → transcribe → 組 SRT）

    status_callback: 可選，status_callback(str) 用來回報目前階段給 GUI 顯示。
    """
    try:
        import whisper
    except ImportError as e:
        raise WhisperNotInstalledError(
            "尚未安裝 openai-whisper，請先執行：pip install openai-whisper"
        ) from e

    if status_callback:
        status_callback(f"🔥 載入 Whisper {model_size} 模型...")
    model = whisper.load_model(model_size)

    if status_callback:
        status_callback("🎤 開始語音辨識，自動判斷語言...")
    result = model.transcribe(video_path, task="transcribe", verbose=False)

    detected_lang = result.get("language", "未知")
    if status_callback:
        status_callback(f"🌐 偵測語言：{detected_lang}")

    srt_text = whisper_segments_to_srt(result["segments"])
    return srt_text, detected_lang
