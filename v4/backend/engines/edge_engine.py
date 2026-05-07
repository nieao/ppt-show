"""
edge-tts 引擎 — 微软云端免费 TTS，最终降级兜底

特点：
    - 零 GPU 占用，零模型下载
    - 中英文质量都稳定
    - 需要联网
    - 首帧延迟 1-3s（网络往返）
"""
from __future__ import annotations
import asyncio
import io
import threading
import time
from typing import Optional

from .base import TTSEngine, TTSResult


# 常用音色映射（别名 → edge-tts voice id）
EDGE_VOICE_ALIASES = {
    # 中文
    "xiaoxiao": "zh-CN-XiaoxiaoNeural",
    "xiaoyi": "zh-CN-XiaoyiNeural",
    "yunjian": "zh-CN-YunjianNeural",
    "yunxi": "zh-CN-YunxiNeural",
    "yunxia": "zh-CN-YunxiaNeural",
    "yunyang": "zh-CN-YunyangNeural",
    # 英文
    "jenny": "en-US-JennyNeural",
    "guy": "en-US-GuyNeural",
    "aria": "en-US-AriaNeural",
    "davis": "en-US-DavisNeural",
}


class EdgeTTSEngine(TTSEngine):
    name = "edge"
    supports_languages = ["zh", "en", "ja", "ko", "de", "fr", "es", "it", "pt", "ru"]

    def __init__(self, config: dict):
        super().__init__(config)
        self._loop = None
        self._lock = threading.Lock()
        # 只要能 import edge-tts 就认为可用，实际请求时再处理网络错误
        try:
            import edge_tts  # noqa: F401
            self._available = True
        except ImportError:
            self._available = False
            self._error = "edge-tts 包未安装，请运行: pip install edge-tts"

    def is_available(self) -> bool:
        return self._available

    def list_voices(self) -> list[str]:
        return list(EDGE_VOICE_ALIASES.keys())

    def _ensure_loop(self):
        """懒加载 asyncio 事件循环（后台线程）"""
        if self._loop and self._loop.is_running():
            return
        with self._lock:
            if self._loop and self._loop.is_running():
                return
            self._loop = asyncio.new_event_loop()
            threading.Thread(target=self._loop.run_forever, daemon=True).start()

    def _resolve_voice(self, voice: Optional[str]) -> str:
        """解析音色名 → 完整 edge-tts voice id"""
        if not voice:
            return self.config.get("voice", "zh-CN-XiaoxiaoNeural")
        # 完整 ID 直接用
        if "-" in voice and "Neural" in voice:
            return voice
        # 别名映射
        return EDGE_VOICE_ALIASES.get(voice.lower(), self.config.get("voice", "zh-CN-XiaoxiaoNeural"))

    async def _async_synth(self, text: str, voice_id: str, rate: str) -> bytes:
        import edge_tts
        communicate = edge_tts.Communicate(text, voice_id, rate=rate)
        buf = io.BytesIO()
        async for chunk in communicate.stream():
            if chunk["type"] == "audio":
                buf.write(chunk["data"])
        buf.seek(0)
        return buf.read()

    def synthesize(
        self,
        text: str,
        voice: Optional[str] = None,
        speed: float = 1.0,
    ) -> TTSResult:
        if not self.is_available():
            raise RuntimeError(f"edge-tts 不可用: {self._error}")

        self._ensure_loop()
        voice_id = self._resolve_voice(voice)

        # 语速：edge-tts 用百分比字符串 "+10%" / "-10%"
        rate_pct = int((speed - 1.0) * 100)
        rate = f"+{rate_pct}%" if rate_pct >= 0 else f"{rate_pct}%"

        t0 = time.time()
        try:
            timeout = self.config.get("timeout", 30)
            future = asyncio.run_coroutine_threadsafe(
                self._async_synth(text, voice_id, rate),
                self._loop,
            )
            audio_bytes = future.result(timeout=timeout)
        except Exception as e:
            raise RuntimeError(f"edge-tts 生成失败: {e}")

        if not audio_bytes or len(audio_bytes) < 100:
            raise RuntimeError("edge-tts 生成音频为空")

        return TTSResult(
            audio_bytes=audio_bytes,
            mime_type="audio/mpeg",  # edge-tts 返回 MP3
            duration_ms=int((time.time() - t0) * 1000),
            engine=self.name,
            voice=voice_id,
            text_length=len(text),
        )
