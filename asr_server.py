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
    """解析 WAV 字节为 torch tensor（16kHz mono）。

    2026-07 修复：torchaudio 2.10 起 load() 依赖 torchcodec（Windows 上
    ffmpeg essentials 构建无共享 DLL，torchcodec 装不上），导致接口 400。
    改为先用标准库 wave 解析 PCM WAV（客户端都发 16k/16bit），
    失败再回退 torchaudio.load（老环境仍兼容）。
    """
    import wave as _wave
    buf = io.BytesIO(data)
    try:
        with _wave.open(buf, "rb") as wf:
            sr = wf.getframerate()
            ch = wf.getnchannels()
            sw = wf.getsampwidth()
            frames = wf.readframes(wf.getnframes())
        if sw != 2:
            raise ValueError(f"仅支持 16bit PCM WAV，收到 sampwidth={sw}")
        arr = np.frombuffer(frames, dtype=np.int16).astype(np.float32) / 32768.0
        if ch > 1:
            arr = arr.reshape(-1, ch).mean(axis=1)
        waveform = torch.from_numpy(arr.copy()).unsqueeze(0)
    except Exception:
        # 非 PCM WAV（如浮点/压缩编码）→ 回退 torchaudio
        buf.seek(0)
        waveform, sr = torchaudio.load(buf)
        if waveform.shape[0] > 1:
            waveform = waveform.mean(dim=0, keepdim=True)
    if sr != 16000:
        waveform = torchaudio.functional.resample(waveform, sr, 16000)
    return waveform  # shape: (1, samples)


def save_wav_pcm16(path, waveform, sr=16000):
    """用标准库 wave 写 16bit PCM WAV（绕开 torchaudio.save 的 torchcodec 依赖）"""
    import wave as _wave
    arr = (waveform.squeeze(0).clamp(-1.0, 1.0).cpu().numpy() * 32767.0).astype(np.int16)
    with _wave.open(path, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(arr.tobytes())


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
    return send_from_directory(".", "asr_test.html")

@app.route("/full")
def full():
    return send_from_directory(".", "test_full.html")

@app.route("/teleprompter")
def teleprompter():
    return send_from_directory(".", "teleprompter.html")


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

    # 保存临时 WAV 供 ASR 使用（standard wave 写盘，避开 torchaudio.save 的 torchcodec 依赖）
    tmp_path = "temp_audio_direct.wav"
    save_wav_pcm16(tmp_path, waveform, 16000)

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
    return jsonify({
        "status": "ok",
        "model_loaded": model is not None,
        "vad_loaded": vad_model is not None,
    })


if __name__ == "__main__":
    load_vad()
    load_model()
    print("\n服务启动: http://localhost:8099")
    print("增强功能: Silero VAD + 直接 WAV 识别")
    print("打开浏览器访问上面的地址进行语音测试\n")
    app.run(host="0.0.0.0", port=8099, debug=False)
