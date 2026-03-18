"""
内容生成服务
- 接收题目 + 语音转写 + 知识库
- 调用 ollama qwen3.5:35b 流式生成补充内容
- 金句提取 + ComfyUI 梗图生成
"""
import json
import re
import random
import time
import urllib.request
import urllib.parse
from flask import Flask, request, jsonify, Response, stream_with_context
from flask_cors import CORS

app = Flask(__name__)
CORS(app)

OLLAMA_URL = "http://localhost:11434/api/chat"
MODEL = "qwen3.5:35b"
COMFYUI_URL = "http://localhost:8188"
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

import subprocess
import io

# 四种风格的系统提示词
_SYS_BASE = "Output ONLY plain Chinese text, 20-30 chars. NEVER use emoji, symbols, markdown, or any non-Chinese-character except commas and periods."

TONE_PROMPTS = {
    "pro": f"Explain the underlying logic of the speech using a vivid analogy or metaphor from everyday life. Use personification to make abstract concepts feel alive and relatable. ONE Chinese sentence. {_SYS_BASE}",
    "easy": f"Explain the speech like telling a story to a friend. Use a simple real-life analogy with personification, making the concept feel like a living character. ONE casual Chinese sentence. {_SYS_BASE}",
    "meme": f"Explain the speech using a funny internet-style analogy with personification. Make the concept sound like a character in a meme. ONE humorous Chinese sentence. {_SYS_BASE}",
    "roast": f"Roast the speech by using a sharp personification analogy that exposes the core logic in a witty way. ONE sarcastic Chinese sentence. {_SYS_BASE}",
}

CLAUDE_MODEL = "sonnet"
CLAUDE_CMD = "claude.cmd"  # Windows 下 npm 全局命令需要 .cmd 后缀


@app.route("/generate", methods=["POST"])
def generate():
    """流式生成补充内容（支持风格切换 + 本地/云端切换）"""
    data = request.json or {}
    title = data.get("title", "")
    transcript = data.get("transcript", "")
    knowledge = data.get("knowledge", "")
    tone = data.get("tone", "easy")
    provider = data.get("provider", "local")

    if not transcript and not title:
        return jsonify({"error": "缺少题目或语音内容"}), 400

    system_prompt = TONE_PROMPTS.get(tone, TONE_PROMPTS["pro"])

    user_prompt = f"""{transcript}

INSTRUCTION: Summarize the above speech into ONE short Chinese sentence (under 15 characters). Output ONLY the sentence itself in plain Chinese text. NO emoji, NO symbols, NO markdown, NO prefix, NO title, NO bullet points. Just the sentence."""

    # 云端模式：调用 claude CLI
    if provider == "cloud":
        return _generate_cloud(system_prompt, user_prompt)

    # 本地模式：调用 ollama
    return _generate_local(system_prompt, user_prompt)


def _generate_local(system_prompt, user_prompt):
    """本地 ollama 流式生成"""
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


def _generate_cloud(system_prompt, user_prompt):
    """云端 claude CLI 流式生成"""
    cmd = [CLAUDE_CMD, "-p", "--model", CLAUDE_MODEL, "--output-format", "text"]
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

            # 流式读取 claude CLI 输出
            reader = io.TextIOWrapper(proc.stdout, encoding="utf-8", errors="replace")
            buf = ""
            while True:
                ch = reader.read(1)
                if not ch:
                    break
                buf += ch
                # 每 4 字或遇到标点就 flush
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


@app.route("/summarize", methods=["POST"])
def summarize():
    """汇总内容生成标题（非流式，快速返回）"""
    data = request.json or {}
    transcript = data.get("transcript", "")
    content = data.get("content", "")
    existing_titles = data.get("existing_titles", [])

    if not transcript and not content:
        return jsonify({"error": "缺少内容"}), 400

    # 已有标题作为去重参考
    titles_ref = ""
    if existing_titles:
        titles_ref = f"\n\n已有标题（不要重复）：\n" + "\n".join(f"- {t}" for t in existing_titles)

    user_prompt = f"""请根据以下演讲内容，生成一个简短的标题。

【演讲转写】：
{transcript[:2000]}

【AI 补充内容】：
{content[:2000]}{titles_ref}

要求：
1. 标题 5-15 个字，精炼概括核心主题
2. 不要加书名号、引号等标点
3. 只输出标题本身，不要任何解释"""

    try:
        title = llm_call("你是标题生成助手。只输出纯中文标题，禁止任何符号图标emoji。", user_prompt, max_tokens=30, temperature=0.5)
        # 清理标题：去掉可能的引号、书名号、换行
        title = title.replace("《", "").replace("》", "").replace('"', '').replace('"', '')
        title = title.replace("「", "").replace("」", "").replace('"', "").replace("'", "")
        title = title.split("\n")[0].strip()
        # 截断过长标题
        if len(title) > 20:
            title = title[:20]
        return jsonify({"title": title})
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/golden_quote", methods=["POST"])
def golden_quote():
    """提取金句 + 生成梗图描述"""
    data = request.json or {}
    transcript = data.get("transcript", "")
    content = data.get("content", "")
    title = data.get("title", "")

    if not transcript and not content:
        return jsonify({"error": "缺少内容"}), 400

    user_prompt = f"""根据以下演讲内容，完成两个任务：

【演讲题目】：{title}
【演讲转写】：{transcript[:1500]}
【AI补充内容】：{content[:1500]}

任务1：提取一句最精彩的金句（10-30字），有力、有洞察、让人印象深刻。
任务2：基于金句含义，用英文描述一幅画面，用于AI生图。
严格要求：
- 只描述白色线条在纯黑背景上的画面
- 禁止出现任何颜色词（no red, blue, green, golden, glowing, colorful, vibrant 等）
- 只能用 white lines, white strokes, white silhouette 等白色描述
- 禁止出现文字、字母、符号、数字
- 描述人物的轮廓、动作姿态、场景构图
- 画面简洁，用隐喻或幽默场景表达观点

请严格按以下JSON格式输出，不要有其他内容：
{{"quote": "中文金句", "prompt": "white line art on black background, ...具体场景描述..."}}"""

    try:
        text = llm_call("你是金句提取和图片描述专家。只输出JSON。金句必须是纯中文，禁止任何符号图标emoji。", user_prompt, max_tokens=400, temperature=0.8)
        # 从回复中提取 JSON
        match = re.search(r'\{.*\}', text, re.DOTALL)
        if match:
            parsed = json.loads(match.group())
            return jsonify(parsed)
        return jsonify({"error": "解析失败", "raw": text}), 500
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/gen_image", methods=["POST"])
def gen_image():
    """调用 ComfyUI Flux2-Klein 生成手绘线稿（异步队列，返回 prompt_id）"""
    data = request.json or {}
    prompt = data.get("prompt", "")

    if not prompt:
        return jsonify({"error": "缺少 prompt"}), 400

    # 构建 Flux2-Klein ComfyUI 工作流（基于 img.json）
    seed = random.randint(1, 2**48)
    full_prompt = f"white chalk line drawing on pure black background, only white lines on black, hand-drawn sketch style, white pencil strokes on blackboard, {prompt}, monochrome white on black only, no color, no gray, no gradient, bold expressive linework, minimal simple composition, high contrast black and white only"

    workflow = {
        "9": {
            "inputs": {"filename_prefix": "speech_meme", "images": ["75:65", 0]},
            "class_type": "SaveImage",
            "_meta": {"title": "保存图像"}
        },
        "76": {
            "inputs": {"value": full_prompt},
            "class_type": "PrimitiveStringMultiline",
            "_meta": {"title": "Prompt"}
        },
        "75:61": {
            "inputs": {"sampler_name": "euler"},
            "class_type": "KSamplerSelect",
            "_meta": {"title": "K采样器选择"}
        },
        "75:62": {
            "inputs": {"steps": 20, "width": ["75:68", 0], "height": ["75:69", 0]},
            "class_type": "Flux2Scheduler",
            "_meta": {"title": "Flux2调度器"}
        },
        "75:63": {
            "inputs": {
                "cfg": 5,
                "model": ["75:70", 0],
                "positive": ["75:74", 0],
                "negative": ["75:67", 0]
            },
            "class_type": "CFGGuider",
            "_meta": {"title": "CFG引导器"}
        },
        "75:64": {
            "inputs": {
                "noise": ["75:73", 0], "guider": ["75:63", 0],
                "sampler": ["75:61", 0], "sigmas": ["75:62", 0],
                "latent_image": ["75:66", 0]
            },
            "class_type": "SamplerCustomAdvanced",
            "_meta": {"title": "自定义采样器（高级）"}
        },
        "75:65": {
            "inputs": {"samples": ["75:64", 0], "vae": ["75:72", 0]},
            "class_type": "VAEDecode",
            "_meta": {"title": "VAE解码"}
        },
        "75:66": {
            "inputs": {"width": ["75:68", 0], "height": ["75:69", 0], "batch_size": 1},
            "class_type": "EmptyFlux2LatentImage",
            "_meta": {"title": "空Latent图像（Flux2）"}
        },
        "75:67": {
            "inputs": {"text": "", "clip": ["75:71", 0]},
            "class_type": "CLIPTextEncode",
            "_meta": {"title": "CLIP Text Encode (Negative Prompt)"}
        },
        "75:68": {
            "inputs": {"value": 1024},
            "class_type": "PrimitiveInt",
            "_meta": {"title": "Width"}
        },
        "75:69": {
            "inputs": {"value": 1024},
            "class_type": "PrimitiveInt",
            "_meta": {"title": "Height"}
        },
        "75:73": {
            "inputs": {"noise_seed": seed},
            "class_type": "RandomNoise",
            "_meta": {"title": "随机噪波"}
        },
        "75:70": {
            "inputs": {"unet_name": "flux-2-klein-9b.safetensors", "weight_dtype": "default"},
            "class_type": "UNETLoader",
            "_meta": {"title": "UNet加载器"}
        },
        "75:71": {
            "inputs": {"clip_name": "qwen_3_8b_fp8mixed.safetensors", "type": "flux2", "device": "default"},
            "class_type": "CLIPLoader",
            "_meta": {"title": "加载CLIP"}
        },
        "75:72": {
            "inputs": {"vae_name": "flux2-vae.safetensors"},
            "class_type": "VAELoader",
            "_meta": {"title": "加载VAE"}
        },
        "75:74": {
            "inputs": {"text": ["76", 0], "clip": ["75:71", 0]},
            "class_type": "CLIPTextEncode",
            "_meta": {"title": "CLIP Text Encode (Positive Prompt)"}
        }
    }

    try:
        queue_data = json.dumps({"prompt": workflow}).encode("utf-8")
        req = urllib.request.Request(
            f"{COMFYUI_URL}/prompt", data=queue_data,
            headers={"Content-Type": "application/json"}
        )
        resp = urllib.request.urlopen(req, timeout=10)
        result = json.loads(resp.read().decode("utf-8"))
        prompt_id = result.get("prompt_id")
        if not prompt_id:
            return jsonify({"error": "队列失败", "detail": result}), 500
        return jsonify({"prompt_id": prompt_id, "model": "flux-2-klein-9b"})
    except Exception as e:
        return jsonify({"error": f"ComfyUI 错误: {e}"}), 500


@app.route("/gen_image_status/<prompt_id>")
def gen_image_status(prompt_id):
    """轮询 ComfyUI 图片生成状态"""
    try:
        req = urllib.request.Request(f"{COMFYUI_URL}/history/{prompt_id}")
        resp = urllib.request.urlopen(req, timeout=5)
        history = json.loads(resp.read().decode("utf-8"))
        if prompt_id in history:
            outputs = history[prompt_id].get("outputs", {})
            for node_id, node_output in outputs.items():
                images = node_output.get("images", [])
                if images:
                    img = images[0]
                    filename = img["filename"]
                    subfolder = img.get("subfolder", "")
                    return jsonify({
                        "status": "done",
                        "image_url": f"/comfyui_image?filename={urllib.parse.quote(filename)}&subfolder={urllib.parse.quote(subfolder)}",
                    })
            # 有历史但没图片（可能出错了）
            return jsonify({"status": "error", "detail": "无输出图片"})
        return jsonify({"status": "pending"})
    except Exception as e:
        return jsonify({"status": "error", "detail": str(e)})


@app.route("/comfyui_image")
def serve_comfyui_image():
    """代理 ComfyUI 输出图片"""
    filename = request.args.get("filename", "")
    subfolder = request.args.get("subfolder", "")
    if not filename:
        return jsonify({"error": "缺少 filename"}), 400
    try:
        params = urllib.parse.urlencode({
            "filename": filename, "subfolder": subfolder, "type": "output"
        })
        req = urllib.request.Request(f"{COMFYUI_URL}/view?{params}")
        resp = urllib.request.urlopen(req, timeout=10)
        image_data = resp.read()
        content_type = resp.headers.get("Content-Type", "image/png")
        return Response(image_data, mimetype=content_type)
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/health")
def health():
    result = {"status": "ok", "model": MODEL, "comfyui": False}
    try:
        req = urllib.request.Request("http://localhost:11434/api/tags")
        urllib.request.urlopen(req, timeout=5)
    except Exception:
        return jsonify({"status": "error", "message": "ollama 未启动"}), 503
    # 检查 ComfyUI
    try:
        req = urllib.request.Request(f"{COMFYUI_URL}/system_stats")
        urllib.request.urlopen(req, timeout=3)
        result["comfyui"] = True
    except Exception:
        pass
    return jsonify(result)


if __name__ == "__main__":
    print("内容生成服务启动: http://localhost:8098")
    print(f"使用模型: {MODEL}")
    print(f"ComfyUI: {COMFYUI_URL}\n")
    app.run(host="0.0.0.0", port=8098, debug=False)
