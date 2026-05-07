"""
VibeVoice-ASR-7B 引擎 — 微软长音频语音识别

特点：
    - 60 分钟单 pass 处理
    - 说话人分离 (Who) + 时间戳 (When) + 内容 (What)
    - 50+ 语言，自动语言切换
    - 自定义热词提高领域准确率
    - 7B 参数，约 17 GB
"""
from __future__ import annotations
import logging
import threading
import time
from pathlib import Path
from typing import Optional

logger = logging.getLogger("v3.asr.vibevoice")


class VibeVoiceASREngine:
    """VibeVoice-ASR 引擎

    接口与 Qwen3-ASR 的 asr_server.py 对齐：
        - load() → 加载模型
        - transcribe(audio_path) → 返回文本
        - is_available() → 是否可用
    """

    name = "vibevoice"

    def __init__(self, config: dict):
        self.config = config
        self._model = None
        self._processor = None
        self._load_lock = threading.Lock()
        self._tried_load = False
        self._available = False
        self._error: Optional[str] = None

    def _resolve_model_path(self) -> Path:
        p = Path(self.config.get("model_path", "./models/vibevoice-asr"))
        if p.is_absolute():
            return p
        v3_root = Path(__file__).parent.parent.parent
        return (v3_root / p).resolve()

    def load(self) -> bool:
        """加载 VibeVoice-ASR 模型"""
        if self._model is not None:
            return True
        if self._tried_load:
            return False
        with self._load_lock:
            if self._model is not None:
                return True
            self._tried_load = True
            try:
                import torch
                from vibevoice.modular.modeling_vibevoice_asr import (
                    VibeVoiceASRForConditionalGeneration,
                )
                from vibevoice.processor.vibevoice_asr_processor import (
                    VibeVoiceASRProcessor,
                )

                model_path = self._resolve_model_path()
                if not model_path.exists():
                    raise FileNotFoundError(
                        f"VibeVoice-ASR 模型未找到: {model_path}\n"
                        f"请运行: huggingface-cli download microsoft/VibeVoice-ASR --local-dir {model_path}"
                    )

                device = self.config.get("device", "cuda")
                logger.info("加载 VibeVoice-ASR %s...", model_path)
                t0 = time.time()

                if device == "cuda" and torch.cuda.is_available():
                    load_dtype = torch.bfloat16
                else:
                    device = "cpu"
                    load_dtype = torch.float32

                self._processor = VibeVoiceASRProcessor.from_pretrained(str(model_path))
                self._model = VibeVoiceASRForConditionalGeneration.from_pretrained(
                    str(model_path),
                    torch_dtype=load_dtype,
                    device_map=device,
                    attn_implementation="sdpa",
                )
                self._model.eval()
                logger.info("VibeVoice-ASR 加载完成 (%.1fs)", time.time() - t0)
                self._available = True
                return True

            except Exception as e:
                self._error = f"{type(e).__name__}: {e}"
                logger.error("VibeVoice-ASR 加载失败: %s", self._error)
                self._available = False
                return False

    def is_available(self) -> bool:
        if not self._tried_load:
            self.load()
        return self._available

    def last_error(self) -> Optional[str]:
        return self._error

    def transcribe(self, audio_path: str, hotwords: Optional[list[str]] = None) -> dict:
        """转录音频文件

        Args:
            audio_path: 音频文件路径（wav/mp3/webm）
            hotwords: 自定义热词列表

        Returns:
            {
                "text": "转录文本",
                "segments": [{"speaker": "SPEAKER_01", "start": 0.0, "end": 1.5, "text": "..."}],
                "language": "zh",
                "engine": "vibevoice"
            }
        """
        if not self.is_available():
            raise RuntimeError(f"VibeVoice-ASR 不可用: {self._error}")

        import torch

        t0 = time.time()
        try:
            hw = hotwords or self.config.get("hotwords", [])

            inputs = self._processor(
                audio=audio_path,
                hotwords=hw if hw else None,
                return_tensors="pt",
            )

            device = self.config.get("device", "cuda")
            for k, v in inputs.items():
                if torch.is_tensor(v):
                    inputs[k] = v.to(device)

            with torch.no_grad():
                outputs = self._model.generate(**inputs)

            result = self._processor.batch_decode(outputs, skip_special_tokens=True)

            elapsed = int((time.time() - t0) * 1000)
            text = result[0] if result else ""

            logger.info("转录完成 (%dms): %s...", elapsed, text[:50])
            return {
                "text": text,
                "engine": self.name,
                "duration_ms": elapsed,
            }

        except Exception as e:
            try:
                torch.cuda.empty_cache()
            except Exception:
                pass
            raise RuntimeError(f"VibeVoice-ASR 转录失败: {e}")

    def health(self) -> dict:
        return {
            "engine": self.name,
            "available": self._available,
            "error": self._error,
            "model_path": str(self._resolve_model_path()),
        }
