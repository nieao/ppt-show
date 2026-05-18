# Codex for Open Source Application Draft

## Primary maintainer

GitHub: https://github.com/nieao

I maintain a group of open-source AI developer and agent tools focused on local-first AI workflows, Codex/Claude productivity, multi-agent experimentation, knowledge visualization, and AI-generated presentations.

## Repositories

### 1. claude-monitor

Repository: https://github.com/nieao/claude-monitor

Claude Monitor is a real-time monitoring dashboard for Claude Code sessions, agent teams, and usage analytics. It tracks active/recent/idle sessions across projects, visualizes agent topology and inter-agent message flows, previews conversation turns, and provides global analytics for model usage, token consumption, and team coordination.

Why it matters:

- It helps developers understand and debug agentic coding workflows.
- It makes multi-agent work observable instead of opaque.
- It is directly useful for maintainers who run many AI coding sessions across repositories.

Codex usage plan:

- Triage issues and reproduce user reports from local session/log data.
- Review PRs that touch log parsing, session state, and WebSocket streaming.
- Add cross-platform support and safer filesystem handling.
- Use Codex Security for local data handling, path traversal, log redaction, and dashboard exposure risks.

### 2. ppt-show

Repository: https://github.com/nieao/ppt-show

PPT Show is an AI lecture and presentation generation system. A user enters a topic, then the system generates a structured lecture with synchronized narration, captions, visual cards, optional images, and a knowledge topology. V3 has a Vite frontend, Flask backend services, provider routing, CLI/API/local model integrations, and an optional ASR path.

Why it matters:

- It explores local-first AI content generation and presentation playback.
- It provides a zero-API-key path through Claude/Codex CLI and edge-tts.
- It is useful for educators, creators, and developers building AI-assisted teaching tools.

Codex usage plan:

- Stabilize V3 startup and cross-platform setup.
- Review provider adapters for Claude CLI, Codex CLI, OpenAI-compatible APIs, TTS, ASR, and image generation.
- Add tests around config loading, provider routing, and API endpoints.
- Improve docs and release workflows for new users.
- Use Codex Security to audit local command execution, secret handling, generated content storage, and provider boundary risks.

### 3. know-canvas

Repository: https://github.com/nieao/know-canvas

Know Canvas is an open-source visual knowledge graph canvas. It turns external files, URLs, and text into an interactive knowledge network, extracting concepts, inferring relationships, and presenting them as draggable, connectable, groupable nodes.

Why it matters:

- It helps users convert scattered documents and links into navigable knowledge structures.
- It combines React/Vite/Tailwind UI with file parsing, AI-assisted concept extraction, and relation modeling.
- It is a natural tool for research, learning, and knowledge management workflows.

Codex usage plan:

- Build and review import/parsing pipelines for Markdown, JSON, CSV, text, URLs, and media nodes.
- Improve E2E coverage and UI regression checks.
- Triage graph-layout, performance, and state management issues.
- Use Codex to maintain documentation and examples for new contributors.

### 4. mem-mem

Repository: https://github.com/nieao/mem-mem

mem-mem is an AI Agent town: a multi-agent simulation where AI residents discuss topics, take bounty tasks, maintain wallets/skills/state, and expose APIs for external OpenClaw-style agents to join the town.

Why it matters:

- It is an experimental playground for multi-agent collaboration and agent-to-agent APIs.
- It helps developers observe how agent personalities, tasks, wallets, and interactions can be modeled.
- It contributes to the broader agent ecosystem by making multi-agent workflows more inspectable and playful.

Codex usage plan:

- Review API contracts for external agent onboarding, bounty tasks, and event/webhook flows.
- Improve simulation determinism, test coverage, and docs.
- Triage issues around agent state, task assignment, and HTTP integration.
- Use Codex to generate reproducible examples and integration tests.

## Why Codex support would help

These projects share a common maintenance burden: they are AI-heavy, cross-platform, provider-rich tools with many moving pieces. Codex would directly help with:

- Issue triage and reproduction across Windows/macOS/Linux environments.
- Pull request review for provider adapters, local file access, API endpoints, and frontend state.
- Security review for local data, secrets, logs, command execution, and network exposure.
- Release workflows, changelog generation, docs updates, and smoke-test automation.
- Keeping experimental agent workflows stable enough for contributors to use and extend.

## Requested support

I am applying for Codex for Open Source support to use Codex for day-to-day coding, triage, review, and maintainer workflows across these repositories. API credits would be used for PR review, maintainer automation, release workflows, and test-generation/evaluation loops. Codex Security would be especially useful for claude-monitor and ppt-show because both touch local developer data, provider credentials, logs, local services, and generated user content.

## Short form answer

I maintain several open-source AI developer tools: claude-monitor for observing Claude Code sessions and agent teams, ppt-show for local-first AI lecture/presentation generation, know-canvas for AI-assisted visual knowledge graphs, and mem-mem for multi-agent simulation and external agent onboarding. Codex would help me maintain these projects through issue triage, PR review, cross-platform fixes, provider integration testing, release automation, and security review around local data, credentials, logs, command execution, and agent APIs.
