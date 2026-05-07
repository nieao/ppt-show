"""
弹幕路由 — 弹幕接收/缓冲、B站弹幕直连、话题聚类决策
"""
import json
import re
import time
import threading
from flask import Blueprint, request, jsonify

from services.llm_client import llm_call
from services.utils import parse_llm_json

# 延迟注入
danmaku_engine = None  # DanmakuEngine
session_mgr = None     # SessionManager
broadcaster = None     # SSEBroadcaster
_bili_service = None

bp_danmaku = Blueprint("danmaku", __name__)


def init_danmaku(engine, sess_mgr, sse_broadcaster):
    """初始化依赖"""
    global danmaku_engine, session_mgr, broadcaster
    danmaku_engine = engine
    session_mgr = sess_mgr
    broadcaster = sse_broadcaster


# ─── 弹幕接收 ───

@bp_danmaku.route("/api/danmaku", methods=["POST"])
def api_danmaku():
    """接收弹幕消息"""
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

    count = danmaku_engine.add_danmaku(msg)
    return jsonify({"ok": True, "buffer_count": count})


@bp_danmaku.route("/api/danmaku/buffer")
def api_danmaku_buffer():
    """获取弹幕缓冲区"""
    since = request.args.get("since", 0, type=float)
    items = danmaku_engine.get_buffer(since)
    return jsonify({"items": items, "count": len(items)})


# ─── 话题聚类决策 ───

@bp_danmaku.route("/api/topics")
def api_topics():
    """获取当前候选话题列表"""
    topics, history = danmaku_engine.get_topics()
    return jsonify({"topics": topics, "history": history})


@bp_danmaku.route("/api/topics/decide", methods=["POST"])
def api_topics_decide():
    """龙虾决策：选择一个话题 → 自动生成提纲 → 推送到 PPT Show"""
    data = request.json or {}
    topic_id = data.get("topic_id")
    topic_title = data.get("title")

    if not topic_id and not topic_title:
        return jsonify({"error": "需要 topic_id 或 title"}), 400

    chosen = danmaku_engine.decide_topic(
        topic_id=topic_id,
        title=topic_title,
        summary=data.get("summary", ""),
    )

    if not chosen:
        return jsonify({"error": "未找到该话题"}), 404

    # 后台生成提纲
    threading.Thread(
        target=_generate_outline_from_topic,
        args=(chosen, data.get("goal", ""), data.get("audience", "直播间观众")),
        daemon=True,
    ).start()

    broadcaster.push("topic_decided", chosen)
    return jsonify({"ok": True, "topic": chosen})


def _generate_outline_from_topic(topic, goal, audience):
    """后台：将选定话题扩展为结构化提纲"""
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
        parsed, err = parse_llm_json(result)
        if parsed and isinstance(parsed, dict):
            session_mgr.set_outline(parsed)
            broadcaster.push("outline_set", parsed)
            print(f"[决策层] 提纲已生成并推送: {parsed.get('title', '')}")
            for i, sec in enumerate(parsed.get("sections", [])):
                speech = sec.get("speech", "")
                print(f"  [{i+1}] {sec.get('title','')}: {speech[:50]}...")
    except Exception as e:
        print(f"[决策层] 提纲生成失败: {e}")


@bp_danmaku.route("/api/topics/cluster", methods=["POST"])
def api_topics_cluster():
    """手动触发弹幕聚类"""
    count = danmaku_engine.manual_cluster()
    if count is None:
        return jsonify({"error": "弹幕缓冲区为空"}), 400
    return jsonify({"ok": True, "danmaku_count": count})


# ─── B站弹幕直连 ───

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
    danmaku_engine.add_danmaku(msg)
    danmaku_engine.auto_cluster_check()


@bp_danmaku.route("/api/bilibili/start", methods=["POST"])
def api_bilibili_start():
    """启动B站弹幕监听"""
    global _bili_service
    data = request.json or {}
    room_id = data.get("room_id")
    if not room_id:
        return jsonify({"error": "缺少 room_id"}), 400

    if _bili_service and _bili_service.is_running:
        _bili_service.stop()

    try:
        from bilibili_danmaku import BilibiliDanmakuService
        _bili_service = BilibiliDanmakuService(
            room_id=int(room_id),
            callback=_danmaku_direct_callback,
        )
        _bili_service.start_in_thread()
        broadcaster.push("bilibili_connected", {"room_id": int(room_id)})
        return jsonify({"ok": True, "room_id": int(room_id)})
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@bp_danmaku.route("/api/bilibili/stop", methods=["POST"])
def api_bilibili_stop():
    """停止B站弹幕监听"""
    global _bili_service
    if _bili_service and _bili_service.is_running:
        _bili_service.stop()
        broadcaster.push("bilibili_disconnected", {})
        return jsonify({"ok": True})
    return jsonify({"ok": True, "message": "未在运行"})


@bp_danmaku.route("/api/bilibili/status")
def api_bilibili_status():
    """B站弹幕服务状态"""
    if _bili_service:
        return jsonify({
            "running": _bili_service.is_running,
            "room_id": _bili_service.room_id,
            "stats": _bili_service.stats,
        })
    return jsonify({"running": False})
