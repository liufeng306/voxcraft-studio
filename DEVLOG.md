# 声绘（VoxCraft Studio）开发记录

- **项目名称**：声绘（VoxCraft Studio / `声绘.app`）
- **开发日期**：2026-12-01 ~ 2026-12-02
- **运行平台**：macOS（Apple Silicon / MLX 本地加速）
- **核心模型**：`Qwen3-TTS-12Hz-1.7B-CustomVoice-bf16`、`Qwen3-TTS-12Hz-1.7B-Base-8bit`、`Qwen3-TTS-12Hz-1.7B-Base-bf16`

---

## 一、背景与重构动机

原版 `peiyin_app.py` 为 229 行单文件原型，存在以下明显局限：
1. 前后端全部耦合在单一 Python 文件中，难以扩展与维护。
2. 仅支持录制单一固定文件 `我的声音.wav`，参考文案写死不可修改，无法管理多音色，也无法对录音进行降噪、变调、变速或声线风格改造。
3. 仅硬编码调用了 `Base-bf16` 克隆模型，未利用本地已下载的 `CustomVoice`（9 角色 + 情绪/方言控制）与 `Base-8bit`（高速省内存克隆）。
4. 缺乏面向实际生产的「多句台词/剧本配音工作台」，无法按角色批量配音、单句重配、合并整轨及导出字幕。
5. 浏览器 WebView 内录音受 macOS 权限限制，无法正常弹出系统麦克风授权，也不支持外接大疆 Mic 2s 热插拔。

---

## 二、迭代历程

### Phase 1：本地资产盘点与架构重构（v2.0）
- **本地模型与环境盘点**：确认本机 `~/.cache/huggingface/hub` 已具备 3 个 Qwen3-TTS 1.7B MLX 模型及 `~/.venvs/tts-clone`（`mlx-audio 0.6.8`、`pywebview 6.2.1`、`sounddevice 0.5.6`、`scipy`）和 `ffmpeg`。
- **模块化拆分**：删除旧版 `peiyin_app.py` 与 `smoke_clone.py`，拆分为 `store.py`、`tts_engine.py`、`audio_fx.py`、`server.py`、`app.py` 及独立 `web/` 前端目录。
- **核心功能落地**：
  - **台词配音台**：多项目管理、批量导入剧本（支持 `角色名：台词` 自动拆句）、单句独立配置角色/音色/语种/情绪指令/语速/停顿/音效、后台线程批量配音与进度条、一键合并 WAV/MP3 并同步生成毫秒级 SRT 字幕。
  - **声音改造实验室**：基于 `ffmpeg` 实现 8 种声线风格预设（洁净人声、播音磁性、温暖播客、复古电台、剧场混响、清亮萌音、沉稳大叔、原声直出）以及变调、变速、混响、智能降噪、去静音、动态响度均衡。
  - **音色库 & 成品库**：完整 CRUD、在线试听、访达（Finder）定位。

### Phase 2：关键问题排查与修复
1. **初始化递归问题**：`store.ensure_dirs()` 与 `create_project()` 互调导致 `RecursionError`；通过 `_ensure=False` 参数修复。
2. **纯离线加载与代理报错**：`huggingface_hub` 在 `load_model()` 时默认发网查 `repo_info`，在存在 SOCKS 代理的环境下触发 `ImportError: Using SOCKS proxy, but the 'socksio' package is not installed`。
   - **修复方案**：在 `tts_engine.py` 中实现 `_resolve_model_path()`，直接定位本地 `~/.cache/huggingface/hub/.../snapshots/<hash>` 快照目录，实现 **100% 纯离线零网络加载**。
3. **端到端验证**：实测 `CustomVoice` 合成 24kHz WAV（4.88s）、`broadcast` + 变调/变速/降噪改造、多段合并导出 MP3 + SRT 字幕以及 `/api/bootstrap` 全部通过。

### Phase 3：品牌重塑、高颜值图标与视觉升级（v2.1）
- **重新命名**：定名为 **「声绘」（VoxCraft Studio）**，打包为 `~/Applications/声绘.app`，清理旧版 `配音.app`。
- **高精 macOS 图标**：设计暗钛电容麦克风 + 液态琥珀金声波 3D 主视觉，并通过 `make_icon.py` 按 macOS Big Sur+ 规范裁切标准圆角、透明安全边距与柔和阴影，生成全尺寸 `AppIcon.icns`。

### Phase 4：原生麦克风权限修复与大疆 Mic 2s 接入（v2.2）
- **根因定位**：WKWebView 内 `getUserMedia` 在未签名脚本启动的 `.app` 中不会触发 macOS TCC 系统麦克风权限弹窗。
- **彻底解决**：
  - 新增 `recorder.py`，改用 **macOS 原生 Core Audio（`sounddevice`）** 直接采集无损 24kHz WAV，并实时推送 64 点波形采样给前端绘制。
  - 在 `安装声绘.sh` 中用 `clang` 编译原生 Mach-O 启动器 `Contents/MacOS/shenghui`，并对 `声绘.app` 执行 `codesign --force --deep --sign -` 本地签名，正确触发系统麦克风权限归属。
  - 支持 **PortAudio 热插拔实时刷新** 与 **大疆 Mic（DJI Mic Mini 2S / Mic 2）自动优先识别置顶**，实测已成功识别并默认选中 `DJI Mic Mini 2S TX-205852`。

### Phase 5：macOS 原生浅色毛玻璃风格升级（v2.3）
- 参照 macOS Sonoma / Sequoia 原生系统面板视觉，将整个界面重构为**浅灰毛玻璃侧边栏 + 纯白柔和阴影卡片 + 苹果蓝/琥珀金高亮**的原生浅色风格。
- 为导航栏、模块标题、8 种声线风格预设、操作按钮、大疆状态卡及成品格式标签配齐统一的 SF Symbols 风格线性/彩色图标。

---

## 三、交付物清单

- **源码与打包脚本**：`/Users/wu/peiyin/`
- **可执行桌面应用**：`~/Applications/声绘.app`
- **发布压缩包**：`dist/声绘_VoxCraft_Studio_v2.3.zip`（含完整源码、图标资产、文档与一键安装脚本）
