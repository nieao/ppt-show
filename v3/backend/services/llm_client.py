"""
统一 LLM 调用层 — 多 provider 分发
  - claude-cli / cloud (默认)  Claude 本地 CLI，免 API Key
  - codex-cli                  OpenAI Codex CLI，走浏览器登录会话，免 API Key
  - openai-web                 chat2api 本地网关（HTTP），走网页会话
  - openai / gpt-5.4           OpenAI 正规 API
  - deepseek                   DeepSeek API（OpenAI Chat Completions 兼容）
  - local / ollama             本地 Ollama
  - mock                       假数据（测试）

配置从 config/config.yaml 的 providers 节点读取，环境变量 ${NAME} 语法展开。
"""
import json
import os
import subprocess
import urllib.request

try:
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).parent.parent.parent))
    from config.config_loader import get_config_dict
    _CFG_PROVIDERS = (get_config_dict() or {}).get("providers", {}) or {}
except Exception:
    _CFG_PROVIDERS = {}


# ===== 默认常量（config 未配置时兜底）=====
OLLAMA_URL = "http://localhost:11434/api/chat"
MODEL = "qwen3.5:35b"
CLAUDE_MODEL = "sonnet"
CLAUDE_CMD = "claude.cmd"  # Windows 下 npm 全局命令需要 .cmd 后缀
CODEX_CMD = "codex.cmd"
DEFAULT_PROVIDER = "cloud"


# ===== 通用：ENV 展开 =====
def _expand_env(val):
    """将 ${ENV_NAME} 替换为环境变量值，用于从 config.yaml 读 key"""
    if not isinstance(val, str):
        return val
    if val.startswith("${") and val.endswith("}"):
        return os.environ.get(val[2:-1], "")
    return val


def _get_provider_cfg(name):
    return (_CFG_PROVIDERS.get("llm", {}) or {}).get(name, {}) or {}


# ===== 主入口 =====
def llm_call(system_prompt, user_prompt, max_tokens=500, temperature=0.7, provider=None, timeout=120, model=None):
    """统一 LLM 调用（非流式）

    Args:
        provider: cloud/claude-cli | codex-cli | openai-web | openai | deepseek | local/ollama | mock
        model: 指定具体模型 id（gpt-5.4 / gpt-5.4-mini / deepseek-chat / ...），不传走 provider 默认
        timeout: 秒，expand_topic 等重型调用建议 >=240
    """
    p = (provider or DEFAULT_PROVIDER).lower()

    if p in ("cloud", "claude-cli", "claude"):
        return _llm_call_claude_cli(system_prompt, user_prompt, timeout=timeout, model=model)
    if p in ("codex-cli", "codex"):
        return _llm_call_codex_cli(system_prompt, user_prompt, timeout=timeout, model=model)
    if p in ("openai-web", "chat2api"):
        return _llm_call_openai_compat(system_prompt, user_prompt, "openai_web",
                                       timeout=timeout, model=model,
                                       max_tokens=max_tokens, temperature=temperature)
    if p in ("openai", "openai-api", "gpt", "gpt-5", "gpt-5.4"):
        return _llm_call_openai_compat(system_prompt, user_prompt, "openai",
                                       timeout=timeout, model=model,
                                       max_tokens=max_tokens, temperature=temperature)
    if p == "deepseek":
        return _llm_call_openai_compat(system_prompt, user_prompt, "deepseek",
                                       timeout=timeout, model=model,
                                       max_tokens=max_tokens, temperature=temperature)
    if p in ("local", "ollama"):
        return _llm_call_ollama(system_prompt, user_prompt, max_tokens, temperature, timeout=timeout)
    if p == "mock":
        return f"[mock] {user_prompt[:50]}..."

    # 未知 provider → 兜底 claude-cli
    return _llm_call_claude_cli(system_prompt, user_prompt, timeout=timeout, model=model)


# ===== Provider 实现 =====

def _llm_call_claude_cli(system_prompt, user_prompt, timeout=120, model=None):
    """Claude CLI 调用（订阅版免 API Key）"""
    # --disallowed-tools 禁用内置工具，避免 claude 把 prompt 当 agent 任务
    cmd = [
        CLAUDE_CMD, "-p", "--model", model or CLAUDE_MODEL, "--output-format", "text",
        "--disallowed-tools",
        "Bash,Edit,Write,Read,Glob,Grep,Task,Agent,WebFetch,WebSearch,NotebookEdit,SlashCommand,TodoWrite",
    ]
    if system_prompt:
        cmd.extend(["--system-prompt", system_prompt])
    proc = subprocess.run(cmd, input=user_prompt.encode("utf-8"),
                          capture_output=True, timeout=timeout)
    if proc.returncode != 0:
        raise RuntimeError(f"claude CLI 失败: {proc.stderr.decode('utf-8', errors='replace')}")
    return proc.stdout.decode("utf-8").strip()


def _llm_call_codex_cli(system_prompt, user_prompt, timeout=120, model=None):
    """OpenAI Codex CLI 调用（网页登录会话，免 API Key）

    参考：https://github.com/openai/codex
    用法：codex exec --model gpt-5.4 "prompt"
    """
    cfg = _get_provider_cfg("codex_cli")
    cmd_name = cfg.get("cmd") or CODEX_CMD
    m = model or cfg.get("default_model") or "gpt-5.4"
    full_prompt = f"{system_prompt}\n\n{user_prompt}" if system_prompt else user_prompt
    cmd = [cmd_name, "exec", "--model", m, "--output-last-message", "-"]
    proc = subprocess.run(cmd, input=full_prompt.encode("utf-8"),
                          capture_output=True, timeout=timeout)
    if proc.returncode != 0:
        raise RuntimeError(f"codex CLI 失败: {proc.stderr.decode('utf-8', errors='replace')}")
    return proc.stdout.decode("utf-8").strip()


def _llm_call_ollama(system_prompt, user_prompt, max_tokens=500, temperature=0.7, timeout=120):
    """Ollama 本地调用"""
    cfg = _get_provider_cfg("ollama")
    url = cfg.get("base_url") or OLLAMA_URL
    m = cfg.get("default_model") or MODEL
    payload = json.dumps({
        "model": m,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        "stream": False,
        "think": False,
        "options": {"num_predict": max_tokens, "temperature": temperature},
    }).encode("utf-8")
    req = urllib.request.Request(url, data=payload,
                                 headers={"Content-Type": "application/json; charset=utf-8"})
    resp = urllib.request.urlopen(req, timeout=timeout)
    result = json.loads(resp.read().decode("utf-8"))
    return result.get("message", {}).get("content", "").strip()


# OpenAI Chat Completions 兼容路径 — OpenAI / DeepSeek / chat2api 共用
def _llm_call_openai_compat(system_prompt, user_prompt, cfg_name,
                            timeout=120, model=None, max_tokens=500, temperature=0.7):
    """用于所有 OpenAI Chat Completions 兼容 API

    cfg_name: openai / deepseek / openai_web (chat2api 本地网关)
    """
    cfg = _get_provider_cfg(cfg_name)
    base_url = _expand_env(cfg.get("base_url")) or _DEFAULT_BASE_URL.get(cfg_name, "")
    api_key = _expand_env(cfg.get("api_key")) or os.environ.get(_DEFAULT_ENV_KEY.get(cfg_name, ""), "")
    m = model or cfg.get("default_model") or _DEFAULT_MODEL.get(cfg_name, "")

    if not base_url:
        raise RuntimeError(f"{cfg_name} 未配置 base_url（config.yaml providers.llm.{cfg_name}）")

    payload = {
        "model": m,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        "temperature": temperature,
        "max_tokens": max_tokens,
        "stream": False,
    }
    req = urllib.request.Request(
        f"{base_url.rstrip('/')}/chat/completions",
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json; charset=utf-8",
            "Authorization": f"Bearer {api_key}" if api_key else "",
        },
    )
    try:
        resp = urllib.request.urlopen(req, timeout=timeout)
        data = json.loads(resp.read().decode("utf-8"))
        return data["choices"][0]["message"]["content"].strip()
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"{cfg_name} HTTP {e.code}: {body[:500]}")


_DEFAULT_BASE_URL = {
    "openai": "https://api.openai.com/v1",
    "deepseek": "https://api.deepseek.com/v1",
    "openai_web": "http://localhost:8080/v1",  # chat2api 默认本地
}
_DEFAULT_ENV_KEY = {
    "openai": "OPENAI_API_KEY",
    "deepseek": "DEEPSEEK_API_KEY",
    "openai_web": "OPENAI_WEB_TOKEN",
}
_DEFAULT_MODEL = {
    "openai": "gpt-5.4",
    "deepseek": "deepseek-chat",
    "openai_web": "gpt-5.4",
}


# ===== 兼容旧代码 =====
def _llm_call_cloud(system_prompt, user_prompt, timeout=120):
    return _llm_call_claude_cli(system_prompt, user_prompt, timeout=timeout)


def _llm_call_local(system_prompt, user_prompt, max_tokens=500, temperature=0.7, timeout=120):
    return _llm_call_ollama(system_prompt, user_prompt, max_tokens, temperature, timeout=timeout)
