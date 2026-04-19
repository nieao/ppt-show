# TTS 引擎详解

V3 内置三个 TTS 引擎，各有特点，互相降级。

## 对比一览

| 特性 | VibeVoice | Qwen3-TTS | edge-tts |
|---|---|---|---|
| **首帧延迟** | ~300ms ⭐ | 2-5s | 1-3s |
| **中文质量** | 实验性 ⚠️ | 优秀 ⭐ | 良好 |
| **英文质量** | 优秀 ⭐ | 良好 | 良好 |
| **GPU 需求** | ~2GB | ~4GB | 0 |
| **联网需求** | 无 | 无 | **需要** |
| **模型大小** | 2GB | 1.2GB | 0 |
| **离线可用** | ✅ | ✅ | ❌ |
| **音色数** | 25 | 7 | 数十 |
| **License** | MIT | Apache 2.0 | 微软服务 |

## 1. VibeVoice-Realtime-0.5B（默认）

### 来源
- **HuggingFace**: `microsoft/VibeVoice-Realtime-0.5B`
- **GitHub**: https://github.com/microsoft/VibeVoice
- **论文**: ICLR 2026 Oral

### 架构
- **backbone**: Qwen2 (24 层, 896 hidden)
- **acoustic tokenizer**: 7.5 Hz 超低帧率
- **diffusion head**: 4 层 DDPM
- 输出 24 kHz WAV

### 优点
- **业界最快首帧**（官方 200-300ms）
- 流式文本输入支持
- 0.5B 轻量，CPU 可用（虽然慢）
- MIT License 商用友好

### 限制
- ⚠️ **中文不稳定**（官方说明：multilingual experimental）
- 25 个内置音色，无中文音色
- 需要 `flash_attention_2` 达到最佳速度（可回退 sdpa）
- 代码依赖 github 源码（pypi 版是老的 1.5B）

### 适用场景
- 英文演讲、英文课程
- 对延迟敏感的场景（实时提词、Demo）
- 无 GPU 或 GPU 内存紧张

### 音色映射

| 别名 | 实际文件 | 性别 | 语言 |
|---|---|---|---|
| alice ⭐默认 | en-Emma_woman | 女 | 英 |
| default | en-Carter_man | 男 | 英 |
| carter | en-Carter_man | 男 | 英 |
| davis | en-Davis_man | 男 | 英 |
| emma | en-Emma_woman | 女 | 英 |
| frank | en-Frank_man | 男 | 英 |
| grace | en-Grace_woman | 女 | 英 |
| mike | en-Mike_man | 男 | 英 |

## 2. Qwen3-TTS-CustomVoice

### 来源
- **HuggingFace**: `Qwen/Qwen3-TTS-12Hz-0.6B-CustomVoice`
- **License**: Apache 2.0

### 优点
- **中文最强**，7 个中文人声
- 中英文都支持
- 表现力丰富（北京腔、成都腔、英文动感/阳光）

### 限制
- 需要 **transformers >= 4.57.3**（和 VibeVoice 的 4.51.3 冲突）
- 约 4GB VRAM
- 首帧延迟 2-5 秒（需全句生成）

### 已知冲突
V3 默认不激活 Qwen3-TTS，因为装了它会破坏 VibeVoice。

**手动启用方法**：
```bash
# 1. 升级 transformers
pip install transformers==4.57.3
# 2. 接受 VibeVoice 不可用
# 3. 编辑 config.yaml:
#    tts.default_engine: qwen
#    tts.vibevoice.enabled: false
```

### 音色

| 音色 | 特点 |
|---|---|
| Vivian ⭐默认 | 女声、明亮 |
| Serena | 女声、温柔 |
| Uncle_Fu | 男声、低沉醇厚 |
| Dylan | 男声、北京 |
| Eric | 男声、成都 |
| Ryan | 男声、英文动感 |
| Aiden | 男声、英文阳光 |

## 3. edge-tts（兜底）

### 来源
- 微软 Edge 浏览器的 TTS 服务
- Python 包：`pip install edge-tts`

### 优点
- **零 GPU、零本地模型**
- 中英日韩德法西俄等多语言稳定支持
- 质量良好（不及前两者但稳定）
- 数十音色可选

### 限制
- **需要联网**（每次调用都要云端请求）
- 首帧 1-3 秒（网络往返）
- 受微软 TOS 限制（研究/个人用）

### 适用场景
- 无 GPU 环境
- 中文场景的默认选择（V3 默认路由）
- 其他引擎失败时的终极兜底

### 音色（部分）

| 别名 | 完整 ID | 语言 | 性别 |
|---|---|---|---|
| xiaoxiao ⭐默认 | zh-CN-XiaoxiaoNeural | 中 | 女 |
| xiaoyi | zh-CN-XiaoyiNeural | 中 | 女 |
| yunjian | zh-CN-YunjianNeural | 中 | 男 |
| yunxi | zh-CN-YunxiNeural | 中 | 男 |
| yunxia | zh-CN-YunxiaNeural | 中 | 男(少年) |
| yunyang | zh-CN-YunyangNeural | 中 | 男(成熟) |
| jenny | en-US-JennyNeural | 英 | 女 |
| guy | en-US-GuyNeural | 英 | 男 |
| aria | en-US-AriaNeural | 英 | 女 |
| davis | en-US-DavisNeural | 英 | 男 |

## 降级链

```
engine=auto → 按语言选 → 尝试 → 失败 → 下一档
                                ↓
               [vibevoice → qwen → edge]
```

举例：
- 英文 + VibeVoice 模型文件缺失 → 降级 Qwen（不可用）→ 降级 edge ✅
- 中文 + edge 网络断开 → 降级 VibeVoice（中文质量差）→ 最终可能失败
- 中文 + VibeVoice 强制指定 → 尝试 VibeVoice（可能出乱码）→ 降级 edge

## 性能实测（RTX 5090）

| 场景 | 引擎 | 首帧 | 总耗时 | 音频大小 |
|---|---|---|---|---|
| 英文短句 (27字) | VibeVoice | ~200ms | 4.4s | 172 KB |
| 英文长句 (60字) | VibeVoice | ~200ms | 2.5s | 83 KB |
| 中文短句 (30字) | edge | ~800ms | 1.8s | 33 KB |
| 中文长句 (80字) | edge | ~1.5s | 2.2s | 45 KB |

> 注：VibeVoice 首次调用 +24s 模型加载，后续常驻 GPU。
