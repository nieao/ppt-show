"""
TTSRouter 单元测试 — 测试纯逻辑（语言检测、降级链构建、路由选择）

不加载实际模型，用 mock engine 替代。
"""
import pytest
from unittest.mock import MagicMock
from types import SimpleNamespace

import sys
from pathlib import Path

# 让测试能 import engines.router
sys.path.insert(0, str(Path(__file__).parent.parent.parent / "backend"))
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from engines.router import detect_language, TTSRouter, FALLBACK_CHAIN
from engines.base import TTSEngine, TTSResult


# ===== detect_language 测试 =====

class TestDetectLanguage:
    def test_chinese_dominant(self):
        assert detect_language("今天天气很好") == "zh"

    def test_english(self):
        assert detect_language("Hello world") == "en"

    def test_mixed_chinese_dominant(self):
        # "今天讲" 3 中文 / 总长 17 = 17.6% < 30% → 实际是 en
        # 需要更高比例才是 zh
        assert detect_language("今天我们来讲一下 Transformer") == "zh"

    def test_mixed_english_dominant(self):
        assert detect_language("Transformer is great 好") == "en"

    def test_empty(self):
        assert detect_language("") == "en"

    def test_numbers_only(self):
        assert detect_language("1234567890") == "en"

    def test_below_threshold_is_english(self):
        # 2 中文 / 18 总长 = 11% < 30% → en
        assert detect_language("你好 hello world test") == "en"

    def test_special_chars(self):
        assert detect_language("🎉🎈🎊") == "en"


# ===== TTSRouter 初始化和路由测试 =====

def make_mock_engine(name, available=True, lang=None):
    eng = MagicMock(spec=TTSEngine)
    eng.name = name
    eng.supports_languages = lang or ["en"]
    eng._available = available
    eng.is_available.return_value = available
    eng.last_error.return_value = None if available else "mock error"
    eng.synthesize.return_value = TTSResult(
        audio_bytes=b"fake",
        mime_type="audio/wav",
        duration_ms=100,
        engine=name,
        voice="default",
        text_length=10,
    )
    eng.health.return_value = {"engine": name, "available": available}
    eng.list_voices.return_value = ["voice_a"]
    return eng


class TestTTSRouter:

    def _make_router(self, engines_spec):
        config = {
            "default_engine": "auto",
            "auto_route": {"chinese": "edge", "english": "vibevoice"},
            "vibevoice": {"enabled": False},
            "qwen": {"enabled": False},
            "edge": {"enabled": False},
        }
        router = TTSRouter(config)
        router.engines = {name: make_mock_engine(name, avail)
                          for name, avail in engines_spec.items()}
        return router

    def test_auto_english_routes_to_vibevoice(self):
        router = self._make_router({"vibevoice": True, "edge": True})
        result = router.synthesize("Hello world")
        assert result.engine == "vibevoice"

    def test_auto_chinese_routes_to_edge(self):
        router = self._make_router({"vibevoice": True, "edge": True})
        result = router.synthesize("你好世界")
        assert result.engine == "edge"

    def test_explicit_engine_overrides_auto(self):
        router = self._make_router({"vibevoice": True, "edge": True})
        result = router.synthesize("你好世界", engine="vibevoice")
        assert result.engine == "vibevoice"

    def test_fallback_when_primary_unavailable(self):
        router = self._make_router({"vibevoice": False, "edge": True})
        result = router.synthesize("Hello world")
        assert result.engine == "edge"

    def test_all_fail_raises(self):
        router = self._make_router({"vibevoice": False, "edge": False})
        with pytest.raises(RuntimeError, match="所有 TTS 引擎均失败"):
            router.synthesize("test")

    def test_empty_text_raises(self):
        router = self._make_router({"edge": True})
        with pytest.raises(ValueError, match="文本不能为空"):
            router.synthesize("")

    def test_health_returns_all_engines(self):
        router = self._make_router({"vibevoice": True, "edge": True})
        h = router.health()
        assert "vibevoice" in h["engines"]
        assert "edge" in h["engines"]

    def test_list_all_voices(self):
        router = self._make_router({"vibevoice": True, "edge": True})
        voices = router.list_all_voices()
        assert "vibevoice" in voices
        assert "edge" in voices


# ===== 降级链测试 =====

class TestFallbackChain:
    def test_chain_order(self):
        assert FALLBACK_CHAIN == ["vibevoice", "qwen", "edge"]

    def test_build_fallback_order_puts_first_first(self):
        router = TTSRouter({
            "default_engine": "auto",
            "auto_route": {"chinese": "edge", "english": "vibevoice"},
        })
        router.engines = {
            "vibevoice": make_mock_engine("vibevoice"),
            "edge": make_mock_engine("edge"),
        }
        order = router._build_fallback_order("edge")
        assert order[0] == "edge"
        assert "vibevoice" in order


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
