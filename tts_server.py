"""
TTS 语音合成服务
- 端口 8097
- 主引擎：Qwen3-TTS-12Hz-0.6B-CustomVoice（本地 GPU）
- 降级引擎：edge-tts（微软免费 TTS，无需 GPU）
- GPU 协调：生成前检查 ComfyUI 队列，避免同时占用显存
"""
import io
import json
import time
import asyncio
import threading
import urllib.request
import numpy as np
import soundfile as sf
import torch
from flask import Flask, request, jsonify, Response
from flask_cors import CORS

app = Flask(__name__)
CORS(app)

COMFYUI_URL = "http://localhost:8188"
MODEL_ID = "Qwen/Qwen3-TTS-12Hz-0.6B-CustomVoice"

# ===== Qwen3-TTS 模型（懒加载）=====
_model = None
_model_lock = threading.Lock()
_gpu_lock = threading.Lock()

# CustomVoice 内置音色
QWEN_VOICES = {
    "vivian": "Vivian",       # 女声，明亮
    "serena": "Serena",       # 女声，温柔
    "uncle_fu": "Uncle_Fu",   # 男声，低沉醇厚
    "dylan": "Dylan",         # 男声，北京清晰
    "eric": "Eric",           # 男声，成都活泼
    "ryan": "Ryan",           # 男声，英文动感
    "aiden": "Aiden",         # 男声，英文阳光
}
DEFAULT_QWEN_VOICE = "Vivian"

# edge-tts 降级音色
EDGE_VOICES = {
    "xiaoxiao": "zh-CN-XiaoxiaoNeural",
    "xiaoyi": "zh-CN-XiaoyiNeural",
    "yunjian": "zh-CN-YunjianNeural",
    "yunxi": "zh-CN-YunxiNeural",
}


def _comfyui_busy():
    """检查 ComfyUI 是否正在生成"""
    try:
        req = urllib.request.Request(f"{COMFYUI_URL}/queue")
        resp = urllib.request.urlopen(req, timeout=2)
        data = json.loads(resp.read().decode("utf-8"))
        return len(data.get("queue_running", [])) > 0
    except Exception:
        return False


def _wait_comfyui():
    """等待 ComfyUI 空闲"""
    waited = 0
    while _comfyui_busy() and waited < 60:
        time.sleep(2)
        waited += 2
    if waited > 0:
        print(f"[TTS] 等待 ComfyUI 空闲 {waited}s")


def _load_model():
    """懒加载 Qwen3-TTS CustomVoice 模型"""
    global _model
    if _model is not None:
        return True

    with _model_lock:
        if _model is not None:
            return True
        print(f"[TTS] 加载模型 {MODEL_ID}...")
        t0 = time.time()
        try:
            from qwen_tts import Qwen3TTSModel
            _model = Qwen3TTSModel.from_pretrained(
                MODEL_ID,
                device_map="cuda:0",
                dtype=torch.bfloat16,
            )
            print(f"[TTS] 模型加载完成 ({time.time()-t0:.1f}s)")
            return True
        except Exception as e:
            print(f"[TTS] Qwen3-TTS 加载失败: {e}")
            _model = None
            return False


def _resolve_voice(name):
    """解析音色名 → Qwen voice name"""
    if not name:
        return DEFAULT_QWEN_VOICE
    # 直接匹配
    if name in QWEN_VOICES.values():
        return name
    # 小写映射
    return QWEN_VOICES.get(name.lower(), DEFAULT_QWEN_VOICE)


def _generate_qwen(text, voice="Vivian", speed=1.0):
    """用 Qwen3-TTS 生成语音，返回 WAV 字节"""
    if not _load_model():
        raise RuntimeError("Qwen3-TTS 模型未加载")

    _wait_comfyui()

    with _gpu_lock:
        try:
            speaker = _resolve_voice(voice)
            wavs, sr = _model.generate_custom_voice(
                text=text,
                speaker=speaker,
                language="Auto",
            )
            audio = wavs[0]
            if isinstance(audio, torch.Tensor):
                audio = audio.cpu().float().numpy()
            if audio.ndim > 1:
                audio = audio.squeeze()

            # 调整语速
            if speed != 1.0 and 0.5 < speed < 2.0:
                from scipy.signal import resample
                new_len = int(len(audio) / speed)
                audio = resample(audio, new_len)

            # 归一化
            peak = np.max(np.abs(audio))
            if peak > 0:
                audio = audio / peak * 0.9

            # 编码为 WAV
            buf = io.BytesIO()
            sf.write(buf, audio, sr, format="WAV", subtype="PCM_16")
            buf.seek(0)
            return buf.read(), "audio/wav"

        except Exception as e:
            # 释放显存
            torch.cuda.empty_cache()
            raise e


# ===== edge-tts 降级 =====
_edge_loop = None

def _ensure_edge_loop():
    global _edge_loop
    if _edge_loop and _edge_loop.is_running():
        return
    _edge_loop = asyncio.new_event_loop()
    threading.Thread(target=_edge_loop.run_forever, daemon=True).start()


async def _edge_tts_async(text, voice_id, rate):
    import edge_tts
    communicate = edge_tts.Communicate(text, voice_id, rate=rate)
    buf = io.BytesIO()
    async for chunk in communicate.stream():
        if chunk["type"] == "audio":
            buf.write(chunk["data"])
    buf.seek(0)
    return buf.read()


def _generate_edge(text, voice="xiaoxiao", speed=1.0):
    """用 edge-tts 降级生成"""
    _ensure_edge_loop()
    voice_id = EDGE_VOICES.get(voice, "zh-CN-XiaoxiaoNeural")
    rate_pct = int((speed - 1.0) * 100)
    rate = f"+{rate_pct}%" if rate_pct >= 0 else f"{rate_pct}%"
    future = asyncio.run_coroutine_threadsafe(
        _edge_tts_async(text, voice_id, rate), _edge_loop
    )
    return future.result(timeout=30), "audio/mpeg"


# ===== API =====
# 当前引擎：edge（默认，快）或 qwen（高质量但慢）
_current_engine = "edge"


@app.route("/tts", methods=["POST"])
def tts():
    """文字转语音 API"""
    data = request.json or {}
    text = data.get("text", "").strip()
    voice = data.get("voice", "Vivian")
    speed = float(data.get("speed", 1.0))
    engine = data.get("engine", _current_engine)  # 可指定引擎

    if not text:
        return jsonify({"error": "缺少文本"}), 400
    if len(text) > 500:
        text = text[:500]

    print(f"[TTS] [{engine}] {text[:50]}... (voice={voice})")
    t0 = time.time()

    try:
        if engine == "qwen":
            try:
                audio_data, mime = _generate_qwen(text, voice, speed)
            except Exception as e:
                print(f"[TTS] Qwen 失败，降级到 edge-tts: {e}")
                audio_data, mime = _generate_edge(text, "xiaoxiao", speed)
        else:
            audio_data, mime = _generate_edge(text, voice, speed)

        if not audio_data or len(audio_data) < 100:
            return jsonify({"error": "生成音频为空"}), 500

        print(f"[TTS] 完成 ({time.time()-t0:.1f}s, {len(audio_data)} bytes)")
        return Response(audio_data, mimetype=mime)

    except Exception as e:
        print(f"[TTS] 失败: {e}")
        return jsonify({"error": str(e)}), 500


@app.route("/tts/engine", methods=["POST"])
def set_engine():
    """切换 TTS 引擎"""
    global _current_engine
    data = request.json or {}
    engine = data.get("engine", "qwen")
    if engine not in ("qwen", "edge"):
        return jsonify({"error": "engine 必须是 qwen 或 edge"}), 400
    _current_engine = engine
    return jsonify({"ok": True, "engine": _current_engine})


@app.route("/voices")
def list_voices():
    return jsonify({
        "qwen": QWEN_VOICES,
        "edge": EDGE_VOICES,
        "current_engine": _current_engine,
    })


@app.route("/health")
def health():
    return jsonify({
        "status": "ok",
        "engine": _current_engine,
        "qwen_loaded": _model is not None,
        "gpu_available": torch.cuda.is_available(),
        "voices_qwen": list(QWEN_VOICES.keys()),
        "voices_edge": list(EDGE_VOICES.keys()),
    })


if __name__ == "__main__":
    print("TTS 服务启动: http://localhost:8097")
    print(f"主引擎: Qwen3-TTS CustomVoice ({MODEL_ID})")
    print(f"降级引擎: edge-tts")
    print(f"GPU: {'可用' if torch.cuda.is_available() else '不可用'}")
    print(f"音色(Qwen): {', '.join(QWEN_VOICES.keys())}")
    print(f"音色(Edge): {', '.join(EDGE_VOICES.keys())}")
    app.run(host="0.0.0.0", port=8097, threaded=True)
