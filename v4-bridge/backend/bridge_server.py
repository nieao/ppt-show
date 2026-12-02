"""
v4-bridge — 桥接管家
把老板的模糊指令翻译成员工详细任务卡 + 员工能力库匹配。

端口 8298 (独立项目,不依赖 v4 主路径)

路由:
    GET  /health                 健康检查
    POST /bridge/expand          老板原话 → JSON {brief, intent, cards:[...]}
    POST /bridge/match           任务卡 + 团队 → 推荐 1-2 人 + 定制说明
    GET  /bridge/members         列出能力库成员
"""
from __future__ import annotations
import json
import subprocess
from pathlib import Path

from flask import Flask, jsonify, request
from flask_cors import CORS

app = Flask(__name__)
CORS(app)

# === 数据 ===
PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_ROOT / "data"
ABILITY_FILE = DATA_DIR / "ability_mock.json"

# === Claude CLI ===
CLAUDE_CMD = "claude.cmd"
CLAUDE_MODEL = "sonnet"


def claude_call(system: str, user: str, timeout: int = 180) -> str:
    """直调 Claude CLI subprocess (独立模块,不依赖 v4 services)"""
    cmd = [CLAUDE_CMD, "-p", "--model", CLAUDE_MODEL, "--output-format", "text"]
    if system:
        cmd.extend(["--system-prompt", system])
    proc = subprocess.run(
        cmd, input=user.encode("utf-8"), capture_output=True, timeout=timeout
    )
    if proc.returncode != 0:
        err = proc.stderr.decode("utf-8", errors="replace")
        raise RuntimeError(f"claude CLI 失败: {err}")
    return proc.stdout.decode("utf-8").strip()


def load_members() -> list:
    if not ABILITY_FILE.exists():
        return []
    try:
        return json.loads(ABILITY_FILE.read_text(encoding="utf-8")).get("members", [])
    except Exception:
        return []


def parse_json_loose(text: str):
    """从可能含 markdown 围栏 / 解释文字的 LLM 输出里提第一个 JSON 对象"""
    if not text:
        return None
    text = text.strip()
    # 去 markdown 代码围栏
    if text.startswith("```"):
        lines = text.split("\n")
        if lines and lines[-1].startswith("```"):
            text = "\n".join(lines[1:-1])
        else:
            text = "\n".join(lines[1:])
    start = text.find("{")
    if start < 0:
        return None
    depth = 0
    in_str = False
    esc = False
    for i, c in enumerate(text[start:], start):
        if esc:
            esc = False
            continue
        if c == "\\":
            esc = True
            continue
        if c == '"':
            in_str = not in_str
            continue
        if in_str:
            continue
        if c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                snippet = text[start:i + 1]
                try:
                    return json.loads(snippet)
                except Exception:
                    return None
    return None


# ─────────────────────────────────────────────────────────────────
# 路由
# ─────────────────────────────────────────────────────────────────

@app.route("/health")
def health():
    return jsonify({"status": "ok", "service": "v4-bridge", "members": len(load_members())})


_EXPAND_SYSTEM = """你是项目方向桥接器。老板的指令往往一句话模糊("做一下""看着办")，
你的任务**不是**把它展开成长清单，而是给出 3-5 个**清晰可选的执行方向**，
让老板/团队一眼扫到自己要的那个方向。每个方向只用 1-2 句话说清楚它是什么、什么场景用，
**不要列详细步骤**——细节由后续 /bridge/refine 阶段展开。

# 输出协议（铁律）

**只输出一个 JSON 对象，严格用以下英文 key，不要中文 key、不要额外字段、不要 markdown 围栏、不要解释文字。**

合法 key 集合（顶层）：`brief` `intent` `directions`
合法 key 集合（每个方向）：`id` `title` `one_liner` `fits_when` `tradeoff` `est_total_hour` `tag`

任何中文 key（如 "方向" / "标题" / "适用场景"）都会让系统解析失败。

# 输出示例（严格按这个结构）

```
{
  "brief": "客户感谢页",
  "intent": "用一个简短形式表达谢意，可能强化关系或引导后续动作",
  "directions": [
    {
      "id": "D1",
      "title": "邮件 H5",
      "one_liner": "用一封带样式的邮件推送给客户，最轻最快",
      "fits_when": "客户量少、关系熟、希望立刻送达",
      "tradeoff": "邮件客户端兼容差，复杂样式会乱；不能跟踪打开行为",
      "est_total_hour": 2,
      "tag": "轻"
    },
    {
      "id": "D2",
      "title": "独立网页",
      "one_liner": "一个可分享的链接页面，能放进微信/邮件/二维码",
      "fits_when": "希望看到访问数据、希望有 CTA 引导后续动作",
      "tradeoff": "需要部署、需要域名管理；初次成本高",
      "est_total_hour": 4,
      "tag": "中"
    },
    {
      "id": "D3",
      "title": "PPT/PDF 文档",
      "one_liner": "做成正式文档，邮件附件或打印送达",
      "fits_when": "对方是老板/政府/正式合作场合",
      "tradeoff": "无法量化效果；不容易让人深入阅读",
      "est_total_hour": 1.5,
      "tag": "正式"
    }
  ]
}
```

# 铁律
1. 给 3-5 个**真正不同**的执行方向（不要换皮）
2. 每个方向 `one_liner` 10-25 字，一句话说清是什么
3. `fits_when` 10-20 字，什么场景该选这个
4. `tradeoff` 10-30 字，这个方向的代价/缺点（最关键的诚实信号）
5. `tag` 用一个汉字短词区分：轻/中/重/正式/快/精/野
6. `est_total_hour` 数字（不含选定后的精修，只是做出 v1 的总工时）
7. 不要列详细步骤、不要列 must/checklist —— 那是下一阶段的事
8. 不要 emoji 不要 markdown
"""


@app.route("/bridge/expand", methods=["POST"])
def expand():
    data = request.json or {}
    text = (data.get("text") or "").strip()
    context = (data.get("context") or "").strip()
    if not text:
        return jsonify({"error": "text required"}), 400
    if len(text) < 3:
        return jsonify({"error": "文字太短，老板请稍微多说几个字"}), 400
    text = text[:1500]
    context = context[:1500]

    user_prompt = (
        f"老板的原话：\n{text}\n\n"
        + (f"额外上下文：\n{context}\n\n" if context else "")
        + "请给出 3-5 个**互斥的执行方向**（alternatives, not steps）。\n"
        + "每个方向都是一个**完整可独立交付的方案**。\n"
        + "比如\"做一个感谢页\"的方向应该是：邮件H5 / 独立网页 / PDF文档 / PPT图片 / 短视频音频，\n"
        + "选一个就不需要做其他几个。**不要给我 step1/step2/step3 这种顺序步骤**。\n\n"
        + "**关键铁律**：\n"
        + "1. 输出**纯 JSON**，第一个字符是 `{`，最后一个字符是 `}`，不要 markdown 围栏不要解释。\n"
        + "2. 每个方向**必须**包含全部 7 个字段：`id` `title` `one_liner` `fits_when` `tradeoff` `est_total_hour` `tag`，缺一个都算失败。\n"
        + "3. 特别是 `tradeoff`（代价/不适合场景）—— 这是让使用者一眼判断该不该选这个方向的关键信号。**不能省略，不能写空字符串**。\n"
        + "4. 不要自创字段（如 `form` / `tagline` / `style_hint` / `tech` / `share_method` / `not_for` / `effort`）。"
    )
    try:
        raw = claude_call(_EXPAND_SYSTEM, user_prompt, timeout=180)
    except subprocess.TimeoutExpired:
        return jsonify({"error": "Claude 超时，试试更短指令"}), 504
    except Exception as e:
        return jsonify({"error": str(e)}), 500

    parsed = parse_json_loose(raw)
    if not parsed:
        return jsonify({"error": "Claude 输出不是 JSON", "raw": raw[:500]}), 500

    # 中文 key → 英文 key 的兜底映射（防止 Claude 不守规矩）
    parsed = _normalize_expand(parsed)
    parsed.setdefault("brief", "")
    parsed.setdefault("intent", "")
    parsed.setdefault("directions", [])
    return jsonify(parsed)


# ─────────────────────────────────────────────────────────────────
# normalize: Claude 偶尔用中文 key 时的兜底
# ─────────────────────────────────────────────────────────────────

_TOP_KEY_MAP = {
    "总览": "brief", "标题": "brief", "title": "brief", "summary": "brief",
    "task": "brief", "task_raw": "brief", "boss_original": "brief",
    "意图": "intent", "目的": "intent", "目标": "intent", "intent_summary": "intent",
    "interpreted_as": "intent", "理解为": "intent",
    "方向": "directions", "选项": "directions", "options": "directions",
    "choices": "directions", "paths": "directions", "alternatives": "directions",
    "approaches": "directions", "solutions": "directions", "ways": "directions",
}
_DIR_KEY_MAP = {
    "方向": "title", "名称": "title", "name": "title",
    "一句话": "one_liner", "简介": "one_liner", "summary": "one_liner",
    "description": "one_liner", "desc": "one_liner", "描述": "one_liner",
    "适用场景": "fits_when", "场景": "fits_when", "use_case": "fits_when", "when": "fits_when",
    "best_for": "fits_when", "适合": "fits_when", "适合场景": "fits_when",
    "代价": "tradeoff", "缺点": "tradeoff", "cons": "tradeoff", "drawback": "tradeoff",
    "not_for": "tradeoff", "不适合": "tradeoff", "limitations": "tradeoff",
    "工时": "est_total_hour", "预估工时": "est_total_hour", "总工时": "est_total_hour",
    "estimate": "est_total_hour", "hours": "est_total_hour",
    "effort": "tag", "投入": "tag", "成本": "tag",
    "标签": "tag", "label": "tag",
    "deliverable": "deliverable", "交付物": "deliverable", "output": "deliverable",
    "format": "format", "格式": "format",
}


def _normalize_expand(d: dict) -> dict:
    if not isinstance(d, dict):
        return {}
    out = {}
    for k, v in d.items():
        nk = _TOP_KEY_MAP.get(k, k)
        # 注意：多个源 key 映射到同一目标时，后映射到非空值优先
        if nk in out and out[nk]:
            continue
        out[nk] = v
    dirs = out.get("directions") or []
    if isinstance(dirs, list):
        norm = []
        for i, dd in enumerate(dirs):
            if not isinstance(dd, dict):
                continue
            nd = {}
            for k, v in dd.items():
                nk = _DIR_KEY_MAP.get(k, k)
                if nk in nd and nd[nk]:
                    continue
                nd[nk] = v
            nd.setdefault("id", f"D{i + 1}")
            # est_total_hour 字符串 → 数字
            import re
            eh = nd.get("est_total_hour")
            if isinstance(eh, str):
                m = re.search(r"[\d.]+", eh)
                if m:
                    try:
                        nd["est_total_hour"] = float(m.group(0))
                    except Exception:
                        pass
            # tag 太长就压缩到首词（"高(需要设计+部署)" → "高"）
            tag = nd.get("tag")
            if isinstance(tag, str) and len(tag) > 4:
                m = re.match(r"^[低中高轻快精野正式重难简易]+", tag)
                if m:
                    nd["tag"] = m.group(0)
            norm.append(nd)
        out["directions"] = norm
    return out


# ─────────────────────────────────────────────────────────────────
# /bridge/refine — 选定方向后展开详细任务卡
# ─────────────────────────────────────────────────────────────────

_REFINE_SYSTEM = """你是把"已选定的执行方向"展开为可勾选任务卡的 AI 助手。
用户已经在 3-5 个方向中选了一个，现在你要把这个方向落到 5-8 张具体任务卡。

# 输出协议（铁律）

**只输出一个 JSON 对象，严格英文 key，不要 markdown 围栏。**

合法 key 集合（顶层）：`direction_id` `cards`
合法 key 集合（每张卡）：`title` `must` `hint` `gotcha` `owner_hint` `eta_hour`

# 输出示例

```
{
  "direction_id": "D1",
  "cards": [
    {
      "title": "确认场景与基调",
      "must": ["问清楚是签约后/项目交付/节日", "确定主体署名是公司还是个人", "确认是否需要 CTA"],
      "hint": "把模糊指令逼出 5 个具体问题再开工",
      "gotcha": "不先问，写出来的文案会满是套话",
      "owner_hint": "项目管理",
      "eta_hour": 0.5
    }
  ]
}
```

# 铁律
1. 一张卡 = 一个人 1-4 小时内能做完
2. 必须有 "确认/澄清"、"验收"、"交付/上线" 类型的卡
3. owner_hint 用通用角色：设计 / 文案 / 开发 / 项目管理 / 综合
4. 每张卡都要有 gotcha — 这是 AI 比人强的地方
5. eta_hour 是数字
6. 卡片数量 5-8 张（不是越多越好）
"""

_CARD_KEY_MAP = {
    "任务": "title", "卡片标题": "title", "name": "title",
    "详细说明": "must", "动作": "must", "checklist": "must", "subtasks": "must", "steps": "must",
    "提示": "hint", "tip": "hint",
    "坑": "gotcha", "注意": "gotcha", "warning": "gotcha", "雷区": "gotcha",
    "负责人": "owner_hint", "角色": "owner_hint", "owner": "owner_hint", "role": "owner_hint",
    "预估工时": "eta_hour", "工时": "eta_hour", "时长": "eta_hour", "estimate": "eta_hour", "hours": "eta_hour",
}


def _normalize_refine(d: dict) -> dict:
    if not isinstance(d, dict):
        return {}
    cards = d.get("cards") or d.get("任务清单") or d.get("卡片") or []
    norm_cards = []
    if isinstance(cards, list):
        for c in cards:
            if not isinstance(c, dict):
                continue
            nc = {}
            for k, v in c.items():
                nk = _CARD_KEY_MAP.get(k, k)
                nc[nk] = v
            eh = nc.get("eta_hour")
            if isinstance(eh, str):
                import re
                m = re.search(r"[\d.]+", eh)
                if m:
                    try:
                        nc["eta_hour"] = float(m.group(0))
                    except Exception:
                        pass
            if isinstance(nc.get("must"), str):
                nc["must"] = [nc["must"]]
            elif not isinstance(nc.get("must"), list):
                nc["must"] = []
            norm_cards.append(nc)
    return {
        "direction_id": d.get("direction_id") or d.get("方向") or "",
        "cards": norm_cards,
    }


@app.route("/bridge/refine", methods=["POST"])
def refine():
    """选定方向后展开详细任务卡"""
    data = request.json or {}
    direction = data.get("direction") or {}
    boss_text = (data.get("boss_text") or "").strip()
    intent = (data.get("intent") or "").strip()
    if not direction.get("title"):
        return jsonify({"error": "direction.title required"}), 400

    direction_block = json.dumps(direction, ensure_ascii=False, indent=2)
    user_prompt = (
        f"老板原话：{boss_text or '(未提供)'}\n\n"
        f"推断意图：{intent or '(未提供)'}\n\n"
        f"用户已选方向：\n{direction_block}\n\n"
        "请为这个方向展开 5-8 张可勾选任务卡。\n\n"
        "**关键铁律**：你必须输出**纯 JSON 对象**，不能输出任何 markdown 标题（### / ## / **）、不能输出 `- [ ]` 列表、不能输出表格。\n"
        "你的输出第一个字符必须是 `{`，最后一个字符必须是 `}`。\n"
        "把任务列表放到 `cards` 数组里，每张卡的勾选项放到 `must` 数组里。"
    )
    try:
        raw = claude_call(_REFINE_SYSTEM, user_prompt, timeout=180)
    except subprocess.TimeoutExpired:
        return jsonify({"error": "Claude 超时"}), 504
    except Exception as e:
        return jsonify({"error": str(e)}), 500

    parsed = parse_json_loose(raw)
    if not parsed:
        return jsonify({"error": "Claude 输出不是 JSON", "raw": raw[:500]}), 500
    return jsonify(_normalize_refine(parsed))


_MATCH_SYSTEM = """你是 AI 任务派单助手。给你一张任务卡 + 团队成员能力库，
为这张卡匹配 1-2 个最合适的人，并为每个人写一段定制化的任务说明。

输出**严格 JSON**：
{
  "ranked": [
    {
      "member_id": "对应 members 里的 id",
      "name": "成员名",
      "score": 数字 0-100,
      "why": "选 ta 的理由(30-50 字，必须引用 ta 的历史/技能)",
      "custom_brief": "给 ta 看的定制版任务说明(80-150 字，结合 ta 的风格 / 雷区)"
    }
  ]
}

铁律：
1. 至少 1 个，至多 2 个
2. why 必须具体引用 ta 的历史/技能，不能空话
3. custom_brief 要因人而异 — 给"细节型"的人，把 must 拆得更细；给"创意型"的人，留空间但圈出验收
4. 不要派给完全不搭的人
5. 纯 JSON，不要 markdown
"""


@app.route("/bridge/match", methods=["POST"])
def match():
    data = request.json or {}
    card = data.get("card") or {}
    if not card.get("title"):
        return jsonify({"error": "card.title required"}), 400

    members = data.get("members") or load_members()
    if not members:
        return jsonify({"error": "ability 库为空"}), 500

    members_block = json.dumps(members, ensure_ascii=False, indent=2)
    card_block = json.dumps(card, ensure_ascii=False, indent=2)

    user_prompt = (
        f"任务卡：\n{card_block}\n\n"
        f"团队成员库：\n{members_block}\n\n"
        "请匹配并输出 JSON。"
    )
    try:
        raw = claude_call(_MATCH_SYSTEM, user_prompt, timeout=180)
    except subprocess.TimeoutExpired:
        return jsonify({"error": "Claude 超时"}), 504
    except Exception as e:
        return jsonify({"error": str(e)}), 500

    parsed = parse_json_loose(raw)
    if not parsed:
        return jsonify({"error": "Claude 输出不是 JSON", "raw": raw[:500]}), 500

    parsed["ranked"] = _normalize_match(parsed)
    if not parsed["ranked"]:
        parsed["_debug_raw"] = raw[:600]
    return jsonify(parsed)


def _normalize_match(parsed: dict) -> list:
    """把 Claude 各种花式输出统一成 [{member_id,name,score,why,custom_brief}, ...]"""
    if not isinstance(parsed, dict):
        return []

    # 路径 A：标准 ranked / matches / recommendations / 中文 key
    ranked = (
        parsed.get("ranked")
        or parsed.get("matches")
        or parsed.get("recommendations")
        or parsed.get("推荐")
        or parsed.get("匹配")
        or parsed.get("排序")
    )

    # 路径 B：单人 assigned_to / assignee 形式 — 转成单元素 ranked
    if not ranked:
        assigned = (
            parsed.get("assigned_to")
            or parsed.get("assignee")
            or parsed.get("recommended")
            or parsed.get("best_match")
        )
        if isinstance(assigned, dict):
            reasons = parsed.get("match_reasons") or parsed.get("reasons") or []
            why = reasons[0] if isinstance(reasons, list) and reasons else (
                parsed.get("why") or parsed.get("reason") or ""
            )
            # custom_brief 可能在 recommended_brief 里
            rb = parsed.get("recommended_brief") or parsed.get("custom_brief") or ""
            if isinstance(rb, dict):
                rb = json.dumps(rb, ensure_ascii=False)
            ranked = [{
                "member_id": assigned.get("id") or assigned.get("member_id") or "",
                "name": assigned.get("name") or "",
                "score": parsed.get("match_score") or parsed.get("score") or 0,
                "why": why,
                "custom_brief": rb,
            }]

    if not isinstance(ranked, list):
        return []

    norm = []
    for r in ranked:
        if not isinstance(r, dict):
            continue
        n = dict(r)
        n.setdefault("member_id", n.get("id") or n.get("成员id") or "")
        n.setdefault("name", n.get("姓名") or n.get("成员") or "")
        n.setdefault("score", n.get("分数") or n.get("评分") or 0)
        n.setdefault("why", n.get("理由") or n.get("原因") or "")
        if "custom_brief" not in n:
            n["custom_brief"] = (
                n.get("brief") or n.get("定制说明") or n.get("说明") or ""
            )
        # score 可能是 0.95 之类小数，转成 0-100
        try:
            s = float(n["score"])
            if 0 < s <= 1:
                n["score"] = round(s * 100)
            else:
                n["score"] = round(s)
        except Exception:
            n["score"] = 0
        norm.append(n)
    return norm


@app.route("/bridge/members")
def list_members_route():
    return jsonify({"members": load_members()})


# ─────────────────────────────────────────────────────────────────
# 主入口
# ─────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    members = load_members()
    print("=" * 60)
    print("v4-bridge 桥接管家")
    print("=" * 60)
    print(f"端口: 8298")
    print(f"能力库: {ABILITY_FILE}")
    print(f"成员数: {len(members)} ({', '.join(m.get('name','?') for m in members[:5])})")
    print(f"健康检查: http://localhost:8298/health")
    print("=" * 60)
    app.run(host="0.0.0.0", port=8298, threaded=True)
