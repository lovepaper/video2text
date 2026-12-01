#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
视频转文案 —— 程序入口
- 直接双击 App：打开图形窗口
- 把视频文件拖到 App 图标上：macOS 会把文件路径作为命令行参数传进来，直接开始提取
"""

from __future__ import annotations

import sys
from pathlib import Path

from core import is_media_file, main_cli


def main() -> int:
    args = sys.argv[1:]
    media = [a for a in args if is_media_file(a)]

    # 显式 --cli 走命令行（脚本调试/批处理用）
    if args and args[0] == "--cli":
        return main_cli(args[1:])

    # 普通双击 / 拖文件到 App 图标：都打开图形界面
    # 拖入的文件会自动开始处理；打包后没有控制台，界面里能看到进度和结果
    from gui import launch
    launch(media)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:  # pragma: no cover
        # 打包成 .app 后没有控制台，弹窗报错比静默退出好
        try:
            import tkinter.messagebox as mb
            mb.showerror("视频转文案 - 启动失败", str(exc))
        except Exception:
            print(f"启动失败：{exc}", file=sys.stderr)
        raise
