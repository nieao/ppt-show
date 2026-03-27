# PPT Show - AI 实时演讲辅助系统

> 语音识别 → AI 内容生成 → 投屏展示，让每一次演讲、教学、对话都有 AI 实时助力

https://github.com/user-attachments/assets/demo.mp4

## 这是什么？

PPT Show 是一个**实时 AI 演讲辅助系统**。你在台上讲话，它在旁边的屏幕上实时生成：

- **金句、类比、补充论据** — 让你的演讲更有说服力
- **知识拓扑图** — 自动可视化你正在讲的知识结构
- **黑板粉笔风梗图** — ComfyUI 实时生成，给观众视觉刺激
- **TTS 自动朗读** — AI 内容可以直接语音播出

三种模式覆盖不同场景：**演讲模式**、**教师模式**（7 级难度调节）、**聊天旁听模式**。

## Demo

https://github.com/user-attachments/assets/demo.mp4

> 完整演示视频：[demo.mp4](./demo.mp4)

### 截图

| 演讲模式 — 语音转写 | 教师模式 — 知识拓扑 + AI 内容 |
|:---:|:---:|
| ![演讲模式](screenshots/demo_01_speech.png) | ![教师模式](screenshots/final_02_ai_content.png) |

## 系统架构

```
┌─────────────────────────────────────────────────────────┐
│                      浏览器前端                          │
│            test_full.html (单文件 SPA)                   │
│                                                         │
│  ┌──────────┐  ┌──────────┐  ┌──────────┐              │
│  │ 演讲模式  │  │ 教师模式  │  │ 聊天模式  │              │
│  │          │  │          │  │          │              │
│  │ 金句/举例 │  │ 范例/测验 │  │ 数据洞察  │              │
│  │ 解释/汇总 │  │ 讲稿/金句 │  │ 思维拓展  │              │
│  └────┬─────┘  └────┬─────┘  └────┬─────┘              │
│       │             │             │                     │
│  ┌────┴─────────────┴─────────────┴────┐               │
│  │  AudioWorklet 实时录音 → ASR 转写    │               │
│  │  SSE 流式接收 AI 内容                │               │
│  │  知识拓扑图 (D3.js Force)            │               │
│  │  ComfyUI 梗图轮询展示               │               │
│  └──────────────────────────────────────┘               │
└──────────────┬──────────────────────────────────────────┘
               │ HTTP / SSE
               ▼
┌──────────────────────────────────────────────────────────┐
│                     后端服务集群                          │
│                                                          │
│  ┌─────────────┐  ┌─────────────┐  ┌─────────────┐     │
│  │  ASR Server  │  │  LLM Server │  │  TTS Server │     │
│  │   :8099      │  │   :8098     │  │   :8097     │     │
│  │              │  │             │  │             │     │
│  │ Qwen3-ASR   │  │ Claude CLI  │  │ Qwen3-TTS  │     │
│  │ Silero VAD  │  │ / Ollama    │  │ / edge-tts  │     │
│  └──────┬──────┘  └──────┬──────┘  └──────┬──────┘     │
│         │                │                │             │
│         ▼                ▼                ▼             │
│  ┌──────────┐    ┌──────────────┐  ┌───────────┐       │
│  │ 本地GPU   │    │ ComfyUI      │  │ 本地GPU   │       │
│  │ ASR模型   │    │ :8188        │  │ TTS模型   │       │
│  └──────────┘    │ Flux2-Klein  │  └───────────┘       │
│                  └──────────────┘                       │
└──────────────────────────────────────────────────────────┘
```

## 数据流

```
    ┌─────────┐     ┌──────────┐     ┌──────────┐     ┌──────────┐
    │  麦克风  │────▶│ ASR 转写  │────▶│ LLM 生成  │────▶│ 前端渲染  │
    │         │     │ Qwen3-ASR│     │ Claude   │     │ 流式展示  │
    └─────────┘     └──────────┘     └─────┬────┘     └──────────┘
                                           │
                                    ┌──────┴──────┐
                                    ▼             ▼
                              ┌──────────┐  ┌──────────┐
                              │ ComfyUI  │  │   TTS    │
                              │ 梗图生成  │  │ 语音合成  │
                              │ Flux2    │  │ Qwen3    │
                              └──────────┘  └──────────┘
```

### 演讲模式流程

```
用户讲话 → VAD 检测 → ASR 转写 → 字幕显示
                                    │
                          ┌─────────┼─────────┐
                          ▼         ▼         ▼
                       金句生成   内容补充   梗图生成
                       (15-30字)  (流式)    (ComfyUI)
                          │         │         │
                          ▼         ▼         ▼
                       右栏展示   右栏展示   左栏展示
```

### 教师模式流程

```
教师讲课 → VAD → ASR → 识别知识点
                          │
              ┌───────────┼───────────┬───────────┐
              ▼           ▼           ▼           ▼
           生动范例     知识金句     扩展讲稿     随堂测验
           (50-80字)   (口诀)      (80-150字)   (选择/简答)
              │           │           │           │
              └───────────┼───────────┘           │
                          ▼                       ▼
                    知识拓扑图生成            测验卡片展示
                    (D3.js Force)
```

### 聊天旁听模式流程

```
甲方发言 ──┐
           ├──▶ AI 旁听分析 ──▶ 每3条触发洞察
乙方发言 ──┘                         │
                          ┌──────────┼──────────┐
                          ▼          ▼          ▼
                       数据洞察   思维拓展   对立视角
                       (DATA+SRC) (拓展)    (反方)
                          │          │          │
                          ▼          ▼          ▼
                       右栏洞察卡片堆叠展示
                          │
                          ▼
                    自动触发梗图 (概念提取)
```

## 远控 API 架构

系统提供 SSE 远控接口，可由外部 Agent（如 OpenClaw）驱动：

```
┌──────────────┐     ┌────────────────────┐     ┌──────────────┐
│  弹幕输入层   │────▶│   决策层 (Agent)     │────▶│  PPT Show    │
│              │     │                    │     │  执行层       │
│ B站直播弹幕   │     │ 话题聚类            │     │              │
│ /api/danmaku │     │ 优先级排序          │     │ /api/outline  │
│              │     │ 演讲规划            │     │ /api/slide    │
│ 弹幕模拟器   │     │ 模式路由            │     │ /api/speak    │
│              │     │                    │     │ /api/mode     │
└──────────────┘     └────────────────────┘     └──────┬───────┘
                                                       │ SSE
                                                       ▼
                                                ┌──────────────┐
                                                │   前端订阅    │
                                                │ /api/commands │
                                                └──────────────┘
```

## 快速开始

### 环境要求

- **Python 3.10+**
- **NVIDIA GPU**（推荐，用于 ASR/TTS/ComfyUI 本地推理）
- **Node.js**（如使用 Claude CLI 作为 LLM 后端）
- **ComfyUI**（可选，用于梗图生成）

### 安装

```bash
# 克隆仓库
git clone https://github.com/nieao/ppt-show.git
cd ppt-show

# 创建虚拟环境
python -m venv asr_env
source asr_env/bin/activate  # Windows: asr_env\Scripts\activate

# 安装依赖
pip install flask flask-cors torch torchaudio transformers silero-vad
pip install edge-tts soundfile numpy

# 可选：B站弹幕
pip install blivedm==0.1.1
```

### 启动

**Windows 用户**（推荐）：
```bash
# 直接双击
start.bat

# 停止所有服务
stop.bat
```

**手动启动**：
```bash
# 1. ASR 语音识别服务 (端口 8099)
python asr_server.py

# 2. LLM 内容生成服务 (端口 8098)
python llm_server.py

# 3. TTS 语音合成服务 (端口 8097，可选)
python tts_server.py

# 4. 打开浏览器
# http://localhost:8099/test_full.html
```

### LLM 后端配置

系统支持两种 LLM 后端，在界面右上角菜单切换：

| 后端 | 配置 | 适用场景 |
|------|------|---------|
| **Claude CLI**（云端） | 安装 [Claude Code](https://claude.ai/claude-code) 并登录 | 高质量生成，推荐 |
| **Ollama**（本地） | 安装 Ollama + `ollama pull qwen3.5:35b` | 离线/低延迟 |

### ComfyUI 梗图（可选）

1. 安装 [ComfyUI](https://github.com/comfyanonymous/ComfyUI)
2. 下载 Flux2-Klein 模型
3. 启动 ComfyUI（默认端口 8188）
4. 系统会自动检测并生成黑板粉笔风格梗图

## 项目结构

```
ppt-show/
├── asr_server.py          # ASR 服务 - Qwen3-ASR + Silero VAD
├── llm_server.py          # LLM 服务 - 内容生成 + 远控 API
├── tts_server.py          # TTS 服务 - Qwen3-TTS / edge-tts
├── bilibili_danmaku.py    # B站弹幕监听
├── test_full.html         # 主界面（单文件 SPA，~4800行）
├── pcm_processor.js       # AudioWorklet 音频处理
├── img.json               # ComfyUI 工作流模板
├── start.bat              # Windows 一键启动
├── stop.bat               # Windows 一键停止
├── screenshots/           # UI 截图
├── doc/                   # 设计文档
│   ├── product_vision.md
│   └── ...
└── memory_lab/            # 记忆驱动 Agent 交流实验室（实验性）
    ├── engine.py
    ├── persona_loader.py
    ├── memory_store.py
    └── lab.html
```

## API 参考

### 内容生成

| 端点 | 方法 | 说明 |
|------|------|------|
| `/generate` | POST | 流式 AI 内容生成（演讲/教师模式） |
| `/gen_chat_insight` | POST | 聊天洞察生成 |
| `/expand_topic` | POST | 话题一键展开（SSE 返回结构化 JSON） |
| `/golden_quote` | POST | 金句提取 + 图片 prompt |
| `/gen_image` | POST | ComfyUI 梗图生成 |
| `/gen_topology` | POST | 知识拓扑图生成 |
| `/speak` | POST | TTS 语音合成代理 |

### 远控 API（Agent 对接）

| 端点 | 方法 | 说明 |
|------|------|------|
| `/api/commands` | GET (SSE) | 前端订阅命令流 |
| `/api/session/start` | POST | 开始新会话 |
| `/api/outline/set` | POST | 设置演讲提纲 |
| `/api/slide/generate` | POST | 生成指定段落 AI 内容 |
| `/api/speak/start` | POST | 触发 TTS 朗读 |
| `/api/mode/set` | POST | 切换运行模式 |
| `/api/danmaku` | POST | 接收弹幕消息 |

## 技术栈

| 层 | 技术 |
|------|------|
| 前端 | 原生 HTML/CSS/JS，AudioWorklet，D3.js Force，SSE |
| ASR | Qwen3-ASR-0.6B + Silero VAD |
| LLM | Claude CLI / Ollama (qwen3.5:35b) |
| TTS | Qwen3-TTS-12Hz-0.6B / edge-tts |
| 图片 | ComfyUI + Flux2-Klein |
| 后端 | Flask + flask-cors |
| 弹幕 | blivedm (B站直播 WebSocket) |

## 设计风格

界面采用**建筑极简唯美风格**（Architectural Minimalism）：

- 黑色主背景 + 暖金色点缀（`#c8a882`）
- 大量留白，衬线标题 + 无衬线正文
- 1px 细线装饰，卡片悬浮微交互
- 梗图风格：黑底白线粉笔素描

## License

MIT

## 致谢

- [Qwen3-ASR](https://github.com/QwenLM/Qwen3) — 语音识别模型
- [Silero VAD](https://github.com/snakers4/silero-vad) — 语音活动检测
- [ComfyUI](https://github.com/comfyanonymous/ComfyUI) — AI 图片生成
- [blivedm](https://github.com/xfgryujk/blivedm) — B站弹幕协议
- [edge-tts](https://github.com/rany2/edge-tts) — 微软免费 TTS
- [RealtimeSTT](https://github.com/KoljaB/RealtimeSTT) — 双层 VAD 架构参考
