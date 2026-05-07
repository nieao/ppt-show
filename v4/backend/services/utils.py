"""
共享工具 — LLM JSON 解析、SSE 广播器
"""
import json
import re
import queue
import threading
import time


def _sanitize_llm_json(raw):
    """清洗 LLM 常见的非法 JSON 写法：中文引号、markdown 围栏、尾随逗号"""
    s = raw.strip()
    if s.startswith("```"):
        s = re.sub(r"^```(?:json)?\s*", "", s)
        s = re.sub(r"\s*```$", "", s)
    s = s.replace("\u201c", "「").replace("\u201d", "」")
    s = s.replace("\u2018", "「").replace("\u2019", "」")
    s = re.sub(r",\s*([}\]])", r"\1", s)
    return s


def parse_llm_json(text):
    """从 LLM 输出中提取 JSON 对象或数组
    返回: (parsed_data, None) 成功 | (None, error_msg) 失败
    """
    cleaned = _sanitize_llm_json(text)

    for candidate in (cleaned, text):
        for pattern in (r'\{.*\}', r'\[.*\]'):
            match = re.search(pattern, candidate, re.DOTALL)
            if not match:
                continue
            try:
                return json.loads(match.group()), None
            except json.JSONDecodeError:
                continue

    return None, "未找到有效 JSON"


class SSEBroadcaster:
    """SSE 事件广播器 — 管理多客户端订阅和消息推送"""

    def __init__(self, maxsize=100):
        self._queues: list[queue.Queue] = []
        self._lock = threading.Lock()
        self._maxsize = maxsize

    def subscribe(self) -> queue.Queue:
        """创建新订阅，返回消息队列"""
        q = queue.Queue(maxsize=self._maxsize)
        with self._lock:
            self._queues.append(q)
        return q

    def unsubscribe(self, q: queue.Queue):
        """取消订阅"""
        with self._lock:
            if q in self._queues:
                self._queues.remove(q)

    def push(self, cmd_type, data=None):
        """向所有订阅者推送消息"""
        msg = {"type": cmd_type, "ts": time.time()}
        if data:
            msg["data"] = data
        with self._lock:
            dead = []
            for i, q in enumerate(self._queues):
                try:
                    q.put_nowait(msg)
                except queue.Full:
                    dead.append(i)
            for i in reversed(dead):
                self._queues.pop(i)

    @property
    def subscriber_count(self):
        with self._lock:
            return len(self._queues)
