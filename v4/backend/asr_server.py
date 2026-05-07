"""
Qwen3-ASR 语音识别服务（增强版）
- Silero VAD 语音活动检测（借鉴 RealtimeSTT 双层 VAD）
- 支持直接接收 WAV（跳过 ffmpeg，借鉴百聆低延迟方案）
- 保留旧 webm 接口向后兼容
"""
import io
import os
import time
import struct
import subprocess
import torch
import torchaudio
import numpy as np
from flask import Flask, request, jsonify, send_from_directory
from flask_cors import CORS

app = Flask(__name__, static_folder=".", static_url_path="")
CORS(app)

# 全局模型实例
model = None
vad_model = None
get_speech_ts = None
# 热词表（专有名词纠正）
hotwords = {}  # {"语音可能识别成的词": "正确的词"}


def load_model():
    """加载 Qwen3-ASR 模型"""
    global model
    MODEL_NAME = "Qwen/Qwen3-ASR-0.6B"
    print(f"正在加载 {MODEL_NAME} 模型...")
    t0 = time.time()
    from qwen_asr import Qwen3ASRModel
    model = Qwen3ASRModel.from_pretrained(
        MODEL_NAME,
        dtype=torch.float16,
        device_map="cuda:0"
    )
    print(f"ASR 模型加载完成，耗时 {time.time()-t0:.1f}s")


def load_vad():
    """加载 Silero VAD 模型（借鉴 RealtimeSTT）"""
    global vad_model, get_speech_ts
    print("正在加载 Silero VAD...")
    t0 = time.time()
    try:
        vad_model, utils = torch.hub.load(
            'snakers4/silero-vad', 'silero_vad',
            trust_repo=True, force_reload=False
        )
        get_speech_ts = utils[0]  # get_speech_timestamps
        print(f"Silero VAD 加载完成，耗时 {time.time()-t0:.1f}s")
    except Exception as e:
        print(f"Silero VAD 加载失败（将使用纯 ASR 模式）: {e}")


def check_speech_vad(waveform, sr=16000):
    """用 Silero VAD 检测音频是否包含语音
    返回: (has_speech, speech_ratio)
    """
    if vad_model is None:
        return True, 1.0

    try:
        # Silero VAD 需要 CPU 上的 float32 tensor
        if waveform.dim() > 1:
            wav = waveform[0]
        else:
            wav = waveform
        wav = wav.float().cpu()

        speech_ts = get_speech_ts(
            wav, vad_model,
            sampling_rate=sr,
            threshold=0.3,          # 语音检测阈值（借鉴 RealtimeSTT 默认值）
            min_speech_duration_ms=250,
            min_silence_duration_ms=100,
        )

        if not speech_ts:
            return False, 0.0

        # 计算语音占比
        total_samples = len(wav)
        speech_samples = sum(ts['end'] - ts['start'] for ts in speech_ts)
        ratio = speech_samples / total_samples if total_samples > 0 else 0.0
        return True, ratio
    except Exception as e:
        print(f"VAD 检测异常: {e}")
        return True, 1.0  # 异常时不拦截


def parse_wav_bytes(data):
    """解析 WAV 字节为 torch tensor（16kHz mono）"""
    buf = io.BytesIO(data)
    waveform, sr = torchaudio.load(buf)
    if sr != 16000:
        waveform = torchaudio.functional.resample(waveform, sr, 16000)
    if waveform.shape[0] > 1:
        waveform = waveform.mean(dim=0, keepdim=True)
    return waveform  # shape: (1, samples)


def run_asr(wav_path, context=""):
    """运行 ASR 识别并应用热词"""
    all_context = context + " " + " ".join(hotwords.values()) if hotwords else context

    result = model.transcribe(wav_path, context=all_context.strip())

    if isinstance(result, list):
        text = "".join([getattr(r, "text", str(r)) for r in result])
    elif hasattr(result, "text"):
        text = result.text
    else:
        text = str(result)

    # 应用热词替换
    for wrong, correct in hotwords.items():
        text = text.replace(wrong, correct)

    return text


@app.route("/")
def index():
    return "ASR 服务运行中。前端已迁移到 v2/frontend/，请通过前端开发服务器访问", 200

@app.route("/full")
def full():
    return "前端已迁移到 v2/frontend/，请通过前端开发服务器访问", 302

@app.route("/teleprompter")
def teleprompter():
    return "前端已迁移到 v2/frontend/，请通过前端开发服务器访问", 302


@app.route("/transcribe_wav", methods=["POST"])
def transcribe_wav():
    """接收 WAV 音频直接识别（无需 ffmpeg）
    借鉴百聆的低延迟方案：前端直出 WAV，跳过格式转换
    """
    if model is None:
        return jsonify({"error": "模型未加载"}), 503

    audio_data = request.data
    if not audio_data or len(audio_data) < 44:
        return jsonify({"error": "未收到有效音频"}), 400

    try:
        waveform = parse_wav_bytes(audio_data)
    except Exception as e:
        return jsonify({"error": f"WAV 解析失败: {e}"}), 400

    # 音频太短（< 0.3s）直接跳过
    duration_s = waveform.shape[1] / 16000
    if duration_s < 0.3:
        return jsonify({"text": "", "time_ms": 0, "vad": False, "reason": "too_short"})

    # Silero VAD 检测（借鉴 RealtimeSTT 的双层验证）
    has_speech, speech_ratio = check_speech_vad(waveform)
    if not has_speech:
        return jsonify({"text": "", "time_ms": 0, "vad": False, "reason": "no_speech"})

    # 保存临时 WAV 供 ASR 使用
    tmp_path = "temp_audio_direct.wav"
    torchaudio.save(tmp_path, waveform, 16000)

    context = request.args.get("context", "")
    t0 = time.time()
    try:
        text = run_asr(tmp_path, context)
        elapsed = time.time() - t0
        return jsonify({
            "text": text,
            "time_ms": round(elapsed * 1000),
            "vad": True,
            "speech_ratio": round(speech_ratio, 2),
            "duration_s": round(duration_s, 2),
        })
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/transcribe", methods=["POST"])
def transcribe():
    """接收 webm 音频文件并识别（旧接口，向后兼容）"""
    if model is None:
        return jsonify({"error": "模型未加载"}), 503

    audio_file = request.files.get("audio")
    if not audio_file:
        return jsonify({"error": "未收到音频"}), 400

    tmp_webm = "temp_audio.webm"
    tmp_path = "temp_audio.wav"
    audio_file.save(tmp_webm)

    try:
        subprocess.run(
            ["ffmpeg", "-y", "-i", tmp_webm, "-ar", "16000", "-ac", "1", tmp_path],
            capture_output=True, timeout=10
        )
    except Exception as e:
        return jsonify({"error": f"音频转换失败: {e}"}), 500

    if not os.path.exists(tmp_path):
        return jsonify({"error": "音频转换失败"}), 500

    # VAD 检测
    try:
        waveform = torchaudio.load(tmp_path)[0]
        has_speech, _ = check_speech_vad(waveform)
        if not has_speech:
            return jsonify({"text": "", "time_ms": 0, "vad": False})
    except Exception:
        pass  # VAD 失败不阻断

    context = request.form.get("context", "")
    t0 = time.time()
    try:
        text = run_asr(tmp_path, context)
        elapsed = time.time() - t0
        return jsonify({
            "text": text,
            "time_ms": round(elapsed * 1000),
        })
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/hotwords", methods=["GET", "POST", "DELETE"])
def manage_hotwords():
    """热词管理：专有名词纠正"""
    global hotwords
    if request.method == "GET":
        return jsonify(hotwords)
    elif request.method == "POST":
        data = request.json or {}
        if "words" in data:
            for w in data["words"]:
                hotwords[w] = w
        else:
            hotwords.update(data)
        return jsonify({"status": "ok", "hotwords": hotwords})
    elif request.method == "DELETE":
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
        "vibevoice_asr": vv_status,
        "vad_loaded": vad_model is not None,
    })


# ===== ASR 引擎切换（V3 新增）=====
_asr_engine = "qwen"  # 默认引擎
_vibevoice_asr = None  # 懒加载


def _get_vibevoice_asr():
    """懒加载 VibeVoice-ASR 引擎"""
    global _vibevoice_asr
    if _vibevoice_asr is not None:
        return _vibevoice_asr
    try:
        import sys
        from pathlib import Path
        sys.path.insert(0, str(Path(__file__).parent))
        from engines.vibevoice_asr_engine import VibeVoiceASREngine
        # 读取配置
        sys.path.insert(0, str(Path(__file__).parent.parent))
        from config.config_loader import get_config_dict
        cfg = get_config_dict().get("asr", {}).get("vibevoice", {})
        _vibevoice_asr = VibeVoiceASREngine(cfg)
        return _vibevoice_asr
    except Exception as e:
        print(f"[ASR] VibeVoice-ASR 初始化失败: {e}")
        return None


@app.route("/asr/engine", methods=["POST"])
def set_asr_engine():
    """切换 ASR 引擎（运行时）

    POST /asr/engine {"engine": "qwen" | "vibevoice"}
    """
    global _asr_engine
    data = request.json or {}
    engine = data.get("engine", "qwen")
    if engine not in ("qwen", "vibevoice"):
        return jsonify({"error": "engine 必须是 qwen 或 vibevoice"}), 400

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
    """列出可用 ASR 引擎"""
    vv = _get_vibevoice_asr()
    return jsonify({
        "current": _asr_engine,
        "engines": {
            "qwen": {"available": model is not None, "model": "Qwen3-ASR-0.6B"},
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
    print("\n服务启动: http://localhost:8199")
    print(f"ASR 引擎: {_asr_engine} (可通过 POST /asr/engine 切换)")
    print("支持引擎: qwen (Qwen3-ASR-0.6B) | vibevoice (VibeVoice-ASR-7B)")
    print("增强功能: Silero VAD + 直接 WAV 识别\n")
    app.run(host="0.0.0.0", port=8199, debug=False)
