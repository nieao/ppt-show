# Contributing to PPT Show

Thanks for helping improve PPT Show. This project is an AI lecture and presentation generation system with a Vite frontend, Flask backend services, optional local models, TTS, ASR, image generation, and playback tooling.

## Good first contributions

- Improve setup docs for Windows, macOS, or Linux.
- Add provider adapters for LLM, TTS, ASR, or image generation backends.
- Fix startup scripts and dependency checks.
- Improve generated lecture quality, subtitle sync, or playback behavior.
- Add tests for provider routing, config loading, and API endpoints.
- Report compatibility issues with local models, CUDA, ComfyUI, or CLI-based providers.

## Development setup

```bash
git clone https://github.com/nieao/ppt-show.git
cd ppt-show/v3
```

On Windows, use:

```cmd
download_models.bat
start.bat
```

For manual development, start the frontend and backend services from the `v3` folder. Model weights and generated outputs should stay local and must not be committed.

## Before opening a pull request

- Do not commit API keys, OAuth tokens, model weights, generated logs, or local `.env` files.
- Keep configuration values generic and use environment variable placeholders such as `${OPENAI_API_KEY}`.
- Update README or docs when changing setup, ports, providers, or user-facing workflows.
- Prefer small, focused pull requests with a clear description and screenshots or logs when relevant.

## Reporting issues

Please include:

- Operating system and Python/Node versions.
- Which providers are enabled, for example Claude CLI, Codex CLI, OpenAI API, edge-tts, Qwen, ComfyUI, or Ollama.
- The exact command you ran.
- Relevant logs with secrets removed.
- Screenshots or short recordings for UI/playback problems.
