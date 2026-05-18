# PPT Show V3 Quickstart

This guide gets the V3 system running locally.

## Requirements

- Windows is the best-tested path today.
- Python 3.10+
- Node.js 18+
- A browser for the Vite frontend
- Optional: CUDA GPU for local ASR/TTS/image generation models
- Optional: Claude CLI, Codex CLI, Ollama, ComfyUI, or cloud provider API keys

## One-click Windows startup

```cmd
cd v3
download_models.bat
start.bat
```

Then open:

```text
http://localhost:5173
```

Click the lecture button at the top, enter a topic, and wait for generation and playback.

## Default services

| Service | Port | Purpose |
| --- | ---: | --- |
| Frontend | 5173 | Vite browser app |
| TTS | 8097 | Text-to-speech routing |
| LLM | 8098 | Lecture generation and provider routing |
| ASR | 8099 | Speech recognition |
| ComfyUI | 8188 | Optional image generation backend |

Ports can be changed in `v3/config/config.yaml`.

## Running without API keys

The default setup is designed to work with local or CLI-based providers where possible:

- `claude-cli` for Claude CLI subscription usage
- `codex-cli` for Codex OAuth usage
- `edge-tts` for free cloud TTS
- `mock` provider for testing UI flows without model calls

Cloud providers use environment variables. Examples:

```cmd
set OPENAI_API_KEY=your_key_here
set DEEPSEEK_API_KEY=your_key_here
set DASHSCOPE_API_KEY=your_key_here
set GEMINI_API_KEY=your_key_here
```

Do not write real keys into tracked files.

## Local model downloads

Model weights are intentionally not stored in Git. Use `download_models.bat` or place downloaded models under `v3/models/`. The `.gitignore` excludes model directories and common weight formats.

## Troubleshooting

- If the browser does not open, visit `http://localhost:5173` manually.
- If a port is occupied, edit `v3/config/config.yaml` or stop the conflicting process.
- If local CUDA models fail, switch TTS/ASR providers to `edge` or `mock` for a quick smoke test.
- If provider calls fail, confirm the CLI is logged in or the required environment variable exists.

## Open source notes

Before sharing logs or examples publicly, remove API keys, local paths, private lecture content, and generated files that include personal data.
