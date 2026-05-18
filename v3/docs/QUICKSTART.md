# PPT Show V3 Quickstart

This guide gets the V3 system running locally.

## Requirements

- Windows is the best-tested path today.
- Python 3.10+
- Node.js 18+
- A browser for the Vite frontend
- Optional: Claude CLI, Codex CLI, Ollama, ComfyUI, or cloud provider API keys
- Optional: CUDA GPU and local model packages for ASR/local TTS/image generation

## One-click Windows startup

```cmd
cd v3
start.bat
```

Then open:

```text
http://localhost:5173
```

Click the lecture button at the top, enter a topic, and wait for generation and playback.

## Default startup behavior

`start.bat` starts the lightweight main path by default:

| Service | Port | Purpose |
| --- | ---: | --- |
| Frontend | 5173 | Vite browser app |
| TTS | 8097 | Text-to-speech routing, with edge-tts fallback |
| LLM | 8098 | Lecture generation and provider routing |

ASR is optional because it needs heavier local model/runtime dependencies. To start it:

```cmd
set PPT_SHOW_ENABLE_ASR=1
start.bat
```

When enabled, ASR uses port `8099` and reports runtime/model availability at:

```text
http://localhost:8099/health
```

## Optional local model downloads

```cmd
cd v3
download_models.bat
```

Model weights are intentionally not stored in Git. Use `download_models.bat` or place downloaded models under `v3/models/`. The `.gitignore` excludes model directories and common weight formats.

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

## Troubleshooting

- If the browser does not open, visit `http://localhost:5173` manually.
- If a port is occupied, edit `v3/config/config.yaml` or stop the conflicting process.
- If local CUDA models fail, keep ASR disabled and use the default edge-tts path for a quick smoke test.
- If provider calls fail, confirm the CLI is logged in or the required environment variable exists.

## Open source notes

Before sharing logs or examples publicly, remove API keys, local paths, private lecture content, and generated files that include personal data.
