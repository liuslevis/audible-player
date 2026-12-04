# Audible Player

[English](#english) | [中文](#中文)

<p align="center">
  <img src="docs/screenshots/player.png" width="240" alt="Player" />
  <img src="docs/screenshots/transcript.png" width="240" alt="Synced transcript" />
  <img src="docs/screenshots/library.png" width="240" alt="Library" />
</p>

---

## English

A self-hosted PWA for listening to your MP3/MP4 audiobooks and courses with
**synced, tappable subtitles**. Subtitles are generated locally on your GPU by
[Qwen3-ASR](https://huggingface.co/Qwen/Qwen3-ASR-1.7B).

### Features

- 📂 Browses any folder structure under `data/` — nested folders become playlists
- 📝 Automatic sentence-level transcription (local GPU, no cloud)
- 🎯 Current sentence is highlighted while playing; tap any sentence to jump there
- 📱 Installable on iPhone/Android ("Add to Home Screen"), no build step
- 🔁 Watches `data/` and transcribes new files in the background
- 🔒 Optional bearer-token auth; optional public access via `tailscale funnel`

### Requirements

- Windows + NVIDIA GPU (CUDA)
- [uv](https://docs.astral.sh/uv/), `ffmpeg` on PATH
- [Tailscale](https://tailscale.com/) (optional, for remote access)

### Quick start

```powershell
# Put your audio files under data/, then:
./script/start.cmd -TestOnly   # transcribe 2 test files, sanity-check the GPU setup
./script/start.cmd             # start the server (use -NoFunnel for LAN only)
./script/start.cmd -GoLive     # transcribe the whole library
```

Open the printed URL on your phone and "Add to Home Screen".

Run on login: `./script/install-autostart.cmd` (remove with `uninstall-autostart.cmd`, stop with `stop.cmd`).

### Tests

```powershell
cd backend; uv sync --extra dev; uv run pytest
cd frontend; node --test
```

See **[DESIGN.md](DESIGN.md)** for architecture and the API.

---

## 中文

一个自托管的 PWA 播放器，用来听 MP3/MP4 有声书和课程，并提供**同步、可点击的字幕**。
字幕由 [Qwen3-ASR](https://huggingface.co/Qwen/Qwen3-ASR-1.7B) 在本地 GPU 上生成。

### 功能

- 📂 直接读取 `data/` 下的任意目录结构，子文件夹即播放列表
- 📝 自动生成句子级字幕（本地 GPU，无需云服务）
- 🎯 播放时高亮当前句子，点击任意句子即可跳转
- 📱 可安装到 iPhone/Android 主屏幕，前端无需构建
- 🔁 监听 `data/` 目录，新文件自动在后台转写
- 🔒 可选 Token 鉴权；可选通过 `tailscale funnel` 公网访问

### 环境要求

- Windows + NVIDIA 显卡（CUDA）
- [uv](https://docs.astral.sh/uv/)，`ffmpeg` 需在 PATH 中
- [Tailscale](https://tailscale.com/)（可选，用于远程访问）

### 快速开始

```powershell
# 把音频文件放到 data/ 下，然后：
./script/start.cmd -TestOnly   # 只转写 2 个测试文件，检查 GPU 环境
./script/start.cmd             # 启动服务（加 -NoFunnel 仅局域网访问）
./script/start.cmd -GoLive     # 转写整个音频库
```

在手机上打开输出的地址，选择“添加到主屏幕”。

开机自启：`./script/install-autostart.cmd`（用 `uninstall-autostart.cmd` 移除，`stop.cmd` 停止）。

### 测试

```powershell
cd backend; uv sync --extra dev; uv run pytest
cd frontend; node --test
```

架构与 API 详见 **[DESIGN.md](DESIGN.md)**。
