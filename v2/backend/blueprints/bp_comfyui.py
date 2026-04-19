"""
ComfyUI 图片生成路由 — /gen_image, /gen_image_status, /comfyui_image
"""
from flask import Blueprint, request, jsonify, Response
from services import comfyui_client

bp_comfyui = Blueprint("comfyui", __name__)


@bp_comfyui.route("/gen_image", methods=["POST"])
def gen_image():
    """调用 ComfyUI Flux2-Klein 生成手绘线稿（异步队列，返回 prompt_id）"""
    data = request.json or {}
    prompt = data.get("prompt", "")
    if not prompt:
        return jsonify({"error": "缺少 prompt"}), 400

    workflow = comfyui_client.build_flux2_workflow(prompt)
    try:
        prompt_id = comfyui_client.queue_prompt(workflow)
        if not prompt_id:
            return jsonify({"error": "队列失败"}), 500
        return jsonify({"prompt_id": prompt_id, "model": "flux-2-klein-4b"})
    except Exception as e:
        return jsonify({"error": f"ComfyUI 错误: {e}"}), 500


@bp_comfyui.route("/gen_image_status/<prompt_id>")
def gen_image_status(prompt_id):
    """轮询 ComfyUI 图片生成状态"""
    return jsonify(comfyui_client.check_status(prompt_id))


@bp_comfyui.route("/comfyui_image")
def serve_comfyui_image():
    """代理 ComfyUI 输出图片"""
    filename = request.args.get("filename", "")
    subfolder = request.args.get("subfolder", "")
    if not filename:
        return jsonify({"error": "缺少 filename"}), 400
    try:
        image_data, content_type = comfyui_client.fetch_image(filename, subfolder)
        return Response(image_data, mimetype=content_type)
    except Exception as e:
        return jsonify({"error": str(e)}), 500
