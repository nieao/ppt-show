"""
流式生成器 — 本地 Ollama / 云端 Claude CLI 流式输出
"""
import io
import json
import subprocess
import urllib.request
from flask import Response, stream_with_context
from services.llm_client import OLLAMA_URL, MODEL, CLAUDE_CMD, CLAUDE_MODEL


def generate_local_stream(system_prompt, user_prompt, max_chars=None):
    """本地 ollama 流式生成，返回 Flask Response"""
    payload = json.dumps({
        "model": MODEL,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        "stream": True,
        "think": False,
        "options": {"num_predict": 200, "temperature": 0.7},
    }).encode("utf-8")

    def stream():
        req = urllib.request.Request(
            OLLAMA_URL, data=payload,
            headers={"Content-Type": "application/json; charset=utf-8"}
        )
        try:
            resp = urllib.request.urlopen(req, timeout=120)
            for line in resp:
                chunk = json.loads(line.decode("utf-8"))
                content = chunk.get("message", {}).get("content", "")
                if content:
                    yield f"data: {json.dumps({'text': content}, ensure_ascii=False)}\n\n"
                if chunk.get("done"):
                    yield f"data: {json.dumps({'done': True})}\n\n"
                    break
        except Exception as e:
            yield f"data: {json.dumps({'error': str(e)})}\n\n"

    return Response(
        stream_with_context(stream()),
        mimetype="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}
    )


def generate_cloud_stream(system_prompt, user_prompt, max_chars=None):
    """云端 claude CLI 流式生成，返回 Flask Response"""
    # --disallowed-tools 禁用所有内置工具，让 claude CLI 纯文本输出
    # 否则它会把 prompt 当 agent 任务，调用 Bash/Edit/Write 等工具
    cmd = [
        CLAUDE_CMD, "-p", "--model", CLAUDE_MODEL, "--output-format", "text",
        "--disallowed-tools",
        "Bash,Edit,Write,Read,Glob,Grep,Task,Agent,WebFetch,WebSearch,NotebookEdit,SlashCommand,TodoWrite",
    ]
    if system_prompt:
        cmd.extend(["--system-prompt", system_prompt])

    def stream():
        try:
            proc = subprocess.Popen(
                cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                stderr=subprocess.PIPE
            )
            proc.stdin.write(user_prompt.encode("utf-8"))
            proc.stdin.close()

            reader = io.TextIOWrapper(proc.stdout, encoding="utf-8", errors="replace")
            buf = ""
            total_chars = 0
            while True:
                ch = reader.read(1)
                if not ch:
                    break
                buf += ch
                total_chars += 1
                if max_chars and total_chars >= max_chars:
                    if buf:
                        yield f"data: {json.dumps({'text': buf}, ensure_ascii=False)}\n\n"
                        buf = ""
                    proc.kill()
                    break
                if len(buf) >= 4 or ch in "\n。，！？；：、":
                    yield f"data: {json.dumps({'text': buf}, ensure_ascii=False)}\n\n"
                    buf = ""
            if buf:
                yield f"data: {json.dumps({'text': buf}, ensure_ascii=False)}\n\n"

            proc.wait(timeout=120)
            yield f"data: {json.dumps({'done': True})}\n\n"
        except FileNotFoundError:
            yield f"data: {json.dumps({'error': 'claude CLI 未安装，请先安装 Claude Code'})}\n\n"
        except Exception as e:
            yield f"data: {json.dumps({'error': str(e)})}\n\n"

    return Response(
        stream_with_context(stream()),
        mimetype="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}
    )


def make_sse_response(generator_func):
    """将生成器函数包装为 SSE Response"""
    return Response(
        stream_with_context(generator_func()),
        mimetype="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}
    )
