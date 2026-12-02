"""
提示词常量集合 — 演讲/教师/聊天模式的系统提示词 + 敏感词过滤规则
"""
import json
from pathlib import Path

# 听众画像目录（demo profiles）
LISTENER_PROFILE_DIR = Path(__file__).resolve().parent.parent / "data" / "listener_profiles"


def load_listener_profile(listener_id: str) -> dict | None:
    """加载听众画像 JSON。文件不存在或非法时返回 None（静默降级到无 lens）。"""
    if not listener_id:
        return None
    safe_id = "".join(c for c in listener_id if c.isalnum() or c in "-_")
    if not safe_id:
        return None
    fp = LISTENER_PROFILE_DIR / f"{safe_id}.json"
    if not fp.exists():
        return None
    try:
        return json.loads(fp.read_text(encoding="utf-8"))
    except Exception:
        return None


_TONE_TASK_ZH = {
    "easy": "提炼一句最有力的金句或标语",
    "meme": "举一个生动具体的例子或类比",
    "pro": "用通俗的语言解释核心逻辑",
    "roast": "把内容浓缩为简短总结",
}


def audience_lens(profile: dict | None, tone: str = "pro") -> str | None:
    """
    把听众画像翻译成 **完整的 system prompt**（替换式，不与 TONE_PROMPTS 拼接）。
    返回 None = 不启用 lens，调用方应走原 TONE_PROMPTS（向后兼容）。

    设计原因：与 TONE_PROMPTS 拼接时，LLM 会被原英文 prompt 的 "20-30 chars"
    硬约束钳住，amplify/compress 字段失效。本函数取代整个 system prompt。
    """
    if not profile:
        return None
    name = profile.get("display_name", "听众")
    one_liner = profile.get("one_liner", "")
    amplify = profile.get("amplify", "")
    compress = profile.get("compress", "")
    pref = profile.get("communication_pref", {}) or {}
    loves = "、".join(pref.get("loves", [])[:4])
    hates = "、".join(pref.get("hates", [])[:3])
    interests = "、".join((profile.get("interests") or [])[:5])

    task = _TONE_TASK_ZH.get(tone, _TONE_TASK_ZH["pro"])

    parts = [
        # 任务和约束放最前，避免被 few-shot 示范带偏
        "你是演讲实时辅助 AI，每次只输出一段 80-130 字的纯中文段落，作为演讲补充材料显示。",
        "严格禁止：HTML、CSS、JavaScript、代码块、emoji、markdown 标题/列表/表格/引用块/加粗/斜体、任何前缀（『翻译：』『卡片：』『正文：』）、任何后缀说明（『翻译说明』『下一步建议』）。",
        "只输出一段普通的中文段落，写完即停。",
        "",
        f"本次任务：{task}，但要专门为『{name}』这位听众优化选材。",
        "",
        f"【听众画像】{name}——{one_liner}",
    ]
    if interests:
        parts.append(f"【听众关心】{interests}")
    if amplify:
        parts.append(f"【放大旋钮】把原文当作一句『抛砖引玉』，用『{amplify}』为坐标系展开。原文没提的具体细节，你被授权从听众领域的真实知识里调用并写出来——不要怕『超出原文』。")
        parts.append(f"【硬性要求】输出中必须包含至少 2 个以下元素，否则视为失败重写：① 具体数字（百分比/年份/金额/规模）；② 真实案例或公司/产品名（例如『像 Git』『Coinbase 年收 30 亿』『FTX 已证伪』）；③ 与听众世界的精确对照（『传统数据库 vs 区块链』『银行 vs 链上结算』）。")
    if compress:
        parts.append(f"【过滤旋钮】不要出现：{compress}")
    if loves:
        parts.append(f"【偏好表达】{loves}")
    if hates:
        parts.append(f"【反感表达】{hates}")

    # Few-shot 示范：用一段同长度的纯文本，让 LLM 看力度也看格式
    example = profile.get("example_translation") or {}
    if example.get("original") and example.get("translated"):
        parts += [
            "",
            "【格式与力度示范】（输出长度、风格请对齐这一段）",
            f"  原文示范：{example['original']}",
            f"  翻译示范：{example['translated']}",
        ]

    parts += [
        "",
        "自检铁律：",
        "1. 是否在 80-130 字之间？少了重写补足，多了删到 130 字内。",
        "2. 是否含 markdown 符号（# > * - | `）、HTML 标签、emoji？有就重写为纯文本。",
        "3. 是否含前缀/后缀说明（『翻译：』『以下是…』『翻译说明』）？有就删除。",
        "4. 这位听众读完会觉得『这是为我写的』吗？不会就重写。",
        "",
        "直接输出一段 80-130 字纯中文段落，写完即停。",
    ]
    return "\n".join(parts)


# ===== 演讲模式提示词 =====
_SYS_BASE = "Output ONLY plain Chinese text, 20-30 chars. NEVER use emoji, symbols, markdown, or any non-Chinese-character except commas and periods."

TONE_PROMPTS = {
    "easy": f"Distill the speech into ONE powerful Chinese golden sentence with personification or metaphor, like a poster tagline. {_SYS_BASE}",
    "meme": f"Give ONE vivid real-life example or analogy that illustrates the speaker's point. Use a concrete scenario anyone can picture. ONE Chinese sentence. {_SYS_BASE}",
    "pro": f"Explain the underlying logic of what the speaker just said in plain language. Make the abstract concept clear and tangible. ONE Chinese sentence. {_SYS_BASE}",
    "roast": f"Summarize everything the speaker said into ONE concise Chinese sentence that captures the overall theme and key takeaway. {_SYS_BASE}",
}

# ===== 教师模式提示词 =====
LEVEL_DESC = {
    1: "幼儿园小朋友（5-6岁）：用最简单的词汇，短句子，生活中的比喻，像讲故事一样",
    2: "小学低年级（7-9岁）：简单词汇，具体形象的例子，活泼有趣的语气",
    3: "小学高年级（10-12岁）：可以用稍微复杂的概念，但要配合生动的类比",
    4: "初中生（13-15岁）：可以引入抽象概念，但需要具体例子辅助理解",
    5: "高中生（16-18岁）：可以使用学科术语，逻辑推理，适当的深度分析",
    6: "大学生（18-22岁）：专业术语，学术视角，跨学科联系，批判性思维",
    7: "研究生/专业人士：学术深度，前沿概念，方法论分析，行业洞察",
}


def teacher_sys(tone_key, level):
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


# ===== 聊天模式提示词 =====
CHAT_SYS = {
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

禁止使用emoji、markdown格式、特殊符号。输出纯中文。""",
}

# ===== 敏感词过滤规则 =====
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
