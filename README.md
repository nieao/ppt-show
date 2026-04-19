# PPT Show — AI 讲课 / 演讲全自动生成与播放系统

> 一句话输入知识点 → AI 自动生成课件 + 同步朗读 + 配图 + 拓扑图 + 字幕
> 建筑极简设计风格 · 零 API Key 可跑（用 Claude / Codex CLI）

[![demo](./demo.mp4)](./demo.mp4)

---

## 一分钟体验

```cmd
cd v3
download_models.bat   :: 首次下模型（~2 GB）
start.bat             :: 一键启动四个服务
```

浏览器自动打开 http://localhost:5173 → 顶部点暖色「讲解」按钮 → 输入`物理老师讲牛顿第二定律` → 等 1-2 分钟 → 自动朗读播放。

---

## 核心特性

### 零成本、零配置跑通

- **Claude CLI** 订阅版本地调用，免 API Key
- **edge-tts** 云端免费语音合成
- 可选扩展：OpenAI GPT-5.4 / DeepSeek / Qwen / Google Nano Banana 2

### 一键知识讲解（V3 核心入口）

顶部「讲解」按钮 → 命令面板式浮窗 → 输入一个话题或课文 → AI 自动生成：

- 5 段教学大纲
- 300-500 字知识体系
- 40+ 句完整讲稿（按难度分级）
- 自动朗读 + 配图 + 拓扑图
- 入讲义库可反复回放

### 讲义库（Library）

统一管理预置范例 + 用户生成历史：

```
LECTURE LIBRARY
讲义库 · 6 项

01 语文老师讲《岳阳楼记》 [生成]  04/19 · 5 段 · 40 句
02 物理老师讲牛顿第二定律 [生成]  04/19 · 4 段 · 37 句
03 水的三态变化           [范例]  教师模式 · 小学二年级
04 光合作用与能量         [范例]  教师模式 · 高中生物
05 通用演讲 Demo          [范例]  演讲模式 · TED 风格
06 AI 会取代程序员吗      [范例]  聊天模式 · 双人对话
```

### 三种系统模式

| 模式 | 右侧 AI 卡片 | 特色 |
|------|-------------|------|
| 演讲 | 金句 / 举例 / 解释 / 汇总 | TED 风格 |
| 教师 | 范例 / 金句 / 讲稿 / 测验 | + 知识拓扑图 + 7 级难度 |
| 聊天 | 数据 / 延展 / 反驳 / 行动 | 双人对话气泡 |

### 流式生成可观看

浮窗里实时进度：

```
生成知识体系              8712 字 · 90%
[=========== 90% ===========]
● ● ● ● ○

21:04:46 ✓ 连接 AI
21:05:33 ✓ 生成大纲 · 5 段
21:05:33 ✓ 生成知识体系 · 322 字
21:05:33 ✓ 生成讲稿 · 5 段 · 40 句
21:06:16 ⏳ 完善内容
```

### 多模型自由切换

抽屉里两个下拉：

**LLM**：Claude CLI / OpenAI Codex OAuth / ChatGPT 网页 / GPT-5.4 API / DeepSeek / Ollama / Mock
**图片**：ComfyUI 本地 / 阿里云 Qwen-Image / Google Nano Banana 2

### TTS 同步字幕

由 `tts:line-start` 事件驱动字幕出现，音画对齐，不飞速滚过。中文固定 `edge + XiaoxiaoNeural`，不会中途切引擎。

---

## 架构概览

```
┌────────────────────────────────────────────────────────────┐
│                   浏览器前端 (Vite + ES Modules)             │
│                                                            │
│  lecture.js      讲解浮窗 + 流式 log                        │
│  lecture-library 讲义库（预置 + localStorage 历史）         │
│  playback.js     PlaybackEngine 状态机                     │
│  tts.js          TTS 播放队列（fixed edge）                 │
│  meme.js         梗图生成 + 画廊                            │
│  topology.js     知识拓扑图（SVG 力导向）                   │
│  ai-generator    流式 AI 卡片                               │
│  outline / toolbar / drawer / recorder / book / remote     │
└─────────────────────────┬──────────────────────────────────┘
          │ /speak (8097)  │ /generate /expand_topic (8098)
          │ /transcribe (8099)                              
          ▼                ▼                                 
┌──────────────────┐  ┌────────────────────────────────────┐
│ TTS Server 8097  │  │ LLM Server 8098  (Flask)           │
│ Router           │  │ services/llm_client (7 provider)   │
│ ├ edge (云)      │  │ blueprints/                        │
│ ├ VibeVoice (本) │  │ ├ bp_generate (expand_topic / ...) │
│ └ Qwen TTS (本)  │  │ ├ bp_comfyui (image 3 引擎)        │
└──────────────────┘  │ └ ...                              │
                      └────────────────────────────────────┘
┌──────────────────┐  ┌────────────────────────────────────┐
│ ASR Server 8099  │  │ ComfyUI 8188 (可选外部)             │
│ Qwen3-ASR-0.6B   │  │ Flux2-Klein-4B 黑底白线粉笔风      │
│ + Silero VAD     │  └────────────────────────────────────┘
└──────────────────┘
```

---

## 目录结构

```
ppt-show/
├── README.md              本文档
├── v3/                    [当前最新版，推荐使用]
│   ├── backend/             Flask 后端（4 服务）
│   ├── frontend/            Vite + ES Modules
│   ├── config/config.yaml   统一配置
│   ├── models/              AI 模型权重（.gitignore，download_models.bat 下）
│   ├── docs/                完整文档
│   │   ├── QUICKSTART.md      三步上手
│   │   ├── USER_GUIDE.md      完整使用说明（14 章）
│   │   ├── UPGRADE_GUIDE.md   V1/V2 → V3 升级指南
│   │   ├── ARCHITECTURE.md    架构设计
│   │   ├── CONFIG_REFERENCE.md config.yaml 字段
│   │   ├── TROUBLESHOOTING.md 故障排查
│   │   ├── TTS_ENGINES.md     TTS 引擎对比
│   │   └── SESSION_*.md       开发会话记录
│   ├── start.bat            一键启动
│   ├── stop.bat             一键停止
│   └── download_models.bat  模型下载
├── v2/                    V2 模块化重建（演进的中间版本）
└── (根目录下是 V1 单体 HTML 遗留版，保留供参考)
```

---

## 文档导航

| 我想 | 看这里 |
|------|--------|
| 3 分钟跑起来 | [v3/docs/QUICKSTART.md](v3/docs/QUICKSTART.md) |
| 完整使用指南 | [v3/docs/USER_GUIDE.md](v3/docs/USER_GUIDE.md) |
| 从旧版升级 | [v3/docs/UPGRADE_GUIDE.md](v3/docs/UPGRADE_GUIDE.md) |
| 架构设计 | [v3/docs/ARCHITECTURE.md](v3/docs/ARCHITECTURE.md) |
| 配置细节 | [v3/docs/CONFIG_REFERENCE.md](v3/docs/CONFIG_REFERENCE.md) |
| 遇到问题 | [v3/docs/TROUBLESHOOTING.md](v3/docs/TROUBLESHOOTING.md) |
| TTS 引擎对比 | [v3/docs/TTS_ENGINES.md](v3/docs/TTS_ENGINES.md) |

---

## 技术栈

**前端**
- Vite 6.3 + ES Modules（零框架，原生 JS）
- 建筑极简设计系统（#1a1a1a + #c8a882 暖色 + 1px 细线）
- EventBus 事件驱动架构
- localStorage 讲义库持久化

**后端**
- Python 3.10+ + Flask 3.0
- 统一 LLM Provider 分发层（7 种）
- 统一图片引擎分发层（3 种）
- TTS Engine Router（fallback 链：vibevoice → qwen → edge）

**AI 集成**
- **LLM**：Claude CLI / OpenAI Codex / chat2api / GPT-5.4 / DeepSeek / Ollama
- **TTS**：edge-tts / VibeVoice-Realtime-0.5B / Qwen3-TTS
- **ASR**：Qwen3-ASR-0.6B + Silero VAD
- **Image**：ComfyUI Flux2-Klein-4B / 阿里云 Qwen-Image / Google Nano Banana 2

---

## 最新亮点（V3 · 2026-04）

- 顶部「讲解」命令面板入口
- 讲义库统一管理（预置 + 历史 + 删除）
- 多 LLM Provider（含 OAuth 免 Key 方案）
- 多图片引擎（含云端 Qwen + Nano Banana 2）
- 流式生成进度图表
- TTS 音画对齐（固定引擎 + tts:line-start 驱动字幕）
- 拓扑图联动当前段高亮
- 全部修复 V3 重构遗漏的事件接线

详见 [UPGRADE_GUIDE.md](v3/docs/UPGRADE_GUIDE.md)。

---

## 开发 / 贡献

```bash
# 后端热改
cd v3/backend && python llm_server.py

# 前端热改（Vite HMR 自动）
cd v3/frontend && npm run dev

# 测试
cd v3/backend && pytest tests/ -v
```

### 加新 LLM Provider

`v3/backend/services/llm_client.py` 里在 `llm_call()` 加分支 + 实现 `_llm_call_xxx` 函数 + config.yaml 加节点 + 前端 `index.html` 加 `<option>`。

### 加新图片引擎

`v3/backend/blueprints/bp_comfyui.py` 的 `gen_image()` 加 `engine` 分支。

---

## 许可证

开源（见 LICENSE 或根据实际情况补充）

---

## 关于

**作者**：你想猫（nieao）
**源码**：https://github.com/nieao/ppt-show
**反馈**：issues / PR 欢迎

有什么想加的模型、功能、场景，开个 issue 聊。
