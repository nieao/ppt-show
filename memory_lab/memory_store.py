"""
记忆存储 — 向量检索 + 分层管理
灵感来源: agent-auto-pipeline-auto/packages/core/memory-store.ts
"""
from __future__ import annotations
import json
import os
import sqlite3
from pathlib import Path
from contracts import Memory, MemoryType, PersonaProfile


class MemoryStore:
    """每个Agent独立的记忆库"""

    def __init__(self, agent_id: str, data_dir: str = "data/personas"):
        self.agent_id = agent_id
        self.db_path = os.path.join(data_dir, agent_id, "memories.db")
        os.makedirs(os.path.dirname(self.db_path), exist_ok=True)
        self._init_db()

    def _init_db(self):
        conn = sqlite3.connect(self.db_path)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS memories (
                id TEXT PRIMARY KEY,
                type TEXT NOT NULL,
                content TEXT NOT NULL,
                importance REAL DEFAULT 0.5,
                timestamp REAL,
                source TEXT DEFAULT ''
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS profile (
                key TEXT PRIMARY KEY,
                value TEXT
            )
        """)
        conn.commit()
        conn.close()

    # ─── 记忆 CRUD ───

    def add(self, memory: Memory) -> None:
        conn = sqlite3.connect(self.db_path)
        conn.execute(
            "INSERT OR REPLACE INTO memories (id, type, content, importance, timestamp, source) VALUES (?, ?, ?, ?, ?, ?)",
            (memory.id, memory.type.value, memory.content, memory.importance, memory.timestamp, memory.source)
        )
        conn.commit()
        conn.close()

    def add_batch(self, memories: list[Memory]) -> int:
        conn = sqlite3.connect(self.db_path)
        for m in memories:
            conn.execute(
                "INSERT OR REPLACE INTO memories (id, type, content, importance, timestamp, source) VALUES (?, ?, ?, ?, ?, ?)",
                (m.id, m.type.value, m.content, m.importance, m.timestamp, m.source)
            )
        conn.commit()
        conn.close()
        return len(memories)

    def query(self, type_filter: MemoryType | None = None, min_importance: float = 0.0, limit: int = 50) -> list[Memory]:
        conn = sqlite3.connect(self.db_path)
        if type_filter:
            rows = conn.execute(
                "SELECT id, type, content, importance, timestamp, source FROM memories WHERE type = ? AND importance >= ? ORDER BY importance DESC LIMIT ?",
                (type_filter.value, min_importance, limit)
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT id, type, content, importance, timestamp, source FROM memories WHERE importance >= ? ORDER BY importance DESC LIMIT ?",
                (min_importance, limit)
            ).fetchall()
        conn.close()
        return [Memory(id=r[0], type=MemoryType(r[1]), content=r[2], importance=r[3], timestamp=r[4], source=r[5]) for r in rows]

    def search(self, keyword: str, limit: int = 10) -> list[Memory]:
        """关键词搜索（简单LIKE匹配，后续可升级为向量检索）"""
        conn = sqlite3.connect(self.db_path)
        rows = conn.execute(
            "SELECT id, type, content, importance, timestamp, source FROM memories WHERE content LIKE ? ORDER BY importance DESC LIMIT ?",
            (f"%{keyword}%", limit)
        ).fetchall()
        conn.close()
        return [Memory(id=r[0], type=MemoryType(r[1]), content=r[2], importance=r[3], timestamp=r[4], source=r[5]) for r in rows]

    def count(self, type_filter: MemoryType | None = None) -> int:
        conn = sqlite3.connect(self.db_path)
        if type_filter:
            row = conn.execute("SELECT COUNT(*) FROM memories WHERE type = ?", (type_filter.value,)).fetchone()
        else:
            row = conn.execute("SELECT COUNT(*) FROM memories").fetchone()
        conn.close()
        return row[0]

    def get_all_types_count(self) -> dict[str, int]:
        conn = sqlite3.connect(self.db_path)
        rows = conn.execute("SELECT type, COUNT(*) FROM memories GROUP BY type").fetchall()
        conn.close()
        return {r[0]: r[1] for r in rows}

    # ─── 人设档案 ───

    def save_profile(self, profile: PersonaProfile) -> None:
        conn = sqlite3.connect(self.db_path)
        data = {
            "id": profile.id, "name": profile.name, "age": profile.age,
            "gender": profile.gender, "occupation": profile.occupation,
            "background": profile.background,
            "big_five": {
                "openness": profile.big_five.openness,
                "conscientiousness": profile.big_five.conscientiousness,
                "extraversion": profile.big_five.extraversion,
                "agreeableness": profile.big_five.agreeableness,
                "neuroticism": profile.big_five.neuroticism,
            },
            "communication_style": profile.communication_style,
            "values": profile.values,
            "interests": profile.interests,
        }
        conn.execute("INSERT OR REPLACE INTO profile (key, value) VALUES (?, ?)", ("profile", json.dumps(data, ensure_ascii=False)))
        conn.commit()
        conn.close()

    def load_profile(self) -> PersonaProfile | None:
        conn = sqlite3.connect(self.db_path)
        row = conn.execute("SELECT value FROM profile WHERE key = 'profile'").fetchone()
        conn.close()
        if not row:
            return None
        from contracts import BigFive
        data = json.loads(row[0])
        bf = data.get("big_five", {})
        return PersonaProfile(
            id=data.get("id", ""),
            name=data.get("name", ""),
            age=data.get("age", 0),
            gender=data.get("gender", ""),
            occupation=data.get("occupation", ""),
            background=data.get("background", ""),
            big_five=BigFive(**bf) if bf else BigFive(),
            communication_style=data.get("communication_style", ""),
            values=data.get("values", []),
            interests=data.get("interests", []),
        )

    # ─── 构建 system prompt 用的记忆摘要 ───

    def build_memory_context(self, max_tokens: int = 2000) -> tuple[str, list[str]]:
        """
        构建注入 system prompt 的记忆上下文。
        返回: (记忆文本, 使用的记忆ID列表)
        """
        profile = self.load_profile()
        lines = []
        memory_ids = []

        # 身份信息
        if profile:
            lines.append(f"【身份】{profile.name}，{profile.age}岁，{profile.gender}，{profile.occupation}")
            if profile.background:
                lines.append(f"【背景】{profile.background}")
            if profile.communication_style:
                lines.append(f"【沟通风格】{profile.communication_style}")
            if profile.values:
                lines.append(f"【价值观】{'、'.join(profile.values)}")
            if profile.interests:
                lines.append(f"【兴趣】{'、'.join(profile.interests)}")
            bf = profile.big_five
            traits = []
            if bf.extraversion > 0.7:
                traits.append("外向健谈")
            elif bf.extraversion < 0.3:
                traits.append("内向沉稳")
            if bf.openness > 0.7:
                traits.append("思维开放")
            elif bf.openness < 0.3:
                traits.append("务实保守")
            if bf.agreeableness > 0.7:
                traits.append("随和友善")
            elif bf.agreeableness < 0.3:
                traits.append("直言不讳")
            if bf.conscientiousness > 0.7:
                traits.append("严谨细致")
            elif bf.conscientiousness < 0.3:
                traits.append("随性灵活")
            if bf.neuroticism > 0.7:
                traits.append("情感丰富")
            elif bf.neuroticism < 0.3:
                traits.append("情绪稳定")
            if traits:
                lines.append(f"【性格特征】{'、'.join(traits)}")

        lines.append("")

        # 按类型取记忆，优先高重要性
        for mtype in [MemoryType.PERSONALITY, MemoryType.KNOWLEDGE, MemoryType.EPISODE, MemoryType.SOCIAL, MemoryType.PREFERENCE]:
            memories = self.query(type_filter=mtype, min_importance=0.3, limit=10)
            if memories:
                label = {
                    MemoryType.PERSONALITY: "性格记忆",
                    MemoryType.KNOWLEDGE: "认知观点",
                    MemoryType.EPISODE: "个人经历",
                    MemoryType.SOCIAL: "社交记忆",
                    MemoryType.PREFERENCE: "偏好习惯",
                }[mtype]
                lines.append(f"【{label}】")
                for m in memories:
                    lines.append(f"- {m.content}")
                    memory_ids.append(m.id)
                lines.append("")

        text = "\n".join(lines)
        # 粗略截断
        if len(text) > max_tokens * 2:
            text = text[:max_tokens * 2]
        return text, memory_ids
