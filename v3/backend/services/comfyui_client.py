"""
ComfyUI 客户端 — 工作流构建、队列提交、状态轮询、图片代理
"""
import json
import random
import urllib.request
import urllib.parse

COMFYUI_URL = "http://localhost:8188"


def build_flux2_workflow(prompt_text, seed=None):
    """构建 Flux2-Klein ComfyUI 工作流 JSON"""
    if seed is None:
        seed = random.randint(1, 2**48)

    full_prompt = (
        f"hand-drawn white chalk illustration on pure black background, "
        f"figurative narrative scene with a clear human subject, "
        f"loose sketchy white pencil strokes on blackboard, "
        f"{prompt_text}, "
        f"expressive character with recognizable pose and emotion, full figure or portrait, "
        f"detailed linework that tells a story, scene composition with foreground subject, "
        f"monochrome white on black only, no color, no gray, no gradient, "
        f"NOT abstract, NOT geometric shapes, NOT circles or squares, NOT minimal symbols, NOT logo style, "
        f"absolutely no text no words no letters no characters no numbers no typography"
    )

    return {
        "9": {
            "inputs": {"filename_prefix": "speech_meme", "images": ["75:65", 0]},
            "class_type": "SaveImage",
            "_meta": {"title": "保存图像"}
        },
        "76": {
            "inputs": {"value": full_prompt},
            "class_type": "PrimitiveStringMultiline",
            "_meta": {"title": "Prompt"}
        },
        "75:61": {
            "inputs": {"sampler_name": "euler"},
            "class_type": "KSamplerSelect",
            "_meta": {"title": "K采样器选择"}
        },
        "75:62": {
            "inputs": {"steps": 12, "width": ["75:68", 0], "height": ["75:69", 0]},
            "class_type": "Flux2Scheduler",
            "_meta": {"title": "Flux2调度器"}
        },
        "75:63": {
            "inputs": {
                "cfg": 5,
                "model": ["75:70", 0],
                "positive": ["75:74", 0],
                "negative": ["75:67", 0]
            },
            "class_type": "CFGGuider",
            "_meta": {"title": "CFG引导器"}
        },
        "75:64": {
            "inputs": {
                "noise": ["75:73", 0], "guider": ["75:63", 0],
                "sampler": ["75:61", 0], "sigmas": ["75:62", 0],
                "latent_image": ["75:66", 0]
            },
            "class_type": "SamplerCustomAdvanced",
            "_meta": {"title": "自定义采样器（高级）"}
        },
        "75:65": {
            "inputs": {"samples": ["75:64", 0], "vae": ["75:72", 0]},
            "class_type": "VAEDecode",
            "_meta": {"title": "VAE解码"}
        },
        "75:66": {
            "inputs": {"width": ["75:68", 0], "height": ["75:69", 0], "batch_size": 1},
            "class_type": "EmptyFlux2LatentImage",
            "_meta": {"title": "空Latent图像（Flux2）"}
        },
        "75:67": {
            "inputs": {"text": "", "clip": ["75:71", 0]},
            "class_type": "CLIPTextEncode",
            "_meta": {"title": "CLIP Text Encode (Negative Prompt)"}
        },
        "75:68": {
            "inputs": {"value": 512},
            "class_type": "PrimitiveInt",
            "_meta": {"title": "Width"}
        },
        "75:69": {
            "inputs": {"value": 512},
            "class_type": "PrimitiveInt",
            "_meta": {"title": "Height"}
        },
        "75:73": {
            "inputs": {"noise_seed": seed},
            "class_type": "RandomNoise",
            "_meta": {"title": "随机噪波"}
        },
        "75:70": {
            "inputs": {"unet_name": "flux-2-klein-4b.safetensors", "weight_dtype": "default"},
            "class_type": "UNETLoader",
            "_meta": {"title": "UNet加载器"}
        },
        "75:71": {
            "inputs": {"clip_name": "qwen_3_4b.safetensors", "type": "flux2", "device": "default"},
            "class_type": "CLIPLoader",
            "_meta": {"title": "加载CLIP"}
        },
        "75:72": {
            "inputs": {"vae_name": "flux2-vae.safetensors"},
            "class_type": "VAELoader",
            "_meta": {"title": "加载VAE"}
        },
        "75:74": {
            "inputs": {"text": ["76", 0], "clip": ["75:71", 0]},
            "class_type": "CLIPTextEncode",
            "_meta": {"title": "CLIP Text Encode (Positive Prompt)"}
        }
    }


def queue_prompt(workflow):
    """提交工作流到 ComfyUI 队列，返回 prompt_id"""
    queue_data = json.dumps({"prompt": workflow}).encode("utf-8")
    req = urllib.request.Request(
        f"{COMFYUI_URL}/prompt", data=queue_data,
        headers={"Content-Type": "application/json"}
    )
    resp = urllib.request.urlopen(req, timeout=10)
    result = json.loads(resp.read().decode("utf-8"))
    return result.get("prompt_id")


def check_status(prompt_id):
    """轮询生成状态，返回 dict: {status, image_url?}"""
    try:
        req = urllib.request.Request(f"{COMFYUI_URL}/history/{prompt_id}")
        resp = urllib.request.urlopen(req, timeout=5)
        history = json.loads(resp.read().decode("utf-8"))
        if prompt_id in history:
            outputs = history[prompt_id].get("outputs", {})
            for node_output in outputs.values():
                images = node_output.get("images", [])
                if images:
                    img = images[0]
                    filename = img["filename"]
                    subfolder = img.get("subfolder", "")
                    return {
                        "status": "done",
                        "image_url": f"/comfyui_image?filename={urllib.parse.quote(filename)}&subfolder={urllib.parse.quote(subfolder)}",
                    }
            return {"status": "error", "detail": "无输出图片"}
        return {"status": "pending"}
    except Exception as e:
        return {"status": "error", "detail": str(e)}


def fetch_image(filename, subfolder=""):
    """从 ComfyUI 获取图片数据，返回 (bytes, content_type)"""
    params = urllib.parse.urlencode({
        "filename": filename, "subfolder": subfolder, "type": "output"
    })
    req = urllib.request.Request(f"{COMFYUI_URL}/view?{params}")
    resp = urllib.request.urlopen(req, timeout=10)
    return resp.read(), resp.headers.get("Content-Type", "image/png")


def is_busy():
    """检查 ComfyUI 是否正在生成"""
    try:
        req = urllib.request.Request(f"{COMFYUI_URL}/queue")
        resp = urllib.request.urlopen(req, timeout=2)
        data = json.loads(resp.read().decode("utf-8"))
        return len(data.get("queue_running", [])) > 0
    except Exception:
        return False


def is_available():
    """检查 ComfyUI 是否可用"""
    try:
        req = urllib.request.Request(f"{COMFYUI_URL}/system_stats")
        urllib.request.urlopen(req, timeout=3)
        return True
    except Exception:
        return False
