# v4-bridge · 桥接管家

> 把老板的「你看着办」翻成员工的「明确清单」

独立模块。验证好了再合并到 v4 主路径。

## 一句话

老板原话 → Claude CLI 展开为 8-12 张可勾选任务卡 → 每张卡可一键派给最合适的人 + 看到「给 ta 的定制版任务说明」。

## 端口（独立于 v4）

| 服务 | 端口 |
|---|---|
| Backend (Flask) | 8298 |
| Frontend (Vite) | 5373 |

可与 v4（5273 / 8197 / 8198 / 8199）和 v3 / 系统服务并行不冲突。

## 启动

```cmd
cd v4-bridge
start.bat
```

浏览器自动打开 `http://localhost:5373`。

## 三主题 UI（顶部右上 switcher）

- **arch** — 建筑极简（默认，跟 v3/v4 同语言）
- **term** — 终端绿字 + 等宽 + 扫描线
- **split** — 圣画双列（左老板写 / 右员工读，演示场景最强）

主题选择 localStorage 持久化（`bridge_theme`）。

## 后端路由

| 路由 | 方法 | 用途 |
|---|---|---|
| `/health` | GET | 服务存活 + 当前 ability 库人数 |
| `/bridge/expand` | POST | `{text, context?}` → `{brief, intent, cards[]}` |
| `/bridge/match` | POST | `{card, members?}` → `{ranked[]}` 1-2 人 + 定制 brief |
| `/bridge/members` | GET | 列出能力库 |

LLM 调用走 **本地 Claude CLI subprocess**（订阅版免 API Key），与 v4 一致。

## 数据

- `data/ability_mock.json` — 5 个 mock 成员（张三 / 李四 / 王五 / 赵六 / 你想猫），每人含 skills / style / history / avoid / load 字段
- 后续替换为真实成员库时，结构保持一致即可

## 设计决策

1. **不依赖 v4** — `bridge_server.py` 内嵌简化版 Claude CLI 调用，独立项目独立跑
2. **MVP 只做 S1+S2** — 老板展开 + 员工匹配两个核心场景
3. **不做 S3 早安联动** — 第二版接到 v4 管家时再做
4. **JSON 容错解析** — `parse_json_loose` 能从 markdown 围栏 / 解释文字里提 JSON
5. **三主题同后端** — 前端只 CSS 切换，逻辑零分支

## 合并到 v4 的路线

- 阶段 1（当前）：独立跑，验证产品价值
- 阶段 2：把 `bp_bridge` 注册到 v4 LLM server (8198)，前端 `bridge.js` 嵌入 v4 作为 systemMode='bridge'
- 阶段 3：跟 v4 管家联动 — 管家的"今天该看 X"卡 → 一键桥接展开为任务清单

## 已知未做

- 公司资料库 RAG（接你已有的"外部知识过滤系统"）
- 真实成员库 CRUD UI
- 任务卡导出（Markdown / 飞书 / Notion）
- 多轮澄清（如果老板指令太模糊，AI 反问 1 句）
