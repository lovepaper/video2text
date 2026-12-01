#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
视频文案提取核心引擎
-------------------------------------------------
链路：视频/音频 -> ffmpeg 抽 16kHz 单声道音频 -> faster-whisper 本地转写 -> 文案文件
全程本地运行，不调用任何在线收费 API。
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Callable

# ---------------------------------------------------------------- 常量

VIDEO_EXTS = {
    ".mp4", ".mov", ".m4v", ".mkv", ".avi", ".flv", ".wmv",
    ".webm", ".ts", ".mts", ".mpg", ".mpeg", ".3gp",
}
AUDIO_EXTS = {".mp3", ".wav", ".m4a", ".aac", ".flac", ".ogg", ".wma", ".opus"}
MEDIA_EXTS = VIDEO_EXTS | AUDIO_EXTS

DEFAULT_MODEL = "small"
MODEL_CHOICES = ("tiny", "base", "small", "medium", "large-v3")

# 首次下载模型：默认走 HF 镜像（国内可用），失败自动回退官方源
HF_MIRROR = "https://hf-mirror.com"

ProgressFn = Callable[[str, float], None]  # (描述, 0~1 进度；-1 表示不确定)


def noop_progress(msg: str, value: float) -> None:
    pass


# ---------------------------------------------------------------- 路径与依赖

def app_data_dir() -> Path:
    """跨平台的用户数据目录。"""
    if sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support" / "Video2Text"
    elif sys.platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA", str(Path.home() / "AppData" / "Local"))) / "Video2Text"
    else:
        base = Path.home() / ".video2text"
    base.mkdir(parents=True, exist_ok=True)
    return base


def model_root(model_size: str = DEFAULT_MODEL) -> Path:
    """模型目录：打包 App 内置了对应模型就直接用（完全离线），否则用用户目录。"""
    if getattr(sys, "frozen", False):
        # PyInstaller onedir 模式的 .app：sys.executable 在 Contents/MacOS/ 下
        candidates = (
            Path(getattr(sys, "_MEIPASS", "")) / "models",
            Path(sys.executable).parent.parent / "Resources" / "models",
        )
        for base in candidates:
            target = base / f"faster-whisper-{model_size}"
            if (target / "config.json").exists():
                return base
    path = app_data_dir() / "models"
    path.mkdir(parents=True, exist_ok=True)
    return path


def find_ffmpeg() -> str:
    """优先系统 ffmpeg，其次 imageio-ffmpeg 自带二进制（打包后无需用户另装）。"""
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception as exc:  # pragma: no cover
        raise RuntimeError(
            "找不到 ffmpeg。请安装 ffmpeg，或在环境中安装 imageio-ffmpeg。"
        ) from exc


def is_media_file(path: str | Path) -> bool:
    p = Path(path)
    return p.is_file() and p.suffix.lower() in MEDIA_EXTS


# ---------------------------------------------------------------- 数据结构

@dataclass
class Segment:
    start: float
    end: float
    text: str


@dataclass
class Transcript:
    source: str
    model: str
    language: str
    duration: float
    segments: list[Segment]
    text: str

    def to_dict(self) -> dict:
        d = asdict(self)
        return d


# ---------------------------------------------------------------- 文本格式化

_SENTENCE_END = re.compile(r"(?<=[。！？!?；;…])\s*|(?<=\.)\s+(?=[A-Z\u4e00-\u9fff])")


def to_paragraphs(text: str, sentences_per_paragraph: int = 3) -> str:
    """把转写文本按句号切成自然段，便于直接阅读/复制。"""
    text = re.sub(r"[ \t]+", " ", text).strip()
    if not text:
        return ""
    parts = [p.strip() for p in _SENTENCE_END.split(text) if p and p.strip()]
    paragraphs = []
    for i in range(0, len(parts), sentences_per_paragraph):
        paragraphs.append("".join(parts[i:i + sentences_per_paragraph]))
    return "\n\n".join(paragraphs)


# 常见同音/形近错字修正（按用户实际反馈可继续扩充）
_CN_FIXES = {
    "待时间戳": "带时间戳", "视頻": "视频", "視頻": "视频",
    "生程": "生成", "時間出": "时间戳", "时间出": "时间戳",
}

def normalize_chinese(text: str) -> str:
    """半角标点转全角 + 常见同音字修正。"""
    if not text:
        return text
    out = []
    for ch in text:
        out.append({",": "，", "?": "？", "!": "！", ";": "；", ":": "："}.get(ch, ch))
    text = "".join(out)
    for wrong, right in _CN_FIXES.items():
        text = text.replace(wrong, right)
    return text


def srt_time(seconds: float) -> str:
    ms = max(0, int(round(seconds * 1000)))
    h, ms = divmod(ms, 3_600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def ts_time(seconds: float) -> str:
    total = max(0, int(seconds))
    h, rem = divmod(total, 3600)
    m, s = divmod(rem, 60)
    return f"{h:02d}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


# ---------------------------------------------------------------- 兼容补丁

_AV_PATCHED = False


def _patch_av_compat() -> None:
    """
    faster-whisper 1.2.x 调用 av.open(..., metadata_errors="ignore")，
    但 PyAV 19+ 移除了该参数。这里做一次性兼容包装，避免用户环境差异导致崩溃。
    """
    global _AV_PATCHED
    if _AV_PATCHED:
        return
    try:
        import av
        import faster_whisper.audio as fa
    except Exception:  # pragma: no cover
        return

    original = av.open

    def compat_open(*args, **kwargs):  # noqa: ANN002, ANN003
        if "metadata_errors" in kwargs:
            kwargs = dict(kwargs)
            kwargs.pop("metadata_errors")
        return original(*args, **kwargs)

    av.open = compat_open
    if getattr(fa, "av", None) is av:
        fa.av = av
    _AV_PATCHED = True


# ---------------------------------------------------------------- 转写器

class Transcriber:
    """
    使用示例：
        t = Transcriber(model_size="small", language="zh")
        result = t.transcribe("视频.mp4", progress=lambda msg, p: print(msg, p))
        paths = t.save(result, "视频.mp4")
    """

    def __init__(
        self,
        model_size: str = DEFAULT_MODEL,
        language: str = "auto",
        device: str = "cpu",
        compute_type: str = "int8",
        use_mirror: bool = True,
    ) -> None:
        if model_size not in MODEL_CHOICES:
            raise ValueError(f"不支持的模型档位：{model_size}，可选 {MODEL_CHOICES}")
        self.model_size = model_size
        self.language = language
        self.device = device
        self.compute_type = compute_type
        self.use_mirror = use_mirror
        self._model = None

    # ---------- 模型 ----------
    def prepare_model(self, progress: ProgressFn = noop_progress) -> None:
        """首次运行时把模型下载到固定目录，之后完全离线可用。"""
        if self._model is not None:
            return
        _patch_av_compat()
        repo_id = f"Systran/faster-whisper-{self.model_size}"
        local_dir = model_root() / f"faster-whisper-{self.model_size}"
        needed = not (local_dir / "config.json").exists()

        if needed:
            progress("首次运行：正在下载语音模型（仅需一次）…", -1)
            self._download_model(repo_id, local_dir, progress)

        progress("正在加载语音模型…", -1)
        from faster_whisper import WhisperModel
        self._model = WhisperModel(
            str(local_dir),
            device=self.device,
            compute_type=self.compute_type,
            cpu_threads=max(2, min(8, os.cpu_count() or 4)),
        )

    def _download_model(self, repo_id: str, local_dir: Path, progress: ProgressFn) -> None:
        try:
            from huggingface_hub import snapshot_download
        except ImportError as exc:  # pragma: no cover
            raise RuntimeError("缺少 huggingface_hub，请执行 pip install huggingface_hub") from exc

        urls = [HF_MIRROR] if self.use_mirror else []
        urls.append(None)  # 官方源兜底

        last_err: Exception | None = None
        for endpoint in urls:
            try:
                if endpoint:
                    progress(f"从镜像下载模型…（{endpoint}）", -1)
                    os.environ["HF_ENDPOINT"] = endpoint
                else:
                    progress("从官方源下载模型…", -1)
                    os.environ.pop("HF_ENDPOINT", None)

                snapshot_download(
                    repo_id=repo_id,
                    local_dir=str(local_dir),
                    allow_patterns=["config.json", "model.bin", "tokenizer.json", "vocabulary.txt", "*.json"],
                )
                return
            except Exception as exc:  # noqa: BLE001
                last_err = exc
                continue
        raise RuntimeError(f"模型下载失败，请检查网络后重试。最后错误：{last_err}")

    # ---------- 抽音频 ----------
    def extract_audio(self, media: Path, progress: ProgressFn) -> Path:
        if media.suffix.lower() in AUDIO_EXTS:
            progress("输入为音频文件，跳过抽音轨", 0.1)
            return media

        ffmpeg = find_ffmpeg()
        wav = Path(tempfile.gettempdir()) / f"v2t_{os.getpid()}_{media.stem[:40]}.wav"
        progress("正在提取音频…", 0.05)
        cmd = [
            ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
            "-i", str(media),
            "-vn", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le",
            str(wav),
        ]
        result = subprocess.run(cmd, capture_output=True, text=True)
        if result.returncode != 0 or not wav.exists():
            raise RuntimeError(f"音频提取失败：{result.stderr.strip() or '未知错误'}")
        progress("音频提取完成", 0.15)
        return wav

    # ---------- 转写 ----------
    def transcribe(self, media: str | Path, progress: ProgressFn = noop_progress) -> Transcript:
        media = Path(media)
        if not media.is_file():
            raise FileNotFoundError(f"文件不存在：{media}")

        self.prepare_model(progress)
        audio = self.extract_audio(media, progress)
        own_temp = audio != media and "v2t_" in audio.name

        try:
            progress("正在转写（本地识别）…", 0.2)
            lang = None if self.language in ("auto", "", "auto-detect") else self.language
            kwargs = dict(
                language=lang,
                vad_filter=True,
                vad_parameters={"min_silence_duration_ms": 500},
                beam_size=5,
                condition_on_previous_text=False,
            )
            # 中文场景给一个简体提示，显著减少繁体输出和同音错别字
            if lang == "zh":
                kwargs["initial_prompt"] = "以下是一段普通话口播，请用简体中文书写，并加上标点。"
            segments_iter, info = self._model.transcribe(str(audio), **kwargs)  # type: ignore[union-attr]

            segments: list[Segment] = []
            duration = float(getattr(info, "duration", 0.0) or 0.0)
            for seg in segments_iter:
                text = (seg.text or "").strip()
                if not text:
                    continue
                segments.append(Segment(start=float(seg.start), end=float(seg.end), text=text))
                if duration > 0:
                    progress(f"正在转写… {ts_time(seg.end)} / {ts_time(duration)}",
                             0.2 + 0.75 * min(1.0, seg.end / duration))

            full_text = "".join(s.text for s in segments)
            if lang == "zh":
                full_text = normalize_chinese(full_text)
                for s in segments:
                    s.text = normalize_chinese(s.text)
            if not full_text.strip():
                raise RuntimeError("没有识别到语音内容。请确认视频里有清晰的人声。")

            progress("转写完成", 1.0)
            return Transcript(
                source=str(media),
                model=self.model_size,
                language=getattr(info, "language", self.language) or self.language,
                duration=duration,
                segments=segments,
                text=full_text,
            )
        finally:
            if own_temp:
                try:
                    audio.unlink(missing_ok=True)
                except OSError:
                    pass

    # ---------- 输出 ----------
    def save(self, result: Transcript, media: str | Path, outdir: str | Path | None = None) -> list[Path]:
        media = Path(media)
        target_dir = Path(outdir) if outdir else media.parent
        target_dir.mkdir(parents=True, exist_ok=True)
        base = target_dir / f"{media.stem}_文案"
        written: list[Path] = []

        p_txt = base.with_suffix(".txt")
        p_txt.write_text(to_paragraphs(result.text), encoding="utf-8")
        written.append(p_txt)

        p_ts = target_dir / f"{media.stem}_文案_带时间戳.txt"
        p_ts.write_text(
            "\n".join(f"[{ts_time(s.start)}] {s.text}" for s in result.segments),
            encoding="utf-8",
        )
        written.append(p_ts)

        p_srt = base.with_suffix(".srt")
        p_srt.write_text(
            "\n".join(
                f"{i}\n{srt_time(s.start)} --> {srt_time(s.end)}\n{s.text}\n"
                for i, s in enumerate(result.segments, 1)
            ),
            encoding="utf-8",
        )
        written.append(p_srt)

        p_json = base.with_suffix(".json")
        p_json.write_text(json.dumps(result.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
        written.append(p_json)

        return written


# ---------------------------------------------------------------- CLI（便于测试/批处理）

def main_cli(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv:
        print("用法：python core.py <视频文件> [更多视频...] [--model small] [--lang zh] [--out 目录]")
        return 2

    model = DEFAULT_MODEL
    lang = "auto"
    outdir = None
    files: list[str] = []
    i = 0
    while i < len(argv):
        a = argv[i]
        if a == "--model" and i + 1 < len(argv):
            model = argv[i + 1]; i += 2
        elif a == "--lang" and i + 1 < len(argv):
            lang = argv[i + 1]; i += 2
        elif a == "--out" and i + 1 < len(argv):
            outdir = argv[i + 1]; i += 2
        else:
            files.append(a); i += 1

    t = Transcriber(model_size=model, language=lang)
    def progress(msg: str, value: float) -> None:
        print(f"[{value:5.2f}] {msg}", flush=True)

    failures = 0
    for f in files:
        try:
            result = t.transcribe(f, progress)
            paths = t.save(result, f, outdir)
            print(f"完成：{f}")
            for p in paths:
                print(f"  -> {p}")
        except Exception as exc:  # noqa: BLE001
            failures += 1
            print(f"失败：{f} -> {exc}", file=sys.stderr)
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main_cli())
