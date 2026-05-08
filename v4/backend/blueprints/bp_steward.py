"""
V4 主动管家 (Steward) 蓝图

提供:
    /steward/projects              项目 CRUD
    /steward/triggers              触发器 CRUD
    /steward/events    SSE         Agent 主动消息流
    /steward/poke      POST        手动 / 内部触发推送一条消息

数据持久化: v4/data/steward.json
后台调度: APScheduler (BackgroundScheduler), 同进程线程
"""
from __future__ import annotations

import json
import queue
import threading
import time
from datetime import datetime
from pathlib import Path

from flask import Blueprint, Response, jsonify, request

from services.llm_client import llm_call

bp_steward = Blueprint("steward", __name__)

# === 数据存储 ===
_BACKEND_DIR = Path(__file__).resolve().parent.parent
_PROJECT_ROOT = _BACKEND_DIR.parent
DATA_DIR = _PROJECT_ROOT / "data"
DATA_DIR.mkdir(parents=True, exist_ok=True)
DATA_FILE = DATA_DIR / "steward.json"
_data_lock = threading.Lock()

DEFAULT_DATA: dict = {
    "projects": [],     # [{id, name, path, description, created_at, last_mentioned_at}]
    "triggers": [],     # [{id, type, cron, message, enabled}]
    "events_log": [],   # 最近 N 条事件,新连接重放
}


def _load() -> dict:
    if not DATA_FILE.exists():
        return json.loads(json.dumps(DEFAULT_DATA))  # deep copy
    try:
        return json.loads(DATA_FILE.read_text(encoding="utf-8"))
    except Exception:
        return json.loads(json.dumps(DEFAULT_DATA))


def _save(data: dict) -> None:
    with _data_lock:
        DATA_FILE.write_text(
            json.dumps(data, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )


# === SSE 事件总线 ===
_subscribers: list[queue.Queue] = []
_subscribers_lock = threading.Lock()


def _broadcast(event: dict) -> None:
    """向所有 SSE 订阅者推送事件,并持久化最近 50 条"""
    with _subscribers_lock:
        dead = []
        for q in list(_subscribers):
            try:
                q.put_nowait(event)
            except queue.Full:
                dead.append(q)
        for q in dead:
            _subscribers.remove(q)
    data = _load()
    data.setdefault("events_log", []).append(event)
    data["events_log"] = data["events_log"][-50:]
    _save(data)


# === 项目 CRUD ===
@bp_steward.route("/steward/projects", methods=["GET"])
def list_projects():
    return jsonify({"projects": _load().get("projects", [])})


@bp_steward.route("/steward/projects", methods=["POST"])
def add_project():
    body = request.json or {}
    name = (body.get("name") or "").strip()
    if not name:
        return jsonify({"error": "name required"}), 400
    data = _load()
    proj = {
        "id": f"p{int(time.time() * 1000)}",
        "name": name,
        "path": (body.get("path") or "").strip(),
        "description": (body.get("description") or "").strip(),
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "last_mentioned_at": None,
    }
    data.setdefault("projects", []).append(proj)
    _save(data)
    return jsonify(proj)


@bp_steward.route("/steward/projects/<pid>", methods=["PATCH"])
def update_project(pid: str):
    body = request.json or {}
    data = _load()
    found = None
    for p in data.get("projects", []):
        if p["id"] == pid:
            for k in ("name", "path", "description", "last_mentioned_at"):
                if k in body:
                    p[k] = body[k]
            found = p
            break
    if not found:
        return jsonify({"error": "project not found"}), 404
    _save(data)
    return jsonify(found)


@bp_steward.route("/steward/projects/<pid>", methods=["DELETE"])
def del_project(pid: str):
    data = _load()
    before = len(data.get("projects", []))
    data["projects"] = [p for p in data.get("projects", []) if p["id"] != pid]
    _save(data)
    return jsonify({"ok": True, "removed": before - len(data["projects"])})


# === 触发器 CRUD ===
@bp_steward.route("/steward/triggers", methods=["GET"])
def list_triggers():
    return jsonify({"triggers": _load().get("triggers", [])})


@bp_steward.route("/steward/triggers", methods=["POST"])
def add_trigger():
    body = request.json or {}
    data = _load()
    trig = {
        "id": f"t{int(time.time() * 1000)}",
        "type": body.get("type", "cron"),
        "cron": body.get("cron", "0 9 * * *"),       # 标准 cron: minute hour day month dow
        "message": body.get("message", "早安, 该看看项目了"),
        "enabled": bool(body.get("enabled", True)),
    }
    data.setdefault("triggers", []).append(trig)
    _save(data)
    _reschedule()
    return jsonify(trig)


@bp_steward.route("/steward/triggers/<tid>", methods=["DELETE"])
def del_trigger(tid: str):
    data = _load()
    before = len(data.get("triggers", []))
    data["triggers"] = [t for t in data.get("triggers", []) if t["id"] != tid]
    _save(data)
    _reschedule()
    return jsonify({"ok": True, "removed": before - len(data["triggers"])})


# === LLM Agent 回话（真接 Claude CLI） ===

_AGENT_SYSTEM = """你是用户的私人项目管家 Agent，名叫"管家"。
你能看到用户当前管理的项目列表和最近的对话历史。

回话规则（严格遵守）：
1. 回答 30-150 字以内，简洁、自然、口语化，绝不啰嗦
2. 当回答涉及某个项目时，用「项目名」格式提及（中文方括号），系统会自动高亮对应卡片
3. 如果用户问"今天该看什么"、"有什么进展"等开放问题，主动从项目列表挑 1-3 个聊
4. 如果用户输入是闲聊，可以闲聊回应，但带回项目话题更好
5. 输出纯中文，不用 markdown / emoji / 任何符号 / 编号
6. 第一人称用"我"，称呼用户用"你"，关系是助手而非长辈
"""


def _agent_user_prompt(user_text: str) -> str:
    """构建 LLM user prompt，注入项目列表 + 最近对话"""
    data = _load()
    projects = data.get("projects", [])
    events = data.get("events_log", [])[-6:]

    proj_block = "[项目列表]"
    if projects:
        for i, p in enumerate(projects, 1):
            line = f"\n{i}. 「{p['name']}」"
            if p.get("description"):
                line += f" — {p['description']}"
            if p.get("last_mentioned_at"):
                line += f"（上次提及 {p['last_mentioned_at']}）"
            proj_block += line
    else:
        proj_block += "\n（用户还没有添加任何项目）"

    hist_block = "[最近对话]"
    if events:
        for e in events:
            kind = e.get("kind", "info")
            tag = "我" if kind not in ("user",) else "你"
            txt = (e.get("text") or "").strip()
            if txt:
                hist_block += f"\n{tag}：{txt}"
    else:
        hist_block += "\n（这是第一轮对话）"

    return f"{proj_block}\n\n{hist_block}\n\n[用户当前消息]\n{user_text}\n\n请按规则回话："


def _detect_mentions(text: str, projects: list) -> list:
    """从 Agent 回答中提取提及的项目名 → mentions"""
    if not text or not projects:
        return []
    found = []
    seen = set()
    for p in projects:
        name = p.get("name", "")
        if not name:
            continue
        # 命中条件：「name」出现 / name 直接出现 / name 主要部分出现（≥3 字）
        if (
            f"「{name}」" in text
            or f"《{name}》" in text
            or (len(name) >= 2 and name in text)
        ):
            if p["id"] not in seen:
                seen.add(p["id"])
                found.append({"id": p["id"], "name": name})
    return found


@bp_steward.route("/steward/chat", methods=["POST"])
def chat():
    """V4 主动管家：用户 → Agent (Claude CLI) → SSE 推回"""
    body = request.json or {}
    user_text = (body.get("text") or "").strip()
    if not user_text:
        return jsonify({"error": "text required"}), 400
    user_text = user_text[:1000]
    provider = body.get("provider") or "claude-cli"

    now_ts = datetime.now().isoformat(timespec="seconds")

    # 先把"用户消息"也写进 events_log（让 Agent 下次有上下文，但不重复 broadcast）
    data = _load()
    user_event = {
        "type": "message",
        "ts": now_ts,
        "text": user_text,
        "kind": "user",
        "mentions": [],
    }
    data.setdefault("events_log", []).append(user_event)
    data["events_log"] = data["events_log"][-50:]
    _save(data)

    # 调 LLM
    try:
        reply = llm_call(
            _AGENT_SYSTEM,
            _agent_user_prompt(user_text),
            provider=provider,
            timeout=60,
            max_tokens=400,
            temperature=0.7,
        )
    except Exception as e:
        err_event = {
            "type": "message",
            "ts": datetime.now().isoformat(timespec="seconds"),
            "text": f"（管家此刻不在状态：{e}）",
            "kind": "error",
            "mentions": [],
        }
        _broadcast(err_event)
        return jsonify({"error": str(e)}), 500

    reply = (reply or "").strip()
    if not reply:
        reply = "（管家没说话…）"

    mentions = _detect_mentions(reply, _load().get("projects", []))
    # 标记 last_mentioned_at
    if mentions:
        d = _load()
        ts2 = datetime.now().isoformat(timespec="seconds")
        for p in d.get("projects", []):
            for m in mentions:
                if p["id"] == m["id"]:
                    p["last_mentioned_at"] = ts2
        _save(d)

    event = {
        "type": "message",
        "ts": datetime.now().isoformat(timespec="seconds"),
        "text": reply,
        "kind": "reply",
        "mentions": mentions,
    }
    _broadcast(event)
    return jsonify({"ok": True, "event": event})


# === 主动 poke ===
@bp_steward.route("/steward/poke", methods=["POST"])
def poke():
    body = request.json or {}
    text = (body.get("text") or "").strip()
    if not text:
        return jsonify({"error": "text required"}), 400
    event = {
        "type": "message",
        "ts": datetime.now().isoformat(timespec="seconds"),
        "text": text,
        "kind": body.get("kind", "info"),
        "mentions": body.get("mentions", []),  # [{id, name}]
    }
    _broadcast(event)
    return jsonify({"ok": True, "event": event})


# === SSE 事件流 ===
@bp_steward.route("/steward/events", methods=["GET"])
def events():
    def stream():
        q: queue.Queue = queue.Queue(maxsize=100)
        with _subscribers_lock:
            _subscribers.append(q)
        try:
            # 新连接补发最近 5 条事件
            data = _load()
            for ev in data.get("events_log", [])[-5:]:
                yield f"data: {json.dumps(ev, ensure_ascii=False)}\n\n"
            yield "event: ready\ndata: {\"ok\":true}\n\n"
            while True:
                try:
                    ev = q.get(timeout=15)
                    yield f"data: {json.dumps(ev, ensure_ascii=False)}\n\n"
                except queue.Empty:
                    yield ": heartbeat\n\n"
        finally:
            with _subscribers_lock:
                if q in _subscribers:
                    _subscribers.remove(q)

    return Response(
        stream(),
        mimetype="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


# === APScheduler ===
_scheduler = None


def _fire_morning():
    """默认每日 09:00 触发: 让 Claude 生成早安话术，挑 1-3 个最久未提及的项目"""
    data = _load()
    projects = data.get("projects", [])
    now_ts = datetime.now().isoformat(timespec="seconds")
    if not projects:
        text = "早安。当前还没有任何项目，要不要先在左侧加一个？"
        mentions: list = []
    else:
        # 按"最久未提及"挑 3 个
        picks = sorted(projects, key=lambda p: p.get("last_mentioned_at") or "")[:3]
        mentions = [{"id": p["id"], "name": p["name"]} for p in picks]

        # 让 Claude 写早安（接不通时降级为模板）
        proj_lines = "\n".join(
            f"- 「{p['name']}」 {p.get('description','')}".strip()
            for p in picks
        )
        try:
            text = llm_call(
                "你是用户的项目管家。早晨打招呼并提醒今天该看哪些项目。"
                "回话 50-120 字，温暖自然，纯中文，不用 markdown / emoji / 编号。"
                "必须用「项目名」格式提及每个项目以便系统高亮卡片。",
                f"现在是早上，给我一段早安播报，提醒以下 {len(picks)} 个项目：\n{proj_lines}",
                provider="claude-cli",
                timeout=60,
                max_tokens=300,
                temperature=0.8,
            ).strip()
        except Exception as e:
            print(f"[steward] 早安 LLM 调用失败，降级模板: {e}")
            names = "、".join(f"「{p['name']}」" for p in picks)
            text = f"早安。今天可以看看这几个项目：{names}。"

        # 标记 last_mentioned_at
        for p in projects:
            for m in mentions:
                if p["id"] == m["id"]:
                    p["last_mentioned_at"] = now_ts
        _save(data)

    event = {
        "type": "message",
        "ts": now_ts,
        "text": text,
        "kind": "morning",
        "mentions": mentions,
    }
    _broadcast(event)


def _fire_custom(tid: str):
    data = _load()
    trig = next((t for t in data.get("triggers", []) if t["id"] == tid), None)
    if not trig or not trig.get("enabled", True):
        return
    event = {
        "type": "message",
        "ts": datetime.now().isoformat(timespec="seconds"),
        "text": trig.get("message") or "(空消息)",
        "kind": "custom",
        "mentions": [],
    }
    _broadcast(event)


def _reschedule():
    """根据 data.triggers 重建用户自定义触发器(默认 morning 不动)"""
    if _scheduler is None:
        return
    # 移除旧的自定义 jobs (id 以 t 开头),保留 default_morning
    for job in list(_scheduler.get_jobs()):
        if job.id.startswith("t"):
            _scheduler.remove_job(job.id)

    from apscheduler.triggers.cron import CronTrigger

    data = _load()
    for t in data.get("triggers", []):
        if not t.get("enabled", True):
            continue
        if t.get("type") != "cron":
            continue
        try:
            parts = (t.get("cron") or "0 9 * * *").split()
            if len(parts) < 5:
                continue
            tid = t["id"]
            _scheduler.add_job(
                _fire_custom,
                CronTrigger(
                    minute=parts[0], hour=parts[1],
                    day=parts[2], month=parts[3], day_of_week=parts[4],
                ),
                id=tid, args=[tid], replace_existing=True,
            )
        except Exception as e:
            print(f"[steward] 触发器 {t.get('id')} 加载失败: {e}")


def start_scheduler():
    """主进程启动调度器(只调一次)"""
    global _scheduler
    if _scheduler is not None:
        return _scheduler
    from apscheduler.schedulers.background import BackgroundScheduler
    from apscheduler.triggers.cron import CronTrigger

    _scheduler = BackgroundScheduler(daemon=True)
    # 默认 09:00 早安
    _scheduler.add_job(
        _fire_morning,
        CronTrigger(hour=9, minute=0),
        id="default_morning",
        replace_existing=True,
    )
    _reschedule()
    _scheduler.start()
    print("[steward] APScheduler 已启动 (默认 09:00 早安 + 用户触发器)")
    return _scheduler
