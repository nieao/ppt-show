"""
图片生成路由 — 多引擎分发

engines:
  - comfyui (默认)  本地 ComfyUI Flux2-Klein
  - qwen            阿里云 DashScope qwen-image-2.0-pro
  - nanobanana2     Google Gemini 3.1 Flash Image (Nano Banana 2)

request body: { prompt, engine?, model? }
  response: { prompt_id, model }  (异步) 或 { image_url, model } (同步)
"""
import base64
import json
import os
import sys
import time
import urllib.request
import urllib.error
from pathlib import Path
from flask import Blueprint, request, jsonify, Response
from services import comfyui_client

# 加载 config providers
try:
    sys.path.insert(0, str(Path(__file__).parent.parent.parent))
    from config.config_loader import get_config_dict
    _CFG = (get_config_dict() or {}).get("providers", {}).get("image", {}) or {}
except Exception:
    _CFG = {}


bp_comfyui = Blueprint("comfyui", __name__)


def _expand_env(val):
    if isinstance(val, str) and val.startswith("${") and val.endswith("}"):
        return os.environ.get(val[2:-1], "")
    return val


# ===== 同步生成产物缓存（prompt_id → image_bytes）=====
_SYNC_IMAGES = {}


@bp_comfyui.route("/gen_image", methods=["POST"])
def gen_image():
    """生成图片，按 engine 参数分发

    响应统一字段：
      - { prompt_id, model, engine }  ComfyUI 异步
      - { prompt_id, image_url, model, engine }  云端同步（prompt_id 本地生成用于前端轮询兼容）
    """
    data = request.json or {}
    prompt = (data.get("prompt") or "").strip()
    engine = (data.get("engine") or "comfyui").lower()
    model = data.get("model")

    if not prompt:
        return jsonify({"error": "缺少 prompt"}), 400

    try:
        if engine in ("qwen", "qwen-cloud", "qwen-image"):
            return _gen_image_qwen(prompt, model)
        if engine in ("nanobanana2", "nano-banana-2", "gemini-image"):
            return _gen_image_nanobanana2(prompt, model)
        # 默认 comfyui
        return _gen_image_comfyui(prompt, model)
    except Exception as e:
        return jsonify({"error": f"{engine} 错误: {e}"}), 500


def _gen_image_comfyui(prompt, model=None):
    workflow = comfyui_client.build_flux2_workflow(prompt)
    prompt_id = comfyui_client.queue_prompt(workflow)
    if not prompt_id:
        return jsonify({"error": "ComfyUI 队列失败"}), 500
    return jsonify({"prompt_id": prompt_id, "model": model or "flux-2-klein-4b", "engine": "comfyui"})


def _gen_image_qwen(prompt, model=None):
    """阿里云 DashScope Qwen-Image 同步生成"""
    cfg = _CFG.get("qwen", {}) or {}
    api_key = _expand_env(cfg.get("api_key")) or os.environ.get("DASHSCOPE_API_KEY", "")
    if not api_key:
        raise RuntimeError("DASHSCOPE_API_KEY 未配置")
    m = model or cfg.get("default_model") or "qwen-image-plus-2026-01-09"
    endpoint = (cfg.get("base_url")
                or "https://dashscope.aliyuncs.com/api/v1/services/aigc/multimodal-generation/generation")

    payload = {
        "model": m,
        "input": {
            "messages": [{"role": "user", "content": [{"text": prompt}]}],
        },
        "parameters": {
            "negative_prompt": cfg.get("negative_prompt", ""),
            "size": cfg.get("size", "1024*1024"),
            "n": 1,
            "prompt_extend": False,
            "watermark": False,
        },
    }
    req = urllib.request.Request(
        endpoint,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json; charset=utf-8",
            "X-DashScope-Async": "enable",  # 走异步，拿 task_id
        },
    )
    resp = urllib.request.urlopen(req, timeout=60)
    result = json.loads(resp.read().decode("utf-8"))
    task_id = result.get("output", {}).get("task_id") or result.get("request_id")
    if not task_id:
        raise RuntimeError(f"Qwen 返回无 task_id: {result}")
    return jsonify({"prompt_id": f"qwen:{task_id}", "model": m, "engine": "qwen"})


def _gen_image_nanobanana2(prompt, model=None):
    """Google Gemini 3.1 Flash Image (Nano Banana 2) 同步生成"""
    cfg = _CFG.get("nanobanana2", {}) or {}
    api_key = _expand_env(cfg.get("api_key")) or os.environ.get("GEMINI_API_KEY", "")
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY 未配置")
    m = model or cfg.get("default_model") or "gemini-3.1-flash-image"
    endpoint = (cfg.get("base_url")
                or f"https://generativelanguage.googleapis.com/v1beta/models/{m}:generateContent")

    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"responseModalities": ["Image"]},
    }
    req = urllib.request.Request(
        f"{endpoint}?key={api_key}",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json; charset=utf-8"},
    )
    resp = urllib.request.urlopen(req, timeout=120)
    result = json.loads(resp.read().decode("utf-8"))

    # 提取 inline_data (base64 image)
    image_b64 = None
    for part in (result.get("candidates", [{}])[0].get("content", {}).get("parts") or []):
        if "inline_data" in part or "inlineData" in part:
            inline = part.get("inline_data") or part.get("inlineData")
            image_b64 = inline.get("data")
            break
    if not image_b64:
        raise RuntimeError(f"Nano Banana 返回无图片: {str(result)[:300]}")

    pid = f"nb2:{int(time.time() * 1000)}"
    _SYNC_IMAGES[pid] = base64.b64decode(image_b64)
    # 同步返回 prompt_id 供前端轮询一次即得图
    return jsonify({"prompt_id": pid, "model": m, "engine": "nanobanana2"})


@bp_comfyui.route("/gen_image_status/<prompt_id>")
def gen_image_status(prompt_id):
    """轮询图片生成状态，按 prompt_id 前缀判定引擎"""
    # Qwen 异步任务
    if prompt_id.startswith("qwen:"):
        task_id = prompt_id.split(":", 1)[1]
        return _check_qwen_status(task_id)
    # Nano Banana 同步（已经在 _SYNC_IMAGES 里）
    if prompt_id.startswith("nb2:"):
        if prompt_id in _SYNC_IMAGES:
            return jsonify({"status": "completed", "filename": prompt_id, "engine": "nanobanana2"})
        return jsonify({"status": "not_found"})
    # ComfyUI
    return jsonify(comfyui_client.check_status(prompt_id))


def _check_qwen_status(task_id):
    cfg = _CFG.get("qwen", {}) or {}
    api_key = _expand_env(cfg.get("api_key")) or os.environ.get("DASHSCOPE_API_KEY", "")
    url = f"https://dashscope.aliyuncs.com/api/v1/tasks/{task_id}"
    try:
        req = urllib.request.Request(url, headers={"Authorization": f"Bearer {api_key}"})
        resp = urllib.request.urlopen(req, timeout=30)
        d = json.loads(resp.read().decode("utf-8"))
        status = d.get("output", {}).get("task_status", "RUNNING").lower()
        if status == "succeeded":
            results = d.get("output", {}).get("results") or d.get("output", {}).get("choices", [{}])[0].get("message", {}).get("content", [])
            img_url = None
            for r in results:
                img_url = r.get("url") or r.get("image") or (r.get("image", {}) or {}).get("url")
                if img_url:
                    break
            if img_url:
                # 下载并缓存
                img_bytes = urllib.request.urlopen(img_url, timeout=30).read()
                pid = f"qwen:{task_id}"
                _SYNC_IMAGES[pid] = img_bytes
                return jsonify({"status": "completed", "filename": pid, "engine": "qwen"})
        if status in ("failed", "canceled"):
            return jsonify({"status": "failed", "error": d.get("output", {}).get("message", "")})
        return jsonify({"status": "running"})
    except Exception as e:
        return jsonify({"status": "error", "error": str(e)})


@bp_comfyui.route("/comfyui_image")
def serve_comfyui_image():
    """代理 ComfyUI 输出图片 + 同步引擎缓存图片"""
    filename = request.args.get("filename", "")
    subfolder = request.args.get("subfolder", "")
    if not filename:
        return jsonify({"error": "缺少 filename"}), 400

    # 云端引擎：从 _SYNC_IMAGES 缓存取
    if filename.startswith("qwen:") or filename.startswith("nb2:"):
        img_bytes = _SYNC_IMAGES.get(filename)
        if not img_bytes:
            return jsonify({"error": "图片不存在或已过期"}), 404
        return Response(img_bytes, mimetype="image/png")

    # ComfyUI 本地
    try:
        image_data, content_type = comfyui_client.fetch_image(filename, subfolder)
        return Response(image_data, mimetype=content_type)
    except Exception as e:
        return jsonify({"error": str(e)}), 500
