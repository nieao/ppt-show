"""
弹幕引擎 — 弹幕缓冲 + 话题聚类决策层
"""
import json
import re
import time
import threading
from services.llm_client import llm_call
from services.utils import parse_llm_json


class DanmakuEngine:
    """弹幕缓冲区 + 话题聚类决策"""

    CLUSTER_INTERVAL = 30    # 聚类间隔（秒）
    CLUSTER_MIN_DANMAKU = 3  # 最少弹幕数才触发聚类

    def __init__(self, broadcaster=None):
        self._buffer = []
        self._buffer_lock = threading.Lock()
        self._candidates = []
        self._candidates_lock = threading.Lock()
        self._history = []              # 已讲过的话题（防重复）
        self._last_cluster_time = 0
        self._broadcaster = broadcaster # SSEBroadcaster 实例

    def _push_cmd(self, cmd_type, data=None):
        if self._broadcaster:
            self._broadcaster.push(cmd_type, data)

    # ─── 弹幕缓冲 ───

    def add_danmaku(self, msg):
        """添加弹幕到缓冲区"""
        with self._buffer_lock:
            self._buffer.append(msg)
            if len(self._buffer) > 200:
                self._buffer[:] = self._buffer[-200:]
            count = len(self._buffer)
        self._push_cmd("danmaku", msg)
        return count

    def get_buffer(self, since=0):
        """获取弹幕缓冲区"""
        with self._buffer_lock:
            if since:
                return [d for d in self._buffer if d["ts"] > since]
            return list(self._buffer)

    def clear_buffer(self):
        with self._buffer_lock:
            self._buffer.clear()

    @property
    def buffer_count(self):
        with self._buffer_lock:
            return len(self._buffer)

    # ─── 话题聚类 ───

    def auto_cluster_check(self):
        """弹幕写入时自动检查是否需要聚类"""
        now = time.time()
        if now - self._last_cluster_time < self.CLUSTER_INTERVAL:
            return
        with self._buffer_lock:
            recent = [d for d in self._buffer if now - d["ts"] < 90]
        if len(recent) < self.CLUSTER_MIN_DANMAKU:
            return
        self._last_cluster_time = now
        threading.Thread(target=self._do_cluster, args=(recent,), daemon=True).start()

    def manual_cluster(self):
        """手动触发聚类，返回弹幕数或 None"""
        with self._buffer_lock:
            recent = [d for d in self._buffer if time.time() - d["ts"] < 120]
        if len(recent) < 1:
            return None
        threading.Thread(target=self._do_cluster, args=(recent,), daemon=True).start()
        return len(recent)

    def _do_cluster(self, danmaku_list):
        """用 LLM 对弹幕做话题聚类"""
        texts = [f"{d['user']}: {d['text']}" for d in danmaku_list]
        history_str = "、".join(self._history[-10:]) if self._history else "无"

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
            parsed, err = parse_llm_json(result)
            if parsed and isinstance(parsed, list):
                candidates = sorted(parsed, key=lambda x: x.get("heat", 0), reverse=True)
                with self._candidates_lock:
                    self._candidates.clear()
                    for i, c in enumerate(candidates):
                        c["id"] = f"topic_{int(time.time())}_{i}"
                        c["status"] = "pending"
                        c["created_at"] = time.time()
                        self._candidates.append(c)
                self._push_cmd("topic_candidates", candidates)
                print(f"[决策层] 生成 {len(candidates)} 个候选话题")
        except Exception as e:
            print(f"[决策层] 聚类失败: {e}")

    # ─── 话题决策 ───

    def get_topics(self):
        with self._candidates_lock:
            return list(self._candidates), self._history[-20:]

    def decide_topic(self, topic_id=None, title=None, summary="", heat=10):
        """选择话题，返回 chosen dict 或 None"""
        chosen = None
        if topic_id:
            with self._candidates_lock:
                for t in self._candidates:
                    if t["id"] == topic_id:
                        t["status"] = "approved"
                        chosen = t
                    else:
                        t["status"] = "rejected"

        if not chosen and title:
            chosen = {"title": title, "summary": summary, "heat": heat}

        if chosen:
            self._history.append(chosen["title"])
        return chosen

    @property
    def topic_history(self):
        return self._history
