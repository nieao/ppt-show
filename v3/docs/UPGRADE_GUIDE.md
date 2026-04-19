# V3 升级说明（从 V1 / V2 → V3）

> 发布日期：2026-04-19
> 分支：v2-upgrade
> 一句话：**一句话输入知识点 → 全自动生成完整课件 + 同步播放**

---

## 一、为什么要升级

| 维度 | V1 / V2 | V3 |
|------|---------|-----|
| 入口 | 藏在抽屉里，先建大纲再开录音 | **顶部「讲解」按钮**，输入「牛顿第二定律」即出完整课件 |
| LLM | 仅 Claude CLI / Ollama | **7 种 provider**：Claude / Codex OAuth / chat2api / OpenAI API / DeepSeek / Ollama / Mock |
| 图片 | 仅本地 ComfyUI | **3 种引擎**：ComfyUI / 阿里云 Qwen-Image / Google Nano Banana 2 |
| TTS | auto 路由（句内会切引擎，声音变化）| 强制锁定 edge + XiaoxiaoNeural，音画对齐 |
| 讲义复用 | 每次重新生成 | **讲义库**（用户生成自动入库 + 预置范例，点演示随时回放）|
| 生成反馈 | 黑盒等待 | **流式 log + 进度条 + 圆点动态**（连接 AI / 大纲 / 知识体系 / 讲稿 / 完善）|
| 事件接线 | v3 重构遗漏，TTS/字幕/拓扑/梗图不联动 | **全部重接**（tts:speak / recorder:addTLine / ai:generate / outline:goto / topology:highlight / meme:genFirst）|
| 拓扑图 | 无联动 | **随段高亮对应知识节点** |
| 字幕 | 每段 300ms 飞速滚过 | **由 TTS 驱动**（`tts:line-start` → 字幕同步出现）|

---

## 二、重大新增

### 2.1 顶部「讲解」按钮（核心入口）

暖色高亮的命令面板入口。点击弹出浮窗：

- 大输入框（衬线字体，暖色下划线聚焦）
- 6 个预设话题快捷点：语文·岳阳楼记 / 物理·牛顿第二定律 / 数学·二次函数 / 生物·光合作用 / 化学·元素周期表 / 历史·鸦片战争
- 回车或点「开始讲解」即触发

对应文件：
- `frontend/src/modules/lecture.js`（新增）
- `frontend/index.html` 浮窗 DOM
- `frontend/src/styles/components.css` 浮窗样式

### 2.2 实时生成 log + 进度图表

浮窗里同时展示：

```
生成知识体系              8712 字 · 90%
[=========== 90% ===========]
● ● ● ● ○

21:04:46 ✓ 连接 AI · 首字 8712 字节
21:05:33 ✓ 生成大纲 · 5 段
21:05:33 ✓ 生成知识体系 · 322 字
21:05:33 ✓ 生成讲稿 · 5 段 · 40 句
21:06:16 ⏳ 完善内容
```

**五阶段推断**（基于流式 JSON 增量解析）：
1. 连接 AI
2. 生成大纲（增量渲染 01-0n 列表）
3. 生成知识体系（前 200 字预览）
4. 生成讲稿（段数 / 句数动态计数，括号深度匹配准确截取 `transcripts: [...]`）
5. 完善内容

### 2.3 讲义库（Library）

**顶部「演示」按钮** → 右侧弹出统一讲义库：

- 预置 4 项：水的三态变化 / 光合作用与能量 / 通用演讲 Demo / AI 会取代程序员吗
- 用户生成：`expand_topic` 成功后**自动入库** localStorage（最多 20 条，同名覆盖）
- 徽章区分：暖色填充「生成」vs 边框「范例」
- 用户项带 × 删除按钮
- **任意系统模式**点「演示」都弹此库，点击时自动切到对应模式

对应文件：
- `frontend/src/modules/lecture-library.js`（新增）
- `frontend/src/modules/playback.js` 的 `_showDemoChooser` / `runLesson` / `startDemo`

### 2.4 多 LLM Provider

`backend/services/llm_client.py` 重写为 provider 分发架构：

| provider | 说明 | 依赖 |
|----------|------|------|
| `claude-cli` | Claude 订阅版本地 CLI | 免 Key |
| `codex-cli` | OpenAI Codex CLI（OAuth 登录）| 免 Key |
| `openai-web` | chat2api 本地网关 | accessToken |
| `openai` | GPT-5.4 官方 API | `OPENAI_API_KEY` |
| `deepseek` | DeepSeek（兼容 OpenAI）| `DEEPSEEK_API_KEY` |
| `ollama` | 本地 Ollama | 免 |
| `mock` | 假数据测试 | 免 |

前端抽屉下拉选择，localStorage 持久化。

### 2.5 多图片引擎

`backend/blueprints/bp_comfyui.py` 扩展 `engine` 参数：

| engine | 说明 | Key |
|--------|------|-----|
| `comfyui` | 本地 Flux2-Klein（原有）| 免 |
| `qwen` | 阿里云 DashScope qwen-image-plus | `DASHSCOPE_API_KEY` |
| `nanobanana2` | Gemini 3.1 Flash Image | `GEMINI_API_KEY` |

云引擎同步返回图片，落到 `_SYNC_IMAGES` 内存缓存；`/comfyui_image` 代理端点统一对外。

---

## 三、修复清单（v3 重构遗漏）

v2→v3 重构时遗漏大量事件接线，今日全部补齐：

| 事件 | 原状 | 修复 |
|------|------|------|
| `tts:speak` | **无 listener**（所有 emit 进黑洞） | `tts.js` init 补 listener |
| `recorder:addTLine` | 无 listener | `recorder.js` init 补 |
| `ai:generate` | 无 listener + genAI 空壳函数 | `ai-generator.js` 重实现完整 `genAI` → 调 `/generate` 流式渲染 `.ai-card` |
| `outline:goto` / `outline:render` | 无 listener（大纲标题不切换）| `outline.js` init 补 |
| `toolbar:setSystemMode/setTone/setMode` | listener 取 `data.mode` 但 emit 传 string | 兼容 string + object |
| `meme:genFirst` / `meme:pregenForTitle` 等 | 无 listener | `meme.js` init 补 |
| `topology:highlight` | 有 listener 但无人 emit | `playback.js` 每段开头 emit 当前段 text |
| `/api/expand_topic` 404 | 前端误加 `/api` 前缀 | 改 `fetch('/expand_topic')` |
| `/api/gen_topology` 404 | 同上 | 改 `fetch('/gen_topology')` |

### 3.1 TTS 死循环 bug

`tts.js` 内部 `emit('tts:speak')` 与我新加的 `on('tts:speak')` 互相触发 → 内部事件名改为 `tts:line-start`（TTS → 外部，专门用于字幕同步），外部调用继续用 `tts:speak`。

### 3.2 autoSpeakSlide 干扰 Demo

`outline.goOutline` 会调 `autoSpeakSlide`，优先朗读 AI 生成的金句内容。Demo 播放时和 playback 控制的原文讲稿冲突 — 加 `demoRunning` guard：Demo 期间 playback 独占朗读。

### 3.3 字幕与 TTS 不对齐

v2：playback 每句 `sleep(300)` 就推下一句，字幕飞速滚过，TTS 还在慢慢播。
v3：
- playback 不主动 addTLine
- TTS 开始播某句时 emit `tts:line-start` → recorder 同步 addTLine
- playback 调 `_waitTTSAdvance()`（等 TTS 队列消化到 ≤1 才推进）
- TTS fetch 强制传 `engine='edge' + voice='zh-CN-XiaoxiaoNeural'`，**不再中英混排切换引擎导致声音变化**

### 3.4 三个点击 bug

顶部工具栏按钮**完全没绑 handler**：

- `#demoBtn`（演示）— `playback.js init` 补 `startDemo`
- `#drawerBtn`（教学设置）— `drawer.js init` 补 `openDrawer`
- `.ai-empty` 占满区域拦截点击 — CSS 加 `pointer-events: none`

### 3.5 comfyuiAvailable 永远 false

初始值 false 且**从无地方设 true**，`pregenFirstMeme` 永远 return。meme.js init 里默认设 true，失败由请求端处理。

### 3.6 梗图尺寸放大

`.left-meme img` 从 100×100 → **180×180**；右栏展开时 70×70 → 120×120。

### 3.7 讲义库启动时隐藏

点演示启动后，`runLesson / runTeacherDemo / runScienceDemo` 都清空 `aiArea.innerHTML`，讲义库选择卡立即消失，AI 卡片接管。滚动条用 `scrollbar-width: none` 全浏览器兼容隐藏。

### 3.8 JSON 解析容错

`_sanitize_llm_json` 自动清洗中文引号 `""` → `「」`、去 markdown 围栏、去尾逗号。修复 Teacher prompt 生成岳阳楼记时 LLM 嵌套引号破坏 JSON 的问题。

### 3.9 timeout 调优

`llm_call` 加 `timeout` 参数（默认 120，重型 240）。`/expand_topic` SSE 路径 180 → 240。

---

## 四、架构变化

### 前端模块（新增/重写）

```
frontend/src/modules/
├── lecture.js               [新] 讲解浮窗 + 流式 log
├── lecture-library.js       [新] 讲义库（预置 + localStorage 历史）
├── playback.js              [重写] PlaybackEngine + runLesson + _showDemoChooser + _waitTTSAdvance
├── ai-generator.js          [重写 genAI] 完整 fetch /generate + 流式渲染 .ai-card
├── tts.js                   [改] 补 on(tts:speak) 监听 + 固定 edge 引擎 + tts:line-start 事件
├── recorder.js              [改] 补 on(recorder:addTLine) + on(tts:line-start)
├── outline.js               [改] 补 on(outline:goto/render) + autoSpeakSlide demoRunning guard
├── topology.js              [改] /gen_topology fetch URL 去 /api 前缀
├── drawer.js                [改] 补 #drawerBtn 绑定 + LLM/图片引擎下拉
├── toolbar.js               [改] 三个 setXxx 监听器兼容 string/object
└── meme.js                  [改] comfyuiAvailable=true + 6 个 meme: 事件监听
```

### 后端

```
backend/
├── services/llm_client.py    [重写] 多 provider 分发（7 种）
├── blueprints/
│   ├── bp_comfyui.py         [重写] engine 参数分发（comfyui/qwen/nanobanana2）
│   └── bp_generate.py        [改] prompt JSON 规则加强 + timeout 240
└── services/utils.py         [改] parse_llm_json 加 _sanitize_llm_json
```

### 配置

```yaml
# v3/config/config.yaml 新增节点
providers:
  llm:
    codex_cli: { cmd, default_model }
    openai_web: { base_url, api_key, default_model }
    openai: { base_url, api_key, default_model }
    deepseek: { base_url, api_key, default_model }
    ollama: { base_url, default_model }
  image:
    qwen: { api_key, default_model, size, negative_prompt }
    nanobanana2: { api_key, default_model }
```

---

## 五、升级步骤

### 5.1 从 V2 升级

```bash
cd v3
# 1) 拉最新代码（或 git pull 到 v2-upgrade 分支）
# 2) 安装依赖
pip install -r backend/requirements.txt
cd frontend && npm install && cd ..
# 3) 下载模型（首次）
download_models.bat
# 4) 启动
start.bat
```

### 5.2 从 V1 升级

V1 是单体 HTML 架构（`test_full.html` 5343 行），直接用 V3 新目录结构，**不兼容原有 localStorage 数据**。建议：

- 老数据导出为 Markdown（V1 抽屉里「导出 MD」）
- V3 里用「讲解」浮窗重新生成

### 5.3 配置 API Key（可选）

如果要用 OpenAI / DeepSeek / 云图片引擎，编辑 `v3/config/config.yaml`：

```yaml
providers:
  llm:
    openai:
      api_key: sk-proj-xxxxx
    deepseek:
      api_key: sk-xxxxx
  image:
    qwen:
      api_key: sk-xxxxx
    nanobanana2:
      api_key: AIzaSyxxxxx
```

或设 `OPENAI_API_KEY` / `DEEPSEEK_API_KEY` / `DASHSCOPE_API_KEY` / `GEMINI_API_KEY` 环境变量。

### 5.4 首次体验

1. `start.bat` → 浏览器自动打开 http://localhost:5173
2. 顶部点「讲解」（暖色按钮）
3. 输入「物理老师讲牛顿第二定律」→ 点「开始讲解」
4. 等 1-2 分钟（Claude CLI 冷启动）→ 课件自动播放

---

## 六、已知限制

- **首字时间长**：Claude CLI / GPT 思考时间 30-90 秒，浮窗前 30-50s 会停在「正在连接 AI」。
- **ComfyUI 首图慢**：Flux2-Klein 9B 约 30-60s 生成一张。
- **TTS 固定中文女声**：目前锁定 `zh-CN-XiaoxiaoNeural`，英文会有腔调。切换在 `config.yaml` 的 `tts` 节点。
- **24 GB 模型**：v3/models/ 已加入 .gitignore，通过 `download_models.bat` 下载。
- **Flask dev server**：单线程开发模式，不适合生产部署。生产用 gunicorn + uvicorn。

---

## 七、下一步规划

- 统一 `emit/on` 改为类型化的 bus（避免 string 直传/对象直传混乱）
- 讲义库增加"重命名 / 导出 / 标签"
- 拓扑图点击节点跳转对应段播放
- 多人同时在线（WebRTC 或 Y.js）
- 生产化（Dockerfile + 反向代理 + systemd）

---

## 八、参考文档

- `QUICKSTART.md` — 三步上手
- `USER_GUIDE.md` — 完整使用说明（14 章）
- `ARCHITECTURE.md` — 架构设计
- `CONFIG_REFERENCE.md` — config.yaml 字段详解
- `TROUBLESHOOTING.md` — 故障排查
- `TTS_ENGINES.md` — TTS 引擎对比
- `SESSION_2026-04-12.md` — V2→V3 初版重构会话记录
- `SESSION_2026-04-19.md` — 今日修复会话记录（本升级的详细过程）
