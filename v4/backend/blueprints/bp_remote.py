"""
远控 API 路由 — SSE 命令流、会话管理、提词器、模式切换、幻灯片生成
"""
import json
import queue
import threading
from flask import Blueprint, request, jsonify, Response, stream_with_context

from services.llm_client import llm_call
from services.prompts import TONE_PROMPTS
from services.stream_generators import generate_local_stream, generate_cloud_stream

# 延迟注入：在 llm_server.py 中设置
session_mgr = None   # SessionManager
broadcaster = None    # SSEBroadcaster

bp_remote = Blueprint("remote", __name__)


def init_remote(sess_mgr, sse_broadcaster):
    """初始化依赖（由 llm_server.py 调用）"""
    global session_mgr, broadcaster
    session_mgr = sess_mgr
    broadcaster = sse_broadcaster


@bp_remote.route("/api/commands")
def api_commands():
    """SSE 命令流 — 前端订阅此端点接收远控指令"""
    q = broadcaster.subscribe()

    def stream():
        yield f"data: {json.dumps({'type': 'connected', 'session': session_mgr.get_session()}, ensure_ascii=False)}\n\n"
        try:
            while True:
                try:
                    msg = q.get(timeout=30)
                    yield f"data: {json.dumps(msg, ensure_ascii=False)}\n\n"
                except queue.Empty:
                    yield f": heartbeat\n\n"
        except GeneratorExit:
            pass
        finally:
            broadcaster.unsubscribe(q)

    return Response(
        stream_with_context(stream()),
        mimetype="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}
    )


@bp_remote.route("/api/session/start", methods=["POST"])
def api_session_start():
    """开始新会话"""
    data = request.json or {}
    session = session_mgr.start_session(
        mode=data.get("mode", "manual"),
        system_mode=data.get("system_mode", "speech"),
        tone=data.get("tone", "easy"),
        provider=data.get("provider", "cloud"),
    )
    broadcaster.push("session_start", {
        "mode": session["mode"],
        "system_mode": session["system_mode"],
    })
    return jsonify({"ok": True, "session": session})


@bp_remote.route("/api/outline/set", methods=["POST"])
def api_outline_set():
    """设置结构化提纲"""
    data = request.json or {}
    outline = data.get("outline")
    if not outline:
        return jsonify({"error": "缺少 outline"}), 400

    sections = outline.get("sections", [])
    if not sections:
        return jsonify({"error": "outline.sections 不能为空"}), 400

    session_mgr.set_outline(outline)
    broadcaster.push("outline_set", outline)
    return jsonify({"ok": True, "sections_count": len(sections)})


@bp_remote.route("/api/slide/generate", methods=["POST"])
def api_slide_generate():
    """为指定段落生成AI内容"""
    data = request.json or {}
    section_idx = data.get("section_index", session_mgr.get_current_section())
    outline = session_mgr.get_outline()

    if not outline or section_idx >= len(outline.get("sections", [])):
        return jsonify({"error": "无效的段落索引"}), 400

    section = outline["sections"][section_idx]
    tone = outline.get("tone", session_mgr.get("tone", "easy"))
    goal = outline.get("goal", "")
    audience = outline.get("audience", "")

    knowledge = "\n".join(f"- {b}" for b in section.get("bullets", []))

    broadcaster.push("slide_goto", {"index": section_idx})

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

    provider = session_mgr.get("provider", "cloud")
    if provider == "cloud":
        return generate_cloud_stream(system_prompt, user_prompt)
    return generate_local_stream(system_prompt, user_prompt)


@bp_remote.route("/api/speak/start", methods=["POST"])
def api_speak_start():
    """触发 TTS 朗读"""
    data = request.json or {}
    text = data.get("text", "").strip()
    if not text:
        return jsonify({"error": "缺少 text"}), 400
    session_mgr.set_speaking(True)
    broadcaster.push("speak", {"text": text})
    return jsonify({"ok": True})


@bp_remote.route("/api/mode/set", methods=["POST"])
def api_mode_set():
    """切换运行模式"""
    data = request.json or {}
    mode = data.get("mode")
    if mode not in ("manual", "assist", "auto"):
        return jsonify({"error": "mode 必须是 manual/assist/auto"}), 400

    kwargs = {}
    for k in ("tone", "system_mode", "provider"):
        if k in data:
            kwargs[k] = data[k]

    session = session_mgr.set_mode(mode, **kwargs)
    broadcaster.push("mode_set", {
        "mode": mode,
        "tone": session["tone"],
        "system_mode": session["system_mode"],
        "provider": session["provider"],
    })
    return jsonify({"ok": True, "session": session})


@bp_remote.route("/api/status")
def api_status():
    """获取当前会话状态"""
    from blueprints.bp_danmaku import danmaku_engine
    return jsonify({
        "session": session_mgr.get_session(),
        "danmaku_count": danmaku_engine.buffer_count if danmaku_engine else 0,
        "subscribers": broadcaster.subscriber_count,
    })


@bp_remote.route("/api/teleprompter/state")
def api_teleprompter_state():
    """提词器获取完整状态快照"""
    return jsonify(session_mgr.get_teleprompter())


@bp_remote.route("/api/teleprompter/sync", methods=["POST"])
def api_teleprompter_sync():
    """主屏推送状态到提词器"""
    data = request.json or {}
    state = session_mgr.sync_teleprompter(data)
    broadcaster.push("teleprompter_sync", state)
    return jsonify({"ok": True})


@bp_remote.route("/api/interrupt", methods=["POST"])
def api_interrupt():
    """中断当前操作"""
    session_mgr.set_speaking(False)
    broadcaster.push("interrupt", {})
    return jsonify({"ok": True})
