"""TTS 引擎抽象层 — 支持 VibeVoice / Qwen3-TTS / edge-tts 三引擎 + 智能路由

公开契约：
    TTSEngine   — 引擎抽象基类
    TTSResult   — 合成结果
    TTSRouter   — 路由器（不要直接 new，调用 build_from_config）
    build_from_config — 唯一构造入口
"""
from .base import TTSEngine, TTSResult
from .router import TTSRouter, build_from_config

__all__ = ["TTSEngine", "TTSResult", "TTSRouter", "build_from_config"]
