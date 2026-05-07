# 架构文档

## 全景图

```
┌─────────────────────────────────────────────────────────────┐
│                     浏览器（前端 Vite）                     │
│                   http://localhost:5173                     │
│  ┌─────────┐ ┌──────────┐ ┌────────┐ ┌──────┐ ┌──────────┐  │
│  │outline  │ │recorder  │ │ai-gen  │ │ meme │ │ tts.js   │  │
│  │drawer   │ │remote    │ │playback│ │book  │ │toolbar   │  │
│  └─────────┘ └──────────┘ └────────┘ └──────┘ └──────────┘  │
│              ↕ (store.js EventBus)                          │
└──────────────────────────┬──────────────────────────────────┘
                           │ HTTP/SSE
        ┌──────────────────┼──────────────────┐
        ↓                  ↓                  ↓
┌──────────────┐  ┌──────────────┐  ┌──────────────┐
│ LLM Server   │  │ ASR Server   │  │ TTS Server   │
│ :8098        │  │ :8099        │  │ :8097        │
│ llm_server   │  │ asr_server   │  │ tts_server   │
│              │  │              │  │              │
│ blueprints/  │  │ SenseVoice   │  │ engines/     │
│  generate    │  │ + VAD        │  │  router.py   │
│  book        │  │              │  │  ├ vibevoice │
│  comfyui     │  │              │  │  ├ qwen      │
│  danmaku     │  │              │  │  └ edge      │
│  remote      │  │              │  │              │
│  misc        │  │              │  │              │
│ services/    │  │              │  │              │
│  llm_client  │  │              │  │              │
│  prompts     │  │              │  │              │
│  stream_gen  │  │              │  │              │
└──────┬───────┘  └──────────────┘  └──────┬───────┘
       │                                   │
       ↓                                   ↓
 ┌──────────┐                      ┌────────────────┐
 │claude CLI│                      │VibeVoice-0.5B  │
 │(subprocess)                     │(local cuda)    │
 │          │                      │Qwen3-TTS       │
 │ComfyUI   │                      │(local cuda)    │
 │:8188     │                      │edge-tts        │
 │(optional)│                      │(cloud)         │
 └──────────┘                      └────────────────┘
```

## 请求流程：TTS 为例

```
用户点击"朗读"
  ↓
frontend/tts.js speakText(text)
  ↓ POST /tts {text, engine:"auto"}
tts_server.py /tts route
  ↓
TTSRouter.synthesize(text, engine="auto")
  ↓
_pick_initial(text, "auto")
  ↓ detect_language(text) → "zh"/"en"
  ↓
auto_route 选引擎："chinese" → edge | "english" → vibevoice
  ↓
构建降级顺序 [first, ...其他]
  ↓
依次 try:
  1. engine.is_available() 检查
  2. engine.synthesize() 实际生成
  3. 异常 → 下一档降级
  ↓
TTSResult(audio_bytes, mime, engine, voice, duration_ms)
  ↓
Flask Response (audio/wav 或 audio/mpeg)
  ↓
frontend 拿到 blob → new Audio() → 播放
```

## 关键设计决策

### 1. 为什么用引擎抽象层而不是硬编码 if/else？

v2 的 tts_server.py 是 `if engine=="qwen": ... elif engine=="edge": ...` 硬编码风格。V3 改为引擎类 + Router 模式：

- **扩展性**：加第 4 个引擎只需实现 `TTSEngine` 基类
- **一致性**：所有引擎都有 `is_available() / synthesize() / health()` 相同接口
- **降级逻辑集中**：Router 一处处理，不散落各 endpoint
- **可测试性**：可以 mock 单个引擎

### 2. 为什么 VibeVoice 默认但中文走 edge？

这是 **"默认 VibeVoice" + "实际效果优先"** 的平衡：

- 满足用户明确要求：默认引擎是 VibeVoice
- 尊重官方说明：VibeVoice 中文不稳定（multilingual experimental）
- 保护用户体验：`auto_route.chinese = edge` 让中文场景走稳定的云端
- 可切换：用户可以改 `auto_route.chinese = vibevoice` 强制全走 VibeVoice

### 3. 为什么配置用 yaml + env 双层？

- **yaml**：开发者和小白改起来直观，带注释
- **环境变量**：容器/CI 部署时覆盖，不改文件
- **代码默认**：yaml 缺失或字段缺失时自动用 `DEFAULTS`

### 4. 为什么三进程而不是合并单进程？

- **隔离性**：TTS 崩溃不影响 LLM 和 ASR
- **资源控制**：TTS 和 Qwen3-TTS 可以独立 kill 释放 VRAM
- **开发友好**：调试某个服务时不用重启全部
- **符合 v2**：最小化改动，降低迁移成本

## 模块依赖图

```
config.yaml
    ↓
config_loader.py ← (single source of truth)
    ↓
tts_server.py
    ↓
engines/router.py
    ↓
engines/base.py (abstract)
    ↓
├─ vibevoice_engine.py → vibevoice (pypi from github)
├─ qwen_engine.py      → qwen_tts
└─ edge_engine.py      → edge-tts (cloud)
```

## 数据流：一次完整演讲

```
1. 用户点录音
2. frontend/recorder.js 开始采集
3. AudioWorklet → VAD 检测语音段
4. 每段 → POST /asr (asr_server)
5. ASR 返回文字 → store.transcript 累积
6. AI 模式触发 → POST /generate (llm_server)
7. LLM 流式返回 SSE → 前端逐 token 渲染
8. 触发 TTS → POST /tts (tts_server)
9. Router 选引擎 → 生成音频
10. 前端播放 + 触发下一段
```
