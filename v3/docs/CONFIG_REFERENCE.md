# config.yaml 配置参考

> 所有字段的详细说明。修改 `config/config.yaml` 后重启服务生效。

## 环境变量覆盖

任何 yaml 字段都可以通过环境变量覆盖，命名规则：

```
PPTSHOW_<SECTION>__<KEY>=<value>
```

例：
```bash
set PPTSHOW_TTS__DEFAULT_ENGINE=vibevoice
set PPTSHOW_PORTS__TTS=9000
```

---

## ports — 服务端口

| 字段 | 默认 | 说明 |
|---|---|---|
| `frontend` | 5173 | 前端 Vite 开发服务器 |
| `llm` | 8098 | LLM 主 API 服务 |
| `asr` | 8099 | 语音识别 ASR 服务 |
| `tts` | 8097 | 文字转语音 TTS 服务 |

**端口冲突处理**：`start.bat` 会自动 kill 占用进程。

---

## tts — 文字转语音（V3 核心）

### tts.default_engine

| 值 | 含义 | 推荐场景 |
|---|---|---|
| `auto` **(默认)** | 按语言自动选，见 `auto_route` | 混合语言场景 |
| `vibevoice` | 强制走微软 VibeVoice | 英文演讲，追求首帧速度 |
| `qwen` | 强制走阿里 Qwen3-TTS | 中文高质量（需 GPU + transformers 4.57+） |
| `edge` | 强制走 edge-tts | 稳定兜底，无 GPU 场景 |

### tts.auto_route

当 `default_engine = auto` 时生效：

| 字段 | 默认 | 说明 |
|---|---|---|
| `chinese` | `edge` | 中文走的引擎（edge 最稳定） |
| `english` | `vibevoice` | 英文走的引擎（VibeVoice 最快） |

### tts.vibevoice — 微软 VibeVoice

| 字段 | 默认 | 说明 |
|---|---|---|
| `enabled` | `true` | 是否启用 |
| `model_path` | `./models/vibevoice-realtime-0.5b` | 模型路径（相对 v3/） |
| `device` | `cuda` | 推理设备（cuda/cpu） |
| `voice` | `alice` | 默认音色（alice=Emma 女声） |
| `max_text_length` | 500 | 单次最大文本长度 |
| `first_frame_timeout` | 5.0 | 首帧超时（秒） |

**可用音色**（25 个，英文 6 个 + 实验性多语言 19 个）：
- 英文：`carter` / `davis` / `emma` / `frank` / `grace` / `mike`
- 别名：`alice`(=Emma) / `default`(=Carter)
- 其他：`de_man` / `de_woman` / `fr_man` / `jp_woman` ... 等

### tts.qwen — 阿里 Qwen3-TTS

| 字段 | 默认 | 说明 |
|---|---|---|
| `enabled` | `true` | 是否启用 |
| `model_id` | `Qwen/Qwen3-TTS-12Hz-0.6B-CustomVoice` | HF 模型 ID |
| `device` | `cuda` | 推理设备 |
| `voice` | `Vivian` | 默认音色 |
| `wait_for_comfyui` | `true` | 等 ComfyUI 空闲（避免 VRAM 抢） |
| `comfyui_url` | `http://localhost:8188` | ComfyUI 地址 |
| `max_wait_seconds` | 60 | 最长等待秒数 |

**可用音色**（7 个）：
- `Vivian` (女·明亮) / `Serena` (女·温柔)
- `Uncle_Fu` (男·低沉) / `Dylan` (男·北京) / `Eric` (男·成都)
- `Ryan` (男·英文动感) / `Aiden` (男·英文阳光)

**已知问题**：Qwen3-TTS 需要 `transformers>=4.57`，但 VibeVoice 需要 `transformers==4.51.3`，二者冲突。V3 默认用 VibeVoice + edge-tts 组合。

### tts.edge — 微软 edge-tts

| 字段 | 默认 | 说明 |
|---|---|---|
| `enabled` | `true` | 是否启用（强烈建议保持 true 作为兜底） |
| `voice` | `zh-CN-XiaoxiaoNeural` | 默认音色 |
| `rate` | `+0%` | 语速调整 |
| `timeout` | 30 | 请求超时 |

**可用音色**（常用，完整列表见 `engines/edge_engine.py`）：
- 中文：`xiaoxiao` / `xiaoyi` / `yunjian` / `yunxi` / `yunxia` / `yunyang`
- 英文：`jenny` / `guy` / `aria` / `davis`

---

## llm — 大语言模型

| 字段 | 默认 | 说明 |
|---|---|---|
| `provider` | `claude-cli` | 提供商 |
| `model` | `claude-sonnet-4-5-20250514` | 模型 ID |
| `timeout` | 120 | 请求超时 |
| `max_tokens` | 4096 | 最大 token |

**provider 选项**：
- `claude-cli` ⭐ — 本地 claude CLI，零 API 成本（需先装 claude）
- `claude-api` — Anthropic 官方 API（需 API Key）
- `openai` — OpenAI API（需 API Key）
- `mock` — 假数据（开发用）

---

## asr — 语音识别

| 字段 | 默认 | 说明 |
|---|---|---|
| `model` | `SenseVoice` | ASR 模型 |
| `language` | `auto` | 语言：auto/zh/en |
| `device` | `cuda` | 推理设备 |

---

## features — 功能开关

| 字段 | 默认 | 说明 |
|---|---|---|
| `bilibili_danmaku` | `false` | B 站弹幕直连（直播场景） |
| `comfyui_meme` | `true` | ComfyUI 梗图生成 |
| `book_import` | `true` | 书籍导入自学 |
| `teleprompter` | `true` | 教师提词器 |
| `remote_control` | `true` | 远程控制（手机/平板同步） |

---

## logging — 日志

| 字段 | 默认 | 说明 |
|---|---|---|
| `level` | `INFO` | DEBUG / INFO / WARNING / ERROR |
| `file` | `./logs/v3.log` | 日志文件 |
| `max_size_mb` | 10 | 单文件最大 |
| `backup_count` | 3 | 保留几个备份 |
