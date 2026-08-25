# -*- coding: utf-8 -*-
"""
SRT 字幕檔的解析與寫回工具。

對應原本 Colab notebook 中的：
  - cell 11（Whisper 產生字幕）的 sec_to_srt_time()
  - cell 12（字幕校對）的 parse_srt() 與 on_save_clicked() 內的寫檔邏輯
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field


@dataclass
class Segment:
    """一句字幕。"""
    idx: str
    start: float          # 秒
    end: float            # 秒
    text: str
    time_str: str          # 原始的 "HH:MM:SS,mmm --> HH:MM:SS,mmm" 字串


def sec_to_srt_time(sec: float) -> str:
    """將秒數轉為 SRT 時間格式 HH:MM:SS,mmm。（對應原 cell 11 的 sec_to_srt_time）"""
    ms = int(round((sec - int(sec)) * 1000))
    s = int(sec) % 60
    m = (int(sec) // 60) % 60
    h = int(sec) // 3600
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def parse_srt(srt_string: str) -> list[Segment]:
    """
    解析 SRT 文字內容為 Segment 列表。
    （對應原 cell 12 的 parse_srt，邏輯與原程式一致）

    注意：此解析器只認得 SRT 的
        idx
        HH:MM:SS,mmm --> HH:MM:SS,mmm
        text...
    區塊格式；.ass 檔案不是這個格式，無法用此函式解析
    （這與原 notebook 的限制相同，原程式同樣未處理 .ass 的逐句校對）。
    """
    blocks = srt_string.strip().split("\n\n")
    segments: list[Segment] = []
    for block in blocks:
        lines = block.split("\n")
        if len(lines) >= 3:
            idx = lines[0]
            times = lines[1]
            text = "\n".join(lines[2:])
            match = re.match(
                r"(\d+):(\d+):(\d+)[,.](\d+)\s*-->\s*(\d+):(\d+):(\d+)[,.](\d+)",
                times,
            )
            if match:
                start = (
                    int(match.group(1)) * 3600
                    + int(match.group(2)) * 60
                    + int(match.group(3))
                    + int(match.group(4)) / 1000
                )
                end = (
                    int(match.group(5)) * 3600
                    + int(match.group(6)) * 60
                    + int(match.group(7))
                    + int(match.group(8)) / 1000
                )
                segments.append(
                    Segment(idx=idx, start=start, end=end, text=text, time_str=times)
                )
    return segments


def segments_to_srt_text(segments: list[Segment]) -> str:
    """將 Segment 列表組回 SRT 檔案文字內容。（對應原 cell 12 的 on_save_clicked 內邏輯）"""
    blocks = []
    for seg in segments:
        block = f"{seg.idx}\n{seg.time_str}\n{seg.text.strip()}\n"
        blocks.append(block)
    return "\n".join(blocks)


def write_srt(path: str, segments: list[Segment]) -> None:
    """將 Segment 列表寫回 .srt 檔案。"""
    with open(path, "w", encoding="utf-8") as f:
        f.write(segments_to_srt_text(segments))


def whisper_segments_to_srt(whisper_segments: list[dict]) -> str:
    """
    將 Whisper 辨識結果的 segments（list of dict，含 start/end/text）
    轉為 SRT 檔案文字內容。
    （對應原 cell 11 中組 srt_content 的迴圈）
    """
    blocks = []
    for i, segment in enumerate(whisper_segments, start=1):
        start = segment["start"]
        end = segment["end"]
        text = segment["text"].strip()
        blocks.append(f"{i}\n{sec_to_srt_time(start)} --> {sec_to_srt_time(end)}\n{text}\n")
    return "\n".join(blocks)
