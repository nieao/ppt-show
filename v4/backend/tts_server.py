"""
PPT Show V4 - TTS 服务
端口：由 config.yaml 决定（v4 默认 8197）

架构：
    Flask API → TTSRouter → [VibeVoice | Qwen3-TTS | edge-tts]

路由策略：
    - engine=auto (默认): 中文走 edge, 英文走 vibevoice
    - engine=vibevoice/qwen/edge: 明确指定
    - 任意引擎失败自动降级（vibevoice → qwen → edge）

V3 改进（相比 v2）:
    - 引擎抽象层（v2 是硬编码 if/else）
    - 统一配置中心（v2 配置散落在源码）
    - 默认 VibeVoice-Realtime-0.5B（v2 默认 edge-tts）
    - 智能语言路由
    - 三层降级
"""
from __future__ import annotations
import sys
from pathlib import Path

# 添加 v3 根目录到 sys.path（使 config/engines 可导入）
V3_ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(V3_ROOT))

import logging

from flask import Flask, request, jsonify, Response
from flask_cors import CORS

from config.config_loader import get_config_dict
from engines import build_from_config


# ---------- 日志配置 ----------
_cfg_dict = get_config_dict()
_log_cfg = _cfg_dict.get("logging", {})
logging.basicConfig(
    level=getattr(logging, _log_cfg.get("level", "INFO"), logging.INFO),
    format="%(asctime)s [%(name)s] %(levelname)s %(message)s",
)
logger = logging.getLogger("v3.tts.server")


# ---------- Flask app + Router ----------
app = Flask(__name__)
CORS(app)

# Router 通过唯一工厂入口构建，避免双初始化路径
_router = build_from_config(_cfg_dict.get("tts", {}))


@app.route("/tts", methods=["POST"])
@app.route("/speak", methods=["POST"])  # 兼容前端 store.js 的 API.TTS = '/speak'
def tts():
    """文字转语音 API

    请求体 JSON:
        text: str (必须)
        engine: "auto"|"vibevoice"|"qwen"|"edge" (可选)
        voice: str (可选)
        speed: float (可选，0.5-2.0)
    返回:
        音频字节 (audio/wav 或 audio/mpeg)
        响应头 X-TTS-Engine 指示实际使用的引擎
    """
    data = request.json or {}
    text = (data.get("text") or "").strip()
    engine = data.get("engine")  # None → 走 config 默认
    voice = data.get("voice")
    try:
        speed = float(data.get("speed", 1.0))
    except (TypeError, ValueError):
        speed = 1.0
    seed = data.get("seed")
    try:
        seed = int(seed) if seed is not None else None
    except (TypeError, ValueError):
        seed = None

    if not text:
        return jsonify({"error": "缺少文本字段 text"}), 400

    max_len = 500
    if len(text) > max_len:
        text = text[:max_len]

    try:
        result = _router.synthesize(text, engine=engine, voice=voice, speed=speed, seed=seed)
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    except RuntimeError as e:
        return jsonify({"error": str(e)}), 503
    except Exception as e:
        return jsonify({"error": f"内部错误: {e}"}), 500

    logger.info(
        "[%s] voice=%s len=%d time=%dms",
        result.engine, result.voice, result.text_length, result.duration_ms,
    )

    response = Response(result.audio_bytes, mimetype=result.mime_type)
    response.headers["X-TTS-Engine"] = result.engine
    response.headers["X-TTS-Voice"] = result.voice
    response.headers["X-TTS-Duration-Ms"] = str(result.duration_ms)
    return response


@app.route("/voices", methods=["GET"])
def list_voices():
    """列出所有引擎的可用音色"""
    return jsonify(_router.list_all_voices())


@app.route("/health", methods=["GET"])
def health():
    """引擎健康状态"""
    return jsonify(_router.health())


@app.route("/tts/engine", methods=["POST"])
def set_default_engine():
    """切换默认引擎（运行时）"""
    data = request.json or {}
    engine = data.get("engine", "auto")
    valid = ["auto", "vibevoice", "vibevoice_large", "qwen", "edge"]
    if engine not in valid:
        return jsonify({"error": f"engine 必须是 {valid} 之一"}), 400
    _router.default_engine = engine
    return jsonify({"ok": True, "default_engine": engine})


def main():
    port = _cfg_dict.get("ports", {}).get("tts", 8197)
    logger.info("=" * 60)
    logger.info("PPT Show V4 - TTS 服务")
    logger.info("=" * 60)
    logger.info("端口: %d", port)
    logger.info("默认引擎: %s", _router.default_engine)
    logger.info(
        "自动路由: 中文 -> %s, 英文 -> %s",
        _router.auto_route.get("chinese"),
        _router.auto_route.get("english"),
    )
    logger.info("已初始化引擎: %s", list(_router.engines.keys()))
    logger.info("=" * 60)
    app.run(host="0.0.0.0", port=port, threaded=True)


if __name__ == "__main__":
    main()
