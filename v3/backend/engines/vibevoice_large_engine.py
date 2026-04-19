"""
VibeVoice-1.5B 引擎 — 微软大模型 TTS

特点：
    - 4 人对话，90 分钟超长音频
    - 中英双语质量均佳
    - 1.5B 参数，约 5.4 GB（需 GPU ~8GB VRAM）
    - 比 Realtime-0.5B 质量更高，但首帧延迟更长

注意：
    微软曾因滥用暂时撤下推理代码（2025-09），
    但 vibevoice 包 (github 源码版) 仍包含 1.5B 推理类。
"""
from __future__ import annotations
import copy
import io
import logging
import os
import threading
import time
from pathlib import Path
from typing import Optional

from .base import TTSEngine, TTSResult

logger = logging.getLogger("v3.tts.vibevoice_large")

# 1.5B 用和 0.5B 不同的 voice preset 目录（同一套 .pt 文件可复用）
VOICE_MAP = {
    "carter": "en-Carter_man",
    "davis": "en-Davis_man",
    "emma": "en-Emma_woman",
    "frank": "en-Frank_man",
    "grace": "en-Grace_woman",
    "mike": "en-Mike_man",
    "alice": "en-Emma_woman",
    "default": "en-Carter_man",
}


class VibeVoiceLargeEngine(TTSEngine):
    name = "vibevoice_large"
    supports_languages = ["en", "zh", "de", "fr", "it", "ja", "ko"]

    def __init__(self, config: dict):
        super().__init__(config)
        self._model = None
        self._processor = None
        self._load_lock = threading.Lock()
        self._gen_lock = threading.Lock()
        self._tried_load = False

    def _resolve_model_path(self) -> Path:
        p = Path(self.config.get("model_path", "./models/vibevoice-1.5b"))
        if p.is_absolute():
            return p
        v3_root = Path(__file__).parent.parent.parent
        return (v3_root / p).resolve()

    def _resolve_voices_dir(self) -> Path:
        v3_root = Path(__file__).parent.parent.parent
        return (v3_root / "models" / "voices").resolve()

    def _load_model(self) -> bool:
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
                from vibevoice.modular.modeling_vibevoice import (
                    VibeVoiceForConditionalGeneration,
                )
                from vibevoice.processor.vibevoice_processor import VibeVoiceProcessor

                model_path = self._resolve_model_path()
                if not model_path.exists():
                    raise FileNotFoundError(f"模型未找到: {model_path}")

                device = self.config.get("device", "cuda")
                logger.info("加载 VibeVoice-1.5B %s...", model_path)
                t0 = time.time()

                if device == "cuda" and torch.cuda.is_available():
                    load_dtype = torch.bfloat16
                    attn_impl = "sdpa"
                else:
                    device = "cpu"
                    load_dtype = torch.float32
                    attn_impl = "sdpa"

                self._processor = VibeVoiceProcessor.from_pretrained(str(model_path))
                self._model = VibeVoiceForConditionalGeneration.from_pretrained(
                    str(model_path),
                    torch_dtype=load_dtype,
                    device_map=device,
                    attn_implementation=attn_impl,
                )
                self._model.eval()

                # 检查 generate 方法是否存在（微软 2025-09 撤下了推理代码）
                if not hasattr(self._model, "generate"):
                    raise RuntimeError(
                        "VibeVoice-1.5B 模型架构已加载，但 generate() 推理方法不可用。"
                        "微软于 2025-09 因安全原因撤下了 1.5B 的推理代码。"
                        "请使用 vibevoice (Realtime-0.5B) 或 edge 作为替代。"
                    )

                logger.info("VibeVoice-1.5B 加载完成 (%.1fs)", time.time() - t0)
                self._available = True
                return True
            except Exception as e:
                self._error = f"{type(e).__name__}: {e}"
                logger.error("VibeVoice-1.5B 加载失败: %s", self._error)
                self._available = False
                return False

    def is_available(self) -> bool:
        if not self._tried_load:
            self._load_model()
        return self._available

    def list_voices(self) -> list[str]:
        return list(VOICE_MAP.keys())

    def _load_voice_preset(self, voice: str):
        import torch
        voice_file = VOICE_MAP.get(voice.lower(), VOICE_MAP["default"])
        voices_dir = self._resolve_voices_dir()
        voice_path = voices_dir / f"{voice_file}.pt"
        if not voice_path.exists():
            matches = list(voices_dir.glob(f"*{voice_file}*.pt"))
            if matches:
                voice_path = matches[0]
            else:
                raise FileNotFoundError(f"Voice preset 未找到: {voice_path}")
        device = self.config.get("device", "cuda")
        return torch.load(voice_path, map_location=device, weights_only=False)

    def synthesize(
        self,
        text: str,
        voice: Optional[str] = None,
        speed: float = 1.0,
    ) -> TTSResult:
        if not self.is_available():
            raise RuntimeError(f"VibeVoice-1.5B 不可用: {self._error}")

        import numpy as np
        import soundfile as sf
        import torch

        voice_name = voice or self.config.get("voice", "carter")
        max_length = self.config.get("max_text_length", 2000)
        if len(text) > max_length:
            text = text[:max_length]

        t0 = time.time()
        with self._gen_lock:
            try:
                # 1.5B 需要说话人脚本格式："Speaker 1: text"
                script_text = f"Speaker 1: {text}"

                # 1.5B 用内置默认语音（voice_samples=None）
                # 如需克隆音色，传入 wav 音频文件路径列表
                inputs = self._processor(
                    text=script_text,
                    voice_samples=None,
                    padding=True,
                    return_tensors="pt",
                )

                device = self.config.get("device", "cuda")
                for k, v in inputs.items():
                    if torch.is_tensor(v):
                        inputs[k] = v.to(device)

                outputs = self._model.generate(
                    **inputs,
                    max_new_tokens=None,
                    cfg_scale=1.5,
                    tokenizer=self._processor.tokenizer,
                    generation_config={"do_sample": False},
                    verbose=False,
                )

                if not outputs.speech_outputs or outputs.speech_outputs[0] is None:
                    raise RuntimeError("未生成有效音频")

                audio = outputs.speech_outputs[0]
                if isinstance(audio, torch.Tensor):
                    audio = audio.detach().cpu().float().numpy()
                if audio.ndim > 1:
                    audio = audio.squeeze()

                if speed != 1.0 and 0.5 < speed < 2.0:
                    from scipy.signal import resample
                    audio = resample(audio, int(len(audio) / speed))

                peak = float(np.max(np.abs(audio))) if audio.size else 0.0
                if peak > 0:
                    audio = audio / peak * 0.9

                buf = io.BytesIO()
                sf.write(buf, audio, 24000, format="WAV", subtype="PCM_16")
                buf.seek(0)
                audio_bytes = buf.read()
            except Exception as e:
                try:
                    torch.cuda.empty_cache()
                except Exception:
                    pass
                raise RuntimeError(f"VibeVoice-1.5B 生成失败: {e}")

        return TTSResult(
            audio_bytes=audio_bytes,
            mime_type="audio/wav",
            duration_ms=int((time.time() - t0) * 1000),
            engine=self.name,
            voice=voice_name,
            text_length=len(text),
        )
