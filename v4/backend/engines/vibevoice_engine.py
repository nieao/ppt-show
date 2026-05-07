"""
VibeVoice-Realtime-0.5B 引擎 — 微软开源，V3 默认 TTS

特点：
    - 首帧 ~300ms（业界领先）
    - 流式文本输入
    - 0.5B 参数，轻量 (~2GB)
    - 英文质量最佳，多语言实验支持
    - ⚠️ 中文不稳定（官方说明）

模型来源：
    https://huggingface.co/microsoft/VibeVoice-Realtime-0.5B

推理代码：
    https://github.com/microsoft/VibeVoice (装：pip install git+https://github.com/microsoft/VibeVoice.git)

Voice preset 来源：
    GitHub demo/voices/streaming_model/*.pt  (25 个音色, 无中文)

容错设计：
    - 加载失败不崩溃，is_available() 返回 False
    - Router 会自动降级到 qwen / edge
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

logger = logging.getLogger("v3.tts.vibevoice")


# VibeVoice 内置音色（文件名前缀 → display name）
VIBEVOICE_VOICES = {
    # 英文（推荐）
    "carter": "en-Carter_man",
    "davis": "en-Davis_man",
    "emma": "en-Emma_woman",
    "frank": "en-Frank_man",
    "grace": "en-Grace_woman",
    "mike": "en-Mike_man",
    # 其他语言（实验性，质量不稳定）
    "de_man": "de-Spk0_man",
    "de_woman": "de-Spk1_woman",
    "fr_man": "fr-Spk0_man",
    "fr_woman": "fr-Spk1_woman",
    "jp_man": "jp-Spk0_man",
    "jp_woman": "jp-Spk1_woman",
    "kr_woman": "kr-Spk0_woman",
    "kr_man": "kr-Spk1_man",
    "sp_woman": "sp-Spk0_woman",
    "sp_man": "sp-Spk1_man",
    "it_woman": "it-Spk0_woman",
    "it_man": "it-Spk1_man",
    # 别名
    "alice": "en-Emma_woman",      # 默认女声
    "default": "en-Carter_man",    # 默认男声
}


class VibeVoiceEngine(TTSEngine):
    name = "vibevoice"
    # 官方承认：英文稳定，其他语言实验性
    supports_languages = ["en", "de", "fr", "it", "jp", "kr", "nl", "pl", "pt", "es"]

    def __init__(self, config: dict):
        super().__init__(config)
        self._model = None
        self._processor = None
        self._voice_cache: dict[str, object] = {}
        self._load_lock = threading.Lock()
        self._gen_lock = threading.Lock()  # 生成互斥（避免并发爆显存）
        self._tried_load = False

    # ---------- 模型加载 ----------

    def _resolve_model_path(self) -> Path:
        """解析模型路径（相对路径 → 绝对路径）"""
        p = Path(self.config.get("model_path", "./models/vibevoice-realtime-0.5b"))
        if p.is_absolute():
            return p
        # 相对 v3/ 目录
        v3_root = Path(__file__).parent.parent.parent
        return (v3_root / p).resolve()

    def _resolve_voices_dir(self) -> Path:
        """voice preset 目录"""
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
                from vibevoice.modular.modeling_vibevoice_streaming_inference import (
                    VibeVoiceStreamingForConditionalGenerationInference,
                )
                from vibevoice.processor.vibevoice_streaming_processor import (
                    VibeVoiceStreamingProcessor,
                )

                model_path = self._resolve_model_path()
                if not model_path.exists():
                    raise FileNotFoundError(
                        f"VibeVoice 模型未找到: {model_path}\n"
                        f"请运行 v3/download_models.bat 下载"
                    )
                voices_dir = self._resolve_voices_dir()
                if not voices_dir.exists() or not any(voices_dir.glob("*.pt")):
                    raise FileNotFoundError(
                        f"VibeVoice voice preset 未找到: {voices_dir}\n"
                        f"请运行 v3/download_models.bat 下载"
                    )

                device = self.config.get("device", "cuda")
                logger.info("加载模型 %s...", model_path)
                t0 = time.time()

                # 选择 dtype 和 attention
                if device == "cuda" and torch.cuda.is_available():
                    load_dtype = torch.bfloat16
                    attn_impl = "flash_attention_2"
                else:
                    device = "cpu"
                    load_dtype = torch.float32
                    attn_impl = "sdpa"

                self._processor = VibeVoiceStreamingProcessor.from_pretrained(str(model_path))

                try:
                    self._model = VibeVoiceStreamingForConditionalGenerationInference.from_pretrained(
                        str(model_path),
                        torch_dtype=load_dtype,
                        device_map=device,
                        attn_implementation=attn_impl,
                    )
                except Exception as e:
                    # flash_attention_2 不可用时回退 sdpa
                    if attn_impl == "flash_attention_2":
                        logger.warning("flash_attention_2 失败，回退 sdpa: %s", e)
                        self._model = VibeVoiceStreamingForConditionalGenerationInference.from_pretrained(
                            str(model_path),
                            torch_dtype=load_dtype,
                            device_map=device,
                            attn_implementation="sdpa",
                        )
                    else:
                        raise

                self._model.eval()
                self._model.set_ddpm_inference_steps(num_steps=5)  # 5 步足够

                logger.info("加载完成 (%.1fs, device=%s)", time.time() - t0, device)
                self._available = True
                return True

            except Exception as e:
                self._error = f"{type(e).__name__}: {e}"
                logger.error("加载失败: %s", self._error)
                self._available = False
                return False

    def is_available(self) -> bool:
        if not self._tried_load:
            self._load_model()
        return self._available

    def list_voices(self) -> list[str]:
        return list(VIBEVOICE_VOICES.keys())

    # ---------- Voice preset 加载 ----------

    def _load_voice_preset(self, voice: str):
        """加载 voice preset .pt 文件（带缓存）"""
        import torch

        voice_file_prefix = VIBEVOICE_VOICES.get(voice.lower(), VIBEVOICE_VOICES["default"])
        voices_dir = self._resolve_voices_dir()
        voice_path = voices_dir / f"{voice_file_prefix}.pt"

        if not voice_path.exists():
            # 尝试模糊匹配
            matches = list(voices_dir.glob(f"*{voice_file_prefix}*.pt"))
            if matches:
                voice_path = matches[0]
            else:
                raise FileNotFoundError(f"Voice preset 未找到: {voice_path}")

        cache_key = str(voice_path)
        if cache_key in self._voice_cache:
            return self._voice_cache[cache_key]

        device = self.config.get("device", "cuda")
        target_device = device if device in ("cuda", "cpu") else "cpu"
        preset = torch.load(voice_path, map_location=target_device, weights_only=False)
        self._voice_cache[cache_key] = preset
        return preset

    # ---------- 合成 ----------

    def synthesize(
        self,
        text: str,
        voice: Optional[str] = None,
        speed: float = 1.0,
    ) -> TTSResult:
        if not self.is_available():
            raise RuntimeError(f"VibeVoice 不可用: {self._error}")

        import numpy as np
        import soundfile as sf
        import torch

        voice_name = voice or self.config.get("voice", "alice")
        max_length = self.config.get("max_text_length", 500)
        if len(text) > max_length:
            text = text[:max_length]

        # 清理文本里的 unicode 引号（弯引号 → 直引号），照官方示例做法
        text = (
            text
            .replace("\u2018", "'").replace("\u2019", "'")
            .replace("\u201c", '"').replace("\u201d", '"')
        )

        t0 = time.time()
        with self._gen_lock:
            try:
                preset = self._load_voice_preset(voice_name)

                inputs = self._processor.process_input_with_cached_prompt(
                    text=text,
                    cached_prompt=preset,
                    padding=True,
                    return_tensors="pt",
                    return_attention_mask=True,
                )

                device = self.config.get("device", "cuda")
                target_device = device if device in ("cuda", "cpu") else "cpu"
                for k, v in inputs.items():
                    if torch.is_tensor(v):
                        inputs[k] = v.to(target_device)

                outputs = self._model.generate(
                    **inputs,
                    max_new_tokens=None,
                    cfg_scale=1.5,
                    tokenizer=self._processor.tokenizer,
                    generation_config={"do_sample": False},
                    verbose=False,
                    all_prefilled_outputs=copy.deepcopy(preset),
                )

                if not outputs.speech_outputs or outputs.speech_outputs[0] is None:
                    raise RuntimeError("VibeVoice 未生成有效音频")

                audio = outputs.speech_outputs[0]
                if isinstance(audio, torch.Tensor):
                    audio = audio.detach().cpu().float().numpy()
                if audio.ndim > 1:
                    audio = audio.squeeze()

                # 调速（简单重采样）
                if speed != 1.0 and 0.5 < speed < 2.0:
                    from scipy.signal import resample
                    new_len = int(len(audio) / speed)
                    audio = resample(audio, new_len)

                # 归一化
                peak = float(np.max(np.abs(audio))) if audio.size else 0.0
                if peak > 0:
                    audio = audio / peak * 0.9

                # 编码 WAV (24kHz per 官方)
                sample_rate = 24000
                buf = io.BytesIO()
                sf.write(buf, audio, sample_rate, format="WAV", subtype="PCM_16")
                buf.seek(0)
                audio_bytes = buf.read()

            except Exception as e:
                try:
                    torch.cuda.empty_cache()
                except Exception:
                    pass
                raise RuntimeError(f"VibeVoice 生成失败: {e}")

        return TTSResult(
            audio_bytes=audio_bytes,
            mime_type="audio/wav",
            duration_ms=int((time.time() - t0) * 1000),
            engine=self.name,
            voice=voice_name,
            text_length=len(text),
        )

    def warmup(self) -> None:
        """预热：触发模型加载"""
        self._load_model()
