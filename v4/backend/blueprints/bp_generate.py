"""
内容生成路由 — /generate, /summarize, /golden_quote, /gen_chat_insight, /gen_topology, /expand_topic
"""
import json
import re
import subprocess
from flask import Blueprint, request, jsonify, Response, stream_with_context

from services.llm_client import llm_call, CLAUDE_CMD, CLAUDE_MODEL
from services.prompts import TONE_PROMPTS, CHAT_SYS, teacher_sys
from services.utils import parse_llm_json
from services.stream_generators import generate_local_stream, generate_cloud_stream, make_sse_response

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

    if not transcript and not title:
        return jsonify({"error": "缺少题目或语音内容"}), 400

    # 根据系统模式选择提示词
    if system_mode == "teacher" and tone.startswith("teach_"):
        system_prompt = teacher_sys(tone, level)
    else:
        system_prompt = TONE_PROMPTS.get(tone, TONE_PROMPTS["pro"])

    # 构建 user_prompt
    user_prompt = _build_user_prompt(system_mode, tone, title, transcript, knowledge)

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
        parsed, err = parse_llm_json(text)
        if parsed:
            return jsonify(parsed)
        return jsonify({"error": err or "解析失败", "raw": text}), 500
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@bp_generate.route("/gen_chat_insight", methods=["POST"])
def gen_chat_insight():
    """聊天模式：分析对话，生成带数据的洞察卡片（流式）

    V4 高级模式可传 max_chars=150 收紧字数；省略时保持 v3 默认 600
    """
    data = request.json or {}
    transcript = data.get("transcript", "")
    context = data.get("context", "")
    tone = data.get("tone", "chat_data")
    provider = data.get("provider", "cloud")
    try:
        max_chars = int(data.get("max_chars", 600))
    except (TypeError, ValueError):
        max_chars = 600
    max_chars = max(40, min(max_chars, 1200))  # 安全夹紧

    if not transcript:
        return jsonify({"error": "缺少对话内容"}), 400

    system_prompt = CHAT_SYS.get(tone, CHAT_SYS["chat_data"])
    context_part = f"\n[之前的对话]\n{context}" if context else ""

    # V4 短卡模式：在 system_prompt 头部追加严格字数约束（提示词层 + max_chars 双重保险）
    if max_chars <= 200:
        system_prompt = (
            f"重要：严格控制输出长度在 {max_chars} 字以内（中文字符），简洁有力，不展开多余说明。\n"
            + system_prompt
        )

    user_prompt = f"""[当前对话内容]
{transcript}{context_part}

请根据以上对话内容，提供一条有数据支持的洞察。"""

    if provider == "cloud":
        return generate_cloud_stream(system_prompt, user_prompt, max_chars=max_chars)
    return generate_local_stream(system_prompt, user_prompt, max_chars=max_chars)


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


@bp_generate.route("/gen_topo_from_dialogue", methods=["POST"])
def gen_topo_from_dialogue():
    """V4 高级模式: 从对话片段提炼 1-2 个新概念节点，并与现有节点连边

    Body:
        transcript: 当前对话片段
        context: 之前的对话上下文（可选）
        existing_nodes: [{id, label}, ...] 当前已经画在画布上的节点
    Returns:
        {"new_nodes": [...], "new_edges": [...]}
    """
    data = request.json or {}
    transcript = (data.get("transcript", "") or "").strip()[:2000]   # 防长输入
    context = (data.get("context", "") or "").strip()[:2000]
    existing_nodes = (data.get("existing_nodes") or [])[:50]          # 节点超过 50 时截断

    if not transcript:
        return jsonify({"error": "缺少对话内容"}), 400

    existing_part = ""
    if existing_nodes:
        labels = [
            f'{n.get("label","")}({n.get("id","")})'
            for n in existing_nodes
            if isinstance(n, dict) and n.get("label")
        ]
        if labels:
            existing_part = "\n[已经画在画布上的节点]\n" + "、".join(labels)

    context_part = f"\n[之前的对话]\n{context}" if context else ""
    next_idx = len(existing_nodes)

    user_prompt = f"""你正在画一张动态思维导图，跟着两个人的聊天实时记录核心概念。
{existing_part}{context_part}

[当前对话片段]
{transcript}

请从这段对话中提炼 1-2 个【新出现的】核心概念作为新节点，每个新节点必须与至少一个现有节点（如果现有节点为空就彼此连边）连边。
严格要求：
- 新节点 label 中文 2-6 字，抓概念，不抓人名 / 语气词 / 通用动词
- 不要重复已经存在的节点 label
- 新节点 id 用 nN 格式，N 从 {next_idx} 开始递增
- 每条边 label 1-3 字，描述关系（如 延伸 / 对比 / 包含 / 反驳 / 因果 / 例证）
- 输出纯 JSON，不要 markdown 围栏，不要解释
- 如果对话里没有真正新的核心概念，返回空数组

JSON 格式：
{{"new_nodes":[{{"id":"n{next_idx}","label":"概念","group":0}}],"new_edges":[{{"from":"...","to":"n{next_idx}","label":"关系"}}]}}"""

    try:
        text = llm_call(
            "你是动态思维导图增量生成器。只输出纯 JSON，禁止任何其他内容。",
            user_prompt, max_tokens=400, temperature=0.5
        )
        parsed, err = parse_llm_json(text)
        if parsed:
            # 兜底：保证字段存在
            parsed.setdefault("new_nodes", [])
            parsed.setdefault("new_edges", [])
            return jsonify(parsed)
        return jsonify({"error": err or "解析失败", "raw": text[:500]}), 500
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@bp_generate.route("/expand_node", methods=["POST"])
def expand_node():
    """V4 高级模式：点击思维导图节点 → 围绕该节点生成 2-3 个子节点 + 边

    Body:
        node_id: 被点击节点 id
        node_label: 被点击节点 label
        context: 最近对话上下文（影响子节点生成方向）
        existing_nodes: [{id, label}, ...] 当前画布上所有节点（用于去重）
    Returns:
        {"new_nodes": [...], "new_edges": [...]}  // 子节点都从 node_id 连出
    """
    data = request.json or {}
    node_id = (data.get("node_id", "") or "").strip()[:40]
    node_label = (data.get("node_label", "") or "").strip()[:40]
    context = (data.get("context", "") or "").strip()[:2000]
    existing_nodes = (data.get("existing_nodes") or [])[:50]

    if not node_id or not node_label:
        return jsonify({"error": "缺少 node_id 或 node_label"}), 400

    existing_part = ""
    if existing_nodes:
        labels = [
            f'{n.get("label","")}({n.get("id","")})'
            for n in existing_nodes
            if isinstance(n, dict) and n.get("label")
        ]
        if labels:
            existing_part = "\n[当前画布上已有的节点 - 不要重复生成]\n" + "、".join(labels)

    context_part = f"\n[最近对话上下文]\n{context}" if context else ""
    next_idx = len(existing_nodes)

    user_prompt = f"""用户在动态思维导图上点击了节点【{node_label}】({node_id})，希望以这个节点为中心扩展更多相关概念。
{existing_part}{context_part}

请围绕【{node_label}】生成 2-3 个【新的】子节点，每个子节点都从【{node_id}】连边出去。
严格要求：
- 子节点必须真的与【{node_label}】相关，结合上下文给出有信息量的扩展
- 子节点 label 中文 2-6 字
- 不要生成已有的节点 label
- 子节点 id 用 nN 格式，N 从 {next_idx} 开始递增
- 每条边的 from 必须是【{node_id}】，to 是新子节点 id，label 1-3 字描述关系
- 输出纯 JSON，不要 markdown 围栏

JSON 格式：
{{"new_nodes":[{{"id":"n{next_idx}","label":"子概念","group":1}}],"new_edges":[{{"from":"{node_id}","to":"n{next_idx}","label":"包含"}}]}}"""

    try:
        text = llm_call(
            "你是动态思维导图节点扩展器。围绕被点击的节点生成 2-3 个子节点。只输出纯 JSON。",
            user_prompt, max_tokens=400, temperature=0.6
        )
        parsed, err = parse_llm_json(text)
        if parsed:
            parsed.setdefault("new_nodes", [])
            parsed.setdefault("new_edges", [])
            return jsonify(parsed)
        return jsonify({"error": err or "解析失败", "raw": text[:500]}), 500
    except Exception as e:
        return jsonify({"error": str(e)}), 500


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
