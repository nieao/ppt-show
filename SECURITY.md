# Security Policy

PPT Show can connect to local CLI tools, local model services, cloud AI APIs, TTS/ASR engines, and optional image generation backends. Please treat configuration and logs carefully.

## Supported versions

Security fixes target the latest `v3` code on the `master` branch.

## Secrets and local data

Do not commit:

- API keys, OAuth access tokens, cookies, or session tokens.
- `.env` files or machine-specific config files.
- Model weights or downloaded model directories.
- Generated audio, transcripts, logs, or user lecture history that may contain private content.

The repository uses environment variable placeholders such as `${OPENAI_API_KEY}`, `${GEMINI_API_KEY}`, and `${DASHSCOPE_API_KEY}`. Keep real values in your shell environment or local `.env` files only.

## Reporting a vulnerability

If you find a vulnerability, please open a private report if GitHub private vulnerability reporting is enabled. Otherwise, contact the maintainer with a minimal reproduction and avoid publishing exploit details until there is a fix.

Useful details include:

- Affected commit or version.
- Operating system and enabled providers.
- Whether the issue involves local file access, command execution, provider credentials, generated content, or browser playback.
- Steps to reproduce with secrets removed.
