"""
会话状态管理 — 线程安全的会话 + 提词器状态
"""
import threading
import time


class SessionManager:
    """管理远控会话状态和提词器状态（线程安全）"""

    def __init__(self):
        self._lock = threading.Lock()
        self._session = {
            "active": False,
            "mode": "manual",       # manual | assist | auto
            "outline": None,        # 当前结构化提纲
            "current_section": 0,   # 当前演讲段落索引
            "speaking": False,      # 是否正在演讲
            "system_mode": "speech",
            "tone": "easy",
            "provider": "cloud",
        }
        self._teleprompter = {
            "outline": [],           # 提纲列表
            "current_index": 0,      # 当前段落
            "knowledge": "",         # 知识库
            "system_mode": "speech", # 系统模式
            "level": 4,              # 难度级别
            "tone": "easy",          # 当前风格
            "transcripts": [],       # 最近转写（最多20条）
            "ai_content": "",        # 最新AI生成内容
            "speaking": False,       # TTS播放中
            "ts": 0,                 # 最后更新时间
        }

    # ─── Session 操作 ───

    def get_session(self):
        with self._lock:
            return dict(self._session)

    def start_session(self, mode="manual", system_mode="speech", tone="easy", provider="cloud"):
        with self._lock:
            self._session.update({
                "active": True,
                "mode": mode,
                "outline": None,
                "current_section": 0,
                "speaking": False,
                "system_mode": system_mode,
                "tone": tone,
                "provider": provider,
            })
            return dict(self._session)

    def set_outline(self, outline):
        with self._lock:
            self._session["outline"] = outline
            self._session["current_section"] = 0

    def get_outline(self):
        with self._lock:
            return self._session.get("outline")

    def get_current_section(self):
        with self._lock:
            return self._session.get("current_section", 0)

    def set_mode(self, mode, **kwargs):
        with self._lock:
            self._session["mode"] = mode
            for k in ("tone", "system_mode", "provider"):
                if k in kwargs:
                    self._session[k] = kwargs[k]
            return dict(self._session)

    def set_speaking(self, speaking):
        with self._lock:
            self._session["speaking"] = speaking

    def get(self, key, default=None):
        with self._lock:
            return self._session.get(key, default)

    # ─── Teleprompter 操作 ───

    def get_teleprompter(self):
        with self._lock:
            return dict(self._teleprompter)

    def sync_teleprompter(self, data):
        with self._lock:
            for key in ("outline", "current_index", "knowledge", "system_mode",
                        "level", "tone", "transcripts", "ai_content", "speaking"):
                if key in data:
                    self._teleprompter[key] = data[key]
            self._teleprompter["ts"] = time.time()
            return dict(self._teleprompter)
