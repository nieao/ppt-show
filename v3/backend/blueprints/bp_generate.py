"""
内容生成路由 — /generate, /summarize, /golden_quote, /gen_chat_insight, /gen_topology, /expand_topic
"""
import json
import re
import subprocess
from flask import Blueprint, request, jsonify, Response, stream_with_context

from services.llm_client import llm_call, CLAUDE_CMD, CLAUDE_MODEL
from services.prompts import TONE_PROMPTS, CHAT_SYS, teacher_sys, audience_lens, load_listener_profile
from services.tongpin_profile_loader import load_tongpin_profile
from services.utils import parse_llm_json
from services.stream_generators import generate_local_stream, generate_cloud_stream, make_sse_response


def _resolve_listener_profile(listener_id: str):
    """
    解析 listener_id 拿到 audience_lens 入参 dict。
      - 'tongpin:sess_XXX:side' → 加载同频真实画像（阶段 2 接入）
      - 'tech' / 'humanities' / 'investor' → demo 静态画像（阶段 1 已有）
      - '' / 未知 → None（向后兼容，走原 TONE_PROMPTS）
    """
    if not listener_id:
        return None
    if listener_id.startswith("tongpin:"):
        parts = listener_id.split(":", 2)
        if len(parts) != 3:
            return None
        _, sess_id, side = parts
        return load_tongpin_profile(sess_id, side)
    return load_listener_profile(listener_id)

bp_generate = Blueprint("generate", __name__)


@bp_generate.route("/generate", methods=["POST"])
def generate():
    """流式生成补充内容（支持风格切换 + 本地/云端切换 + 教师模式）"""
    data = request.json or {}
    title = data.get("title", "")
    transcript = data.get("transcript", "")
    knowledge = data.get("knowledge", "")
    tone = data.get("tone", "easy")
    provider = data.get("provider", "local")
    level = max(1, min(7, data.get("level", 4)))
    system_mode = data.get("system_mode", "speech")
    listener_id = data.get("listener_id", "")  # 听众透镜（可选）
    focus_tag = (data.get("focus_tag") or "").strip()[:80]  # 拓扑图焦点节点（可选）

    if not transcript and not title:
        return jsonify({"error": "缺少题目或语音内容"}), 400

    # 听众透镜：启用时完全替换 system_prompt + 用极简 user_prompt
    # 不启用时走原 TONE_PROMPTS + 原 user_prompt（向后兼容，无 listener_id 行为不变）
    # listener_id 支持两种：'tech/humanities/investor' (demo) 或 'tongpin:sess_XXX:side' (阶段 2)
    listener_profile = _resolve_listener_profile(listener_id)
    lens_prompt = audience_lens(listener_profile, tone)
    if lens_prompt:
        system_prompt = lens_prompt
        # lens 启用时 user 只送原始数据，所有指令在 system 里
        knowledge_part = f"\n\n【背景知识】：\n{knowledge[:2000]}" if knowledge else ""
        user_prompt = f"【演讲题目】：{title}\n【演讲内容】：{transcript}{knowledge_part}"
    else:
        if system_mode == "teacher" and tone.startswith("teach_"):
            system_prompt = teacher_sys(tone, level)
        else:
            system_prompt = TONE_PROMPTS.get(tone, TONE_PROMPTS["pro"])
        user_prompt = _build_user_prompt(system_mode, tone, title, transcript, knowledge)

    # 拓扑图焦点：把 tag 作为延伸方向追加到 user_prompt 末尾（向后兼容，空则不影响）
    if focus_tag:
        user_prompt = (
            f"{user_prompt}\n\n"
            f"【焦点方向】用户在拓扑图上点击了节点『{focus_tag}』。"
            f"请将后续内容沿这个方向延伸——围绕『{focus_tag}』展开补充。"
        )

    # 短输出模式
    max_chars = None
    if system_mode == "teacher" and tone in ("teach_quote", "teach_example"):
        max_chars = 60 if tone == "teach_quote" else 150

    if provider == "cloud":
        return generate_cloud_stream(system_prompt, user_prompt, max_chars=max_chars)
    return generate_local_stream(system_prompt, user_prompt, max_chars=max_chars)


def _build_user_prompt(system_mode, tone, title, transcript, knowledge):
    """根据系统模式和风格构建用户提示词"""
    if system_mode == "teacher":
        knowledge_part = f"\n\n【课程知识库】：\n{knowledge[:2000]}" if knowledge else ""
        if tone == "teach_quote":
            return f"""【教师正在讲述】：
{transcript}{knowledge_part}

请把以上知识点浓缩成一句朗朗上口的金句或口诀（15-30字），方便学生记忆。只输出金句本身，不要任何解释。"""
        elif tone == "teach_example":
            return f"""【教师正在讲述】：
{transcript}{knowledge_part}

请生成一个贴近学生生活的具体范例或类比（50-80字）。只输出范例内容。"""
        else:
            return f"""【教师正在讲述】：
{transcript}{knowledge_part}

请根据以上教学内容生成辅助材料。输出纯中文，禁止使用任何符号、emoji、markdown格式。"""

    # 演讲模式
    tone_instructions = {
        "easy": "请紧扣演讲中提到的具体人物、事物、事件，提炼一句有力的金句（15-30字）。金句必须引用或化用演讲者的原话或核心观点，不要泛泛而谈。只输出金句本身。",
        "meme": "请紧扣演讲中提到的具体人物、事物、事件，举一个生动具体的例子或类比（50-100字）。例子必须与演讲者正在讲的内容直接相关，用听众熟悉的场景来解释。只输出例子内容。",
        "pro": "请紧扣演讲中提到的具体人物、事物、事件，用通俗的语言解释其核心逻辑（50-100字）。解释必须围绕演讲者提到的关键概念展开，不要引入无关内容。只输出解释内容。",
        "roast": "请紧扣演讲中提到的具体人物、事物、事件，将内容浓缩为一段总结（30-80字）。总结必须涵盖演讲者提到的关键词和核心论点。只输出总结内容。",
    }
    instruction = tone_instructions.get(tone, tone_instructions["easy"])
    knowledge_part = f"\n\n【背景知识】：\n{knowledge[:2000]}" if knowledge else ""
    return f"""【演讲题目】：{title}
【演讲内容】：{transcript}{knowledge_part}

{instruction}
要求：输出纯中文，禁止使用任何符号、emoji、markdown格式。"""


@bp_generate.route("/summarize", methods=["POST"])
def summarize():
    """汇总内容生成标题（非流式，快速返回）"""
    data = request.json or {}
    transcript = data.get("transcript", "")
    content = data.get("content", "")
    existing_titles = data.get("existing_titles", [])

    if not transcript and not content:
        return jsonify({"error": "缺少内容"}), 400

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
        title = title.replace("《", "").replace("》", "").replace('"', '').replace('"', '')
        title = title.replace("「", "").replace("」", "").replace('"', "").replace("'", "")
        title = title.split("\n")[0].strip()
        if len(title) > 20:
            title = title[:20]
        return jsonify({"title": title})
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@bp_generate.route("/golden_quote", methods=["POST"])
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
任务2：基于演讲内容，用英文描述一幅 **具体的画面**，用于 AI 生图。

严格要求（违反任何一条都算失败重写）：
- 画面主体必须是一个**具体的人物或场景**，必须能从【演讲转写】或【AI补充内容】里直接找到对应的故事/例子/角色
  例：演讲讲"道歉" → 画面是"a woman bowing her head, holding a letter, sitting at a small table, soft regretful expression"
  例：演讲讲"创业失败" → 画面是"a man standing alone in front of a closed shop, hands in pockets, head down"
- **禁止抽象几何**：不能出现 abstract shapes / geometric forms / circles / squares / triangles / arrows / icons / logos / energy fields / glowing orbs / silhouettes only
- **必须有人物**：full figure 或 portrait，要有清晰的姿势、动作、表情、手势——不能只有轮廓
- **必须有环境**：人物身处的场景元素（桌子、窗户、街道、椅子、门、信件、镜子等），让画面"讲一个故事"
- 只描述白色线条在纯黑背景上的手绘画面（white chalk lines on black, hand-drawn sketch）
- 禁止任何颜色词（no red/blue/green/golden/glowing/colorful/vibrant）
- 禁止文字字母符号数字（no text/letters/numbers）

请严格按以下JSON格式输出，不要有其他内容：
{{"quote": "中文金句", "prompt": "hand-drawn white chalk on black, [具体的人物 + 姿态 + 表情 + 环境道具], ..."}}"""

    try:
        text = llm_call("你是金句提取和图片描述专家。只输出JSON。金句必须是纯中文，禁止任何符号图标emoji。", user_prompt, max_tokens=400, temperature=0.8)
        parsed, err = parse_llm_json(text)
        if parsed:
            return jsonify(parsed)
        return jsonify({"error": err or "解析失败", "raw": text}), 500
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@bp_generate.route("/gen_chat_insight", methods=["POST"])
def gen_chat_insight():
    """聊天模式：分析对话，生成带数据的洞察卡片（流式）"""
    data = request.json or {}
    transcript = data.get("transcript", "")
    context = data.get("context", "")
    tone = data.get("tone", "chat_data")
    provider = data.get("provider", "cloud")

    if not transcript:
        return jsonify({"error": "缺少对话内容"}), 400

    system_prompt = CHAT_SYS.get(tone, CHAT_SYS["chat_data"])
    context_part = f"\n[之前的对话]\n{context}" if context else ""
    user_prompt = f"""[当前对话内容]
{transcript}{context_part}

请根据以上对话内容，提供一条有数据支持的洞察。"""

    if provider == "cloud":
        return generate_cloud_stream(system_prompt, user_prompt, max_chars=600)
    return generate_local_stream(system_prompt, user_prompt, max_chars=600)


@bp_generate.route("/gen_topology", methods=["POST"])
def gen_topology():
    """根据大纲和知识库生成知识拓扑图（JSON 节点+边）"""
    data = request.json or {}
    outline = data.get("outline", [])
    knowledge = data.get("knowledge", "")
    title = data.get("title", "")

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
        parsed, err = parse_llm_json(text)
        if parsed:
            return jsonify(parsed)
        return jsonify({"error": err or "解析失败", "raw": text}), 500
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@bp_generate.route("/generate_lens_cards", methods=["POST"])
def generate_lens_cards():
    """
    阶段 3 · lens 多角度卡片
    输入：title + transcript + listener_id（必须）
    输出：{for_listener, q, c, r} 三张卡片，强制 LLM 在 lens 和 topic 之间架桥

    每张卡都有双重硬约束：
      - 必须引用演讲中的具体细节（数字/人名/场景）
      - 必须体现该听者画像的某个具体特征
    设计目的：突破 stage 2 paragraph 模式的桥接力天花板。
    """
    data = request.json or {}
    title = data.get("title", "")
    transcript = data.get("transcript", "")
    listener_id = data.get("listener_id", "")

    if not transcript:
        return jsonify({"error": "缺少 transcript"}), 400
    if not listener_id:
        return jsonify({"error": "lens cards 必须指定 listener_id"}), 400

    profile = _resolve_listener_profile(listener_id)
    if not profile:
        return jsonify({"error": f"未找到 listener: {listener_id}（mock 数据会被过滤）"}), 404

    name = profile.get("display_name", "听众")
    one_liner = profile.get("one_liner", "")
    amplify = profile.get("amplify", "")
    compress = profile.get("compress", "")
    loves = "、".join((profile.get("communication_pref") or {}).get("loves", [])[:3])
    interests = "、".join((profile.get("interests") or [])[:3])

    system_prompt = (
        "你是「lens 翻译器」——把演讲内容翻译成『当一个具体的人听到这段话，他会有什么反应』。\n"
        "只输出严格 JSON，不要 markdown 围栏，不要任何解释。\n"
        "JSON 字段值内禁止英文双引号，需要引用一律用「」或《》。\n"
        "三张卡每张都必须满足双重约束（缺一不可）：\n"
        "  约束 A — 必须引用演讲转写中的某个具体细节（数字/人名/场景/动作），不能脱开演讲泛泛而谈\n"
        "  约束 B — 必须明显体现该听者的画像特征，普通人写不出来"
    )

    user_prompt = f"""【听者画像】
名字：{name}
一句话：{one_liner}
最关心 / amplify：{amplify}
反感 / compress：{compress}
偏好表达：{loves}
兴趣：{interests}

【演讲题目】{title}
【演讲转写】{transcript}

请站在「{name}」刚听到这段话的瞬间，输出 3 张卡片：

【卡 q · 他会问的一个问题】30-50 字
要求：
- 引用演讲中某个具体细节（如某个数字、某个人名、某个场景）
- 反映他的核心关心点
- 是真心的疑问，不要反问句

【卡 c · 他会担心的一个副作用】40-60 字
要求：
- 普通听众听到这段话不会立刻想到、但他会
- 与他的价值观连接（比如他反感的某种倾向）
- 包含一个具体情境或比喻

【卡 r · 他会共鸣的一个细节】40-60 字
要求：
- 抓住演讲中一个最容易被忽略的小细节（一个副词、一句举例、一个语气）
- 说出"为什么这一句让他停一下"
- 用第二人称对演讲者说话

输出严格 JSON：
{{"q": "...", "c": "...", "r": "..."}}"""

    # 一次主调 + 失败一次重试（解析失败时附 raw 输出做更严格的 prompt）
    last_raw = ""
    last_err = ""
    for attempt in range(2):
        sp = system_prompt
        up = user_prompt
        if attempt == 1:
            # 重试时强化 JSON 约束
            sp += "\n\n上次解析失败，输出必须满足：① 第一个字符是 {，最后一个字符是 }；② 字符串值内绝不能有英文双引号 \"，只能用「」或《》；③ 不要 markdown 围栏不要任何引导句。"
            up += f"\n\n上次的失败输出（仅供你避坑参考，请不要复述）：{last_raw[:200]}"
        try:
            text = llm_call(sp, up, max_tokens=800, timeout=300)
            last_raw = text
            parsed, err = parse_llm_json(text)
            if parsed and "q" in parsed and "c" in parsed and "r" in parsed:
                parsed["for_listener"] = name
                parsed["_attempt"] = attempt + 1
                return jsonify(parsed)
            last_err = err or "缺少 q/c/r 字段"
        except Exception as e:
            last_err = str(e)

    return jsonify({"error": last_err, "raw": last_raw[:500]}), 500


@bp_generate.route("/expand_topic", methods=["POST"])
def expand_topic():
    """话题一键展开：输入话题 → 生成三种模式的完整内容"""
    data = request.json or {}
    topic = data.get("topic", "").strip()
    mode = data.get("mode", "speech")
    if not topic:
        return jsonify({"error": "缺少 topic 参数"}), 400

    system_prompt, user_prompt = _build_expand_prompts(topic, mode)
    print(f"[话题展开] 模式={mode}, 话题={topic}")

    def gen():
        try:
            cmd = [CLAUDE_CMD, "-p", "--model", CLAUDE_MODEL, "--output-format", "text"]
            if system_prompt:
                cmd.extend(["--system-prompt", system_prompt])
            proc = subprocess.Popen(
                cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            )
            stdout, stderr = proc.communicate(input=user_prompt.encode("utf-8"), timeout=240)
            if proc.returncode != 0:
                err = stderr.decode("utf-8", errors="replace")
                yield f'data: {json.dumps({"error": err})}\n\n'
                return

            raw = stdout.decode("utf-8").strip()
            parsed, err = parse_llm_json(raw)
            if parsed:
                yield f'data: {json.dumps({"result": parsed})}\n\n'
            else:
                yield f'data: {json.dumps({"error": err or "无法解析返回内容", "raw": raw[:500]})}\n\n'
        except Exception as e:
            yield f'data: {json.dumps({"error": str(e)})}\n\n'

    return make_sse_response(gen)


def _build_expand_prompts(topic, mode):
    """构建话题展开的 system_prompt 和 user_prompt"""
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
        system_prompt = "你是教育内容设计专家。根据话题生成教学大纲和详细教学讲解。只输出 JSON，不要其他文字。字符串值内禁止出现任何英文双引号或中文直引号，需要引用时一律用「」书名号用《》。"
        user_prompt = f"""话题：{topic}

请生成 3-5 个教学段落。输出严格 JSON 格式：
{{
  "outline": ["知识点1标题", "知识点2标题"],
  "knowledge": "这个话题的核心知识体系和教学要点（300字以内）",
  "transcripts": [
    ["第1个知识点的第1句讲解", "第1个知识点的第2句讲解"],
    ["第2个知识点的第1句讲解"]
  ],
  "levels": [3, 4, 5],
  "tones": ["teach_example", "teach_quote", "teach_script"]
}}

要求：
- outline: 知识点标题，可用 主题 — 副标题 格式（破折号两边留空格）
- knowledge: 完整知识体系，包含概念定义、原理、应用
- transcripts: 每段 6-10 句，每句 15-40 字，像优秀老师在课堂上讲课
- levels: 每段的难度级别（1=小学低年级，4=初中，7=大学）
- tones: 每段的教学风格（teach_example/teach_quote/teach_script/teach_quiz）

JSON 写作强制规则（违反会导致解析失败）：
1. 字符串值内部**绝不能**出现英文双引号 " 或中文直引号 " "
2. 要引用原文、书名、专有名词，一律用「」或《》
3. 不要使用 markdown 代码围栏，直接输出 JSON"""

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

    return system_prompt, user_prompt
