"""
TTS 引擎基类

所有引擎（VibeVoice / Qwen / edge）都继承这个基类，提供统一接口。
"""
from __future__ import annotations
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Optional


@dataclass
class TTSResult:
    """TTS 生成结果"""
    audio_bytes: bytes           # 音频字节
    mime_type: str               # "audio/wav" | "audio/mpeg"
    duration_ms: int             # 实际耗时（毫秒）
    engine: str                  # 生成引擎名
    voice: str                   # 使用的音色
    text_length: int             # 输入文本长度
    error: Optional[str] = None  # 错误信息（失败时）


class TTSEngine(ABC):
    """TTS 引擎抽象基类

    子类需实现：
        - name: 引擎名（vibevoice/qwen/edge）
        - supports_languages: 支持的语言列表 ["zh","en"]
        - is_available(): 引擎是否可用（模型加载成功）
        - synthesize(text, voice, speed): 核心合成方法

    子类可选：
        - list_voices(): 返回可用音色列表
        - warmup(): 预热（启动时调用）
    """

    name: str = "base"
    supports_languages: list[str] = []

    def __init__(self, config: dict):
        """初始化
        Args:
            config: 来自 config.yaml 的 tts.<engine> 子配置
        """
        self.config = config
        self._available = False
        self._error: Optional[str] = None

    @abstractmethod
    def is_available(self) -> bool:
        """引擎是否可用（模型已加载/网络通）"""
        return self._available

    def last_error(self) -> Optional[str]:
        """返回最近一次错误消息（公共接口，替代直接读 _error）

        保持权威边界：调用方（Router）只依赖公共方法，不碰内部字段。
        """
        return self._error

    @abstractmethod
    def synthesize(
        self,
        text: str,
        voice: Optional[str] = None,
        speed: float = 1.0,
    ) -> TTSResult:
        """核心合成方法
        Args:
            text: 待合成文本
            voice: 音色名（None 用引擎默认）
            speed: 语速倍率 0.5-2.0
        Returns:
            TTSResult
        Raises:
            RuntimeError: 引擎不可用或合成失败
        """
        raise NotImplementedError

    def list_voices(self) -> list[str]:
        """返回可用音色列表"""
        return []

    def warmup(self) -> None:
        """预热（启动时调用，可选）"""
        pass

    def health(self) -> dict:
        """健康状态（非阻塞：不触发模型加载）"""
        return {
            "engine": self.name,
            "available": self._available,  # 直接读缓存，不调 is_available()
            "loaded": getattr(self, "_tried_load", True),
            "error": self._error,
            "supports_languages": self.supports_languages,
            "voices": self.list_voices()[:10],
        }
