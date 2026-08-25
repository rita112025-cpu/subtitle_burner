# -*- coding: utf-8 -*-
"""
ffmpeg 相關操作：環境檢查、截圖、燒錄字幕。

對應原本 Colab notebook 中的：
  - cell 6（字幕樣式設定 / FORCE_STYLE 組字串）
  - cell 12 的 make_screenshot()
  - cell 14 的燒錄字幕（subprocess 呼叫 ffmpeg）
"""

from __future__ import annotations

import os
import shutil
import subprocess
from dataclasses import dataclass


def check_ffmpeg() -> bool:
    """檢查系統是否可以找到 ffmpeg 執行檔。"""
    return shutil.which("ffmpeg") is not None


def rgb_to_ass_colour(rgb_hex: str) -> str:
    """
    將 '#RRGGBB'（tkinter colorchooser 回傳的格式）轉為 ASS 字幕濾鏡用的
    '&H00BBGGRR&' 格式（原 cell 6 註解已說明 ASS 是 BGR 順序）。
    """
    rgb_hex = rgb_hex.lstrip("#")
    r, g, b = rgb_hex[0:2], rgb_hex[2:4], rgb_hex[4:6]
    return f"&H00{b}{g}{r}&".upper()


@dataclass
class SubtitleStyle:
    """
    字幕樣式設定。欄位與原 cell 6 的變數一一對應：
    FONT_NAME / FONT_SIZE / BOLD / PRIMARY_COLOUR / OUTLINE_COLOUR /
    OUTLINE / SHADOW / ALIGNMENT / MARGIN_V
    """
    font_name: str = "Noto Sans CJK TC"
    font_size: int = 24
    bold: bool = True
    primary_colour: str = "&H00FFFFFF&"   # 白色
    outline_colour: str = "&H00000000&"   # 黑色
    outline: int = 2
    shadow: int = 1
    alignment: int = 2                    # 數字鍵盤方向，2=正下方置中
    margin_v: int = 30

    def build_force_style(self) -> str:
        """組出 ffmpeg subtitles 濾鏡用的 force_style 字串。（對應原 cell 6 的 FORCE_STYLE）"""
        return (
            f"FontName={self.font_name},"
            f"FontSize={self.font_size},"
            f"Bold={1 if self.bold else 0},"
            f"PrimaryColour={self.primary_colour},"
            f"OutlineColour={self.outline_colour},"
            f"Outline={self.outline},"
            f"Shadow={self.shadow},"
            f"Alignment={self.alignment},"
            f"MarginV={self.margin_v}"
        )


def capture_screenshot(video_path: str, start_time: float, out_path: str) -> bool:
    """
    用 ffmpeg 截取 video_path 在 start_time（秒）的畫面存成 out_path（PNG）。
    （對應原 cell 12 的 make_screenshot，回傳是否成功）
    """
    h = int(start_time // 3600)
    m = int((start_time % 3600) // 60)
    s = int(start_time % 60)
    ms = int((start_time % 1) * 1000)
    timestamp = f"{h:02d}:{m:02d}:{s:02d}.{ms:03d}"

    cmd = ["ffmpeg", "-ss", timestamp, "-i", video_path,
           "-frames:v", "1", "-q:v", "2", out_path, "-y"]
    subprocess.run(cmd, capture_output=True)
    return os.path.exists(out_path)


def build_burn_command(video_path: str, subtitle_path: str,
                        style: SubtitleStyle, output_path: str) -> list[str]:
    """組出燒錄字幕用的 ffmpeg 指令（對應原 cell 14）。"""
    safe_path = subtitle_path.replace("\\", "/")
    if subtitle_path.lower().endswith(".ass"):
        vf_filter = f"ass='{safe_path}'"
    else:
        vf_filter = f"subtitles='{safe_path}':force_style='{style.build_force_style()}'"

    return [
        "ffmpeg", "-i", video_path,
        "-vf", vf_filter,
        "-c:v", "libx264",
        "-preset", "fast",
        "-crf", "22",
        "-c:a", "copy",
        output_path, "-y",
    ]


def burn_subtitles(video_path: str, subtitle_path: str, style: SubtitleStyle,
                    output_path: str, line_callback=None) -> subprocess.CompletedProcess:
    """
    執行燒錄字幕（對應原 cell 14 的 subprocess.run(cmd, check=True)）。

    line_callback: 可選，每讀到一行 ffmpeg 的 stderr 輸出就呼叫一次
                    line_callback(line: str)，供 GUI 即時顯示進度用。
    """
    cmd = build_burn_command(video_path, subtitle_path, style, output_path)

    if line_callback is None:
        return subprocess.run(cmd, check=True, capture_output=True, text=True)

    process = subprocess.Popen(
        cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True, bufsize=1,
    )
    for line in process.stdout:  # type: ignore[union-attr]
        line_callback(line.rstrip("\n"))
    returncode = process.wait()
    if returncode != 0:
        raise subprocess.CalledProcessError(returncode, cmd)
    return subprocess.CompletedProcess(cmd, returncode)
