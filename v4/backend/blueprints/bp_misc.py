"""
杂项路由 — /health, /speak (TTS 代理), /filter_sensitive
"""
import json
import re
import urllib.request
from flask import Blueprint, request, jsonify, Response

from services.llm_client import MODEL
from services.prompts import SENSITIVE_PATTERNS
from services import comfyui_client

bp_misc = Blueprint("misc", __name__)

TTS_URL = "http://localhost:8197"


@bp_misc.route("/health")
def health():
    """健康检查"""
    result = {"status": "ok", "model": MODEL, "comfyui": False}
    # 检查 Ollama
    try:
        req = urllib.request.Request("http://localhost:11434/api/tags")
        urllib.request.urlopen(req, timeout=5)
    except Exception:
        return jsonify({"status": "error", "message": "ollama 未启动"}), 503
    # 检查 ComfyUI
    result["comfyui"] = comfyui_client.is_available()
    # 检查 TTS
    try:
        req = urllib.request.Request(f"{TTS_URL}/health")
        resp = urllib.request.urlopen(req, timeout=3)
        tts_data = json.loads(resp.read().decode("utf-8"))
        result["tts"] = tts_data.get("status") == "ok"
    except Exception:
        result["tts"] = False
    return jsonify(result)


@bp_misc.route("/speak", methods=["POST"])
def speak():
    """TTS 代理：转发到 TTS 服务"""
    data = request.json or {}
    text = data.get("text", "").strip()
    voice = data.get("voice", "Chelsie")
    speed = float(data.get("speed", 1.0))

    if not text:
        return jsonify({"error": "缺少文本"}), 400

    try:
        payload = json.dumps({"text": text, "voice": voice, "speed": speed}).encode("utf-8")
        req = urllib.request.Request(
            f"{TTS_URL}/tts",
            data=payload,
            headers={"Content-Type": "application/json"},
        )
        resp = urllib.request.urlopen(req, timeout=120)
        audio_data = resp.read()
        content_type = resp.headers.get("Content-Type", "audio/wav")
        return Response(audio_data, mimetype=content_type)
    except Exception as e:
        return jsonify({"error": f"TTS 服务异常: {str(e)}"}), 500


@bp_misc.route("/filter_sensitive", methods=["POST"])
def filter_sensitive_api():
    """过滤导出内容中的敏感词"""
    data = request.json or {}
    text = data.get("text", "")
    for pat in SENSITIVE_PATTERNS:
        text = re.sub(pat, "", text, flags=re.IGNORECASE)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    return jsonify({"text": text})
