# PPT Show v2 — 模块化重建

> 从 5343 行单体 HTML 重建为 Vite + ES Modules 模块化架构

## 快速启动

```bash
# 一键启动（ASR + LLM + 前端）
start.bat

# 一键停止
stop.bat
```

启动后自动打开 http://localhost:5173

## 架构对比

| 指标 | v1（原版） | v2（重建） |
|------|-----------|-----------|
| 最大文件 | test_full.html **5343 行** | playback.js **880 行** |
| 前端文件数 | 2 个 HTML | 18 个（12 模块 + 4 CSS + HTML + store + main） |
| 前端架构 | 单体 HTML + 内联 CSS/JS | Vite + ES Modules + EventBus |
| 后端架构 | Flask App Factory + 模块化 | 直接迁移（已是好架构） |
| 总代码量 | ~9000 行 | 9515 行 |
| 构建工具 | 无 | Vite（热更新 + proxy） |
| 模块通信 | 全局函数直接调用 | EventBus 事件解耦 |

## 目录结构

```
v2/
├── frontend/                    ← Vite + ES Modules
│   ├── index.html               ← 精简 DOM 骨架 (268行)
│   ├── package.json             ← vite 作为唯一依赖
│   ├── vite.config.js           ← dev server + 13 条 proxy 规则
│   ├── public/
│   │   └── pcm_processor.js     ← AudioWorklet 处理器
│   └── src/
│       ├── main.js              ← 入口：导入所有模块，按依赖顺序初始化
│       ├── store.js             ← 集中状态管理 + EventBus (270行)
│       ├── styles/
│       │   ├── tokens.css       ← 设计变量（建筑极简色彩体系）
│       │   ├── layout.css       ← 网格布局、左右分栏
│       │   ├── components.css   ← 全部组件样式
│       │   └── animations.css   ← @keyframes + 入场动画
│       ├── modules/
│       │   ├── outline.js       ← 大纲管理（翻页、编辑、删除）
│       │   ├── recorder.js      ← AudioWorklet + VAD 录音 + ASR
│       │   ├── ai-generator.js  ← AI 内容生成 + 备选预生成
│       │   ├── meme.js          ← ComfyUI 梗图 + Gallery + Slideshow
│       │   ├── tts.js           ← TTS 语音合成 + 播放队列
│       │   ├── playback.js      ← PlaybackEngine 状态机 + 3种Demo (880行)
│       │   ├── topic-expand.js  ← 话题一键展开（提纲/Demo模式）
│       │   ├── toolbar.js       ← 模式切换 + 工具栏 + 难度滑条
│       │   ├── topology.js      ← 知识拓扑图（力导向 SVG）
│       │   ├── remote.js        ← 远控 SSE 订阅 + 弹幕浮动
│       │   ├── book.js          ← 书籍导入 + 自学模式
│       │   └── drawer.js        ← 设置抽屉 + 方案管理 + 导出
│       └── utils/
│           └── helpers.js       ← sleep/escapeHTML/downloadFile
├── backend/                     ← Flask 模块化架构（从 v1 迁移）
│   ├── llm_server.py            ← App Factory 主入口 (端口 8098)
│   ├── asr_server.py            ← ASR 服务 (端口 8099)
│   ├── tts_server.py            ← TTS 代理
│   ├── book_parser.py           ← 书籍解析
│   ├── bilibili_danmaku.py      ← B站弹幕直连
│   ├── services/                ← 7 个共享业务逻辑模块
│   │   ├── llm_client.py        ← LLM 调用（Ollama/Claude CLI）
│   │   ├── prompts.py           ← 提示词常量
│   │   ├── utils.py             ← SSEBroadcaster + 工具函数
│   │   ├── session_manager.py   ← 线程安全会话管理
│   │   ├── danmaku_engine.py    ← 弹幕缓冲 + 话题聚类
│   │   ├── comfyui_client.py    ← ComfyUI 工作流管理
│   │   └── stream_generators.py ← 流式输出
│   ├── blueprints/              ← 6 个 Flask Blueprint 路由
│   │   ├── bp_generate.py       ← /generate, /summarize, /golden_quote 等
│   │   ├── bp_comfyui.py        ← /gen_image, /gen_image_status
│   │   ├── bp_remote.py         ← /api/commands(SSE), /api/session/*
│   │   ├── bp_danmaku.py        ← /api/danmaku/*, /api/bilibili/*
│   │   ├── bp_book.py           ← /api/book/upload, /api/book/generate
│   │   └── bp_misc.py           ← /health, /speak, /filter_sensitive
│   ├── tests/                   ← 50 个 pytest 测试
│   ├── img.json                 ← ComfyUI Flux2-Klein 工作流模板
│   └── requirements.txt         ← Python 依赖
├── start.bat                    ← 一键启动（端口清理+依赖检查+启动+开浏览器）
└── stop.bat                     ← 一键停止所有服务
```

## 三模式功能

### 演讲模式
- AI 金句 / 举例 / 解释 / 汇总（4种 tone）
- ComfyUI 黑底白线粉笔素描梗图
- 实时语音识别 + 转写字幕

### 教师模式
- 范例 / 金句 / 讲稿 / 测验
- 知识拓扑图（力导向 SVG）
- 7 级难度调节（幼儿园→研究生）
- 教师提词器（SSE 实时同步）

### 聊天模式
- 数据洞察 / 思维拓展 / 对立视角 / 行动建议
- 甲乙对话气泡
- AI 洞察卡片

## 模块通信设计

v2 使用 **EventBus 事件解耦**，替代 v1 的全局函数直接调用：

```
outline:changed  → meme 预生成 + 拓扑刷新
transcript:ready → AI 生成触发
tts:speak        → TTS 播放
ai:generate      → AI 内容生成
drawer:open      → 抽屉显示
playback:start   → Demo 播放
toolbar:setMode  → 模式切换
```

## 端口分配

| 服务 | 端口 | 说明 |
|------|------|------|
| Vite Dev Server | 5173 | 前端（proxy → 8098） |
| LLM Server | 8098 | Flask API + 远控 SSE |
| ASR Server | 8099 | Qwen3-ASR + Silero VAD |
| ComfyUI | 8188 | Flux2-Klein-9B（外部） |

## 开发

```bash
# 前端开发（热更新）
cd frontend && npm run dev

# 后端开发
cd backend && python llm_server.py

# 运行测试
cd backend && pytest tests/ -v
```

## 重建过程

使用**元认知自组织系统**（Meta-Cognition）驱动，5 个 Stage 流水线：

| Stage | 任务 | 并行度 |
|-------|------|--------|
| 1 | Vite 脚手架搭建 | 1 |
| 2 | CSS 提取 + HTML 结构 + 状态管理 + 后端迁移 | 4 路并行 |
| 3 | 8 个独立模块迁移 | 2 组并行 |
| 4 | 4 个依赖模块迁移 | 1 组 |
| 5 | main.js 接线 + start.bat + 验证 | 1 |
