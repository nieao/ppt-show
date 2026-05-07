# PPT Show V4

V3 的延续。在 V3 全功能之上叠加两大能力：

1. **高级模式（聊天）** — 对话过程中动态长出思维导图，节点可点击下钻，AI 参考内容收紧到 150 字
2. **主动 Agent 管家** — 项目卡片 + APScheduler 定时主动说话 + SSE 消息流 + 提及自动高亮卡片

V3 现有的 演讲 / 教师 / 聊天 三种 systemMode 行为完全保持不变，新功能默认关闭。

## 端口

| 服务 | 端口 | 来源 |
|---|---|---|
| Frontend (Vite) | 5273 | v3 +100 |
| LLM | 8198 | v3 +100 |
| ASR | 8199 | v3 +100 |
| TTS | 8197 | v3 +100 |

可与 v3 并行运行不冲突。

## 启动

```cmd
cd v4
start.bat
```

浏览器自动打开 `http://localhost:5273`。

## 高级模式（聊天）

工具栏右上角点齿轮 → 出现「高级模式：关」按钮 → 点亮变暖色「高级模式：开」（localStorage 持久化）。

切到聊天模式 + 高级开后：

- 每组对话后，后端 `/gen_topo_from_dialogue` 提炼 1-2 个新概念节点，画到右侧思维导图
- 点击任意节点 → 后端 `/expand_node` 围绕该节点生 2-3 子节点（节点附近增量布局，不重跑全局）
- 洞察卡片走 `/gen_chat_insight` 路由 + `max_chars=150`（修了 v3 一个隐藏 bug：ai:generateChatInsight 事件无监听导致洞察空跑）

关闭高级模式 = v3 行为完全一致。

## 主动管家

工具栏「管家」按钮 → 进入独立 layout：

- **左侧**：项目卡片列（手动添加 名称 / 路径 / 描述）
- **右侧**：管家消息流，时间戳 + 文本气泡
- **底部**：输入框，Enter 发送
- **TTS**：默认朗读 Agent 主动消息（用户自己说的不读）

### 默认触发器

每天 09:00 自动播报，从项目列表挑 1-3 个生成「今天该看 X、Y、Z」。可在 `/steward/triggers` 加自定义 cron。

### 后端 API

| 路由 | 方法 | 用途 |
|---|---|---|
| `/steward/projects` | GET / POST | 列出 / 新增项目 |
| `/steward/projects/<id>` | PATCH / DELETE | 更新 / 删除 |
| `/steward/triggers` | GET / POST | 列出 / 新增触发器 |
| `/steward/triggers/<id>` | DELETE | 删除触发器 |
| `/steward/poke` | POST | 手动 / 内部推一条消息 |
| `/steward/events` | GET (SSE) | 消息流 |

数据存 `v4/data/steward.json`（git 忽略，用户私有）。

## 端到端测试

```cmd
node _e2e_smoke.cjs
```

需先 `start.bat` 跑起 LLM(8198) + Vite(5273)。脚本默认 13 个断言全过：

- 页面加载 + 模块 init
- 高级模式开关 + localStorage 持久化
- 系统模式切换（演讲 / 教师 / 聊天 / 管家）
- 管家 layout 显示 + 项目卡片 + SSE 消息 + 提及高亮 + 用户对话双气泡
- 高级模式 3 个新路由 wired

## 架构

```
v4/
├── backend/
│   ├── blueprints/
│   │   ├── bp_generate.py     # 加了 /gen_topo_from_dialogue, /expand_node
│   │   └── bp_steward.py      # 新: 管家 CRUD + SSE + APScheduler
│   └── llm_server.py          # 注册 bp_steward + start_scheduler()
├── frontend/src/modules/
│   ├── topology.js            # 加了 mergeTopology / expandNode / 高级监听
│   ├── ai-generator.js        # 加了 genChatInsight (修 v3 隐藏 bug)
│   ├── toolbar.js             # 加了 setAdvancedMode + steward 模式
│   └── steward.js             # 新: 项目卡片 + 消息流 + SSE
├── data/steward.json          # 项目 + 触发器 + 事件日志
└── .screenshots/              # E2E 自动截图（不入库）
```

## 已知未做（后续）

- 管家「主动准备东西」「进展跟推」两类触发：需要追踪用户活动 / 长期记忆，下一阶段
- 项目状态变化检测（git commits / CI 状态）：触发器框架已就绪，加 trigger.type='git_watch' 即可
- 用户输入 → LLM 自然回话：当前是 echo 占位，接 `/generate` 路由即可（核心 wired up，加 50 行代码）
