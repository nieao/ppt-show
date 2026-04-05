"""
内容生成服务
- 接收题目 + 语音转写 + 知识库
- 调用 ollama qwen3.5:35b 流式生成补充内容
- 金句提取 + ComfyUI 梗图生成
- 远控 API（供龙虾/OpenClaw 调用）
"""
import json
import re
import random
import time
import queue
import threading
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

# easy=金句模式, meme=举例模式, pro=解释模式, roast=汇总模式
TONE_PROMPTS = {
    "easy": f"Distill the speech into ONE powerful Chinese golden sentence with personification or metaphor, like a poster tagline. {_SYS_BASE}",
    "meme": f"Give ONE vivid real-life example or analogy that illustrates the speaker's point. Use a concrete scenario anyone can picture. ONE Chinese sentence. {_SYS_BASE}",
    "pro": f"Explain the underlying logic of what the speaker just said in plain language. Make the abstract concept clear and tangible. ONE Chinese sentence. {_SYS_BASE}",
    "roast": f"Summarize everything the speaker said into ONE concise Chinese sentence that captures the overall theme and key takeaway. {_SYS_BASE}",
}

# ===== 教师模式提示词 =====
# 难度级别描述（1-7，对应滑条位置）
LEVEL_DESC = {
    1: "幼儿园小朋友（5-6岁）：用最简单的词汇，短句子，生活中的比喻，像讲故事一样",
    2: "小学低年级（7-9岁）：简单词汇，具体形象的例子，活泼有趣的语气",
    3: "小学高年级（10-12岁）：可以用稍微复杂的概念，但要配合生动的类比",
    4: "初中生（13-15岁）：可以引入抽象概念，但需要具体例子辅助理解",
    5: "高中生（16-18岁）：可以使用学科术语，逻辑推理，适当的深度分析",
    6: "大学生（18-22岁）：专业术语，学术视角，跨学科联系，批判性思维",
    7: "研究生/专业人士：学术深度，前沿概念，方法论分析，行业洞察",
}

def _teacher_sys(tone_key, level):
    """根据教师模式子类型和难度级别生成系统提示词"""
    lvl = LEVEL_DESC.get(level, LEVEL_DESC[4])
    base = f"你是课堂教学辅助AI。目标受众：{lvl}。输出纯中文，禁止emoji、符号、markdown。"

    if tone_key == "teach_example":
        return f"{base}\n根据教师正在讲述的内容，生成一个贴近学生生活的具体范例或类比。要形象生动，让学生一听就懂。50-80字。只输出范例内容，不要标题、编号、解释。"
    elif tone_key == "teach_quote":
        return f"你是金句口诀生成器。目标受众：{lvl}。只输出一句15-30字的中文金句或口诀，朗朗上口便于背诵。禁止输出任何标题、编号、解释、补充内容。只输出金句本身。"
    elif tone_key == "teach_script":
        return f"{base}\n基于教师正在讲述的要点，生成一段扩展讲稿。补充背景知识、衔接语、引导提问。帮助教师更流畅地展开教学。80-150字。"
    elif tone_key == "teach_quiz":
        return f"{base}\n根据教师刚讲的内容，出一道随堂检测题（选择题或简答题）。题目要紧扣刚才的知识点，难度适配学生水平。附上简短答案。60-100字。"
    return base

CLAUDE_MODEL = "sonnet"
CLAUDE_CMD = "claude.cmd"  # Windows 下 npm 全局命令需要 .cmd 后缀


@app.route("/generate", methods=["POST"])
def generate():
    """流式生成补充内容（支持风格切换 + 本地/云端切换 + 教师模式）"""
    data = request.json or {}
    title = data.get("title", "")
    transcript = data.get("transcript", "")
    knowledge = data.get("knowledge", "")
    tone = data.get("tone", "easy")
    provider = data.get("provider", "local")
    level = max(1, min(7, data.get("level", 4)))  # 难度级别 1-7，默认4（初中）
    system_mode = data.get("system_mode", "speech")  # speech | teacher

    if not transcript and not title:
        return jsonify({"error": "缺少题目或语音内容"}), 400

    # 根据系统模式选择提示词
    if system_mode == "teacher" and tone.startswith("teach_"):
        system_prompt = _teacher_sys(tone, level)
    else:
        system_prompt = TONE_PROMPTS.get(tone, TONE_PROMPTS["pro"])

    # 教师模式的 user_prompt
    if system_mode == "teacher":
        knowledge_part = f"\n\n【课程知识库】：\n{knowledge[:2000]}" if knowledge else ""
        if tone == "teach_quote":
            user_prompt = f"""【教师正在讲述】：
{transcript}{knowledge_part}

请把以上知识点浓缩成一句朗朗上口的金句或口诀（15-30字），方便学生记忆。只输出金句本身，不要任何解释。"""
        elif tone == "teach_example":
            user_prompt = f"""【教师正在讲述】：
{transcript}{knowledge_part}

请生成一个贴近学生生活的具体范例或类比（50-80字）。只输出范例内容。"""
        else:
            user_prompt = f"""【教师正在讲述】：
{transcript}{knowledge_part}

请根据以上教学内容生成辅助材料。输出纯中文，禁止使用任何符号、emoji、markdown格式。"""
    else:
        # 演讲模式：根据 tone 生成不同类型的内容，紧扣录音中的人、物、事
        tone_instructions = {
            "easy": "请紧扣演讲中提到的具体人物、事物、事件，提炼一句有力的金句（15-30字）。金句必须引用或化用演讲者的原话或核心观点，不要泛泛而谈。只输出金句本身。",
            "meme": "请紧扣演讲中提到的具体人物、事物、事件，举一个生动具体的例子或类比（50-100字）。例子必须与演讲者正在讲的内容直接相关，用听众熟悉的场景来解释。只输出例子内容。",
            "pro": "请紧扣演讲中提到的具体人物、事物、事件，用通俗的语言解释其核心逻辑（50-100字）。解释必须围绕演讲者提到的关键概念展开，不要引入无关内容。只输出解释内容。",
            "roast": "请紧扣演讲中提到的具体人物、事物、事件，将内容浓缩为一段总结（30-80字）。总结必须涵盖演讲者提到的关键词和核心论点。只输出总结内容。",
        }
        instruction = tone_instructions.get(tone, tone_instructions["easy"])
        knowledge_part = f"\n\n【背景知识】：\n{knowledge[:2000]}" if knowledge else ""
        user_prompt = f"""【演讲题目】：{title}
【演讲内容】：{transcript}{knowledge_part}

{instruction}
要求：输出纯中文，禁止使用任何符号、emoji、markdown格式。"""

    # 短输出模式：金句和范例限制字数
    max_chars = None
    if system_mode == "teacher" and tone in ("teach_quote", "teach_example"):
        max_chars = 60 if tone == "teach_quote" else 150

    # 云端模式：调用 claude CLI
    if provider == "cloud":
        return _generate_cloud(system_prompt, user_prompt, max_chars=max_chars)

    # 本地模式：调用 ollama
    return _generate_local(system_prompt, user_prompt, max_chars=max_chars)


def _generate_local(system_prompt, user_prompt, max_chars=None):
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


def _generate_cloud(system_prompt, user_prompt, max_chars=None):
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
            total_chars = 0
            while True:
                ch = reader.read(1)
                if not ch:
                    break
                buf += ch
                total_chars += 1
                # max_chars 截断（金句/范例等短输出模式）
                if max_chars and total_chars >= max_chars:
                    if buf:
                        yield f"data: {json.dumps({'text': buf}, ensure_ascii=False)}\n\n"
                        buf = ""
                    proc.kill()
                    break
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
    full_prompt = f"white chalk line drawing on pure black background, only white lines on black, hand-drawn sketch style, white pencil strokes on blackboard, {prompt}, monochrome white on black only, no color, no gray, no gradient, bold expressive linework, minimal simple composition, high contrast black and white only, absolutely no text no words no letters no characters no numbers no symbols no writing no typography"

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
            "inputs": {"steps": 12, "width": ["75:68", 0], "height": ["75:69", 0]},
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
            "inputs": {"value": 512},
            "class_type": "PrimitiveInt",
            "_meta": {"title": "Width"}
        },
        "75:69": {
            "inputs": {"value": 512},
            "class_type": "PrimitiveInt",
            "_meta": {"title": "Height"}
        },
        "75:73": {
            "inputs": {"noise_seed": seed},
            "class_type": "RandomNoise",
            "_meta": {"title": "随机噪波"}
        },
        "75:70": {
            "inputs": {"unet_name": "flux-2-klein-4b.safetensors", "weight_dtype": "default"},
            "class_type": "UNETLoader",
            "_meta": {"title": "UNet加载器"}
        },
        "75:71": {
            "inputs": {"clip_name": "qwen_3_4b.safetensors", "type": "flux2", "device": "default"},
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
        return jsonify({"prompt_id": prompt_id, "model": "flux-2-klein-4b"})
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


@app.route("/gen_chat_insight", methods=["POST"])
def gen_chat_insight():
    """聊天模式：分析对话，生成带数据的洞察卡片（流式）"""
    data = request.json or {}
    transcript = data.get("transcript", "")
    context = data.get("context", "")
    tone = data.get("tone", "chat_data")
    provider = data.get("provider", "cloud")

    if not transcript:
        return jsonify({"error": "缺少对话内容"}), 400

    # 聊天模式提示词
    chat_sys = {
        "chat_data": """你是一个见多识广的聊天伙伴，正在旁听两个人的对话。你的任务是在他们聊天时，适时插入有价值的信息补充。

输出规则（严格遵守）：
1. 第一行必须是一个具体数据或事实，格式为：DATA:数据内容
   - 优先用数字/百分比/金额/时间等可量化数据
   - 如果没有精确数据，用一个震撼性的事实陈述
2. 第二行是来源标注，格式为：SRC:来源说明
3. 空一行后，用3-5句话以朋友的口吻解释这个数据为什么重要，与他们讨论的话题有什么关系
4. 最后可以抛出一个引发思考的问题

示例输出：
DATA:全球每天产生2.5万亿字节数据
SRC:IBM 数据科学研究院
你们刚才聊到信息爆炸，这个数字可能比想象的还夸张。换个角度想，这意味着过去两年产生的数据量超过了人类历史上所有数据的总和。真正的问题不是数据太多，而是我们能从中提取多少有用的洞察。你们觉得，信息过载的解药到底是更好的过滤器，还是更强的处理能力？

禁止使用emoji、markdown格式、特殊符号。输出纯中文。""",

        "chat_expand": """你是一个善于发散思维的智囊，正在旁听两个人的对话。你的任务是帮他们发现"不知道自己不知道的"。

输出规则（严格遵守）：
1. 第一行必须是一个出人意料的关联事实，格式为：DATA:事实内容
2. 第二行是来源标注，格式为：SRC:来源说明
3. 空一行后，用3-5句话解释这个看似无关的事实如何与他们的话题产生联系
4. 揭示一个他们可能忽略的维度或盲区

禁止使用emoji、markdown格式、特殊符号。输出纯中文。""",

        "chat_counter": """你是一个温和但犀利的思辨者，正在旁听两个人的对话。你的任务是提供对立视角和反面论据。

输出规则（严格遵守）：
1. 第一行必须是一个反直觉的数据或事实，格式为：DATA:数据内容
2. 第二行是来源标注，格式为：SRC:来源说明
3. 空一行后，用3-5句话以理性友好的口吻，解释为什么事情可能不像表面看起来那样
4. 不是为了反驳，而是为了让讨论更全面

禁止使用emoji、markdown格式、特殊符号。输出纯中文。""",

        "chat_action": """你是一个注重实操的顾问，正在旁听两个人的对话。你的任务是把抽象讨论转化为可执行的行动。

输出规则（严格遵守）：
1. 第一行必须是一个关键行动指标或基准数据，格式为：DATA:数据内容
2. 第二行是来源标注，格式为：SRC:来源说明
3. 空一行后，用3-5句话给出具体可操作的建议
4. 每个建议要足够具体，能直接执行

禁止使用emoji、markdown格式、特殊符号。输出纯中文。"""
    }

    system_prompt = chat_sys.get(tone, chat_sys["chat_data"])
    context_part = f"\n[之前的对话]\n{context}" if context else ""
    user_prompt = f"""[当前对话内容]
{transcript}{context_part}

请根据以上对话内容，提供一条有数据支持的洞察。"""

    if provider == "cloud":
        return _generate_cloud(system_prompt, user_prompt, max_chars=600)
    return _generate_local(system_prompt, user_prompt, max_chars=600)


@app.route("/gen_topology", methods=["POST"])
def gen_topology():
    """根据大纲和知识库生成知识拓扑图（JSON 节点+边）"""
    data = request.json or {}
    outline = data.get("outline", [])
    knowledge = data.get("knowledge", "")
    title = data.get("title", "")
    level = data.get("level", 4)

    if not outline and not knowledge and not title:
        return jsonify({"error": "缺少内容"}), 400

    outline_text = "、".join(outline) if outline else title
    knowledge_part = f"\n\n知识库参考：\n{knowledge[:2000]}" if knowledge else ""

    user_prompt = f"""请根据以下课程大纲生成知识拓扑图的JSON数据。

【课程大纲】：{outline_text}{knowledge_part}

要求：
1. 生成 nodes 数组和 edges 数组
2. 每个 node 包含：id（字符串）、label（中文2-6字）、group（属于哪个大纲章节的索引，从0开始）
3. 每个 edge 包含：from（源id）、to（目标id）、label（可选，关系描述1-3字）
4. 节点数量 8-15 个，覆盖核心概念
5. 边表示知识点之间的逻辑关系（因果、包含、对比、递进等）
6. 输出纯JSON，不要任何其他内容

JSON格式：
{{"nodes":[{{"id":"n1","label":"概念名","group":0}}],"edges":[{{"from":"n1","to":"n2","label":"关系"}}]}}"""

    try:
        text = llm_call(
            "你是知识图谱生成专家。只输出纯JSON，禁止任何其他内容。",
            user_prompt, max_tokens=800, temperature=0.5
        )
        match = re.search(r'\{.*\}', text, re.DOTALL)
        if match:
            parsed = json.loads(match.group())
            return jsonify(parsed)
        return jsonify({"error": "解析失败", "raw": text}), 500
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/expand_topic", methods=["POST"])
def expand_topic():
    """话题一键展开：输入话题 → 生成三种模式的完整内容"""
    data = request.json or {}
    topic = data.get("topic", "").strip()
    mode = data.get("mode", "speech")  # speech | teacher | chat
    if not topic:
        return jsonify({"error": "缺少 topic 参数"}), 400

    # 根据模式构建不同的 prompt
    if mode == "speech":
        system_prompt = "你是演讲内容策划大师。根据话题生成演讲提纲和详细演讲稿。只输出 JSON，不要其他文字。"
        user_prompt = f"""话题：{topic}

请生成 4-6 个演讲段落。输出严格 JSON 格式：
{{
  "outline": ["段落1标题", "段落2标题", ...],
  "knowledge": "关于这个话题的核心知识点和数据（200字以内，作为AI生成参考资料）",
  "transcripts": [
    ["第1段的第1句话", "第1段的第2句话", "第1段的第3句话", ...],
    ["第2段的第1句话", ...],
    ...
  ]
}}

要求：
- outline: 每个标题简洁有力，8-15字
- knowledge: 包含关键数据、事实、背景，供AI辅助生成时参考
- transcripts: 每段 6-10 句，每句 15-40 字，口语化、生动、像 TED 演讲
- 整体叙事要有起承转合，从引入到高潮到总结"""

    elif mode == "teacher":
        system_prompt = "你是教育内容设计专家。根据话题生成教学大纲和详细教学讲解。只输出 JSON，不要其他文字。"
        user_prompt = f"""话题：{topic}

请生成 3-5 个教学段落。输出严格 JSON 格式：
{{
  "outline": ["知识点1标题", "知识点2标题", ...],
  "knowledge": "这个话题的核心知识体系和教学要点（300字以内）",
  "transcripts": [
    ["第1个知识点的第1句讲解", "第1个知识点的第2句讲解", ...],
    ["第2个知识点的第1句讲解", ...],
    ...
  ],
  "levels": [3, 4, 5],
  "tones": ["teach_example", "teach_quote", "teach_script"]
}}

要求：
- outline: 知识点标题，可用"主题 — 副标题"格式
- knowledge: 完整知识体系，包含概念定义、原理、应用
- transcripts: 每段 6-10 句，每句 15-40 字，像优秀老师在课堂上讲课
- levels: 每段的难度级别（1=小学低年级，4=初中，7=大学）
- tones: 每段的教学风格（teach_example/teach_quote/teach_script/teach_quiz）"""

    else:  # chat
        system_prompt = "你是对话内容创作者。根据话题生成两人深度讨论的对话脚本。只输出 JSON，不要其他文字。"
        user_prompt = f"""话题：{topic}

请生成甲乙两人关于此话题的讨论对话。输出严格 JSON 格式：
{{
  "title": "讨论标题（简短有力）",
  "dialogue": [
    {{"speaker": "A", "text": "甲说的第1句话"}},
    {{"speaker": "B", "text": "乙说的第2句话"}},
    ...
  ],
  "tones": ["chat_data", "chat_expand", "chat_counter", "chat_action"]
}}

要求：
- 对话 12-16 条，交替进行
- 每条 20-50 字，口语化、有观点碰撞
- 内容要有层次：先抛出现象 → 引用数据 → 展开分析 → 提出反面 → 给出建议
- 甲偏理性（喜欢数据），乙偏感性（喜欢举例和反驳）
- tones: 每 3 条对话触发一次洞察时使用的风格序列"""

    print(f"[话题展开] 模式={mode}, 话题={topic}")

    def gen():
        try:
            # 用 claude CLI 流式生成
            cmd = [CLAUDE_CMD, "-p", "--model", CLAUDE_MODEL, "--output-format", "text"]
            if system_prompt:
                cmd.extend(["--system-prompt", system_prompt])
            proc = subprocess.Popen(
                cmd,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            )
            stdout, stderr = proc.communicate(input=user_prompt.encode("utf-8"), timeout=180)
            if proc.returncode != 0:
                err = stderr.decode("utf-8", errors="replace")
                yield f'data: {json.dumps({"error": err})}\n\n'
                return

            raw = stdout.decode("utf-8").strip()
            # 提取 JSON
            match = re.search(r'\{.*\}', raw, re.DOTALL)
            if match:
                result = json.loads(match.group())
                yield f'data: {json.dumps({"result": result})}\n\n'
            else:
                yield f'data: {json.dumps({"error": "无法解析返回内容", "raw": raw[:500]})}\n\n'
        except json.JSONDecodeError as e:
            yield f'data: {json.dumps({"error": f"JSON 解析失败: {str(e)}", "raw": raw[:500] if raw else ""})}\n\n'
        except Exception as e:
            yield f'data: {json.dumps({"error": str(e)})}\n\n'

    return Response(stream_with_context(gen()), mimetype="text/event-stream")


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
    # 检查 TTS
    try:
        req = urllib.request.Request("http://127.0.0.1:8097/health")
        resp = urllib.request.urlopen(req, timeout=3)
        tts_data = json.loads(resp.read().decode("utf-8"))
        result["tts"] = tts_data.get("status") == "ok"
    except Exception:
        result["tts"] = False
    return jsonify(result)


# ===== TTS 代理 =====
TTS_URL = "http://localhost:8097"

@app.route("/speak", methods=["POST"])
def speak():
    """TTS 代理：转发到 TTS 服务，协调 GPU"""
    data = request.json or {}
    text = data.get("text", "").strip()
    voice = data.get("voice", "Chelsie")
    speed = float(data.get("speed", 1.0))

    if not text:
        return jsonify({"error": "缺少文本"}), 400

    try:
        payload = json.dumps({"text": text, "voice": voice, "speed": speed}).encode("utf-8")
        req = urllib.request.Request(
            f"{TTS_URL}/tts",
            data=payload,
            headers={"Content-Type": "application/json"},
        )
        resp = urllib.request.urlopen(req, timeout=120)
        audio_data = resp.read()
        content_type = resp.headers.get("Content-Type", "audio/wav")
        return Response(audio_data, mimetype=content_type)
    except Exception as e:
        return jsonify({"error": f"TTS 服务异常: {str(e)}"}), 500


# ===== 敏感词过滤 =====
SENSITIVE_PATTERNS = [
    # 提示词/系统指令
    r"INSTRUCTION:.*?(?:\n|$)", r"Output ONLY.*?(?:\n|$)",
    r"NO emoji.*?(?:\n|$)", r"system[_\s]prompt",
    r"你是金句提取.*?(?:\n|$)", r"请严格按.*?JSON.*?(?:\n|$)",
    # 模型/技术
    r"\bollama\b", r"\bComfyUI\b", r"\bclaude\b", r"\bqwen\b", r"\bFlux\b",
    r"localhost:\d+", r"http://\S+", r"api[_\s]key", r"prompt_id",
    r"checkpoint", r"workflow", r"max_tokens", r"temperature",
    r"num_predict", r"system_mode", r"provider",
]

@app.route("/filter_sensitive", methods=["POST"])
def filter_sensitive_api():
    """过滤导出内容中的敏感词"""
    data = request.json or {}
    text = data.get("text", "")
    for pat in SENSITIVE_PATTERNS:
        text = re.sub(pat, "", text, flags=re.IGNORECASE)
    # 清理多余空行
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    return jsonify({"text": text})


# ===== 远控 API（龙虾/OpenClaw 对接层）=====
# SSE 命令队列：前端通过 /api/commands 订阅，后端推送控制指令
_cmd_queues = []  # 多个前端可同时订阅
_cmd_lock = threading.Lock()

# 会话状态
_session = {
    "active": False,
    "mode": "manual",      # manual | assist | auto
    "outline": None,       # 当前结构化提纲
    "current_section": 0,  # 当前演讲段落索引
    "speaking": False,     # 是否正在演讲
    "system_mode": "speech",
    "tone": "easy",
    "provider": "cloud",
}

# 弹幕缓冲区（供龙虾聚类用）
_danmaku_buffer = []
_danmaku_lock = threading.Lock()

# 提词器状态（主屏推送，提词器拉取）
_teleprompter = {
    "outline": [],           # 提纲列表
    "current_index": 0,      # 当前段落
    "knowledge": "",         # 知识库
    "system_mode": "speech", # 系统模式
    "level": 4,              # 难度级别
    "tone": "easy",          # 当前风格
    "transcripts": [],       # 最近转写（最多20条）
    "ai_content": "",        # 最新AI生成内容
    "speaking": False,       # TTS播放中
    "ts": 0,                 # 最后更新时间
}


def _push_cmd(cmd_type, data=None):
    """向所有订阅的前端推送命令"""
    msg = {"type": cmd_type, "ts": time.time()}
    if data:
        msg["data"] = data
    with _cmd_lock:
        dead = []
        for i, q in enumerate(_cmd_queues):
            try:
                q.put_nowait(msg)
            except queue.Full:
                dead.append(i)
        for i in reversed(dead):
            _cmd_queues.pop(i)


@app.route("/api/commands")
def api_commands():
    """SSE 命令流 — 前端订阅此端点接收远控指令"""
    q = queue.Queue(maxsize=100)
    with _cmd_lock:
        _cmd_queues.append(q)

    def stream():
        # 连接成功后推送当前状态
        yield f"data: {json.dumps({'type': 'connected', 'session': _session}, ensure_ascii=False)}\n\n"
        try:
            while True:
                try:
                    msg = q.get(timeout=30)
                    yield f"data: {json.dumps(msg, ensure_ascii=False)}\n\n"
                except queue.Empty:
                    # 心跳保活
                    yield f": heartbeat\n\n"
        except GeneratorExit:
            pass
        finally:
            with _cmd_lock:
                if q in _cmd_queues:
                    _cmd_queues.remove(q)

    return Response(
        stream_with_context(stream()),
        mimetype="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}
    )


@app.route("/api/session/start", methods=["POST"])
def api_session_start():
    """开始新会话，重置状态"""
    data = request.json or {}
    _session["active"] = True
    _session["mode"] = data.get("mode", "manual")
    _session["outline"] = None
    _session["current_section"] = 0
    _session["speaking"] = False
    _session["system_mode"] = data.get("system_mode", "speech")
    _session["tone"] = data.get("tone", "easy")
    _session["provider"] = data.get("provider", "cloud")
    with _danmaku_lock:
        _danmaku_buffer.clear()
    _push_cmd("session_start", {
        "mode": _session["mode"],
        "system_mode": _session["system_mode"],
    })
    return jsonify({"ok": True, "session": _session})


@app.route("/api/outline/set", methods=["POST"])
def api_outline_set():
    """设置结构化提纲（龙虾决策层输出）"""
    data = request.json or {}
    outline = data.get("outline")
    if not outline:
        return jsonify({"error": "缺少 outline"}), 400

    # 验证提纲结构
    title = outline.get("title", "")
    sections = outline.get("sections", [])
    if not sections:
        return jsonify({"error": "outline.sections 不能为空"}), 400

    _session["outline"] = outline
    _session["current_section"] = 0

    # 推送到前端：加载大纲 + 跳转第一页
    _push_cmd("outline_set", outline)
    return jsonify({"ok": True, "sections_count": len(sections)})


@app.route("/api/slide/generate", methods=["POST"])
def api_slide_generate():
    """为指定段落生成AI内容（可选，龙虾可预生成）"""
    data = request.json or {}
    section_idx = data.get("section_index", _session.get("current_section", 0))
    outline = _session.get("outline")

    if not outline or section_idx >= len(outline.get("sections", [])):
        return jsonify({"error": "无效的段落索引"}), 400

    section = outline["sections"][section_idx]
    # 用结构化提纲构造生成请求
    tone = outline.get("tone", _session["tone"])
    goal = outline.get("goal", "")
    audience = outline.get("audience", "")

    knowledge = "\n".join(f"- {b}" for b in section.get("bullets", []))
    transcript = f"主题：{outline['title']}\n目标：{goal}\n受众：{audience}\n当前段落：{section['title']}\n要点：{knowledge}"

    # 推送前端跳转到对应页
    _push_cmd("slide_goto", {"index": section_idx})

    # 触发AI内容生成（复用现有 /generate 逻辑）
    system_prompt = TONE_PROMPTS.get(tone, TONE_PROMPTS["easy"])
    tone_instructions = {
        "easy": f"请围绕「{section['title']}」展开，生成一句有力的金句。只输出金句。",
        "meme": f"请围绕「{section['title']}」举一个生动例子。只输出例子。",
        "pro": f"请围绕「{section['title']}」解释核心逻辑。只输出解释。",
        "roast": f"请围绕「{section['title']}」做简洁总结。只输出总结。",
    }
    instruction = tone_instructions.get(tone, tone_instructions["easy"])
    user_prompt = f"""【演讲题目】：{outline['title']}
【当前段落】：{section['title']}
【要点】：{knowledge}
【目标受众】：{audience}
【风格要求】：{goal}

{instruction}
要求：输出纯中文，禁止使用任何符号、emoji、markdown格式。"""

    provider = _session.get("provider", "cloud")
    if provider == "cloud":
        return _generate_cloud(system_prompt, user_prompt)
    return _generate_local(system_prompt, user_prompt)


@app.route("/api/speak/start", methods=["POST"])
def api_speak_start():
    """触发 TTS 朗读（龙虾可指定开场话术）"""
    data = request.json or {}
    text = data.get("text", "").strip()
    if not text:
        return jsonify({"error": "缺少 text"}), 400

    _session["speaking"] = True
    # 推送前端触发 TTS
    _push_cmd("speak", {"text": text})
    return jsonify({"ok": True})


@app.route("/api/mode/set", methods=["POST"])
def api_mode_set():
    """切换运行模式"""
    data = request.json or {}
    mode = data.get("mode")
    if mode not in ("manual", "assist", "auto"):
        return jsonify({"error": "mode 必须是 manual/assist/auto"}), 400
    _session["mode"] = mode

    # 同时支持切换 tone / system_mode / provider
    if "tone" in data:
        _session["tone"] = data["tone"]
    if "system_mode" in data:
        _session["system_mode"] = data["system_mode"]
    if "provider" in data:
        _session["provider"] = data["provider"]

    _push_cmd("mode_set", {
        "mode": mode,
        "tone": _session["tone"],
        "system_mode": _session["system_mode"],
        "provider": _session["provider"],
    })
    return jsonify({"ok": True, "session": _session})


@app.route("/api/status")
def api_status():
    """获取当前会话状态"""
    return jsonify({
        "session": _session,
        "danmaku_count": len(_danmaku_buffer),
        "subscribers": len(_cmd_queues),
    })


@app.route("/api/teleprompter/state")
def api_teleprompter_state():
    """提词器获取完整状态快照"""
    return jsonify(_teleprompter)


@app.route("/api/teleprompter/sync", methods=["POST"])
def api_teleprompter_sync():
    """主屏推送状态到提词器（前端调用）"""
    data = request.json or {}
    for key in ("outline", "current_index", "knowledge", "system_mode",
                "level", "tone", "transcripts", "ai_content", "speaking"):
        if key in data:
            _teleprompter[key] = data[key]
    _teleprompter["ts"] = time.time()
    # 同时通过 SSE 推送给提词器
    _push_cmd("teleprompter_sync", _teleprompter)
    return jsonify({"ok": True})


@app.route("/api/interrupt", methods=["POST"])
def api_interrupt():
    """中断当前操作"""
    _session["speaking"] = False
    _push_cmd("interrupt", {})
    return jsonify({"ok": True})


@app.route("/api/danmaku", methods=["POST"])
def api_danmaku():
    """接收弹幕消息（弹幕输入层 → 缓冲区，供龙虾聚类）"""
    data = request.json or {}
    msg = {
        "platform": data.get("platform", "local"),
        "roomId": data.get("roomId", ""),
        "user": data.get("user", "匿名"),
        "text": data.get("text", ""),
        "ts": data.get("ts", time.time()),
    }
    if not msg["text"]:
        return jsonify({"error": "缺少 text"}), 400

    with _danmaku_lock:
        _danmaku_buffer.append(msg)
        # 保留最近 200 条
        if len(_danmaku_buffer) > 200:
            _danmaku_buffer[:] = _danmaku_buffer[-200:]
        count = len(_danmaku_buffer)

    # 通知前端有新弹幕
    _push_cmd("danmaku", msg)
    return jsonify({"ok": True, "buffer_count": count})


@app.route("/api/danmaku/buffer")
def api_danmaku_buffer():
    """获取弹幕缓冲区（龙虾聚类用）"""
    since = request.args.get("since", 0, type=float)
    with _danmaku_lock:
        if since:
            items = [d for d in _danmaku_buffer if d["ts"] > since]
        else:
            items = list(_danmaku_buffer)
    return jsonify({"items": items, "count": len(items)})


# ===== 龙虾决策层（弹幕聚类 → 候选话题 → 龙虾选择）=====
_topic_candidates = []       # 当前候选话题列表
_topic_lock = threading.Lock()
_topic_history = []          # 已讲过的话题（防重复）
_last_cluster_time = 0       # 上次聚类时间
_CLUSTER_INTERVAL = 30       # 聚类间隔（秒）
_CLUSTER_MIN_DANMAKU = 3     # 最少弹幕数才触发聚类


def _auto_cluster_check():
    """弹幕写入时自动检查是否需要聚类（由 _danmaku_direct_callback 触发）"""
    global _last_cluster_time
    now = time.time()
    if now - _last_cluster_time < _CLUSTER_INTERVAL:
        return
    with _danmaku_lock:
        recent = [d for d in _danmaku_buffer if now - d["ts"] < 90]
    if len(recent) < _CLUSTER_MIN_DANMAKU:
        return
    _last_cluster_time = now
    # 在后台线程聚类，不阻塞弹幕接收
    threading.Thread(target=_do_cluster, args=(recent,), daemon=True).start()


def _do_cluster(danmaku_list):
    """用 LLM 对弹幕做话题聚类，生成候选话题"""
    texts = [f"{d['user']}: {d['text']}" for d in danmaku_list]
    history_str = "、".join(_topic_history[-10:]) if _topic_history else "无"

    user_prompt = f"""以下是直播间最近的弹幕（{len(texts)}条）：

{chr(10).join(texts)}

已讲过的话题（不要重复）：{history_str}

请将这些弹幕归纳为 2-4 个候选话题。每个话题包含：
1. title：话题标题（5-15字）
2. heat：热度分（1-10，基于提及次数和观众情绪）
3. summary：一句话描述观众想听什么（20-40字）
4. related_users：提到这个话题的用户名列表

严格按 JSON 数组格式输出，不要其他内容：
[{{"title":"话题标题","heat":8,"summary":"描述","related_users":["用户A","用户B"]}}]"""

    try:
        result = llm_call(
            "你是直播弹幕分析师。将弹幕归纳为热门话题。只输出JSON数组。",
            user_prompt, max_tokens=600, temperature=0.5
        )
        match = re.search(r'\[.*\]', result, re.DOTALL)
        if match:
            candidates = json.loads(match.group())
            # 按热度排序
            candidates.sort(key=lambda x: x.get("heat", 0), reverse=True)
            with _topic_lock:
                _topic_candidates.clear()
                for i, c in enumerate(candidates):
                    c["id"] = f"topic_{int(time.time())}_{i}"
                    c["status"] = "pending"  # pending | approved | rejected
                    c["created_at"] = time.time()
                    _topic_candidates.append(c)
            # 推送候选话题到前端和龙虾
            _push_cmd("topic_candidates", candidates)
            print(f"[决策层] 生成 {len(candidates)} 个候选话题")
    except Exception as e:
        print(f"[决策层] 聚类失败: {e}")


@app.route("/api/topics")
def api_topics():
    """获取当前候选话题列表（龙虾拉取用）"""
    with _topic_lock:
        return jsonify({"topics": list(_topic_candidates), "history": _topic_history[-20:]})


@app.route("/api/topics/decide", methods=["POST"])
def api_topics_decide():
    """龙虾决策：选择一个话题 → 自动生成提纲 → 推送到 PPT Show"""
    data = request.json or {}
    topic_id = data.get("topic_id")
    topic_title = data.get("title")  # 也可以直接传标题（手动模式）

    if not topic_id and not topic_title:
        return jsonify({"error": "需要 topic_id 或 title"}), 400

    chosen = None
    if topic_id:
        with _topic_lock:
            for t in _topic_candidates:
                if t["id"] == topic_id:
                    t["status"] = "approved"
                    chosen = t
                else:
                    t["status"] = "rejected"

    if not chosen and topic_title:
        chosen = {"title": topic_title, "summary": data.get("summary", ""), "heat": 10}

    if not chosen:
        return jsonify({"error": "未找到该话题"}), 404

    _topic_history.append(chosen["title"])

    # 用 LLM 把话题扩展为结构化提纲
    threading.Thread(
        target=_generate_outline_from_topic,
        args=(chosen, data.get("goal", ""), data.get("audience", "直播间观众")),
        daemon=True,
    ).start()

    _push_cmd("topic_decided", chosen)
    return jsonify({"ok": True, "topic": chosen})


def _generate_outline_from_topic(topic, goal, audience):
    """后台：将选定话题扩展为结构化提纲（含演讲稿），推送到前端"""
    user_prompt = f"""请为以下直播话题生成演讲提纲，每段都要写一段完整的演讲稿（speech字段）：

【话题】：{topic['title']}
【观众需求】：{topic.get('summary', '')}
【目标受众】：{audience}
【风格要求】：{goal or '轻松有趣，像聊天，像跟朋友说话'}

生成 3-5 个段落，每段包含：
- title：段落标题
- bullets：2-3个要点关键词
- speech：一段50-120字的演讲话术，口语化，像主播对着镜头聊天

严格按 JSON 格式输出：
{{"title":"{topic['title']}","goal":"{goal or '轻松有趣'}","audience":"{audience}","sections":[{{"title":"段落标题","bullets":["要点1","要点2"],"speech":"大家好，这一段我们来聊聊..."}}]}}"""

    try:
        result = llm_call(
            "你是直播演讲稿生成专家。生成口语化、自然的演讲话术。只输出JSON。",
            user_prompt, max_tokens=1500, temperature=0.7
        )
        match = re.search(r'\{.*\}', result, re.DOTALL)
        if match:
            outline = json.loads(match.group())
            _session["outline"] = outline
            _session["current_section"] = 0
            _push_cmd("outline_set", outline)
            print(f"[决策层] 提纲已生成并推送: {outline.get('title', '')}")
            # 打印演讲稿预览
            for i, sec in enumerate(outline.get("sections", [])):
                speech = sec.get("speech", "")
                print(f"  [{i+1}] {sec.get('title','')}: {speech[:50]}...")
    except Exception as e:
        print(f"[决策层] 提纲生成失败: {e}")


@app.route("/api/topics/cluster", methods=["POST"])
def api_topics_cluster():
    """手动触发弹幕聚类（不等自动触发）"""
    with _danmaku_lock:
        recent = [d for d in _danmaku_buffer if time.time() - d["ts"] < 120]
    if len(recent) < 1:
        return jsonify({"error": "弹幕缓冲区为空"}), 400
    threading.Thread(target=_do_cluster, args=(recent,), daemon=True).start()
    return jsonify({"ok": True, "danmaku_count": len(recent)})


# ===== B站弹幕直连 =====
_bili_service = None

def _danmaku_direct_callback(dm):
    """同进程回调：弹幕直接写入缓冲区 + 推送 SSE + 触发聚类检查"""
    msg = {
        "platform": dm.get("platform", "bilibili"),
        "roomId": dm.get("roomId", ""),
        "user": dm.get("user", "匿名"),
        "text": dm.get("text", ""),
        "ts": dm.get("ts", time.time()),
    }
    if not msg["text"]:
        return
    with _danmaku_lock:
        _danmaku_buffer.append(msg)
        if len(_danmaku_buffer) > 200:
            _danmaku_buffer[:] = _danmaku_buffer[-200:]
    _push_cmd("danmaku", msg)
    # 检查是否需要自动聚类
    _auto_cluster_check()


@app.route("/api/bilibili/start", methods=["POST"])
def api_bilibili_start():
    """启动B站弹幕监听"""
    global _bili_service
    data = request.json or {}
    room_id = data.get("room_id")
    if not room_id:
        return jsonify({"error": "缺少 room_id"}), 400

    # 停掉旧的
    if _bili_service and _bili_service.is_running:
        _bili_service.stop()

    try:
        from bilibili_danmaku import BilibiliDanmakuService
        _bili_service = BilibiliDanmakuService(
            room_id=int(room_id),
            callback=_danmaku_direct_callback,
        )
        _bili_service.start_in_thread()
        _push_cmd("bilibili_connected", {"room_id": int(room_id)})
        return jsonify({"ok": True, "room_id": int(room_id)})
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/api/bilibili/stop", methods=["POST"])
def api_bilibili_stop():
    """停止B站弹幕监听"""
    global _bili_service
    if _bili_service and _bili_service.is_running:
        _bili_service.stop()
        _push_cmd("bilibili_disconnected", {})
        return jsonify({"ok": True})
    return jsonify({"ok": True, "message": "未在运行"})


@app.route("/api/bilibili/status")
def api_bilibili_status():
    """B站弹幕服务状态"""
    if _bili_service:
        return jsonify({
            "running": _bili_service.is_running,
            "room_id": _bili_service.room_id,
            "stats": _bili_service.stats,
        })
    return jsonify({"running": False})


# ===== 书籍导入 API =====
import os
import tempfile

# 书籍解析结果缓存
_book_cache = {}  # book_id → { title, chapters, ... }


@app.route("/api/book/upload", methods=["POST"])
def api_book_upload():
    """上传书籍文件，解析并返回章节结构"""
    f = request.files.get("file")
    if not f:
        return jsonify({"error": "缺少文件"}), 400

    filename = f.filename or "unknown.txt"
    ext = os.path.splitext(filename)[1].lower()
    if ext not in ('.pdf', '.docx', '.doc', '.txt', '.md', '.epub', '.mobi'):
        return jsonify({"error": f"不支持的格式: {ext}"}), 400

    # 保存临时文件
    tmp = tempfile.NamedTemporaryFile(delete=False, suffix=ext)
    f.save(tmp.name)
    tmp.close()

    try:
        from book_parser import parse_file
        result = parse_file(tmp.name)
        # 用原始文件名作为标题
        result["title"] = os.path.splitext(filename)[0]
        # 缓存解析结果
        book_id = f"book_{int(time.time())}"
        _book_cache[book_id] = result
        # 只保留最近 5 本
        if len(_book_cache) > 5:
            oldest = list(_book_cache.keys())[0]
            del _book_cache[oldest]

        return jsonify({
            "book_id": book_id,
            "title": result["title"],
            "char_count": result["char_count"],
            "chapter_count": result["chapter_count"],
            "chapters": [
                {"title": ch["title"], "char_count": len(ch["text"])}
                for ch in result["chapters"]
            ],
        })
    except Exception as e:
        return jsonify({"error": str(e)}), 500
    finally:
        try:
            os.unlink(tmp.name)
        except OSError:
            pass


@app.route("/api/book/generate", methods=["POST"])
def api_book_generate():
    """将书籍章节转化为教学内容（SSE 流式返回进度）"""
    data = request.json or {}
    book_id = data.get("book_id")
    chapter_indices = data.get("chapters")  # 可选：指定章节索引，默认全部
    level = data.get("level", 4)
    max_chapters = data.get("max_chapters", 8)  # 最多处理章节数

    if not book_id or book_id not in _book_cache:
        return jsonify({"error": "无效的 book_id，请先上传文件"}), 400

    book = _book_cache[book_id]
    chapters = book["chapters"]

    # 选择章节
    if chapter_indices:
        selected = [chapters[i] for i in chapter_indices if i < len(chapters)]
    else:
        selected = chapters[:max_chapters]

    if not selected:
        return jsonify({"error": "没有可用的章节"}), 400

    def gen():
        outline = []
        knowledge_parts = []
        transcripts = []
        tones = []
        levels = []

        yield f'data: {json.dumps({"progress": "start", "total": len(selected)})}\n\n'

        for i, ch in enumerate(selected):
            yield f'data: {json.dumps({"progress": "chapter", "index": i, "title": ch["title"]})}\n\n'

            # 截取章节文本（每章最多 3000 字给 AI）
            ch_text = ch["text"][:3000]

            # 用 claude CLI 生成教学内容
            sys_prompt = f"""你是教学内容设计专家。根据书籍章节内容，生成一段教学讲稿。
目标受众难度级别：{level}（1=幼儿园，4=初中，7=研究生）。
只输出 JSON，不要其他文字。"""

            user_prompt = f"""【章节标题】：{ch["title"]}
【章节内容摘要】：
{ch_text}

请生成教学内容，严格按 JSON 格式输出：
{{
  "title": "教学标题（简洁，8-20字）",
  "knowledge": "本章核心知识点摘要（100-200字，包含关键概念、定义、数据）",
  "transcript": ["讲解第1句话", "讲解第2句话", ...],
  "tone": "teach_example 或 teach_script 或 teach_quiz"
}}

要求：
- title：简洁有力的教学标题
- knowledge：提炼核心概念和关键信息
- transcript：8-12 句，每句 15-40 字，口语化，像优秀老师在课堂上讲课
- tone：根据内容自动选择最合适的教学风格"""

            try:
                result_text = llm_call(sys_prompt, user_prompt, max_tokens=1200, temperature=0.6)
                match = re.search(r'\{.*\}', result_text, re.DOTALL)
                if match:
                    parsed = json.loads(match.group())
                    outline.append(parsed.get("title", ch["title"]))
                    knowledge_parts.append(parsed.get("knowledge", ""))
                    transcripts.append(parsed.get("transcript", []))
                    tones.append(parsed.get("tone", "teach_script"))
                    levels.append(level)

                    yield f'data: {json.dumps({"progress": "done", "index": i, "title": parsed.get("title", ch["title"])})}\n\n'
                else:
                    # 解析失败，用原始标题
                    outline.append(ch["title"])
                    knowledge_parts.append(ch_text[:200])
                    transcripts.append([ch_text[j:j+40] for j in range(0, min(len(ch_text), 400), 40)])
                    tones.append("teach_script")
                    levels.append(level)
                    yield f'data: {json.dumps({"progress": "fallback", "index": i, "title": ch["title"]})}\n\n'
            except Exception as e:
                print(f"[书籍] 章节 {i} 生成失败: {e}")
                outline.append(ch["title"])
                knowledge_parts.append(ch_text[:200])
                transcripts.append([])
                tones.append("teach_script")
                levels.append(level)
                yield f'data: {json.dumps({"progress": "error", "index": i, "error": str(e)[:100]})}\n\n'

        # 完成：返回完整教学数据
        result = {
            "outline": outline,
            "knowledge": "\n\n".join(knowledge_parts),
            "transcripts": transcripts,
            "tones": tones,
            "levels": levels,
        }
        yield f'data: {json.dumps({"progress": "complete", "result": result})}\n\n'

    return Response(stream_with_context(gen()), mimetype="text/event-stream",
                    headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


if __name__ == "__main__":
    print("内容生成服务启动: http://localhost:8098")
    print(f"使用模型: {MODEL}")
    print(f"ComfyUI: {COMFYUI_URL}")
    print(f"TTS: {TTS_URL}")
    print("远控 API: /api/commands (SSE) | /api/status | /api/outline/set")
    print("B站弹幕: /api/bilibili/start {room_id} | /api/bilibili/stop\n")
    app.run(host="0.0.0.0", port=8098, debug=False, threaded=True)
