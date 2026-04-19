# PPT Show V3

> 实时 AI 演讲辅助系统 · 默认使用微软 VibeVoice TTS · 小白友好

**一句话启动**：双击 `start.bat`，浏览器自动打开 http://localhost:5173。

---

## 📖 文档

- **🚀 [QUICKSTART.md](QUICKSTART.md)** — 三步上手（小白必看）
- **⚙️ [docs/CONFIG_REFERENCE.md](docs/CONFIG_REFERENCE.md)** — config.yaml 每个字段的详细说明
- **🏗️ [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)** — 系统架构 + 数据流
- **🎤 [docs/TTS_ENGINES.md](docs/TTS_ENGINES.md)** — 三 TTS 引擎对比
- **❓ [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md)** — 常见问题排查

## ⚡ V3 相比 V2 的改进

1. **默认 VibeVoice TTS** — 英文首帧 300ms，业界最快
2. **统一配置中心** — 所有可调项集中在 `config/config.yaml`
3. **智能语言路由** — 中文自动走 edge-tts（稳定），英文自动走 VibeVoice（高质量）
4. **三层降级** — 任意引擎失败自动降级，不影响使用
5. **一键启动** — `start.bat` 自动检查 10 项环境并给中文错误提示
6. **E2E 测试** — `tests/e2e/` 包含语料、10 用户画像、自动评分

## 📦 技术栈

- **前端**：Vite 6 + ES Modules + 12 个模块化组件
- **后端**：Flask + 三服务（LLM 8098 / ASR 8099 / TTS 8097）
- **TTS**：VibeVoice-Realtime-0.5B（默认）+ Qwen3-TTS + edge-tts
- **LLM**：本地 claude CLI（零 API 成本）
- **ASR**：SenseVoice

## 🎯 核心场景

1. **演讲模式** — 实时语音转写 + AI 金句/梗图/拓扑图
2. **教师模式** — 7 级难度知识拓扑 + TTS 自动朗读
3. **聊天旁听模式** — 对话内容 AI 补充
4. **书籍导入自学** — 上传 PDF/EPUB 自动生成课程
5. **教师提词器** — 主屏/副屏/手机/平板实时同步

## 🔧 开发

```bash
# 测试配置加载
cd v3 && python -c "from config.config_loader import load_config; print(load_config().tts.default_engine)"

# 测试 TTS 路由
cd v3/backend && python -m pytest ../tests/unit/test_tts_router.py

# E2E 全流程
cd v3/tests/e2e && python test_e2e.py --persona all
```
