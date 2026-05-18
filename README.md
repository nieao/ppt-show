# PPT Show

AI lecture and presentation generation system. Enter a topic, then PPT Show generates a structured lecture with synchronized narration, captions, visual cards, images, and a knowledge topology.

PPT Show is designed for low-friction local use: it can run through Claude CLI or Codex CLI without API keys, uses `edge-tts` as the default lightweight narration path, and supports optional local/cloud providers for LLMs, TTS, ASR, and image generation.

[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)
[![V3](https://img.shields.io/badge/current-V3-c8a882.svg)](v3/docs/QUICKSTART.md)

## Quick Start

```cmd
cd v3
start.bat
```

Open:

```text
http://localhost:5173
```

Click the top lecture button, enter a topic such as `物理老师讲牛顿第二定律`, and wait for generation and playback.

For details, see [V3 Quickstart](v3/docs/QUICKSTART.md).

## What It Does

- Generates teaching outlines, knowledge summaries, lecture scripts, and playback-ready sections.
- Plays synchronized narration and captions.
- Shows AI cards, examples, summaries, and knowledge topology highlights while the lecture plays.
- Keeps a lecture library with generated and preset examples.
- Supports presentation, teacher, and chat-style modes.
- Routes LLM calls through Claude CLI, Codex CLI, OpenAI-compatible APIs, DeepSeek, Ollama, ChatGPT web gateway, or mock mode.
- Routes TTS through edge-tts by default, with optional local VibeVoice/Qwen paths.
- Supports optional ASR and image generation integrations.

## V3 Architecture

```text
Browser frontend (Vite + ES modules)
  lecture panel, playback, captions, topology, library
        |
        | /generate, /expand_topic
        v
LLM backend (Flask, port 8098)
  provider routing, generation endpoints, ComfyUI/image routes
        |
        | /speak
        v
TTS backend (Flask, port 8097)
  edge-tts fallback, optional VibeVoice/Qwen engines

Optional:
ASR backend (Flask, port 8099)
ComfyUI image backend (default port 8188)
```

## Services

| Service | Default port | Default behavior |
| --- | ---: | --- |
| Frontend | 5173 | Started by `start.bat` |
| TTS | 8097 | Started by `start.bat`, uses edge-tts fallback |
| LLM | 8098 | Started by `start.bat` |
| ASR | 8099 | Optional, set `PPT_SHOW_ENABLE_ASR=1` before startup |
| ComfyUI | 8188 | Optional external service |

ASR is intentionally optional in the open source startup path because local ASR models require heavier model/runtime dependencies.

## Configuration

Main configuration lives in:

```text
v3/config/config.yaml
```

Cloud providers read secrets from environment variables such as:

```cmd
set OPENAI_API_KEY=your_key_here
set DEEPSEEK_API_KEY=your_key_here
set DASHSCOPE_API_KEY=your_key_here
set GEMINI_API_KEY=your_key_here
```

Do not commit real API keys, OAuth tokens, logs, model weights, or generated private content.

## Optional Local Models

Model weights are not stored in Git. To download supported local assets:

```cmd
cd v3
download_models.bat
```

Local model features may require extra packages such as `torch`, `torchaudio`, `transformers`, `huggingface_hub`, provider-specific model packages, and a compatible GPU setup.

## Documentation

| Need | Document |
| --- | --- |
| Run V3 | [v3/docs/QUICKSTART.md](v3/docs/QUICKSTART.md) |
| User guide | [v3/docs/USER_GUIDE.md](v3/docs/USER_GUIDE.md) |
| Upgrade notes | [v3/docs/UPGRADE_GUIDE.md](v3/docs/UPGRADE_GUIDE.md) |
| Architecture | [v3/docs/ARCHITECTURE.md](v3/docs/ARCHITECTURE.md) |
| Config reference | [v3/docs/CONFIG_REFERENCE.md](v3/docs/CONFIG_REFERENCE.md) |
| Troubleshooting | [v3/docs/TROUBLESHOOTING.md](v3/docs/TROUBLESHOOTING.md) |
| TTS engines | [v3/docs/TTS_ENGINES.md](v3/docs/TTS_ENGINES.md) |

## Development

```bash
cd v3/backend
python llm_server.py
```

```bash
cd v3/frontend
npm install
npm run dev
```

For the Windows one-click path, use `v3/start.bat` and `v3/stop.bat`.

## Contributing

Pull requests are welcome. Good areas for contribution include:

- Provider adapters for LLM, TTS, ASR, and image generation.
- Cross-platform startup scripts.
- Tests for config loading, provider routing, and API endpoints.
- Playback polish, caption sync, and generated lecture quality.
- Documentation for local model setup and GPU compatibility.

See [CONTRIBUTING.md](CONTRIBUTING.md) and [SECURITY.md](SECURITY.md).

## License

MIT. See [LICENSE](LICENSE).
