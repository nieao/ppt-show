"""
统一 LLM 调用层 — 支持 local (Ollama) / cloud (Claude CLI)
"""
import json
import subprocess
import urllib.request

# 默认配置
OLLAMA_URL = "http://localhost:11434/api/chat"
MODEL = "qwen3.5:35b"
CLAUDE_MODEL = "sonnet"
CLAUDE_CMD = "claude.cmd"  # Windows 下 npm 全局命令需要 .cmd 后缀
DEFAULT_PROVIDER = "cloud"  # cloud | local


def llm_call(system_prompt, user_prompt, max_tokens=500, temperature=0.7, provider=None):
    """统一 LLM 调用（非流式），根据 provider 选择后端"""
    p = provider or DEFAULT_PROVIDER
    if p == "cloud":
        return _llm_call_cloud(system_prompt, user_prompt)
    return _llm_call_local(system_prompt, user_prompt, max_tokens, temperature)


def _llm_call_local(system_prompt, user_prompt, max_tokens=500, temperature=0.7):
    """ollama 非流式调用"""
    payload = json.dumps({
        "model": MODEL,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        "stream": False,
        "think": False,
        "options": {"num_predict": max_tokens, "temperature": temperature},
    }).encode("utf-8")
    req = urllib.request.Request(
        OLLAMA_URL, data=payload,
        headers={"Content-Type": "application/json; charset=utf-8"}
    )
    resp = urllib.request.urlopen(req, timeout=120)
    result = json.loads(resp.read().decode("utf-8"))
    return result.get("message", {}).get("content", "").strip()


def _llm_call_cloud(system_prompt, user_prompt):
    """claude CLI 非流式调用"""
    cmd = [CLAUDE_CMD, "-p", "--model", CLAUDE_MODEL, "--output-format", "text"]
    if system_prompt:
        cmd.extend(["--system-prompt", system_prompt])
    proc = subprocess.run(
        cmd, input=user_prompt.encode("utf-8"),
        capture_output=True, timeout=120
    )
    if proc.returncode != 0:
        raise RuntimeError(f"claude CLI 失败: {proc.stderr.decode('utf-8', errors='replace')}")
    return proc.stdout.decode("utf-8").strip()
