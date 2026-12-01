# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller 打包配置：生成 macOS .app（拖入视频到图标即可处理）"""

from pathlib import Path

app_name = "视频转文案"

info_plist = {
    "CFBundleDisplayName": app_name,
    "CFBundleName": app_name,
    "CFBundleIdentifier": "com.video2text.local",
    "CFBundleDocumentTypes": [
        {
            "CFBundleTypeName": "Video or Audio",
            "CFBundleTypeExtensions": [
                "mp4", "mov", "m4v", "mkv", "avi", "flv", "wmv",
                "webm", "ts", "mts", "mpg", "mpeg", "3gp",
                "mp3", "wav", "m4a", "aac", "flac", "ogg", "wma", "opus",
            ],
            "CFBundleTypeRole": "Viewer",
            "LSHandlerRank": "Alternate",
        }
    ],
    "LSMinimumSystemVersion": "10.13.0",
    "NSHighResolutionCapable": True,
}

a = Analysis(
    ["main.py"],
    pathex=[str(Path(SPECPATH))],
    binaries=[],
    datas=[],
    hiddenimports=[
        "faster_whisper", "ctranslate2", "av", "tokenizers",
        "huggingface_hub", "imageio_ffmpeg", "tkinterdnd2",
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["torch", "transformers", "matplotlib", "numpy.testing"],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="video2text",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="Video2Text",
)

app = BUNDLE(
    coll,
    name="Video2Text",
    icon=None,
    bundle_identifier="com.video2text.local",
    info_plist=info_plist,
)
