"""
TTS 引擎路由器 — 智能语言检测 + 三层降级

路由策略：
    1. 用户明确指定 engine → 尝试该引擎（失败降级）
    2. engine=auto → 按语言检测自动选
        - 中文字符占比 > 30% → 走 tts.auto_route.chinese
        - 否则走 tts.auto_route.english
    3. 任何引擎失败 → 按降级链 [vibevoice → qwen → edge] 依次尝试

设计目标：
    - 单点调用：app 层只调 router.synthesize()
    - 透明降级：上层不需要关心哪个引擎实际干活
    - 可观测：每次调用返回实际用了哪个引擎
"""
from __future__ import annotations
import logging
import threading
from typing import Optional

from .base import TTSEngine, TTSResult
from .edge_engine import EdgeTTSEngine
from .qwen_engine import QwenTTSEngine
from .vibevoice_engine import VibeVoiceEngine
from .vibevoice_large_engine import VibeVoiceLargeEngine

logger = logging.getLogger("v3.tts.router")

# 降级链顺序：失败时依次尝试
FALLBACK_CHAIN = ["vibevoice", "vibevoice_large", "qwen", "edge"]


def detect_language(text: str) -> str:
    """极简语言检测：看中文字符占比"""
    if not text:
        return "en"
    chinese_chars = sum(1 for ch in text if "\u4e00" <= ch <= "\u9fff")
    ratio = chinese_chars / max(len(text), 1)
    return "zh" if ratio > 0.3 else "en"


class TTSRouter:
    """TTS 引擎路由器"""

    def __init__(self, config: dict):
        """
        Args:
            config: tts 配置节 (cfg.tts 对应的 dict)
        """
        self.config = config
        self.default_engine = config.get("default_engine", "auto")
        self.auto_route = config.get("auto_route", {"chinese": "edge", "english": "vibevoice"})

        self.engines: dict[str, TTSEngine] = {}
        self._init_engines()

    def _init_engines(self):
        """初始化所有启用的引擎（延迟加载模型）"""
        engine_specs = [
            ("vibevoice", VibeVoiceEngine),
            ("vibevoice_large", VibeVoiceLargeEngine),
            ("qwen", QwenTTSEngine),
            ("edge", EdgeTTSEngine),
        ]
        for name, cls in engine_specs:
            cfg = self.config.get(name, {})
            if not cfg.get("enabled", True):
                continue
            try:
                self.engines[name] = cls(cfg)
            except Exception as e:
                logger.error("%s 初始化失败: %s", name, e)

    # ---------- 路由决策 ----------

    def _pick_initial(self, text: str, preferred: Optional[str]) -> str:
        """选择首选引擎"""
        # 用户明确指定
        if preferred and preferred != "auto":
            return preferred
        # auto 模式：按语言路由
        lang = detect_language(text)
        if lang == "zh":
            return self.auto_route.get("chinese", "edge")
        return self.auto_route.get("english", "vibevoice")

    def _build_fallback_order(self, first: str) -> list[str]:
        """构建降级顺序：first → chain 里其余的"""
        order = [first]
        for e in FALLBACK_CHAIN:
            if e != first and e in self.engines:
                order.append(e)
        return order

    # ---------- 对外 API ----------

    def synthesize(
        self,
        text: str,
        engine: Optional[str] = None,
        voice: Optional[str] = None,
        speed: float = 1.0,
        seed: Optional[int] = None,
    ) -> TTSResult:
        """合成语音，自动路由 + 降级

        Args:
            text: 文本
            engine: 指定引擎 ("auto"|"vibevoice"|"qwen"|"edge")
            voice: 音色名
            speed: 语速

        Returns:
            TTSResult (audio_bytes + engine 实际用的引擎名)

        Raises:
            RuntimeError: 所有引擎都失败
        """
        if not text or not text.strip():
            raise ValueError("文本不能为空")

        preferred = engine or self.default_engine
        first = self._pick_initial(text, preferred)
        order = self._build_fallback_order(first)

        last_error: Optional[str] = None
        for eng_name in order:
            if eng_name not in self.engines:
                continue
            eng = self.engines[eng_name]
            try:
                if not eng.is_available():
                    last_error = f"{eng_name} 不可用: {eng.last_error()}"
                    logger.info("跳过 %s: %s", eng_name, last_error)
                    continue
                # seed 仅 qwen 引擎支持(控种子复现)，其余引擎不传避免 TypeError
                if seed is not None and getattr(eng, "name", "") == "qwen":
                    result = eng.synthesize(text, voice=voice, speed=speed, seed=int(seed))
                else:
                    result = eng.synthesize(text, voice=voice, speed=speed)
                return result
            except Exception as e:
                last_error = f"{eng_name} 失败: {e}"
                logger.warning("%s, 尝试下一档降级", last_error)
                continue

        raise RuntimeError(f"所有 TTS 引擎均失败。最后错误: {last_error}")

    def health(self) -> dict:
        """返回所有引擎的健康状态"""
        return {
            "default_engine": self.default_engine,
            "auto_route": self.auto_route,
            "engines": {name: eng.health() for name, eng in self.engines.items()},
        }

    def list_all_voices(self) -> dict:
        """返回每个引擎的可用音色"""
        return {name: eng.list_voices() for name, eng in self.engines.items()}


# ===== 工厂方法（从配置构建）=====

def build_from_config(config: Optional[dict] = None) -> TTSRouter:
    """从配置构建 TTSRouter

    这是 Router 的**唯一**构造入口。调用方不应直接 ``TTSRouter(...)``，
    以便让配置加载的耦合点集中于此。

    Args:
        config: tts 配置段（dict）。缺省时自动从 config/config_loader 加载。
    """
    if config is None:
        import sys
        from pathlib import Path
        sys.path.insert(0, str(Path(__file__).parent.parent.parent))
        from config.config_loader import get_config_dict
        config = get_config_dict().get("tts", {})
    return TTSRouter(config)
