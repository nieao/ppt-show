"""
Memory Lab 服务端 — Flask API + SSE
灵感来源: ppt_show/llm_server.py 的API模式
"""
from __future__ import annotations
import asyncio
import json
import queue
import threading
from flask import Flask, request, jsonify, Response, send_from_directory
from flask_cors import CORS
from engine import ConversationEngine

app = Flask(__name__, static_folder=None)
CORS(app)

# 全局引擎
engine = ConversationEngine(data_dir="data/personas")

# SSE事件队列
sse_queues: list[queue.Queue] = []


def broadcast_sse(event_type: str, data: dict):
    """广播SSE事件到所有客户端"""
    msg = f"event: {event_type}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"
    dead = []
    for q in sse_queues:
        try:
            q.put_nowait(msg)
        except queue.Full:
            dead.append(q)
    for q in dead:
        sse_queues.remove(q)


engine.on_event(broadcast_sse)

# 异步事件循环（后台线程）
_loop = asyncio.new_event_loop()


def _start_loop():
    asyncio.set_event_loop(_loop)
    _loop.run_forever()


_thread = threading.Thread(target=_start_loop, daemon=True)
_thread.start()


def run_async(coro):
    """在后台事件循环中运行协程"""
    future = asyncio.run_coroutine_threadsafe(coro, _loop)
    return future.result(timeout=300)


# ─── 静态文件 ───

@app.route("/")
def index():
    import os
    lab_dir = os.path.dirname(os.path.abspath(__file__))
    return send_from_directory(lab_dir, "lab.html")


# ─── SSE ───

@app.route("/api/events")
def sse():
    q = queue.Queue(maxsize=100)
    sse_queues.append(q)

    def stream():
        yield "event: connected\ndata: {}\n\n"
        while True:
            try:
                msg = q.get(timeout=30)
                yield msg
            except queue.Empty:
                yield ": heartbeat\n\n"

    return Response(stream(), mimetype="text/event-stream",
                    headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


# ─── Agent 管理 ───

@app.route("/api/agents", methods=["GET"])
def list_agents():
    """列出所有已加载的Agent"""
    agents = []
    for key in engine.agents:
        agents.append(engine.get_agent_info(key))
    return jsonify({"agents": agents})


@app.route("/api/agents/available", methods=["GET"])
def available_agents():
    """列出所有可用的内置人设"""
    from persona_loader import SAMPLE_PERSONAS
    available = []
    for key, data in SAMPLE_PERSONAS.items():
        p = data["profile"]
        available.append({
            "id": key,
            "name": p["name"],
            "age": p["age"],
            "occupation": p["occupation"],
            "loaded": key in engine.agents,
        })
    return jsonify({"agents": available})


@app.route("/api/agents/load", methods=["POST"])
def load_agent():
    """加载指定Agent"""
    data = request.json or {}
    key = data.get("id", "")
    try:
        engine.load_agent(key)
        return jsonify(engine.get_agent_info(key))
    except Exception as e:
        return jsonify({"error": str(e)}), 400


@app.route("/api/agents/load_all", methods=["POST"])
def load_all_agents():
    """加载所有内置Agent"""
    engine.load_all_sample_agents()
    agents = [engine.get_agent_info(k) for k in engine.agents]
    return jsonify({"agents": agents})


@app.route("/api/agents/<agent_id>", methods=["GET"])
def get_agent(agent_id):
    """获取Agent详细信息"""
    info = engine.get_agent_info(agent_id)
    if not info:
        return jsonify({"error": "Agent未找到"}), 404
    return jsonify(info)


@app.route("/api/agents/<agent_id>/memories", methods=["GET"])
def get_memories(agent_id):
    """获取Agent的记忆列表"""
    if agent_id not in engine.agents:
        return jsonify({"error": "Agent未找到"}), 404
    store = engine.agents[agent_id].memory
    mtype = request.args.get("type")
    limit = int(request.args.get("limit", 50))
    from contracts import MemoryType
    type_filter = MemoryType(mtype) if mtype else None
    memories = store.query(type_filter=type_filter, limit=limit)
    return jsonify({
        "agent_id": agent_id,
        "count": len(memories),
        "memories": [
            {"id": m.id, "type": m.type.value, "content": m.content, "importance": m.importance}
            for m in memories
        ],
    })


# ─── 实验场景 ───

@app.route("/api/random_topic", methods=["GET"])
def get_random_topic():
    """获取随机话题+场合"""
    from persona_loader import random_topic_with_scenario, TOPICS, SCENARIOS
    topic, scenario = random_topic_with_scenario()
    return jsonify({
        "topic": topic,
        "scenario": scenario,
        "all_topics": TOPICS,
        "all_scenarios": [s["name"] for s in SCENARIOS],
    })


@app.route("/api/scenario/same_question", methods=["POST"])
def scenario_same_question():
    """场景1：同题异答"""
    data = request.json or {}
    question = data.get("question", "")
    agent_keys = data.get("agents")
    if not question:
        return jsonify({"error": "请提供问题"}), 400
    result = run_async(engine.same_question(question, agent_keys))
    return jsonify(result)


@app.route("/api/scenario/dialogue", methods=["POST"])
def scenario_dialogue():
    """场景2：Agent-to-Agent长时对话（后台运行）"""
    data = request.json or {}
    agent_a = data.get("agent_a", "")  # 空=随机
    agent_b = data.get("agent_b", "")  # 空=随机
    topic = data.get("topic", "")  # 空=随机
    duration_hours = float(data.get("duration_hours", 8))
    turn_interval = int(data.get("turn_interval", 30))
    scenario_name = data.get("scenario", "")  # 空=随机
    shuffle_people = data.get("shuffle_people", True)  # 每20轮换人
    # 用一个共享变量来传递conversation id
    result_holder = {"conv_id": None, "error": None}

    async def _run():
        try:
            conv = await engine.agent_dialogue(agent_a, agent_b, topic, duration_hours, turn_interval, scenario_name, shuffle_people)
            result_holder["conv_id"] = conv.id
        except Exception as e:
            result_holder["error"] = str(e)

    asyncio.run_coroutine_threadsafe(_run(), _loop)

    # 等对话创建成功（最多120秒，因为第一条LLM调用可能要30-60秒）
    import time as _time
    start = _time.time()
    while _time.time() - start < 120:
        # 检查是否有新的running dialogue
        for cid, running in engine._running_dialogues.items():
            if running and cid in engine.conversations:
                conv = engine.conversations[cid]
                if conv.messages:  # 至少有一条消息了
                    return jsonify({
                        "conversation_id": cid,
                        "status": "running",
                        "topic": conv.topic,
                        "participants": conv.participants,
                        "duration_hours": duration_hours,
                        "turn_interval": turn_interval,
                    })
        if result_holder["error"]:
            return jsonify({"error": result_holder["error"]}), 500
        _time.sleep(1)
    return jsonify({"error": "启动超时（120秒）"}), 500


@app.route("/api/scenario/dialogue/stop", methods=["POST"])
def stop_dialogue():
    """停止长对话"""
    data = request.json or {}
    conv_id = data.get("conversation_id", "")
    if engine.stop_dialogue(conv_id):
        return jsonify({"status": "stopped", "conversation_id": conv_id})
    return jsonify({"error": "对话未在运行"}), 404


@app.route("/api/scenario/dialogue/running", methods=["GET"])
def running_dialogues():
    """获取正在运行的对话"""
    return jsonify({"dialogues": engine.get_running_dialogues()})


@app.route("/api/scenario/chat", methods=["POST"])
def scenario_chat():
    """场景3：人-Agent对话"""
    data = request.json or {}
    agent_key = data.get("agent", "")
    message = data.get("message", "")
    conversation_id = data.get("conversation_id")
    if not agent_key or not message:
        return jsonify({"error": "请提供 agent 和 message"}), 400
    msg = run_async(engine.human_to_agent(agent_key, message, conversation_id))
    # 找到conversation_id
    for cid, conv in engine.conversations.items():
        if conv.messages and conv.messages[-1].id == msg.id:
            conversation_id = cid
            break
    return jsonify({
        "conversation_id": conversation_id,
        "speaker": msg.speaker,
        "content": msg.content,
        "memories_used": msg.memories_used,
    })


@app.route("/api/scenario/matching", methods=["POST"])
def scenario_matching():
    """场景5：Agent代理社交匹配"""
    data = request.json or {}
    agent_a = data.get("agent_a", "")
    agent_b = data.get("agent_b", "")
    if not agent_a or not agent_b:
        return jsonify({"error": "请提供 agent_a 和 agent_b"}), 400
    result = run_async(engine.social_matching(agent_a, agent_b))
    return jsonify(result)


# ─── 会话查询 ───

@app.route("/api/conversations/<conv_id>", methods=["GET"])
def get_conversation(conv_id):
    result = engine.get_conversation(conv_id)
    if not result:
        return jsonify({"error": "会话未找到"}), 404
    return jsonify(result)


# ─── 启动 ───

if __name__ == "__main__":
    print("=" * 50)
    print("  Memory Lab - 记忆驱动Agent交流实验室")
    print("  http://localhost:8097")
    print("=" * 50)
    # 预加载所有Agent
    engine.load_all_sample_agents()
    for key in engine.agents:
        info = engine.get_agent_info(key)
        print(f"  已加载: {info['name']} ({info['occupation']}) - {info['memory_count']}条记忆")
    print("=" * 50)
    app.run(host="0.0.0.0", port=8097, debug=False, threaded=True)
