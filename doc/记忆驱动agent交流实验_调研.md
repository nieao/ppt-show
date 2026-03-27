# 记忆驱动Agent交流实验 — 开源数据集调研

> 2026-03-20 调研

## 核心实验目标

用不同人的真实记忆/人格数据塑造不同的Agent，让Agent之间或Agent与人之间对话，验证"记忆是Agent的核心护城河"这一假设。

---

## 一、最适合实验的数据集（按优先级）

### 1. Twin-2K-500（哥伦比亚大学）⭐ 首选
- **地址**: https://huggingface.co/datasets/LLM-Digital-Twin/Twin-2K-500
- **内容**: 2,058名真实参与者回答500+问题，涵盖人口统计、Big Five人格、认知能力、经济偏好、行为实验
- **规模**: 2,058人 × 500问题，平均每人2.42小时
- **语言**: 英文
- **为什么首选**: 专门为构建LLM数字孪生体设计，可以benchmark不同记忆注入方法（prompt/RAG/微调）的效果差异

### 2. CharacterLLM — Experience Reconstruction ⭐ 方法论参考
- **地址**: https://github.com/choosewhatulike/trainable-agents
- **内容**: 9个历史人物的"经验重建"数据（贝多芬、凯撒、埃及艳后等）
- **Pipeline**: 人物profile → LLM提取场景 → 扩展为完整对话场景
- **为什么重要**: 展示了如何从任意人物资料构建记忆数据的完整流程，我们可以用同样方法处理真实用户数据

### 3. MSC — Multi-Session Chat（Meta）⭐ 最贴近真实场景
- **地址**: https://parl.ai/projects/msc/
- **内容**: 人-人多session聊天，间隔数小时到数天，每session标注"对对方的重要了解"
- **规模**: 5 sessions × 多段对话
- **为什么重要**: 最接近真实的"跨session记忆积累"，展示人如何在多次对话中逐渐了解对方

### 4. CPED — 中文个性情感对话 ⭐ 中文首选
- **地址**: https://github.com/scutcyr/CPED
- **内容**: 392个说话者（40部电视剧），标注Big Five人格 + 13种情绪 + 19种对话行为
- **规模**: 12K对话，133K话语（含音频视频特征）
- **语言**: 中文
- **为什么重要**: 中文场景最佳选择，有完整人格五因素标注

### 5. ChatHaruhi — 聊天春日 ⭐ 中文角色扮演
- **地址**: https://github.com/LC1332/Chat-Haruhi-Suzumiya
- **内容**: 32个中英文影视/动漫角色，23K剧本对话 + 27K生成对话
- **规模**: 54K对话
- **语言**: 中文+英文
- **为什么重要**: 展示了从文本提取角色记忆 + prompt控制的方法

---

## 二、记忆系统架构参考

### Letta（原MemGPT）
- **地址**: https://github.com/letta-ai/letta
- **架构**: core memory（人格/关系） + archival memory（长期知识） + recall memory（对话历史）
- **核心设计**: agent可以自编辑自己的记忆

### Mem0
- **地址**: https://github.com/mem0ai/mem0
- **功能**: 自动从对话中提取用户偏好和记忆，向量检索

### PersonaHub（腾讯AI Lab）
- **地址**: https://huggingface.co/datasets/proj-persona/PersonaHub
- **规模**: 10亿persona（发布3.7亿），自动从网页策展

---

## 三、评测基准

| 数据集 | 测什么 | 规模 |
|--------|--------|------|
| LoCoMo (Snap) | 超长期对话记忆 | 10段×300轮，7512 QA |
| LongMemEval | 5种长期记忆能力 | 500题，~115K tokens |
| LLM-Personas | 人格一致性（39种量表） | 693问×115维度 |

---

## 四、元资源
- [Awesome-Memory-for-Agents（清华）](https://github.com/TsinghuaC3I/Awesome-Memory-for-Agents)
- [Awesome-LLM-Role-Playing-with-Persona](https://github.com/Neph0s/awesome-llm-role-playing-with-persona)
- [Awesome-Personalized-LLM](https://github.com/HqWu-HITCS/Awesome-Personalized-LLM)
