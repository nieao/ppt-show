# 记忆驱动Agent交流 — GitHub竞品对比

> 2026-03-20 调研

## 直接竞品

| 项目 | Stars | 核心思路 | 与我们的差异 |
|------|-------|---------|-------------|
| **Stanford Generative Agents** | 17k+ | 25个Agent在小镇生活，记忆流+反思+规划 | 侧重社会模拟，非个人记忆塑形 |
| **Microsoft TinyTroupe** | 8k+ | TinyPerson人设+TinyWorld环境，多Agent对话 | 人设是手工定义，非记忆驱动 |
| **Project Sid (Altera)** | 1k+ | 1000+ Agent在Minecraft中涌现文化 | 游戏环境，非对话场景 |
| **AI Persona Lab** | 200+ | Streamlit多人设群聊+知识图谱 | 最接近，但无记忆增量实验 |

## 记忆基础设施

| 项目 | Stars | 核心能力 |
|------|-------|---------|
| **Letta (MemGPT)** | 50k+ | core/archival/recall三级记忆，Agent自编辑 |
| **Mem0** | 50k+ | 向量+KV+图三级存储，多层级记忆 |
| **MemoryOS (BAI-LAB)** | 1k+ | OS式层级记忆，LoCoMo提升49% |

## 我们的差异化

**现有项目都没做的事**：用真实人类数据(Twin-2K-500)的记忆注入同一个LLM，对比证明"记忆是人格的核心变量"。

我们的独特点：
1. **记忆增量实验** — 50→200→500条记忆，找到"变成真人"的拐点
2. **Agent代理社交** — 两个Agent替主人判断是否值得认识
3. **复用现有ASR/TTS** — 支持语音参与实验，不只是文字
4. **建筑极简可视化** — 实时展示记忆命中和对话差异
