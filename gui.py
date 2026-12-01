#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
视频转文案 —— 图形界面
-------------------------------------------------
面向不使用命令行的用户：
  1) 双击 App 打开窗口 -> 点「选择视频」-> 自动出文案
  2) 或把视频文件直接拖到 App 图标上 -> 自动出文案（macOS 原生支持）
  3) 窗口内也支持拖拽（若环境安装了 tkinterdnd2）
"""

from __future__ import annotations

import os
import queue
import subprocess
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from core import (
    MEDIA_EXTS,
    MODEL_CHOICES,
    DEFAULT_MODEL,
    Transcriber,
    is_media_file,
)

try:
    from tkinterdnd2 import DND_FILES, TkinterDnD  # type: ignore
    HAS_DND = True
except Exception:  # pragma: no cover
    HAS_DND = False
    DND_FILES = None
    TkinterDnD = None


APP_TITLE = "视频转文案"
APP_VERSION = "1.0.0"

BG = "#1e1e1e"
FG = "#e8e8e8"
ACCENT = "#4a90d9"


class App:
    def __init__(self, root: tk.Tk, initial_files: list[str] | None = None) -> None:
        self.root = root
        self.q: queue.Queue = queue.Queue()
        self.running = False
        self.last_outputs: list[Path] = []
        self.initial_files = [f for f in (initial_files or []) if is_media_file(f)]

        root.title(f"{APP_TITLE}  v{APP_VERSION}")
        root.geometry("760x560")
        root.minsize(640, 480)
        root.configure(bg=BG)

        self._build_ui()
        root.after(120, self._pump)

        if self.initial_files:
            root.after(300, lambda: self._start(self.initial_files))

    # ------------------------------------------------------------ UI
    def _build_ui(self) -> None:
        style = ttk.Style()
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        style.configure("TFrame", background=BG)
        style.configure("TLabel", background=BG, foreground=FG)
        style.configure("Title.TLabel", font=("PingFang SC", 18, "bold"), foreground=FG)
        style.configure("Sub.TLabel", foreground="#9a9a9a", font=("PingFang SC", 11))
        style.configure("TButton", padding=7)
        style.configure("Accent.TButton", foreground="#ffffff", background=ACCENT)
        style.map("Accent.TButton", background=[("active", "#3a7bc0")])
        style.configure("TProgressbar", troughcolor="#2b2b2b", background=ACCENT)

        main = ttk.Frame(self.root, padding=18)
        main.pack(fill="both", expand=True)

        ttk.Label(main, text="视频转文案", style="Title.TLabel").pack(anchor="w")
        ttk.Label(
            main,
            text="本地识别，不上传视频，不花一分钱。把视频拖到 App 图标上，或点下面的按钮选择。",
            style="Sub.TLabel",
        ).pack(anchor="w", pady=(4, 14))

        # 拖放区
        drop = tk.Frame(
            main,
            bg="#2a2a2a",
            highlightbackground="#444444",
            highlightthickness=2,
            height=150,
        )
        drop.pack(fill="x", pady=(0, 12))
        drop.pack_propagate(False)

        self.drop_label = tk.Label(
            drop,
            text="把视频拖到这里\n\n或直接点「选择视频」按钮",
            bg="#2a2a2a",
            fg="#bdbdbd",
            font=("PingFang SC", 13),
            justify="center",
        )
        self.drop_label.pack(expand=True, fill="both")

        drop.bind("<Button-1>", lambda e: self.choose_files())
        self.drop_label.bind("<Button-1>", lambda e: self.choose_files())
        if HAS_DND:
            for w in (drop, self.drop_label):
                w.drop_target_register(DND_FILES)
                w.dnd_bind("<<Drop>>", lambda e: self._on_drop(e.data))

        # 设置行
        row = ttk.Frame(main)
        row.pack(fill="x", pady=(0, 10))
        ttk.Label(row, text="识别精度：").pack(side="left")
        self.model_var = tk.StringVar(value=DEFAULT_MODEL)
        model_names = {"tiny": "极快（草稿）", "base": "快", "small": "推荐·均衡", "medium": "更准（慢）", "large-v3": "最准（很慢）"}
        ttk.Combobox(
            row, textvariable=self.model_var,
            values=[f"{m}  {model_names[m]}" for m in MODEL_CHOICES],
            state="readonly", width=24,
        ).pack(side="left", padx=(0, 14))
        self.model_var.set(f"{DEFAULT_MODEL}  {model_names[DEFAULT_MODEL]}")

        ttk.Label(row, text="语言：").pack(side="left")
        self.lang_var = tk.StringVar(value="自动识别")
        ttk.Combobox(
            row, textvariable=self.lang_var,
            values=["自动识别", "中文", "英文", "日文", "韩文"],
            state="readonly", width=12,
        ).pack(side="left")

        # 按钮行
        btns = ttk.Frame(main)
        btns.pack(fill="x", pady=(0, 10))
        self.choose_btn = ttk.Button(btns, text="选择视频…", command=self.choose_files)
        self.choose_btn.pack(side="left", padx=(0, 8))
        self.run_btn = ttk.Button(btns, text="开始提取", style="Accent.TButton", command=self.run)
        self.run_btn.pack(side="left", padx=(0, 8))
        self.open_btn = ttk.Button(btns, text="打开结果文件夹", command=self.open_output, state="disabled")
        self.open_btn.pack(side="left")

        # 进度
        self.progress = ttk.Progressbar(main, mode="determinate", maximum=100)
        self.progress.pack(fill="x", pady=(0, 8))
        self.status = ttk.Label(main, text="就绪", style="Sub.TLabel")
        self.status.pack(anchor="w", pady=(0, 6))

        # 日志
        self.log = tk.Text(main, height=12, bg="#252525", fg="#cfcfcf",
                           insertbackground="#cfcfcf", relief="flat", wrap="word")
        self.log.pack(fill="both", expand=True)
        self.log.configure(state="disabled")

    # ------------------------------------------------------------ 交互
    def _log(self, text: str) -> None:
        self.log.configure(state="normal")
        self.log.insert("end", text + "\n")
        self.log.see("end")
        self.log.configure(state="disabled")

    def _on_drop(self, data: str) -> None:
        files = self._parse_drop(data)
        media = [f for f in files if is_media_file(f)]
        if media:
            self._start(media)
        else:
            messagebox.showwarning(APP_TITLE, "拖进来的不是支持的视频/音频文件。")

    @staticmethod
    def _parse_drop(data: str) -> list[str]:
        out: list[str] = []
        for chunk in data.split("} {"):
            s = chunk.strip().strip("{}").strip()
            if not s:
                continue
            # macOS 路径可能含空格，tkdnd 用 {} 包裹
            out.append(s)
        if len(out) == 1 and "\n" in out[0]:
            out = [x.strip() for x in out[0].splitlines() if x.strip()]
        return out

    def choose_files(self) -> None:
        if self.running:
            return
        files = filedialog.askopenfilenames(
            title="选择视频（可多选）",
            filetypes=[("视频/音频", "*.mp4 *.mov *.m4v *.mkv *.avi *.flv *.wmv *.webm *.mp3 *.wav *.m4a *.aac *.flac"),
                       ("所有文件", "*.*")],
        )
        if files:
            self._start(list(files))

    def _start(self, files: list[str]) -> None:
        if self.running:
            messagebox.showinfo(APP_TITLE, "正在处理中，请稍候。")
            return
        self.running = True
        self.choose_btn.configure(state="disabled")
        self.run_btn.configure(state="disabled")
        self.open_btn.configure(state="disabled")
        self.progress["value"] = 0
        self._log(f"待处理：{len(files)} 个文件")
        t = threading.Thread(target=self._worker, args=(files,), daemon=True)
        t.start()

    def run(self) -> None:
        # 兼容旧按钮：点击等同选择文件
        self.choose_files()

    def _worker(self, files: list[str]) -> None:
        model_raw = self.model_var.get().split()[0]
        lang_map = {"自动识别": "auto", "中文": "zh", "英文": "en", "日文": "ja", "韩文": "ko"}
        lang = lang_map.get(self.lang_var.get(), "auto")

        def progress(msg: str, value: float) -> None:
            self.q.put(("progress", msg, value))

        outputs: list[Path] = []
        try:
            transcriber = Transcriber(model_size=model_raw, language=lang)
            for idx, f in enumerate(files, 1):
                self.q.put(("progress", f"[{idx}/{len(files)}] {Path(f).name}", 0.0))
                try:
                    result = transcriber.transcribe(f, progress)
                    paths = transcriber.save(result, f)
                    outputs.extend(paths)
                    self.q.put(("log", f"完成：{Path(f).name}  ->  {paths[0]}"))
                except Exception as exc:  # noqa: BLE001
                    self.q.put(("log", f"失败：{Path(f).name} —— {exc}"))
            self.q.put(("done", outputs))
        except Exception as exc:  # noqa: BLE001
            self.q.put(("error", str(exc)))
            self.q.put(("done", outputs))

    def _pump(self) -> None:
        try:
            while True:
                item = self.q.get_nowait()
                kind = item[0]
                if kind == "progress":
                    _, msg, value = item
                    self.status.configure(text=msg)
                    self.progress["value"] = max(0, min(100, value * 100)) if value >= 0 else 0
                    if value < 0:
                        self.progress.config(mode="indeterminate")
                        self.progress.start(12)
                    else:
                        self.progress.stop()
                        self.progress.config(mode="determinate")
                elif kind == "log":
                    self._log(item[1])
                elif kind == "error":
                    self._log(f"错误：{item[1]}")
                    messagebox.showerror(APP_TITLE, item[1])
                elif kind == "done":
                    self.last_outputs = item[1]
                    self.running = False
                    self.choose_btn.configure(state="normal")
                    self.run_btn.configure(state="normal")
                    self.open_btn.configure(state="normal" if self.last_outputs else "disabled")
                    self.status.configure(text="全部完成" if self.last_outputs else "未生成结果")
                    self.progress["value"] = 100 if self.last_outputs else 0
                    self.progress.stop()
                    if self.last_outputs:
                        self._log(f"共生成 {len(self.last_outputs)} 个文件。")
        except queue.Empty:
            pass
        self.root.after(120, self._pump)

    def open_output(self) -> None:
        if not self.last_outputs:
            return
        folder = self.last_outputs[0].parent
        try:
            if sys.platform == "darwin":
                subprocess.run(["open", str(folder)], check=False)
            elif sys.platform == "win32":
                os.startfile(str(folder))  # type: ignore[attr-defined]
            else:
                subprocess.run(["xdg-open", str(folder)], check=False)
        except Exception as exc:  # noqa: BLE001
            messagebox.showerror(APP_TITLE, str(exc))


def make_root() -> tk.Tk:
    if HAS_DND:
        return TkinterDnD.Tk()  # type: ignore[return-value]
    return tk.Tk()


def launch(initial_files: list[str] | None = None) -> None:
    root = make_root()
    App(root, initial_files)
    root.mainloop()
