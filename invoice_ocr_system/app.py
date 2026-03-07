#!/usr/bin/env python3
"""
写真・手書き注文書 OCR 処理システム（Mac版） - デスクトップ GUI
起動: .venv/bin/python app.py
"""
from __future__ import annotations
import logging
import subprocess
import sys
import threading
import tkinter as tk
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, font, messagebox, ttk

from main import process_file
from src.config import Config
from src.data_extractor import DataExtractor
from src.exporter import Exporter
from src.input_handler import (
    SUPPORTED_IMAGE_EXTS,
    SUPPORTED_PDF_EXTS,
    InputHandler,
)
from src.ocr_engine import OCREngine
from src.preprocessor import ImagePreprocessor
from src.validator import DataValidator, ValidationResult

SUPPORTED_EXTS = SUPPORTED_IMAGE_EXTS | SUPPORTED_PDF_EXTS


class ColorButton(tk.Frame):
    """macOS でも背景色・ホバーが確実に反映されるカスタムボタン（tk.Frame + tk.Label）"""

    def __init__(self, parent, text, command, bg, fg,
                 active_bg, disabled_bg="#d0d0d0", disabled_fg="#888", **kwargs):
        # Frame でボーダーを管理し、内側の Label でテキストを表示
        super().__init__(parent, bg=bg, bd=2, relief="flat")
        self._bg = bg
        self._fg = fg
        self._active_bg = active_bg
        self._disabled_bg = disabled_bg
        self._disabled_fg = disabled_fg
        self._command = command
        self._state = "normal"

        self._label = tk.Label(self, text=text, bg=bg, fg=fg,
                               cursor="hand2", **kwargs)
        self._label.pack(expand=True, fill="both")

        # Frame と Label 両方にイベントを登録
        for widget in (self, self._label):
            widget.bind("<Enter>",    self._on_enter)
            widget.bind("<Leave>",    self._on_leave)
            widget.bind("<Button-1>", self._on_click)

    def _on_enter(self, _):
        if self._state == "normal":
            tk.Frame.configure(self, bg=self._active_bg, relief="groove")
            self._label.configure(bg=self._active_bg)

    def _on_leave(self, _):
        if self._state == "normal":
            tk.Frame.configure(self, bg=self._bg, relief="flat")
            self._label.configure(bg=self._bg)

    def _on_click(self, _):
        if self._state == "normal" and self._command:
            self._command()

    def configure(self, **kwargs):
        if "state" in kwargs:
            self._state = kwargs.pop("state")
            if self._state == "disabled":
                tk.Frame.configure(self, bg=self._disabled_bg, relief="flat")
                self._label.configure(bg=self._disabled_bg,
                                      fg=self._disabled_fg, cursor="")
            else:
                tk.Frame.configure(self, bg=self._bg, relief="flat")
                self._label.configure(bg=self._bg,
                                      fg=self._fg, cursor="hand2")
        if kwargs:
            tk.Frame.configure(self, **kwargs)

    # ttk 互換のため
    config = configure


class GuiLogHandler(logging.Handler):
    """ログをGUIのTextウィジェットへ転送するハンドラ"""

    LEVEL_COLORS = {
        "DEBUG": "gray",
        "INFO": "black",
        "WARNING": "#b8860b",
        "ERROR": "#cc0000",
        "CRITICAL": "#cc0000",
    }

    def __init__(self, text_widget: tk.Text):
        super().__init__()
        self.text_widget = text_widget

    def emit(self, record: logging.LogRecord):
        msg = self.format(record)
        color = self.LEVEL_COLORS.get(record.levelname, "black")

        def append():
            self.text_widget.configure(state="normal")
            self.text_widget.insert("end", msg + "\n", record.levelname)
            self.text_widget.tag_configure(record.levelname, foreground=color)
            self.text_widget.see("end")
            self.text_widget.configure(state="disabled")

        self.text_widget.after(0, append)


class OCRApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("写真・手書き注文書 OCR 処理システム（Mac版）")
        self.resizable(True, True)
        self.minsize(680, 600)

        self._config = Config()
        self._selected_files: list[Path] = []
        self._output_path: Path | None = None
        self._last_dir: Path = Path.home()  # ファイルダイアログの初期ディレクトリ

        self._build_ui()
        self._setup_logging()

    # ── UI 構築 ────────────────────────────────────────────

    def _build_ui(self):
        pad = {"padx": 12, "pady": 6}

        # タイトル
        title_font = font.Font(family="Helvetica", size=15, weight="bold")
        tk.Label(self, text="写真・手書き注文書 OCR 処理システム（Mac版）", font=title_font).pack(
            pady=(14, 4)
        )
        ttk.Separator(self, orient="horizontal").pack(fill="x", padx=10)

        self._build_file_section(pad)
        ttk.Separator(self, orient="horizontal").pack(fill="x", padx=10, pady=4)
        self._build_control_section(pad)
        ttk.Separator(self, orient="horizontal").pack(fill="x", padx=10, pady=4)
        self._build_log_section(pad)
        ttk.Separator(self, orient="horizontal").pack(fill="x", padx=10, pady=4)
        self._build_result_section(pad)

    def _build_file_section(self, pad):
        frame = tk.Frame(self)
        frame.pack(fill="both", expand=False, **pad)

        tk.Label(frame, text="ファイル選択", font=("Helvetica", 11, "bold")).pack(
            anchor="w"
        )

        list_frame = tk.Frame(frame)
        list_frame.pack(fill="both", expand=True, pady=(4, 0))

        v_scrollbar = tk.Scrollbar(list_frame, orient="vertical")
        h_scrollbar = tk.Scrollbar(list_frame, orient="horizontal")
        self._file_listbox = tk.Listbox(
            list_frame,
            height=5,
            yscrollcommand=v_scrollbar.set,
            xscrollcommand=h_scrollbar.set,
            selectmode="extended",
            activestyle="dotbox",
        )
        v_scrollbar.config(command=self._file_listbox.yview)
        h_scrollbar.config(command=self._file_listbox.xview)
        self._file_listbox.pack(side="left", fill="both", expand=True)
        v_scrollbar.pack(side="right", fill="y")
        h_scrollbar.pack(side="bottom", fill="x")

        btn_frame = tk.Frame(frame)
        btn_frame.pack(fill="x", pady=(6, 0))
        tk.Button(
            btn_frame, text="ファイル追加", width=12, command=self.add_files
        ).pack(side="left", padx=(0, 6))
        tk.Button(
            btn_frame, text="フォルダ追加", width=12, command=self.add_folder
        ).pack(side="left", padx=(0, 6))
        tk.Button(
            btn_frame, text="選択解除", width=10, command=self.remove_selected
        ).pack(side="left", padx=(0, 6))
        tk.Button(btn_frame, text="クリア", width=8, command=self.clear_files).pack(
            side="left"
        )

    def _build_control_section(self, pad):
        frame = tk.Frame(self)
        frame.pack(fill="x", **pad)

        self._start_btn = ColorButton(
            frame,
            text="  OCR 処理開始  ",
            command=self.start_processing,
            bg="#2ecc71",
            fg="white",
            active_bg="#27ae60",
            font=("Helvetica", 12, "bold"),
            padx=16,
            pady=8,
            relief="flat",
        )
        self._start_btn.pack(side="left")

        progress_frame = tk.Frame(frame)
        progress_frame.pack(side="left", fill="x", expand=True, padx=(16, 0))

        self._progress_label = tk.Label(progress_frame, text="", anchor="w")
        self._progress_label.pack(fill="x")

        self._progress_bar = ttk.Progressbar(
            progress_frame, orient="horizontal", mode="determinate"
        )
        self._progress_bar.pack(fill="x", pady=(2, 0))

    def _build_log_section(self, pad):
        frame = tk.Frame(self)
        frame.pack(fill="both", expand=True, **pad)

        tk.Label(frame, text="ログ", font=("Helvetica", 11, "bold")).pack(anchor="w")

        log_frame = tk.Frame(frame)
        log_frame.pack(fill="both", expand=True, pady=(4, 0))

        scrollbar = tk.Scrollbar(log_frame)
        self._log_text = tk.Text(
            log_frame,
            height=10,
            state="disabled",
            wrap="word",
            yscrollcommand=scrollbar.set,
            bg="#f8f8f8",
            font=("Courier", 10),
        )
        scrollbar.config(command=self._log_text.yview)
        self._log_text.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")

    def _build_result_section(self, pad):
        frame = tk.Frame(self)
        frame.pack(fill="x", **pad)

        self._result_label = tk.Label(
            frame, text="", font=("Helvetica", 11), anchor="w"
        )
        self._result_label.pack(fill="x")

        self._output_label = tk.Label(
            frame, text="", fg="#555", anchor="w", wraplength=600
        )
        self._output_label.pack(fill="x", pady=(2, 4))

        self._open_btn = ColorButton(
            frame,
            text="  出力ファイルを開く  ",
            command=self.open_output,
            bg="#e67e22",
            fg="white",
            active_bg="#d35400",
            font=("Helvetica", 11, "bold"),
            padx=12,
            pady=6,
            relief="flat",
        )
        self._open_btn.configure(state="disabled")
        self._open_btn.pack(anchor="w")

    # ── ログ設定 ────────────────────────────────────────────

    def _setup_logging(self):
        self._config.LOG_DIR.mkdir(exist_ok=True, parents=True)
        log_file = (
            self._config.LOG_DIR
            / f"ocr_{datetime.now().strftime('%Y%m%d_%H%M%S')}.log"
        )
        fmt = "%(asctime)s [%(levelname)s] %(name)s - %(message)s"
        formatter = logging.Formatter(fmt)

        gui_handler = GuiLogHandler(self._log_text)
        gui_handler.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(message)s", "%H:%M:%S"))

        file_handler = logging.FileHandler(log_file, encoding="utf-8")
        file_handler.setFormatter(formatter)

        root_logger = logging.getLogger()
        root_logger.setLevel(logging.INFO)
        root_logger.handlers.clear()
        root_logger.addHandler(gui_handler)
        root_logger.addHandler(file_handler)

    # ── ファイル操作 ────────────────────────────────────────

    def _display_path(self, path: Path) -> str:
        """リストボックス表示用：ホームディレクトリからの相対パス、それ以外はフルパス"""
        try:
            return str(path.relative_to(Path.home()))
        except ValueError:
            return str(path)

    def add_files(self):
        ext_list = " ".join(f"*{e}" for e in sorted(SUPPORTED_EXTS))
        paths = filedialog.askopenfilenames(
            title="ファイルを選択",
            initialdir=str(self._last_dir),
            filetypes=[("対応ファイル", ext_list), ("すべて", "*.*")],
        )
        if paths:
            self._last_dir = Path(paths[0]).parent
        for p in paths:
            path = Path(p)
            if path not in self._selected_files:
                self._selected_files.append(path)
                self._file_listbox.insert("end", self._display_path(path))

    def add_folder(self):
        folder = filedialog.askdirectory(
            title="フォルダを選択",
            initialdir=str(self._last_dir),
        )
        if not folder:
            return
        folder_path = Path(folder)
        self._last_dir = folder_path.parent
        added = 0
        for p in sorted(folder_path.rglob("*")):
            if p.is_file() and p.suffix.lower() in SUPPORTED_EXTS:
                if p not in self._selected_files:
                    self._selected_files.append(p)
                    self._file_listbox.insert("end", self._display_path(p))
                    added += 1
        if added == 0:
            messagebox.showinfo("情報", "対応ファイルが見つかりませんでした。")

    def remove_selected(self):
        indices = list(self._file_listbox.curselection())
        for i in reversed(indices):
            self._file_listbox.delete(i)
            del self._selected_files[i]

    def clear_files(self):
        self._file_listbox.delete(0, "end")
        self._selected_files.clear()

    # ── OCR 処理 ────────────────────────────────────────────

    def start_processing(self):
        if not self._selected_files:
            messagebox.showwarning("警告", "ファイルを選択してください。")
            return

        self._start_btn.configure(state="disabled")
        self._result_label.configure(text="")
        self._output_label.configure(text="")
        self._open_btn.configure(state="disabled")
        self._output_path = None

        self._log_text.configure(state="normal")
        self._log_text.delete("1.0", "end")
        self._log_text.configure(state="disabled")

        self._progress_bar["value"] = 0
        self._progress_bar["maximum"] = len(self._selected_files)
        self._progress_label.configure(text=f"0 / {len(self._selected_files)}")

        thread = threading.Thread(target=self._run_ocr, daemon=True)
        thread.start()

    def _run_ocr(self):
        logger = logging.getLogger(__name__)
        config = self._config
        config.OUTPUT_DIR.mkdir(exist_ok=True, parents=True)

        handler     = InputHandler(config)
        preprocessor = ImagePreprocessor(config)
        engine      = OCREngine(config)
        extractor   = DataExtractor(config)
        validator   = DataValidator(config)
        exporter    = Exporter(config)

        files = self._selected_files
        logger.info(f"処理対象: {len(files)} ファイル")

        records = []
        errors = []

        for idx, file_path in enumerate(files, 1):
            try:
                data, vr = process_file(
                    file_path, handler, preprocessor, engine, extractor, validator
                )
                records.append((data, vr))
                icon = "✅" if vr.status == "OK" else ("⚠️" if vr.status == "要確認" else "❌")
                logger.info(f"{icon} {file_path.name} -> {vr.status}")
            except Exception as e:
                logger.error(f"❌ {file_path.name} の処理でエラー: {e}", exc_info=True)
                errors.append(file_path.name)

            self.after(0, self._on_progress, idx, len(files))

        if records:
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            output_path = exporter.export(records, timestamp=timestamp)
            self.after(0, self._on_complete, records, errors, output_path)
        else:
            logger.error("処理に成功したファイルがありません。")
            self.after(0, self._on_complete, [], errors, None)

    def _on_progress(self, current: int, total: int):
        self._progress_bar["value"] = current
        self._progress_label.configure(text=f"{current} / {total}")

    def _on_complete(self, records, errors, output_path: Path | None):
        self._start_btn.configure(state="normal")

        if not records:
            self._result_label.configure(
                text="処理に成功したファイルがありません。", fg="#cc0000"
            )
            return

        ok    = sum(1 for _, vr in records if vr.status == "OK")
        warn  = sum(1 for _, vr in records if vr.status == "要確認")
        err   = sum(1 for _, vr in records if vr.status == "エラー")
        summary = f"処理完了  ✅ OK: {ok}  ⚠️ 要確認: {warn}  ❌ エラー: {err}"
        if errors:
            summary += f"  （処理失敗: {len(errors)}件）"

        self._result_label.configure(text=summary, fg="#222")

        if output_path:
            self._output_path = output_path
            self._output_label.configure(text=f"出力: {output_path}")
            self._open_btn.configure(state="normal")

    # ── 出力を開く ──────────────────────────────────────────

    def open_output(self):
        if self._output_path and self._output_path.exists():
            subprocess.run(["open", str(self._output_path)])


if __name__ == "__main__":
    app = OCRApp()
    app.mainloop()
