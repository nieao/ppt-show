"""
PPT Show V3 - optional ASR service.

The ASR stack is useful, but it depends on heavyweight local models and GPU/runtime
packages. Public users should be able to start the rest of PPT Show even when ASR is
not configured, so this service degrades cleanly and exposes health details instead
of crashing on import or startup.
"""
from __future__ import annotations

import io
import os
import subprocess
import tempfile
import time
from pathlib import Path

import numpy as np
from flask import Flask, request, jsonify
from flask_cors import CORS

try:
    import torch
except Exception as exc:  # pragma: no cover - depends on local runtime
    torch = None
    TORCH_IMPORT_ERROR = exc
else:
    TORCH_IMPORT_ERROR = None

try:
    import torchaudio
except Exception as exc:  # pragma: no cover - depends on local runtime
    torchaudio = None
    TORCHAUDIO_IMPORT_ERROR = exc
else:
    TORCHAUDIO_IMPORT_ERROR = None

app = Flask(__name__)
CORS(app)

model = None
model_error = None
vad_model = None
vad_error = None
get_speech_ts = None
hotwords = {}
_asr_engine = "qwen"
_vibevoice_asr = None


def _runtime_ready_for_qwen() -> tuple[bool, str]:
    if torch is None:
        return False, f"torch import failed: {TORCH_IMPORT_ERROR}"
    if torchaudio is None:
        return False, f"torchaudio import failed: {TORCHAUDIO_IMPORT_ERROR}"
    return True, "ok"


def load_model() -> bool:
    """Load Qwen3-ASR if available. Never raise during service startup."""
    global model, model_error
    if model is not None:
        return True

    ok, reason = _runtime_ready_for_qwen()
    if not ok:
        model_error = reason
        print(f"[ASR] Qwen ASR unavailable: {reason}")
        return False

    model_name = "Qwen/Qwen3-ASR-0.6B"
    print(f"[ASR] Loading {model_name}...")
    started = time.time()
    try:
        from qwen_asr import Qwen3ASRModel

        model = Qwen3ASRModel.from_pretrained(
            model_name,
            dtype=torch.float16,
            device_map="cuda:0" if torch.cuda.is_available() else "cpu",
        )
        model_error = None
        print(f"[ASR] Model loaded in {time.time() - started:.1f}s")
        return True
    except Exception as exc:  # pragma: no cover - model/runtime dependent
        model = None
        model_error = str(exc)
        print(f"[ASR] Qwen ASR load failed: {exc}")
        return False


def load_vad() -> bool:
    """Load Silero VAD if possible. Failure is non-fatal."""
    global vad_model, vad_error, get_speech_ts
    if vad_model is not None:
        return True
    if torch is None:
        vad_error = f"torch import failed: {TORCH_IMPORT_ERROR}"
        print(f"[ASR] VAD unavailable: {vad_error}")
        return False

    try:
        vad_model, utils = torch.hub.load(
            "snakers4/silero-vad",
            "silero_vad",
            trust_repo=True,
            force_reload=False,
        )
        get_speech_ts = utils[0]
        vad_error = None
        print("[ASR] Silero VAD loaded")
        return True
    except Exception as exc:  # pragma: no cover - network/runtime dependent
        vad_model = None
        get_speech_ts = None
        vad_error = str(exc)
        print(f"[ASR] Silero VAD load failed; continuing without VAD: {exc}")
        return False


def check_speech_vad(waveform, sr=16000):
    if vad_model is None or get_speech_ts is None:
        return True, 1.0
    try:
        wav = waveform[0] if waveform.dim() > 1 else waveform
        wav = wav.float().cpu()
        speech_ts = get_speech_ts(
            wav,
            vad_model,
            sampling_rate=sr,
            threshold=0.3,
            min_speech_duration_ms=250,
            min_silence_duration_ms=100,
        )
        if not speech_ts:
            return False, 0.0
        total_samples = len(wav)
        speech_samples = sum(ts["end"] - ts["start"] for ts in speech_ts)
        return True, speech_samples / total_samples if total_samples else 0.0
    except Exception as exc:
        print(f"[ASR] VAD check failed; allowing audio through: {exc}")
        return True, 1.0


def parse_wav_bytes(data):
    if torchaudio is None:
        raise RuntimeError(f"torchaudio is not available: {TORCHAUDIO_IMPORT_ERROR}")
    waveform, sr = torchaudio.load(io.BytesIO(data))
    if sr != 16000:
        waveform = torchaudio.functional.resample(waveform, sr, 16000)
    if waveform.shape[0] > 1:
        waveform = waveform.mean(dim=0, keepdim=True)
    return waveform


def run_asr(wav_path, context=""):
    if model is None and not load_model():
        raise RuntimeError(f"ASR model is not available: {model_error}")

    all_context = context + " " + " ".join(hotwords.values()) if hotwords else context
    result = model.transcribe(wav_path, context=all_context.strip())

    if isinstance(result, list):
        text = "".join([getattr(r, "text", str(r)) for r in result])
    elif hasattr(result, "text"):
        text = result.text
    else:
        text = str(result)

    for wrong, correct in hotwords.items():
        text = text.replace(wrong, correct)
    return text


@app.route("/")
def index():
    return jsonify({
        "service": "PPT Show V3 ASR Server",
        "status": "ok",
        "health": "/health",
        "frontend": "http://localhost:5173",
    })


@app.route("/full")
def full():
    return jsonify({"redirect": "http://localhost:5173"}), 302


@app.route("/teleprompter")
def teleprompter():
    return jsonify({"redirect": "http://localhost:5173"}), 302


@app.route("/transcribe_wav", methods=["POST"])
def transcribe_wav():
    audio_data = request.data
    if not audio_data or len(audio_data) < 44:
        return jsonify({"error": "未收到有效音频"}), 400

    try:
        waveform = parse_wav_bytes(audio_data)
    except Exception as exc:
        return jsonify({"error": f"WAV 解析失败: {exc}"}), 400

    duration_s = waveform.shape[1] / 16000
    if duration_s < 0.3:
        return jsonify({"text": "", "time_ms": 0, "vad": False, "reason": "too_short"})

    has_speech, speech_ratio = check_speech_vad(waveform)
    if not has_speech:
        return jsonify({"text": "", "time_ms": 0, "vad": False, "reason": "no_speech"})

    if torchaudio is None:
        return jsonify({"error": f"torchaudio is not available: {TORCHAUDIO_IMPORT_ERROR}"}), 503

    context = request.args.get("context", "")
    started = time.time()
    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
        tmp_path = tmp.name
    try:
        torchaudio.save(tmp_path, waveform, 16000)
        text = run_asr(tmp_path, context)
        return jsonify({
            "text": text,
            "time_ms": round((time.time() - started) * 1000),
            "vad": True,
            "speech_ratio": round(speech_ratio, 2),
            "duration_s": round(duration_s, 2),
        })
    except Exception as exc:
        return jsonify({"error": str(exc)}), 503
    finally:
        try:
            os.remove(tmp_path)
        except OSError:
            pass


@app.route("/transcribe", methods=["POST"])
def transcribe():
    audio_file = request.files.get("audio")
    if not audio_file:
        return jsonify({"error": "未收到音频"}), 400

    with tempfile.NamedTemporaryFile(suffix=".webm", delete=False) as webm:
        tmp_webm = webm.name
    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as wav:
        tmp_wav = wav.name

    try:
        audio_file.save(tmp_webm)
        proc = subprocess.run(
            ["ffmpeg", "-y", "-i", tmp_webm, "-ar", "16000", "-ac", "1", tmp_wav],
            capture_output=True,
            timeout=15,
        )
        if proc.returncode != 0 or not Path(tmp_wav).exists():
            stderr = proc.stderr.decode("utf-8", errors="replace") if proc.stderr else ""
            return jsonify({"error": f"音频转换失败: {stderr[:500]}"}), 500

        text = run_asr(tmp_wav, request.form.get("context", ""))
        return jsonify({"text": text})
    except Exception as exc:
        return jsonify({"error": str(exc)}), 503
    finally:
        for path in (tmp_webm, tmp_wav):
            try:
                os.remove(path)
            except OSError:
                pass


@app.route("/hotwords", methods=["GET", "POST", "DELETE"])
def manage_hotwords():
    global hotwords
    if request.method == "GET":
        return jsonify(hotwords)
    if request.method == "POST":
        data = request.json or {}
        if "words" in data:
            for word in data["words"]:
                hotwords[word] = word
        else:
            hotwords.update(data)
        return jsonify({"status": "ok", "hotwords": hotwords})
    hotwords = {}
    return jsonify({"status": "ok", "hotwords": hotwords})


@app.route("/health")
def health():
    vv_status = None
    if _vibevoice_asr:
        vv_status = _vibevoice_asr.health()
    return jsonify({
        "status": "ok",
        "asr_engine": _asr_engine,
        "qwen_loaded": model is not None,
        "qwen_error": model_error,
        "vad_loaded": vad_model is not None,
        "vad_error": vad_error,
        "torch_available": torch is not None,
        "torchaudio_available": torchaudio is not None,
        "vibevoice_asr": vv_status,
    })


def _get_vibevoice_asr():
    global _vibevoice_asr
    if _vibevoice_asr is not None:
        return _vibevoice_asr
    try:
        import sys
        sys.path.insert(0, str(Path(__file__).parent))
        from engines.vibevoice_asr_engine import VibeVoiceASREngine

        sys.path.insert(0, str(Path(__file__).parent.parent))
        from config.config_loader import get_config_dict

        cfg = get_config_dict().get("asr", {}).get("vibevoice", {})
        _vibevoice_asr = VibeVoiceASREngine(cfg)
        return _vibevoice_asr
    except Exception as exc:
        print(f"[ASR] VibeVoice-ASR init failed: {exc}")
        return None


@app.route("/asr/engine", methods=["POST"])
def set_asr_engine():
    global _asr_engine
    data = request.json or {}
    engine = data.get("engine", "qwen")
    if engine not in ("qwen", "vibevoice"):
        return jsonify({"error": "engine 必须是 qwen 或 vibevoice"}), 400

    if engine == "qwen" and model is None and not load_model():
        return jsonify({"error": "Qwen ASR 不可用", "detail": model_error}), 503

    if engine == "vibevoice":
        vv = _get_vibevoice_asr()
        if not vv or not vv.is_available():
            return jsonify({
                "error": "VibeVoice-ASR 不可用",
                "detail": vv.last_error() if vv else "初始化失败",
            }), 503

    _asr_engine = engine
    return jsonify({"ok": True, "asr_engine": _asr_engine})


@app.route("/asr/engines")
def list_asr_engines():
    vv = _get_vibevoice_asr()
    return jsonify({
        "current": _asr_engine,
        "engines": {
            "qwen": {"available": model is not None, "model": "Qwen3-ASR-0.6B", "error": model_error},
            "vibevoice": {
                "available": vv.is_available() if vv else False,
                "model": "VibeVoice-ASR-7B",
                "error": vv.last_error() if vv else "未初始化",
            },
        },
    })


if __name__ == "__main__":
    load_vad()
    load_model()
    print("\nPPT Show V3 ASR 服务启动: http://localhost:8099")
    print(f"ASR 引擎: {_asr_engine} (可通过 POST /asr/engine 切换)")
    print("如果 qwen_loaded=false，请先安装模型依赖或继续只使用讲解/朗读主链路。\n")
    app.run(host="0.0.0.0", port=8099, debug=False)
