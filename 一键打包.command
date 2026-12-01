#!/bin/bash
# ============================================================
# 视频转文案 —— Mac 一键打包器
# 用法：在 Mac 上双击本文件，会自动生成「视频转文案.app」并放到桌面
# 不需要懂命令行。全程只需要联网下载一次依赖和语音模型。
# ============================================================

set -e
cd "$(dirname "$0")"

echo ""
echo "=========================================="
echo "  视频转文案 · Mac 一键打包"
echo "=========================================="
echo ""

# ---- 1. 检查 Python ----
PYTHON=""
for c in python3 python; do
    if command -v "$c" >/dev/null 2>&1; then
        VER=$("$c" -c 'import sys; print(sys.version_info[0]*10+sys.version_info[1])' 2>/dev/null || echo 0)
        if [ "$VER" -ge 39 ]; then
            PYTHON="$c"
            break
        fi
    fi
done

if [ -z "$PYTHON" ]; then
    echo "未检测到 Python 3.9+。"
    echo ""
    echo "请先安装 Python（约 2 分钟）："
    echo "  1. 打开 https://www.python.org/downloads/macos/"
    echo "  2. 下载并安装最新版 Python 3"
    echo "  3. 安装完后再双击本文件"
    echo ""
    open "https://www.python.org/downloads/macos/" 2>/dev/null || true
    read -r -p "安装好后按回车继续…"
    exit 1
fi

echo "[1/5] Python 已找到：$($PYTHON --version)"

# 必须有 tkinter（图形界面），Homebrew 版 Python 常缺这个
if ! "$PYTHON" -c "import tkinter" >/dev/null 2>&1; then
    echo ""
    echo "检测到的 Python 缺少图形界面支持（tkinter）。"
    echo "请到 python.org 下载安装官方版 Python 3："
    echo "  https://www.python.org/downloads/macos/"
    echo "安装好后重新安装本脚本。"
    open "https://www.python.org/downloads/macos/" 2>/dev/null || true
    exit 1
fi

# ---- 2. 创建独立环境 ----
if [ ! -d ".venv" ]; then
    echo "[2/5] 创建独立运行环境…"
    "$PYTHON" -m venv .venv
fi
VPY=".venv/bin/python"
"$VPY" -m pip install --quiet --upgrade pip setuptools wheel

# ---- 3. 安装依赖（国内自动用清华镜像）----
echo "[3/5] 安装依赖（首次约 3-8 分钟，请耐心）…"
"$VPY" -m pip install -q --disable-pip-version-check \
    -i https://pypi.tuna.tsinghua.edu.cn/simple \
    -r requirements.txt \
    pyinstaller

# ---- 4. 预下载语音模型（这样用户拿到 .app 后完全离线可用）----
echo "[4/5] 预下载语音模型（约 500MB，只需这一次）…"
HF_ENDPOINT=https://hf-mirror.com "$VPY" -c "
import sys
sys.path.insert(0, '.')
from core import Transcriber
Transcriber(model_size='small').prepare_model(lambda msg, p: print('   ', msg))
print('    模型就绪')
" || {
    echo "模型下载失败，可能是网络问题。App 首次运行时会自动重试下载。"
}

# ---- 5. 打包成 .app ----
echo "[5/5] 打包 App…"
rm -rf build dist Video2Text.app
".venv/bin/pyinstaller" --noconfirm --clean video2text.spec >/dev/null 2>&1 || {
    echo "打包失败，显示详细日志："
    ".venv/bin/pyinstaller" --noconfirm --clean video2text.spec
    exit 1
}

# 把模型一起塞进 App，确保完全离线
APP_MODEL="dist/Video2Text.app/Contents/Resources/models"
mkdir -p "$APP_MODEL"
if [ -d "$HOME/Library/Application Support/Video2Text/models" ]; then
    cp -R "$HOME/Library/Application Support/Video2Text/models/." "$APP_MODEL/"
fi

# 让 core.py 在打包环境里优先从 App 内置目录读模型
# （通过环境变量告知，见 core.py 的 app_data_dir）
DEST="$HOME/Desktop/视频转文案.app"
[ -d "$HOME/Desktop" ] || DEST="$HOME/视频转文案.app"
rm -rf "$DEST"
cp -R "dist/Video2Text.app" "$DEST"

echo ""
echo "=========================================="
echo "  完成！桌面上已生成「视频转文案.app」"
echo "  把这个 .app 文件发给任何 Mac 用户即可"
echo "  对方双击就能用，不需要装 Python"
echo "=========================================="
open "$HOME/Desktop" 2>/dev/null || true
echo ""
