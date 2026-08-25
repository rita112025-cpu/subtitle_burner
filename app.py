# -*- coding: utf-8 -*-
"""
影片字幕燒錄工具 - 本地 GUI 桌面版主程式。

分頁對應原 Colab notebook 的步驟：
  Tab 1「影片與字幕來源」  = 原第2步（上傳影片）+ 第4步（選擇字幕來源 / Whisper）
  Tab 2「字幕樣式」        = 原第3步（FORCE_STYLE 設定）
  Tab 3「字幕校對」        = 原第4步中的逐句校對 widget（可截圖對照畫面）
  Tab 4「燒錄與輸出」      = 原第5步（燒錄）+ 第6步（下載，此處為另存新檔）
"""

from __future__ import annotations

import os
import queue
import subprocess
import tempfile
import threading
import tkinter as tk
from tkinter import ttk, filedialog, messagebox, colorchooser
from tkinter import font as tkfont

from .asr_utils import AVAILABLE_MODEL_SIZES, WhisperNotInstalledError, transcribe_to_srt
from .media_utils import SubtitleStyle, build_burn_command, burn_subtitles, capture_screenshot, check_ffmpeg, rgb_to_ass_colour
from .srt_utils import Segment, parse_srt, write_srt

VIDEO_EXTS = (".mp4", ".mkv", ".mov", ".avi", ".webm")
SUBTITLE_EXTS = (".srt", ".ass")

PREVIEW_MAX_WIDTH = 640


class ScrollableFrame(ttk.Frame):
    """可垂直捲動的容器（用於字幕校對分頁的逐句列表）。"""

    def __init__(self, parent, *args, **kwargs):
        super().__init__(parent, *args, **kwargs)
        self.canvas = tk.Canvas(self, borderwidth=0, highlightthickness=0)
        vsb = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.inner = ttk.Frame(self.canvas)

        self.inner.bind(
            "<Configure>",
            lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all")),
        )
        self._window_id = self.canvas.create_window((0, 0), window=self.inner, anchor="nw")
        self.canvas.bind(
            "<Configure>",
            lambda e: self.canvas.itemconfig(self._window_id, width=e.width),
        )
        self.canvas.configure(yscrollcommand=vsb.set)

        self.canvas.pack(side="left", fill="both", expand=True)
        vsb.pack(side="right", fill="y")

        self.canvas.bind("<Enter>", self._bind_mousewheel)
        self.canvas.bind("<Leave>", self._unbind_mousewheel)

    def _bind_mousewheel(self, _event):
        self.canvas.bind_all("<MouseWheel>", self._on_mousewheel)
        self.canvas.bind_all("<Button-4>", lambda e: self.canvas.yview_scroll(-1, "units"))
        self.canvas.bind_all("<Button-5>", lambda e: self.canvas.yview_scroll(1, "units"))

    def _unbind_mousewheel(self, _event):
        self.canvas.unbind_all("<MouseWheel>")
        self.canvas.unbind_all("<Button-4>")
        self.canvas.unbind_all("<Button-5>")

    def _on_mousewheel(self, event):
        self.canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")

    def clear(self):
        for child in self.inner.winfo_children():
            child.destroy()


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("影片字幕燒錄工具")
        self.geometry("960x720")
        self.minsize(760, 560)

        # ---- 狀態 ----
        self.video_path: str | None = None
        self.subtitle_path: str | None = None
        self.style = SubtitleStyle()
        self.segments: list[Segment] = []
        self._segment_rows: list[tuple[Segment, tk.StringVar]] = []
        self._preview_photo = None  # 保留參照避免被 GC 回收
        self._log_queue: "queue.Queue[str]" = queue.Queue()
        # 背景執行緒不會直接呼叫 self.after()（在部分環境下不安全，
        # 例如尚未進入 mainloop 時），一律把「要在主執行緒執行的動作」
        # 放進這個 queue，由主執行緒的輪詢迴圈取出執行。
        self._event_queue: "queue.Queue" = queue.Queue()
        self._burn_running = False
        self._whisper_running = False

        self._build_widgets()
        self._poll_background()

        if not check_ffmpeg():
            self.log("⚠️ 找不到 ffmpeg，請先安裝並確認在系統 PATH 中，否則截圖與燒錄功能無法使用。")
        else:
            self.log("✅ 環境檢查：已找到 ffmpeg。")

    # ------------------------------------------------------------------
    # 版面建立
    # ------------------------------------------------------------------
    def _build_widgets(self):
        self.notebook = ttk.Notebook(self)
        self.notebook.pack(side="top", fill="both", expand=True, padx=8, pady=(8, 4))
        self.notebook.bind("<<NotebookTabChanged>>", self._on_tab_changed)

        self.tab_source = ttk.Frame(self.notebook)
        self.tab_style = ttk.Frame(self.notebook)
        self.tab_review = ttk.Frame(self.notebook)
        self.tab_burn = ttk.Frame(self.notebook)

        self.notebook.add(self.tab_source, text="1. 影片與字幕來源")
        self.notebook.add(self.tab_style, text="2. 字幕樣式")
        self.notebook.add(self.tab_review, text="3. 字幕校對")
        self.notebook.add(self.tab_burn, text="4. 燒錄與輸出")

        self._build_tab_source(self.tab_source)
        self._build_tab_style(self.tab_style)
        self._build_tab_review(self.tab_review)
        self._build_tab_burn(self.tab_burn)

        # 底部常駐訊息紀錄（對應原本 Colab 每個 cell 印出的狀態訊息）
        log_frame = ttk.LabelFrame(self, text="訊息紀錄")
        log_frame.pack(side="bottom", fill="x", padx=8, pady=(0, 8))
        self.log_text = tk.Text(log_frame, height=6, state="disabled", wrap="word")
        log_scroll = ttk.Scrollbar(log_frame, orient="vertical", command=self.log_text.yview)
        self.log_text.configure(yscrollcommand=log_scroll.set)
        self.log_text.pack(side="left", fill="both", expand=True)
        log_scroll.pack(side="right", fill="y")

    # ---- Tab 1：影片與字幕來源 ----
    def _build_tab_source(self, tab):
        video_frame = ttk.LabelFrame(tab, text="第2步：選擇影片")
        video_frame.pack(fill="x", padx=10, pady=8)

        self.video_path_var = tk.StringVar(value="（尚未選擇）")
        ttk.Label(video_frame, textvariable=self.video_path_var, anchor="w").pack(
            side="left", fill="x", expand=True, padx=6, pady=6
        )
        ttk.Button(video_frame, text="瀏覽...", command=self._choose_video).pack(side="right", padx=6, pady=6)

        sub_frame = ttk.LabelFrame(tab, text="第4步：選擇字幕來源")
        sub_frame.pack(fill="x", padx=10, pady=8)

        self.subtitle_source_var = tk.StringVar(value="upload")
        ttk.Radiobutton(
            sub_frame, text="選項 A：上傳字幕檔（.srt / .ass）",
            variable=self.subtitle_source_var, value="upload",
        ).pack(anchor="w", padx=6, pady=(6, 0))

        upload_row = ttk.Frame(sub_frame)
        upload_row.pack(fill="x", padx=24, pady=(0, 6))
        self.subtitle_path_var = tk.StringVar(value="（尚未選擇）")
        ttk.Label(upload_row, textvariable=self.subtitle_path_var, anchor="w").pack(
            side="left", fill="x", expand=True
        )
        ttk.Button(upload_row, text="瀏覽...", command=self._choose_subtitle_file).pack(side="right")

        ttk.Radiobutton(
            sub_frame, text="選項 B：使用 Whisper 自動辨識（自動判斷語言）",
            variable=self.subtitle_source_var, value="whisper",
        ).pack(anchor="w", padx=6, pady=(6, 0))

        whisper_row = ttk.Frame(sub_frame)
        whisper_row.pack(fill="x", padx=24, pady=(0, 6))
        ttk.Label(whisper_row, text="模型大小：").pack(side="left")
        self.whisper_model_var = tk.StringVar(value="medium")
        ttk.OptionMenu(whisper_row, self.whisper_model_var, "medium", *AVAILABLE_MODEL_SIZES).pack(
            side="left", padx=(0, 12)
        )
        self.whisper_btn = ttk.Button(whisper_row, text="開始辨識", command=self._start_whisper)
        self.whisper_btn.pack(side="left")

    def _choose_video(self):
        path = filedialog.askopenfilename(
            title="選擇影片檔案",
            filetypes=[("影片檔案", " ".join(f"*{e}" for e in VIDEO_EXTS)), ("所有檔案", "*.*")],
        )
        if not path:
            return
        if not path.lower().endswith(VIDEO_EXTS):
            messagebox.showwarning("格式警告", "副檔名不在常見清單內，仍會嘗試使用此檔案。")
        self.video_path = path
        size_mb = os.path.getsize(path) / 1024 / 1024
        self.video_path_var.set(f"{path}  ({size_mb:.1f} MB)")
        self.log(f"✅ 已選擇影片：{path}（{size_mb:.1f} MB）")

    def _choose_subtitle_file(self):
        path = filedialog.askopenfilename(
            title="選擇字幕檔案",
            filetypes=[("字幕檔案", "*.srt *.ass"), ("所有檔案", "*.*")],
        )
        if not path:
            return
        if not path.lower().endswith(SUBTITLE_EXTS):
            messagebox.showwarning("格式警告", "副檔名不是 .srt 或 .ass，仍會嘗試使用此檔案。")
        self.subtitle_source_var.set("upload")
        self.subtitle_path = path
        self.subtitle_path_var.set(path)
        self.log(f"✅ 已選擇字幕：{path}")

    def _start_whisper(self):
        if self._whisper_running:
            return
        if not self.video_path or not os.path.exists(self.video_path):
            messagebox.showerror("缺少影片", "請先完成第2步：選擇影片。")
            return
        self._whisper_running = True
        self.whisper_btn.configure(state="disabled")
        model_size = self.whisper_model_var.get()
        threading.Thread(target=self._whisper_worker, args=(model_size,), daemon=True).start()

    def _whisper_worker(self, model_size: str):
        try:
            srt_text, lang = transcribe_to_srt(
                self.video_path, model_size=model_size, status_callback=self.log
            )
        except WhisperNotInstalledError as e:
            self.run_on_main(self._on_whisper_error, str(e))
            return
        except Exception as e:  # noqa: BLE001 - 顯示給使用者看
            self.run_on_main(self._on_whisper_error, f"{type(e).__name__}: {e}")
            return

        base, _ = os.path.splitext(self.video_path)
        out_path = f"{base}_whisper.srt"
        with open(out_path, "w", encoding="utf-8") as f:
            f.write(srt_text)

        self.run_on_main(self._on_whisper_done, out_path, lang)

    def _on_whisper_done(self, out_path: str, lang: str):
        self._whisper_running = False
        self.whisper_btn.configure(state="normal")
        self.subtitle_source_var.set("upload")
        self.subtitle_path = out_path
        self.subtitle_path_var.set(out_path)
        self.log(f"✅ Whisper 辨識完成，語言：{lang}，已產生字幕：{out_path}")
        messagebox.showinfo("辨識完成 ✅", f"語言：{lang}\n字幕檔：{out_path}\n\n可前往「字幕校對」或直接到「燒錄與輸出」。")

    def _on_whisper_error(self, message: str):
        self._whisper_running = False
        self.whisper_btn.configure(state="normal")
        self.log(f"❌ Whisper 辨識失敗：{message}")
        messagebox.showerror("Whisper 辨識失敗", message)

    # ---- Tab 2：字幕樣式（對應原 cell 6） ----
    def _build_tab_style(self, tab):
        form = ttk.Frame(tab)
        form.pack(fill="both", expand=True, padx=10, pady=10)

        row = 0
        ttk.Label(form, text="字型：").grid(row=row, column=0, sticky="w", pady=4)
        available_fonts = sorted(set(tkfont.families(self)))
        default_font = self.style.font_name if self.style.font_name in available_fonts else (
            next((f for f in available_fonts if "Noto" in f), available_fonts[0] if available_fonts else "TkDefaultFont")
        )
        self.font_name_var = tk.StringVar(value=default_font)
        font_combo = ttk.Combobox(form, textvariable=self.font_name_var, values=available_fonts, width=30)
        font_combo.grid(row=row, column=1, sticky="w", pady=4)
        font_combo.bind("<<ComboboxSelected>>", self._on_style_change)
        ttk.Label(
            form, text="（僅列出目前系統已安裝的字型；燒錄結果是否正確顯示，取決於該字型是否真的可用）",
            foreground="#666666",
        ).grid(row=row, column=2, sticky="w", padx=(10, 0))
        row += 1

        ttk.Label(form, text="字體大小：").grid(row=row, column=0, sticky="w", pady=4)
        self.font_size_var = tk.IntVar(value=self.style.font_size)
        ttk.Spinbox(form, from_=8, to=96, textvariable=self.font_size_var, width=6,
                    command=self._on_style_change).grid(row=row, column=1, sticky="w", pady=4)
        row += 1

        self.bold_var = tk.BooleanVar(value=self.style.bold)
        ttk.Checkbutton(form, text="粗體", variable=self.bold_var, command=self._on_style_change).grid(
            row=row, column=0, columnspan=2, sticky="w", pady=4
        )
        row += 1

        ttk.Label(form, text="字幕顏色：").grid(row=row, column=0, sticky="w", pady=4)
        self._primary_hex = "#FFFFFF"
        self.primary_swatch = tk.Label(form, bg=self._primary_hex, width=6, relief="sunken")
        self.primary_swatch.grid(row=row, column=1, sticky="w", pady=4)
        ttk.Button(form, text="選色...", command=self._pick_primary_colour).grid(row=row, column=1, sticky="e")
        row += 1

        ttk.Label(form, text="外框顏色：").grid(row=row, column=0, sticky="w", pady=4)
        self._outline_hex = "#000000"
        self.outline_swatch = tk.Label(form, bg=self._outline_hex, width=6, relief="sunken")
        self.outline_swatch.grid(row=row, column=1, sticky="w", pady=4)
        ttk.Button(form, text="選色...", command=self._pick_outline_colour).grid(row=row, column=1, sticky="e")
        row += 1

        ttk.Label(form, text="外框粗細：").grid(row=row, column=0, sticky="w", pady=4)
        self.outline_width_var = tk.IntVar(value=self.style.outline)
        ttk.Spinbox(form, from_=0, to=10, textvariable=self.outline_width_var, width=6,
                    command=self._on_style_change).grid(row=row, column=1, sticky="w", pady=4)
        row += 1

        ttk.Label(form, text="陰影：").grid(row=row, column=0, sticky="w", pady=4)
        self.shadow_var = tk.IntVar(value=self.style.shadow)
        ttk.Spinbox(form, from_=0, to=5, textvariable=self.shadow_var, width=6,
                    command=self._on_style_change).grid(row=row, column=1, sticky="w", pady=4)
        row += 1

        ttk.Label(form, text="位置（數字鍵盤方向）：").grid(row=row, column=0, sticky="nw", pady=4)
        align_frame = ttk.Frame(form)
        align_frame.grid(row=row, column=1, sticky="w", pady=4)
        self.alignment_var = tk.IntVar(value=self.style.alignment)
        layout = [[7, 8, 9], [4, 5, 6], [1, 2, 3]]
        for r, line in enumerate(layout):
            for c, num in enumerate(line):
                ttk.Radiobutton(
                    align_frame, text=str(num), value=num, variable=self.alignment_var,
                    command=self._on_style_change,
                ).grid(row=r, column=c, padx=2, pady=2)
        row += 1

        ttk.Label(form, text="距下緣距離 (px)：").grid(row=row, column=0, sticky="w", pady=4)
        self.margin_v_var = tk.IntVar(value=self.style.margin_v)
        ttk.Spinbox(form, from_=0, to=200, textvariable=self.margin_v_var, width=6,
                    command=self._on_style_change).grid(row=row, column=1, sticky="w", pady=4)
        row += 1

        ttk.Label(form, text="目前樣式字串：").grid(row=row, column=0, sticky="nw", pady=(16, 4))
        self.style_preview_var = tk.StringVar()
        ttk.Label(form, textvariable=self.style_preview_var, foreground="#0a5", wraplength=500, justify="left").grid(
            row=row, column=1, columnspan=2, sticky="w", pady=(16, 4)
        )

        self._sync_style_from_vars()

    def _pick_primary_colour(self):
        rgb = colorchooser.askcolor(color=self._primary_hex, title="選擇字幕顏色")
        if rgb[1]:
            self._primary_hex = rgb[1]
            self.primary_swatch.configure(bg=self._primary_hex)
            self._on_style_change()

    def _pick_outline_colour(self):
        rgb = colorchooser.askcolor(color=self._outline_hex, title="選擇外框顏色")
        if rgb[1]:
            self._outline_hex = rgb[1]
            self.outline_swatch.configure(bg=self._outline_hex)
            self._on_style_change()

    def _on_style_change(self, _event=None):
        self._sync_style_from_vars()

    def _sync_style_from_vars(self):
        self.style.font_name = self.font_name_var.get()
        self.style.font_size = self.font_size_var.get()
        self.style.bold = self.bold_var.get()
        self.style.outline = self.outline_width_var.get()
        self.style.shadow = self.shadow_var.get()
        self.style.alignment = self.alignment_var.get()
        self.style.margin_v = self.margin_v_var.get()
        self.style.primary_colour = rgb_to_ass_colour(self._primary_hex)
        self.style.outline_colour = rgb_to_ass_colour(self._outline_hex)
        self.style_preview_var.set(self.style.build_force_style())

    # ---- Tab 3：字幕校對（對應原 cell 12） ----
    def _build_tab_review(self, tab):
        top = ttk.Frame(tab)
        top.pack(fill="x", padx=10, pady=(10, 4))
        ttk.Button(top, text="載入字幕以校對", command=self._load_segments_for_review).pack(side="left")
        self.review_count_var = tk.StringVar(value="尚未載入")
        ttk.Label(top, textvariable=self.review_count_var).pack(side="left", padx=10)
        ttk.Button(top, text="💾 儲存修改後的字幕", command=self._save_reviewed_segments).pack(side="right")

        body = ttk.Frame(tab)
        body.pack(fill="both", expand=True, padx=10, pady=4)

        self.scrollable = ScrollableFrame(body)
        self.scrollable.pack(side="left", fill="both", expand=True)

        preview_frame = ttk.LabelFrame(body, text="畫面預覽")
        preview_frame.pack(side="right", fill="y", padx=(8, 0))
        self.preview_label = ttk.Label(preview_frame, text="（點時間或📸截圖）", width=48)
        self.preview_label.pack(padx=6, pady=6)

    def _load_segments_for_review(self):
        if not self.subtitle_path or not os.path.exists(self.subtitle_path):
            messagebox.showerror("缺少字幕", "請先在「影片與字幕來源」分頁取得字幕檔。")
            return
        if self.subtitle_path.lower().endswith(".ass"):
            messagebox.showinfo(
                "不支援逐句校對",
                ".ass 字幕檔不支援逐句校對（與原 Colab 版本相同的限制），"
                "請直接前往「燒錄與輸出」分頁進行燒錄。",
            )
            return

        with open(self.subtitle_path, "r", encoding="utf-8") as f:
            srt_text = f.read()
        self.segments = parse_srt(srt_text)
        self.review_count_var.set(f"共 {len(self.segments)} 條字幕")
        self.log(f"📖 共 {len(self.segments)} 條字幕")

        self.scrollable.clear()
        self._segment_rows = []
        for seg in self.segments:
            self._add_segment_row(seg)

    def _add_segment_row(self, seg: Segment):
        row = ttk.Frame(self.scrollable.inner)
        row.pack(fill="x", pady=1)

        ttk.Button(
            row, text=seg.time_str, width=26,
            command=lambda s=seg.start: self._on_screenshot_click(s),
        ).pack(side="left", padx=2)

        text_var = tk.StringVar(value=seg.text)
        ttk.Entry(row, textvariable=text_var).pack(side="left", fill="x", expand=True, padx=2)

        ttk.Button(
            row, text="📸", width=3,
            command=lambda s=seg.start: self._on_screenshot_click(s),
        ).pack(side="left", padx=2)

        self._segment_rows.append((seg, text_var))

    def _on_screenshot_click(self, start_time: float):
        if not self.video_path or not os.path.exists(self.video_path):
            messagebox.showwarning("沒有影片", "沒有影片檔案，將無法產生截圖。請確認已完成第2步上傳影片。")
            return
        threading.Thread(target=self._screenshot_worker, args=(start_time,), daemon=True).start()

    def _screenshot_worker(self, start_time: float):
        tmp_path = os.path.join(tempfile.gettempdir(), "subtitle_burner_preview.png")
        ok = capture_screenshot(self.video_path, start_time, tmp_path)
        self.run_on_main(self._on_screenshot_done, tmp_path if ok else None)

    def _on_screenshot_done(self, path: str | None):
        if not path:
            self.log("❌ 截圖失敗")
            return
        img = tk.PhotoImage(file=path)
        if img.width() > PREVIEW_MAX_WIDTH:
            factor = (img.width() // PREVIEW_MAX_WIDTH) + 1
            img = img.subsample(factor, factor)
        self._preview_photo = img  # 保留參照
        self.preview_label.configure(image=self._preview_photo, text="")

    def _save_reviewed_segments(self):
        if not self._segment_rows:
            messagebox.showinfo("沒有內容", "目前沒有已載入的字幕可以儲存。")
            return
        for seg, text_var in self._segment_rows:
            seg.text = text_var.get().strip()
        write_srt(self.subtitle_path, [seg for seg, _ in self._segment_rows])
        self.log("✅ 字幕已儲存，接下來可以前往「燒錄與輸出」分頁")

    # ---- Tab 4：燒錄與輸出（對應原 cell 14 + cell 16） ----
    def _build_tab_burn(self, tab):
        info_frame = ttk.LabelFrame(tab, text="目前設定")
        info_frame.pack(fill="x", padx=10, pady=8)
        self.burn_info_var = tk.StringVar()
        ttk.Label(info_frame, textvariable=self.burn_info_var, justify="left").pack(
            anchor="w", padx=8, pady=8
        )

        out_frame = ttk.LabelFrame(tab, text="輸出檔案")
        out_frame.pack(fill="x", padx=10, pady=8)
        self.output_path_var = tk.StringVar()
        ttk.Entry(out_frame, textvariable=self.output_path_var).pack(
            side="left", fill="x", expand=True, padx=8, pady=8
        )
        ttk.Button(out_frame, text="另存新檔位置...", command=self._choose_output_path).pack(
            side="right", padx=8, pady=8
        )

        self.burn_btn = ttk.Button(tab, text="🔄 開始燒錄", command=self._start_burn)
        self.burn_btn.pack(padx=10, pady=(0, 8))

        self.burn_progress = ttk.Progressbar(tab, mode="indeterminate")
        self.burn_progress.pack(fill="x", padx=10, pady=(0, 8))

        self.post_burn_frame = ttk.Frame(tab)
        self.post_burn_frame.pack(fill="x", padx=10, pady=(0, 8))
        self.open_file_btn = ttk.Button(
            self.post_burn_frame, text="▶ 開啟輸出檔案", command=self._open_output_file, state="disabled"
        )
        self.open_file_btn.pack(side="left", padx=(0, 8))
        self.open_folder_btn = ttk.Button(
            self.post_burn_frame, text="📂 在檔案總管中顯示", command=self._open_output_folder, state="disabled"
        )
        self.open_folder_btn.pack(side="left")

    def _refresh_burn_tab(self):
        video = self.video_path or "（尚未選擇）"
        subtitle = self.subtitle_path or "（尚未選擇）"
        self._sync_style_from_vars()
        self.burn_info_var.set(
            f"影片：{video}\n字幕：{subtitle}\n樣式：{self.style.build_force_style()}"
        )
        if self.video_path and not self.output_path_var.get():
            base, ext = os.path.splitext(self.video_path)
            self.output_path_var.set(f"{base}_with_subtitles{ext or '.mp4'}")

    def _choose_output_path(self):
        initial = self.output_path_var.get() or "output_with_subtitles.mp4"
        path = filedialog.asksaveasfilename(
            title="另存新檔位置",
            defaultextension=".mp4",
            initialfile=os.path.basename(initial),
            initialdir=os.path.dirname(initial) or None,
            filetypes=[("MP4 影片", "*.mp4"), ("所有檔案", "*.*")],
        )
        if path:
            self.output_path_var.set(path)

    def _start_burn(self):
        if self._burn_running:
            return
        if not self.video_path or not os.path.exists(self.video_path):
            messagebox.showerror("缺少影片", "請先完成第2步：選擇影片。")
            return
        if not self.subtitle_path or not os.path.exists(self.subtitle_path):
            messagebox.showerror("缺少字幕", "請先完成第4步：取得字幕。")
            return
        if not check_ffmpeg():
            messagebox.showerror("找不到 ffmpeg", "請先安裝 ffmpeg 並確認在系統 PATH 中。")
            return

        output_path = self.output_path_var.get().strip()
        if not output_path:
            messagebox.showerror("缺少輸出路徑", "請先指定輸出檔案位置。")
            return

        self._sync_style_from_vars()
        self._burn_running = True
        self.burn_btn.configure(state="disabled")
        self.burn_progress.start(10)
        self.log("🔄 正在燒錄字幕，請稍候...")
        self.log(
            f"🎨 套用樣式：{self.style.font_name} / 大小{self.style.font_size} / 位置{self.style.alignment}"
        )

        threading.Thread(
            target=self._burn_worker, args=(output_path,), daemon=True
        ).start()

    def _burn_worker(self, output_path: str):
        try:
            burn_subtitles(
                self.video_path, self.subtitle_path, self.style, output_path,
                line_callback=self.log,
            )
        except Exception as e:  # noqa: BLE001 - 顯示給使用者看
            self.run_on_main(self._on_burn_finished, False, output_path, str(e))
            return
        self.run_on_main(self._on_burn_finished, True, output_path, None)

    def _on_burn_finished(self, success: bool, output_path: str, error: str | None):
        self._burn_running = False
        self.burn_btn.configure(state="normal")
        self.burn_progress.stop()
        if success:
            size_mb = os.path.getsize(output_path) / 1024 / 1024
            self.log("✅ 燒錄完成！")
            self.log(f"📦 輸出大小：{size_mb:.1f} MB")
            self.log(f"📁 輸出位置：{output_path}")
            self.open_file_btn.configure(state="normal")
            self.open_folder_btn.configure(state="normal")
            messagebox.showinfo("完成", f"燒錄完成！\n{output_path}\n({size_mb:.1f} MB)")
        else:
            self.log(f"❌ 燒錄失敗：{error}")
            messagebox.showerror("燒錄失敗", error or "未知錯誤")

    def _open_output_file(self):
        path = self.output_path_var.get().strip()
        if path and os.path.exists(path):
            os.startfile(path)
        else:
            messagebox.showwarning("找不到檔案", "輸出檔案不存在，請確認燒錄已完成。")

    def _open_output_folder(self):
        path = self.output_path_var.get().strip()
        if path and os.path.exists(path):
            subprocess.Popen(["explorer", "/select,", os.path.normpath(path)])
        else:
            messagebox.showwarning("找不到檔案", "輸出檔案不存在，請確認燒錄已完成。")

    # ------------------------------------------------------------------
    def _on_tab_changed(self, _event):
        current = self.notebook.index(self.notebook.select())
        if current == 3:  # 燒錄與輸出
            self._refresh_burn_tab()

    def log(self, msg: str):
        """執行緒安全：可從背景執行緒呼叫。"""
        self._log_queue.put(msg)

    def run_on_main(self, callback, *args):
        """執行緒安全：把 callback(*args) 排入佇列，改由主執行緒稍後執行。"""
        self._event_queue.put(lambda: callback(*args))

    def _poll_background(self):
        try:
            while True:
                msg = self._log_queue.get_nowait()
                self.log_text.configure(state="normal")
                self.log_text.insert("end", msg + "\n")
                self.log_text.see("end")
                self.log_text.configure(state="disabled")
        except queue.Empty:
            pass

        try:
            while True:
                fn = self._event_queue.get_nowait()
                fn()
        except queue.Empty:
            pass

        self.after(100, self._poll_background)


def main():
    app = App()
    app.mainloop()


if __name__ == "__main__":
    main()
