# 视频转文案（Video2Text）交接文档

> 最后更新：2026-12-02
> 用途：让接手的人（或下次的自己）在 5 分钟内搞清楚项目现状、怎么跑、坑在哪、下一步做什么。

---

## 1. 一句话定位

本地离线把视频/音频里的口播转成文案的桌面小工具，面向**不懂命令行的 Mac 用户**——拖进去就出结果，零成本、不上传、不联网。

## 2. 关键地址与路径

| 项目 | 值 |
|---|---|
| GitHub 仓库 | https://github.com/lovepaper/video2text （公开） |
| 本地路径 | `C:/Users/v_jinqqqiu/WorkBuddy/2026-12-01-17-40-28/video2text` |
| 当前分支 | `main`，已跟踪 `origin/main` |
| 最新提交 | `d6fa352` feat: 视频转文案工具 v1.0（本地 ASR + GUI + Mac 一键打包 + PRD） |
| 初始提交 | `0dd30d6` Initial commit（GitHub 自动生成的 MIT LICENSE） |
| 源码包 | `../dist/视频转文案_源码包.zip`（与仓库内容一致，20KB） |

## 3. 当前状态

**已完成并推送**：
- 核心引擎 `core.py`：ffmpeg 抽音轨 → faster-whisper 本地转写 → 4 种输出
- 图形界面 `gui.py`：选文件/拖拽、批量、进度、精度档位、语言选择、结果文件夹直达
- 入口 `main.py`：双击开界面；拖文件到 App 图标自动处理；`--cli` 批处理
- Mac 一键打包 `一键打包.command`：双击自动装依赖、预下载模型、PyInstaller 打包、放桌面
- 打包配置 `video2text.spec`
- 文档：`PRD.md`（10 节完整需求）、`README.md`（用户/打包者/开发者三视角）、`LICENSE`（MIT）、`.gitignore`

**未完成 / 待外部验证**：
- Mac 实机打包出 `.app` 并拖放验证（Windows 侧无法产出 Mac 二进制，只能给脚本）
- 外部用户试用反馈
- PRD 里的 P2 项（自定义词表、断点续跑、Windows exe、画面 OCR）

## 4. 目录结构

```
video2text/
├── core.py              # 提取引擎（Transcriber 类 + CLI）
├── gui.py               # Tkinter 界面
├── main.py              # 入口
├── requirements.txt     # 依赖
├── video2text.spec      # PyInstaller 打包配置（含文件类型关联）
├── 一键打包.command     # Mac 双击打包脚本
├── PRD.md               # 产品需求文档
├── README.md            # 使用说明
├── LICENSE              # MIT
├── .gitignore
├── docs/
│   └── HANDOFF.md       # 本文件
└── tests/               # 本地测试样本（被 .gitignore 排除，未上传）
    ├── jfk.flac / jfk_test.mp4              # 英文样本
    ├── chinese_test.mp3 / chinese_test.mp4  # 中文样本
    └── *_文案.*                              # 转写结果
```

## 5. 技术链路

```
视频/音频
  → ffmpeg 抽 16kHz 单声道 wav（系统 ffmpeg 优先，imageio-ffmpeg 兜底）
  → faster-whisper small（CTranslate2，本地，int8）转写
  → 中文后处理（简体标点 + 同音错字表）
  → 输出 4 文件：正文 txt / 带时间戳 txt / srt / json
```

**关键设计决策**：
- 选 faster-whisper 而非 openai-whisper：不需要 torch，本地快，跨平台
- 默认 small 档位：速度与中文准确率平衡点
- 模型打包进 App：最终用户完全离线，首次无需下载
- Tkinter 而非 Qt/ Electron：Python 自带，打包体积可控
- PyInstaller onedir BUNDLE：原生 `.app`，支持拖放文件关联

## 6. 环境事实与踩过的坑（重要）

### 6.1 GitHub / gh CLI

- **gh 已登录，账号 `lovepaper`**，token 存于 keyring，scope：`gist`、`read:org`、`repo`
- **坑：gh 不在 bash 的 PATH 里**。`gh --version` 会报 command not found，但实际已安装。
  - 完整路径：`C:/Program Files/GitHub CLI/gh.exe`
  - 用法：`"/c/Program Files/GitHub CLI/gh.exe" auth status`
  - 或者把该目录加进 PATH 再直接敲 `gh`
- git credential manager 里也存有同一账号凭据，普通 `git push` 走 HTTPS 可直接推，无需额外授权
- **不要再问用户"要不要授权 GitHub"**——凭据已就绪，直接用

### 6.2 PyAV 与 faster-whisper 版本冲突（已修）

- 现象：`open() got an unexpected keyword argument 'metadata_errors'`
- 根因：faster-whisper 1.2.x 调用 `av.open(..., metadata_errors="ignore")`，PyAV 19+ 移除了该参数
- 修复：`core.py` 里的 `_patch_av_compat()` 做一次性兼容包装，剥掉该参数
- 别删这个补丁

### 6.3 模型下载（国内网络）

- 默认走 `https://hf-mirror.com` 镜像，失败自动回退官方源
- 打包脚本里预下载模型到 `~/Library/Application Support/Video2Text/models`，再塞进 `.app/Contents/Resources/models`
- `core.py` 的 `model_root()` 在打包环境优先读 App 内置模型目录

### 6.4 中文识别后处理

- 给 whisper 传 `initial_prompt` 引导简体输出
- `normalize_chinese()` 做半角标点转全角 + 常见同音错字修正（错字表 `_CN_FIXES` 可继续扩充）
- 实测 small 档位：13 秒中文视频输出完整可读简体文案

## 7. 验证记录

| 项 | 结果 |
|---|---|
| 英文 jfk 视频（11s，tiny 档） | 完整转写出 "And so my fellow Americans ask not what your country can do for you..." |
| 中文合成语音视频（13s，small 档） | 输出 `大家好，欢迎收听今天的节目。这是一段用于测试视频转文案功能的中文语音...` |
| 四种输出文件 | 均生成且内容正确 |
| Python 语法检查 | `core.py` / `gui.py` / `main.py` 全部通过 |
| Git 状态 | `## main...origin/main`，无本地未提交改动 |
| GitHub 远程文件 | API 核实 10 个文件全部到位 |

## 8. 常用命令速查

```bash
# 进入项目
cd "C:/Users/v_jinqqqiu/WorkBuddy/2026-12-01-17-40-28/video2text"

# 命令行转写一个视频
python main.py --cli 视频.mp4 --model small --lang zh

# 批量转写
python main.py --cli *.mp4 --model small --lang zh

# 打开图形界面
python main.py

# gh 正确用法（不在 PATH）
"/c/Program Files/GitHub CLI/gh.exe" auth status

# 推送
git push origin main
```

## 9. 下一步建议

1. **Mac 实机验证**（最高优先级）：找一台 Mac，双击 `一键打包.command`，确认能产出 `.app`，再拖一个视频验证出文案。这是唯一还没在真实目标环境验证的环节。
2. 收集试用反馈后，按 PRD 的 P2 清单迭代。
3. 若给别人接手打包，把 `../dist/视频转文案_源码包.zip` 发给对方即可（含全部源码和文档）。

## 10. 相关文档

- [PRD.md](../PRD.md) —— 产品需求
- [README.md](../README.md) —— 使用说明
