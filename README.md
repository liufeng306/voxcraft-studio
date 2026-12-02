# 声绘 · VoxCraft Studio

基于 Apple Silicon 本地 **Qwen3-TTS 1.7B (MLX)** 与 **macOS Core Audio** 打造的离线高拟真桌面配音与声音改造工作台。

## 核心功能

- **台词配音工作台**：多项目管理、批量导入剧本（自动识别 `角色名：台词`）、9 种内置高拟真角色（支持情绪指令与北京话/四川话方言）+ 无限自定义克隆音色、单句重配/全篇批量配音、一键合并导出 `WAV / MP3` 整轨与精确时间轴 `SRT` 字幕。
- **录音与声音改造实验室**：基于 macOS 原生 Core Audio（`sounddevice`）直接采集无损 24kHz WAV，自动优先识别并热插拔接入 **大疆 Mic 2s（DJI Mic Mini 2S）** 与本机麦克风；内置 8 种声线风格预设（洁净人声、播音磁性、温暖播客、复古电台、剧场混响、清亮萌音、沉稳大叔等）与音调/语速/混响/降噪精调，支持一键存入永久克隆音色库。
- **音色库与成品库**：统一管理内置角色、自定义克隆音色及所有生成的单句/整轨音频与 SRT 字幕，支持一键在访达（Finder）定位。
- **纯离线运行**：直连本地 HuggingFace 缓存快照，不依赖外网与代理，关窗自动释放统一内存。

## 项目结构

```text
peiyin/
├── app.py               # 桌面主入口（pywebview 原生窗口 + 本地服务）
├── server.py            # ThreadingHTTPServer REST API 与后台批量调度
├── tts_engine.py        # Qwen3-TTS (CustomVoice / Base-8bit / Base-bf16) 引擎管理
├── audio_fx.py          # ffmpeg 声音改造滤镜、整轨拼接与 SRT 字幕导出
├── recorder.py          # Core Audio 原生录音引擎（支持 DJI Mic 2s 热插拔优先识别）
├── store.py             # 音色库、台词项目与成品持久化管理
├── make_icon.py         # macOS Big Sur+ 标准圆角透明图标生成器
├── 安装声绘.sh           # 原生 Mach-O 启动器编译、本地签名与打包脚本
├── web/                 # macOS 原生浅色毛玻璃风格工作台前端
│   ├── index.html
│   ├── style.css
│   └── app.js
├── README.md            # 项目说明
└── DEVLOG.md            # 完整开发与迭代记录
```

## 快速安装与运行（macOS Apple Silicon）

1. 确认已安装 `ffmpeg`（`brew install ffmpeg`）和本地 Python 虚拟环境 `~/.venvs/tts-clone`（包含 `mlx-audio`、`pywebview`、`sounddevice`、`numpy`、`scipy`、`pillow`）。
2. 确保本地 `~/.cache/huggingface/hub` 已缓存 `mlx-community/Qwen3-TTS-12Hz-1.7B-*` 模型。
3. 执行一键打包并启动：

```bash
chmod +x 安装声绘.sh
./安装声绘.sh
```

打包完成后，直接在 **启动台 / Spotlight** 搜索 **「声绘」** 双击即可启动。
