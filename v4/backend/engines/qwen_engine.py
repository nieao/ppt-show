"""
Qwen3-TTS-CustomVoice 引擎 — 阿里开源的中文 TTS，质量优秀

特点：
    - 中文最强
    - 需要 GPU (约 4GB VRAM)
    - 和 ComfyUI 共享 GPU 时需要等待（避免 VRAM 抢占）
    - 首帧延迟 2-5s

音色（7 种）:
    Vivian (女, 明亮) / Serena (女, 温柔) / Uncle_Fu (男, 低沉)
    Dylan (男, 北京) / Eric (男, 成都) / Ryan (男, 英文动感) / Aiden (男, 英文阳光)
"""
from __future__ import annotations
import io
import json
import logging
import threading
import time
import urllib.request
from typing import Optional

from .base import TTSEngine, TTSResult

logger = logging.getLogger("v3.tts.qwen")


QWEN_VOICE_MAP = {
    "vivian": "Vivian",
    "serena": "Serena",
    "uncle_fu": "Uncle_Fu",
    "dylan": "Dylan",
    "eric": "Eric",
    "ryan": "Ryan",
    "aiden": "Aiden",
}


class QwenTTSEngine(TTSEngine):
    name = "qwen"
    supports_languages = ["zh", "en"]

    def __init__(self, config: dict):
        super().__init__(config)
        self._model = None
        self._model_lock = threading.Lock()
        self._gpu_lock = threading.Lock()
        # 懒加载：is_available() 在真正需要时才加载模型
        self._tried_load = False

    def _load_model(self) -> bool:
        if self._model is not None:
            return True
        if self._tried_load and self._model is None:
            return False  # 已试过，失败了
        with self._model_lock:
            if self._model is not None:
                return True
            self._tried_load = True
            try:
                import torch
                from qwen_tts import Qwen3TTSModel
                model_id = self.config.get("model_id", "Qwen/Qwen3-TTS-12Hz-0.6B-CustomVoice")
                device = self.config.get("device", "cuda")
                logger.info("加载模型 %s...", model_id)
                t0 = time.time()
                self._model = Qwen3TTSModel.from_pretrained(
                    model_id,
                    device_map=f"{device}:0" if device == "cuda" else device,
                    dtype=torch.bfloat16,
                )
                logger.info("加载完成 (%.1fs)", time.time() - t0)
                self._available = True
                return True
            except Exception as e:
                self._error = f"Qwen3-TTS 加载失败: {e}"
                logger.warning("%s", self._error)
                self._available = False
                return False

    def is_available(self) -> bool:
        # 延迟加载：首次调用时加载模型
        if not self._tried_load:
            self._load_model()
        return self._available

    def list_voices(self) -> list[str]:
        return list(QWEN_VOICE_MAP.keys())

    def _comfyui_busy(self) -> bool:
        """检查 ComfyUI 是否在使用 GPU"""
        if not self.config.get("wait_for_comfyui", False):
            return False
        try:
            url = self.config.get("comfyui_url", "http://localhost:8188")
            req = urllib.request.Request(f"{url}/queue")
            resp = urllib.request.urlopen(req, timeout=2)
            data = json.loads(resp.read().decode("utf-8"))
            return len(data.get("queue_running", [])) > 0
        except Exception:
            return False

    def _wait_comfyui(self) -> None:
        """等 ComfyUI 空闲"""
        max_wait = self.config.get("max_wait_seconds", 60)
        waited = 0
        while self._comfyui_busy() and waited < max_wait:
            time.sleep(2)
            waited += 2

    def _resolve_voice(self, voice: Optional[str]) -> str:
        if not voice:
            return self.config.get("voice", "Vivian")
        if voice in QWEN_VOICE_MAP.values():
            return voice
        return QWEN_VOICE_MAP.get(voice.lower(), self.config.get("voice", "Vivian"))

    def synthesize(
        self,
        text: str,
        voice: Optional[str] = None,
        speed: float = 1.0,
        seed: Optional[int] = None,
    ) -> TTSResult:
        if not self.is_available():
            raise RuntimeError(f"Qwen3-TTS 不可用: {self._error}")

        import numpy as np
        import soundfile as sf
        import torch

        self._wait_comfyui()
        speaker = self._resolve_voice(voice)
        # 锁普通话：language="Auto" 会随机路由到 beijing_dialect/sichuan_dialect 造成"随机方言"，
        # 显式固定 chinese 治本。可用 config qwen_language 覆盖。
        language = self.config.get("qwen_language", "chinese")

        t0 = time.time()
        with self._gpu_lock:
            try:
                # 控种子(可复现)：同 seed+文本+音色+语言 → 同一段音频，杜绝随机性
                if seed is not None:
                    torch.manual_seed(int(seed))
                    if torch.cuda.is_available():
                        torch.cuda.manual_seed_all(int(seed))
                wavs, sr = self._model.generate_custom_voice(
                    text=text,
                    speaker=speaker,
                    language=language,
                )
                audio = wavs[0]
                if isinstance(audio, torch.Tensor):
                    audio = audio.cpu().float().numpy()
                if audio.ndim > 1:
                    audio = audio.squeeze()

                # 调速
                if speed != 1.0 and 0.5 < speed < 2.0:
                    from scipy.signal import resample
                    new_len = int(len(audio) / speed)
                    audio = resample(audio, new_len)

                # 归一化
                peak = np.max(np.abs(audio))
                if peak > 0:
                    audio = audio / peak * 0.9

                buf = io.BytesIO()
                sf.write(buf, audio, sr, format="WAV", subtype="PCM_16")
                buf.seek(0)
                audio_bytes = buf.read()
            except Exception as e:
                torch.cuda.empty_cache()
                raise RuntimeError(f"Qwen3-TTS 生成失败: {e}")

        return TTSResult(
            audio_bytes=audio_bytes,
            mime_type="audio/wav",
            duration_ms=int((time.time() - t0) * 1000),
            engine=self.name,
            voice=speaker,
            text_length=len(text),
        )
