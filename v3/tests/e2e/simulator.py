"""
E2E 用户仿真器

从 personas.json 读取 10 种用户画像，对每个画像按其行为规则
调用 TTS API，收集结果用于评分。
"""
from __future__ import annotations
import json
import random
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Optional

import requests


E2E_DIR = Path(__file__).parent
CORPUS_DIR = E2E_DIR / "corpus"
PERSONAS_FILE = E2E_DIR / "personas" / "personas.json"

DEFAULT_TTS_URL = "http://localhost:8097"


@dataclass
class Interaction:
    """一次用户交互的结果"""
    persona_id: str
    corpus_id: str
    endpoint: str
    method: str
    request_body: dict
    status_code: int
    response_time_ms: int
    engine_used: Optional[str] = None
    voice_used: Optional[str] = None
    audio_bytes: int = 0
    error: Optional[str] = None
    ok: bool = False


@dataclass
class PersonaResult:
    """单个 persona 的测试结果"""
    persona_id: str
    persona_name: str
    interactions: list[Interaction] = field(default_factory=list)
    total: int = 0
    success: int = 0
    failure: int = 0
    avg_response_time_ms: float = 0.0
    score: float = 0.0

    def summary(self) -> dict:
        return {
            "persona_id": self.persona_id,
            "persona_name": self.persona_name,
            "total": self.total,
            "success": self.success,
            "failure": self.failure,
            "success_rate": round(self.success / max(self.total, 1) * 100, 2),
            "avg_response_time_ms": round(self.avg_response_time_ms, 1),
            "score": round(self.score, 2),
        }


class UserSimulator:
    """用户仿真器"""

    def __init__(self, tts_url: str = DEFAULT_TTS_URL):
        self.tts_url = tts_url.rstrip("/")
        self.personas = self._load_personas()
        self.corpus = self._load_corpus()

    def _load_personas(self) -> list[dict]:
        with open(PERSONAS_FILE, "r", encoding="utf-8") as f:
            return json.load(f)

    def _load_corpus(self) -> list[dict]:
        """合并所有语料"""
        all_corpus = []
        for f in sorted(CORPUS_DIR.glob("*.json")):
            with open(f, "r", encoding="utf-8") as fh:
                all_corpus.extend(json.load(fh))
        return all_corpus

    def _filter_corpus(self, filter_spec: dict) -> list[dict]:
        """按 persona.corpus_filter 筛选语料"""
        if not filter_spec:
            return self.corpus
        result = []
        for c in self.corpus:
            match = True
            for k, v in filter_spec.items():
                cv = c.get(k)
                if isinstance(v, list):
                    if cv not in v:
                        match = False
                        break
                elif cv != v:
                    match = False
                    break
            if match:
                result.append(c)
        return result

    # ---------- 单次请求 ----------

    def _call_tts(
        self,
        text: str,
        engine: Optional[str] = None,
        voice: Optional[str] = None,
        speed: float = 1.0,
        timeout: int = 60,
    ) -> tuple[int, dict, bytes, int]:
        """调用 /tts
        Returns: (status, headers_dict, body, elapsed_ms)
        """
        body = {"text": text}
        if engine:
            body["engine"] = engine
        if voice:
            body["voice"] = voice
        if speed != 1.0:
            body["speed"] = speed

        t0 = time.time()
        try:
            r = requests.post(
                f"{self.tts_url}/tts",
                json=body,
                timeout=timeout,
            )
            elapsed = int((time.time() - t0) * 1000)
            return r.status_code, dict(r.headers), r.content, elapsed
        except Exception as e:
            elapsed = int((time.time() - t0) * 1000)
            return 0, {}, str(e).encode(), elapsed

    def _call_health(self) -> tuple[int, dict, int]:
        t0 = time.time()
        try:
            r = requests.get(f"{self.tts_url}/health", timeout=5)
            elapsed = int((time.time() - t0) * 1000)
            return r.status_code, r.json(), elapsed
        except Exception as e:
            elapsed = int((time.time() - t0) * 1000)
            return 0, {"error": str(e)}, elapsed

    def _call_voices(self) -> tuple[int, dict, int]:
        t0 = time.time()
        try:
            r = requests.get(f"{self.tts_url}/voices", timeout=5)
            elapsed = int((time.time() - t0) * 1000)
            return r.status_code, r.json(), elapsed
        except Exception as e:
            elapsed = int((time.time() - t0) * 1000)
            return 0, {"error": str(e)}, elapsed

    # ---------- 单个 persona 跑 ----------

    def run_persona(self, persona: dict) -> PersonaResult:
        result = PersonaResult(
            persona_id=persona["id"],
            persona_name=persona["name"],
        )

        # 健康巡检型
        if persona.get("health_only"):
            for _ in range(persona.get("max_interactions", 3)):
                status, body, elapsed = self._call_health()
                result.interactions.append(Interaction(
                    persona_id=persona["id"],
                    corpus_id="health",
                    endpoint="/health",
                    method="GET",
                    request_body={},
                    status_code=status,
                    response_time_ms=elapsed,
                    ok=(status == 200),
                ))
            self._finalize(result, persona)
            return result

        # 筛选语料
        corpus = self._filter_corpus(persona.get("corpus_filter", {}))
        if not corpus:
            print(f"[{persona['id']}] 无匹配语料, 跳过")
            self._finalize(result, persona)
            return result

        max_inter = min(persona.get("max_interactions", 5), len(corpus) * 3)
        skip_engines = persona.get("skip_engines", [])
        concurrent = persona.get("concurrent", False)

        def interact_once(idx: int, c: dict) -> Interaction:
            # 决策 engine
            if persona["id"] == "P02":  # 极客：强制指定
                engine_choices = ["vibevoice", "auto"]
            elif persona["id"] == "P07":  # 多引擎对比
                engine_choices = [["vibevoice", "qwen", "edge"][idx % 3]]
            elif persona["id"] == "P08":  # 离线
                engine_choices = [e for e in ["vibevoice", "qwen"] if e not in skip_engines]
            else:
                engine_choices = ["auto"]

            engine = random.choice(engine_choices) if engine_choices else None

            # voice 和 speed
            voice = None
            if persona["id"] == "P02":
                voice = random.choice(["alice", "carter", "grace"])
            speed = 1.0
            if persona["id"] == "P02":
                speed = random.choice([0.8, 1.0, 1.5])

            text = c.get("transcript", "")
            expected_status = c.get("expected_status", 200)

            status, headers, body, elapsed = self._call_tts(
                text, engine=engine, voice=voice, speed=speed,
            )

            # 判定成功
            if isinstance(expected_status, list):
                ok = status in expected_status
            else:
                ok = status == expected_status

            return Interaction(
                persona_id=persona["id"],
                corpus_id=c.get("id", "?"),
                endpoint="/tts",
                method="POST",
                request_body={"text": text[:50], "engine": engine, "voice": voice, "speed": speed},
                status_code=status,
                response_time_ms=elapsed,
                engine_used=headers.get("X-Tts-Engine") or headers.get("x-tts-engine"),
                voice_used=headers.get("X-Tts-Voice") or headers.get("x-tts-voice"),
                audio_bytes=len(body) if status == 200 else 0,
                error=None if ok else (body[:200].decode("utf-8", errors="replace") if body else f"status={status}"),
                ok=ok,
            )

        # 执行
        if concurrent:
            with ThreadPoolExecutor(max_workers=5) as pool:
                futures = [
                    pool.submit(interact_once, i, random.choice(corpus))
                    for i in range(max_inter)
                ]
                for f in as_completed(futures):
                    result.interactions.append(f.result())
        else:
            for i in range(max_inter):
                c = corpus[i % len(corpus)]
                result.interactions.append(interact_once(i, c))
                # 模拟真人节奏
                if persona["id"] != "P04":
                    time.sleep(random.uniform(0.1, 0.3))

        self._finalize(result, persona)
        return result

    def _finalize(self, result: PersonaResult, persona: dict):
        result.total = len(result.interactions)
        result.success = sum(1 for i in result.interactions if i.ok)
        result.failure = result.total - result.success
        if result.total > 0:
            result.avg_response_time_ms = sum(
                i.response_time_ms for i in result.interactions
            ) / result.total

        # 评分
        from scorer import score_persona
        result.score = score_persona(result, persona)

    # ---------- 跑所有 ----------

    def run_all(self) -> list[PersonaResult]:
        results = []
        for p in self.personas:
            print(f"\n[{p['id']}] 开始: {p['name']}")
            r = self.run_persona(p)
            print(f"[{p['id']}] {r.success}/{r.total} 通过, 评分 {r.score:.2f}")
            results.append(r)
        return results
