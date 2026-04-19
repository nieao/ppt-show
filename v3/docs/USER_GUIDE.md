# PPT Show V3 使用说明

> 版本：2026-04-19 · 适配 v2-upgrade 分支
> 面向：第一次使用的老师 / 讲者 / 开发者

---

## 一、这是什么

一个"一句话输入话题 → 自动生成完整课件 + 同步朗读 + 配图 + 拓扑图 + 字幕"的 AI 讲课助手。三种系统模式：

- **演讲模式**：TED 风格金句/举例/解释/汇总
- **教师模式**：范例/金句/讲稿/测验 + 知识拓扑图
- **聊天模式**：双人对话 + 数据洞察卡片

内置**讲义库**：用户生成的课件自动入库 + 4 个预置范例可反复回放。

---

## 二、快速启动

### 前置依赖

| 软件 | 最低版本 | 备注 |
|------|----------|------|
| Python | 3.10+ | 装时勾选 Add to PATH |
| Node.js | 18+ | — |
| Git | 任意 | — |
| Chrome / Edge | 任意 | 播放音频与浏览器自动化 |
| NVIDIA GPU | 可选 | 仅本地 TTS / ASR 重型模型需要，有 CUDA 12.x |

### 第一次运行

```cmd
:: 项目目录：v3/
:: 1) 下载模型（首次一次，2GB 左右）
download_models.bat

:: 2) 启动全部服务（4 个后台窗口）
start.bat
```

启动完成后自动打开 http://localhost:5173。

若 `start.bat` 闪退，用四条命令分别在四个终端里启动：

```cmd
cd v3/backend & python tts_server.py     :: 端口 8097
cd v3/backend & python llm_server.py     :: 端口 8098
cd v3/backend & python asr_server.py     :: 端口 8099
cd v3/frontend & npx vite --host         :: 端口 5173
```

### 停止

```cmd
stop.bat
```

---

## 三、服务与端口

| 服务 | 端口 | 作用 |
|------|------|------|
| Frontend | 5173 | 主界面（Vite dev server） |
| TTS | 8097 | 语音合成（edge-tts / VibeVoice / Qwen）|
| LLM | 8098 | 内容生成（Claude CLI / GPT / DeepSeek / Ollama）|
| ASR | 8099 | 语音识别（Qwen3-ASR / Silero VAD）|
| ComfyUI | 8188 | 本地图片生成（可选，外部运行）|

---

## 四、核心功能

### 1. 一键知识讲解（最常用入口）

**顶部工具栏「讲解」按钮**（暖色高亮）→ 浮窗输入话题：

- 直接输入：`语文老师讲《岳阳楼记》` / `物理老师讲牛顿第二定律`
- 点预设快捷：6 个一键话题（语文/物理/数学/生物/化学/历史）
- 按 Enter 或点「开始讲解」

浮窗里**实时进度图表**：

```
⏳ 连接 AI              00:30
✓  生成大纲 · 5 段       00:45
✓  生成知识体系 · 293 字
⏳ 生成讲稿 3/5 段 · 24 句
·  完善内容

[=========90%===========]
● ● ● ● ○
```

生成完成后浮窗自动关闭，自动：
1. 切到教师模式
2. 填大纲
3. 启动 PlaybackEngine 逐段朗读播放
4. 课件自动入库（下次「演示」可回放）

一句话生成耗时：~60-120 秒（取决于 LLM）。

### 2. 讲义库（演示按钮）

**顶部「演示」按钮** → 右侧弹出讲义库选择卡：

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

- **[生成]** 徽章 = 用户历史课件（localStorage 保存，× 按钮删除）
- **[范例]** 徽章 = 预置 Demo（不可删）
- 点任意一项 → 自动切对应系统模式 → 开始播放
- 任何系统模式下点「演示」都会弹此库

### 3. 播放过程

每段课件播放时：

- **左上大纲**：当前段号 + 标题（01 → 02 → 03...）
- **左中梗图**：ComfyUI / Qwen / Nano Banana 生成的 180×180 黑底白线插图
- **左下字幕**：TTS 逐句同步显示（音画对齐，不飞速跑过）
- **右上拓扑图**：知识点网络 + 当前段相关节点高亮
- **右中 AI 卡片**：每 5 句触发一张「范例 / 金句 / 讲稿 / 测验」卡片，流式填充
- **底部控制条**：◀ ❚❚ ▶ ■ 段落进度 + 当前/总段数

### 4. 三种系统模式

| 模式 | 左侧 | 右侧 AI 卡片 tone | 触发条件 |
|------|------|-------------------|----------|
| 演讲 | 大纲 + 梗图 | 金句 / 举例 / 解释 / 汇总 | 抽屉「演讲模式」|
| 教师 | 大纲 + 梗图 + 知识拓扑图 | 范例 / 金句 / 讲稿 / 测验 | 抽屉「教师模式」|
| 聊天 | 对话气泡 | 数据 / 延展 / 反驳 / 行动 | 抽屉「聊天模式」|

在教师模式下，左栏右侧会显示 7 级难度滑条（幼儿园 → 研究生），AI 生成的内容难度会按此调整。

---

## 五、AI 模型与引擎切换

### 打开「教学设置」抽屉 → AI 模型与引擎

两个下拉：

#### LLM 模型（文本生成）

| 选项 | 说明 | 需要的 Key |
|------|------|----------|
| Claude CLI（订阅版，免 Key）| 本地 claude 命令，默认推荐 | 免 |
| OpenAI Codex CLI（OAuth）| 本地 codex 命令，OAuth 登录一次 | 免 |
| ChatGPT 网页（chat2api）| 走 chat2api 本地网关代理 ChatGPT 会话 | OAuth accessToken |
| OpenAI GPT-5.4 API | OpenAI 官方 API | `OPENAI_API_KEY` |
| DeepSeek | DeepSeek API（兼容 OpenAI 协议）| `DEEPSEEK_API_KEY` |
| Ollama 本地 | 本地 Ollama 模型 | 免 |
| Mock（测试）| 假数据 | 免 |

#### 图片引擎（梗图生成）

| 选项 | 说明 | Key |
|------|------|-----|
| ComfyUI 本地（Flux2-Klein）| 本地 ComfyUI，首图 30-60s | 免（要本地 ComfyUI 运行）|
| 阿里云 Qwen-Image | DashScope qwen-image-plus | `DASHSCOPE_API_KEY` |
| Google Nano Banana 2 | Gemini 3.1 Flash Image | `GEMINI_API_KEY` |

选择会**自动保存到 localStorage**，下次打开浏览器延续。

### Key 配置方式

#### 方式 A：config.yaml（推荐）

编辑 `v3/config/config.yaml` 的 `providers` 节点：

```yaml
providers:
  llm:
    openai:
      base_url: https://api.openai.com/v1
      api_key: sk-proj-xxxxxxxxxxxx         # 直接填
      default_model: gpt-5.4                # 可选 gpt-5.4-mini / gpt-5.4-pro
    deepseek:
      base_url: https://api.deepseek.com/v1
      api_key: sk-xxxxxxxxxxxx
      default_model: deepseek-chat          # 或 deepseek-reasoner
    openai_web:
      base_url: http://localhost:8080/v1    # chat2api 地址
      api_key: ${OPENAI_WEB_TOKEN}          # 或直接填 accessToken
      default_model: gpt-5.4
    codex_cli:
      cmd: codex.cmd
      default_model: gpt-5.4

  image:
    qwen:
      api_key: sk-xxxxxxxxxxxx
      default_model: qwen-image-plus-2026-01-09
      size: "1024*1024"
    nanobanana2:
      api_key: AIzaSyxxxxxxxxxxxx
      default_model: gemini-3.1-flash-image
```

改完 **重启 LLM 服务**（`stop.bat` → `start.bat`）生效。

#### 方式 B：环境变量

```powershell
# PowerShell 永久设置
[Environment]::SetEnvironmentVariable("OPENAI_API_KEY", "sk-...", "User")
[Environment]::SetEnvironmentVariable("DEEPSEEK_API_KEY", "sk-...", "User")
[Environment]::SetEnvironmentVariable("DASHSCOPE_API_KEY", "sk-...", "User")
[Environment]::SetEnvironmentVariable("GEMINI_API_KEY", "AIza...", "User")
```

config.yaml 里用 `${OPENAI_API_KEY}` 语法引用，不暴露 key 在代码里。

#### 方式 C：OAuth 免 Key

**Codex CLI（推荐，最简单）**：

```cmd
npm install -g @openai/codex   :: 全局安装
codex login                     :: 浏览器弹 OAuth，登录一次
:: 之后前端选「OpenAI Codex CLI（OAuth）」直接用
```

**chat2api**：搭建一个本地网关（`https://github.com/lanqian528/chat2api`），浏览器 F12 拿到 `accessToken` 填 config。

---

## 六、TTS 语音配置

### 默认

- 引擎：**edge-tts**（微软云端免费，网络必需）
- 音色：`zh-CN-XiaoxiaoNeural`（中文女声）
- 速度：100%

**固定引擎**设计：前端调 `/speak` 时强制传 `engine: 'edge'`，**防止中英混排句子触发 auto 路由切换到 vibevoice**（避免声音变化）。

### 切换音色/引擎

改 `v3/config/config.yaml` 的 `tts` 节点：

```yaml
tts:
  default_engine: edge           # 或 vibevoice / qwen
  edge:
    voice: zh-CN-XiaoxiaoNeural  # 可选: Xiaoyi / Yunjian / Yunxi / Yunyang
    rate: "+0%"                  # +50% / -20% 等
  vibevoice:                     # 本地英文高质量
    enabled: true
    voice: alice                 # emma / carter / davis 等 25 个
```

前端切换：抽屉的 LLM 下拉**只影响文本生成**，TTS 引擎在 config.yaml 里统一。

### 朗读开关

顶部工具栏「朗读：开」按钮手动切换。默认开启。**讲义演示启动时强制开 TTS**，避免用户关掉后看不到同步字幕。

---

## 七、抽屉设置详解

点顶部「教学设置」按钮打开抽屉，从上到下：

### 1. 系统模式
切换演讲 / 教师 / 聊天三种模式。

### 2. AI 模型与引擎
见第五节。

### 3. 话题一键展开（旧入口，建议改用顶部「讲解」按钮）
输入框 + 「提纲模式」/「Demo 模式」两按钮。提纲模式只填大纲等真人朗读；Demo 模式自动生成讲稿并播放。

### 4. 导入书籍（教师模式可见）
上传 PDF / DOCX / TXT / EPUB / MOBI，AI 自动按章节切片 + 生成讲解。

### 5. 演讲提纲
手动维护大纲列表（无 AI 时用）。

### 6. 热词 / 专有名词
ASR 识别时替换错误词：`错误词=正确词` 格式。多项目分别保存。

### 7. 知识库
粘贴课程相关的知识文本，AI 生成时会参考这里的内容。

### 8. 方案管理
把当前大纲+热词+知识库保存为一个"方案"（localStorage），可多方案切换。

### 9. 导出文档
导出当前课件为 Markdown 或 HTML 文档（含完整转写、AI 生成内容）。

---

## 八、键盘与快捷操作

| 按键 | 作用 |
|------|------|
| ← / ↑ | 上一段 |
| → / ↓ | 下一段 |
| 双击左侧大标题 | 编辑当前段标题 |
| 浮窗 Esc | 关闭浮窗 |
| 浮窗 Enter | 提交输入 |

---

## 九、提词器（副屏 / 手机 / 平板）

顶部「提词器」按钮 → 打开独立窗口 `http://localhost:8099/teleprompter`。

- 通过 SSE 实时同步当前段标题 + 讲稿
- 可拖到第二显示器 / 手机浏览器访问本机 IP:8099/teleprompter

---

## 十、常见问题

### Q1：点「讲解」后「正在连接 AI」几十秒不动

**原因**：Claude CLI / GPT 首次响应慢，通常 30-60 秒才开始吐数据。后端已收到请求。

**对策**：耐心等 60-120 秒。如超过 4 分钟仍无进展，看后端日志是否有报错。

### Q2：TTS 有时声音变化

**已修**：前端强制锁定 `engine=edge + voice=zh-CN-XiaoxiaoNeural`，不会再切换。若仍有变化，检查 `v3/config/config.yaml` 的 `tts.default_engine` 是否被改为 `auto`。

### Q3：字幕和朗读不同步

**已修**：playback 通过 `_waitTTSAdvance()` 等 TTS 队列消化；字幕由 `tts:line-start` 事件驱动 `addTLine()`，音频开始播时字幕才出现。**不要多次快速点「演示」**，会触发多个 playback 实例冲突。

### Q4：拓扑图没出现

**检查**：
- 教师模式才显示拓扑区域（演讲 / 聊天模式隐藏）
- 大纲长度 ≥ 3 段才会自动生成拓扑
- 后端 LLM 必须在线（/gen_topology 调 LLM 生成节点）

### Q5：梗图不出来

**检查**：
- ComfyUI 8188 是否运行（Flux2-Klein 模型加载占 4-6 GB VRAM）
- 首图生成 30-60s 属正常，耐心等
- 云引擎（Qwen / Nano Banana）需 Key 配置正确

### Q6：浏览器音频没声

首次点击任何按钮后才解锁音频（浏览器自动播放策略）。若仍无声：

- 检查音量与系统默认输出设备
- F12 控制台搜 `[TTS]` 看是否有 `播放被阻止`

### Q7：8097/8098/8099 端口被占

`stop.bat` 会清空；或手动 `netstat -ano | findstr :端口` + `taskkill /F /PID xxx`。

---

## 十一、目录结构速查

```
v3/
├── backend/              后端 Flask 多服务
│   ├── llm_server.py     LLM 主 API (8098)
│   ├── tts_server.py     TTS (8097)
│   ├── asr_server.py     ASR (8099)
│   ├── services/         共享业务逻辑
│   │   ├── llm_client.py   多 provider 分发（claude-cli/codex-cli/openai/deepseek/ollama/mock）
│   │   ├── prompts.py      提示词常量
│   │   └── ...
│   ├── blueprints/       Flask 路由
│   │   ├── bp_generate.py    /generate /expand_topic /gen_topology ...
│   │   ├── bp_comfyui.py     /gen_image 多引擎（comfyui/qwen/nanobanana2）
│   │   └── ...
│   └── engines/          TTS/ASR 引擎路由器
├── frontend/             前端 Vite + ES Modules
│   └── src/modules/
│       ├── lecture.js        讲解浮窗 + 流式 log
│       ├── lecture-library.js 讲义库（预置 + 历史）
│       ├── playback.js       PlaybackEngine 状态机
│       ├── tts.js            TTS 前端播放
│       ├── meme.js           梗图 + 画廊
│       ├── topology.js       知识拓扑图
│       └── ...
├── config/
│   └── config.yaml       主配置（端口/TTS/LLM/providers/ASR）
├── models/               VibeVoice / Qwen 模型权重（~24 GB）
├── logs/                 运行日志
├── docs/                 文档目录
│   ├── QUICKSTART.md       三步上手
│   ├── USER_GUIDE.md       本文档（完整使用说明）
│   ├── ARCHITECTURE.md     架构设计
│   ├── CONFIG_REFERENCE.md config.yaml 字段详解
│   ├── TROUBLESHOOTING.md  故障排查
│   └── TTS_ENGINES.md      TTS 引擎对比
├── start.bat             一键启动
├── stop.bat              一键停止
└── download_models.bat   首次模型下载
```

---

## 十二、一分钟上手清单

1. 装 Python / Node.js / Git
2. `download_models.bat` 下模型
3. `start.bat` 启动
4. 浏览器自动打开 http://localhost:5173
5. 顶部点「讲解」
6. 输入`语文老师讲《岳阳楼记》`
7. 等 1-2 分钟 → 听课件自动朗读 + 看动画同步

就这么简单。

---

## 十三、扩展开发

### 加新的 LLM provider

改 `v3/backend/services/llm_client.py`：

1. 在 `llm_call()` 里加新 `p == "xxx"` 分支
2. 写 `_llm_call_xxx(system_prompt, user_prompt, ...)` 函数
3. `config.yaml` 的 `providers.llm.xxx` 加配置项
4. 前端 `index.html` 加新 `<option value="xxx">` 到下拉

### 加新图片引擎

改 `v3/backend/blueprints/bp_comfyui.py`：

1. `gen_image()` 里加 `engine in ("xxx",)` 分支
2. 写 `_gen_image_xxx()` 函数调对应 API
3. `config.yaml` 的 `providers.image.xxx` 加配置项

### 加新 TTS 引擎

看 `v3/backend/engines/` 下的 `edge_engine.py` / `qwen_engine.py` 作为模板，继承 `TTSEngine` 基类。注册到 `engines/router.py` 的 `FALLBACK_CHAIN`。

---

## 十四、反馈与支持

项目在 v2-upgrade 分支持续迭代。遇到问题：

1. 查 `v3/logs/v3.log` 后端日志
2. 浏览器 F12 看 console
3. `v3/docs/TROUBLESHOOTING.md` 对照排查表

今晚修复清单详见 `v3/docs/SESSION_2026-04-19.md`。
