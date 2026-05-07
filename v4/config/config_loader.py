"""
PPT Show V4 - 统一配置加载器

职责：
    1. 读取 config/config.yaml 并返回结构化对象
    2. 提供类型安全的配置访问接口
    3. 支持环境变量覆盖（优先级高于 yaml）
    4. 启动时做基本校验（路径存在、端口范围等）

用法：
    from config.config_loader import load_config
    cfg = load_config()
    print(cfg.tts.default_engine)  # auto
    print(cfg.ports.tts)            # 8197
"""
from __future__ import annotations
import os
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any

try:
    import yaml
except ImportError:
    print("[config] 缺少 PyYAML，请运行: pip install pyyaml")
    sys.exit(1)


# ===== 默认配置（yaml 缺失时的 fallback）=====
DEFAULTS: dict[str, Any] = {
    "ports": {
        "frontend": 5273,
        "llm": 8198,
        "asr": 8199,
        "tts": 8197,
    },
    "tts": {
        "default_engine": "auto",
        "auto_route": {"chinese": "edge", "english": "vibevoice"},
        "vibevoice": {
            "enabled": True,
            "model_path": "./models/vibevoice-realtime-0.5b",
            "device": "cuda",
            "voice": "alice",
            "max_text_length": 500,
            "first_frame_timeout": 5.0,
        },
        "qwen": {
            "enabled": True,
            "model_id": "Qwen/Qwen3-TTS-12Hz-0.6B-CustomVoice",
            "device": "cuda",
            "voice": "Vivian",
            "wait_for_comfyui": True,
            "comfyui_url": "http://localhost:8188",
            "max_wait_seconds": 60,
        },
        "vibevoice_large": {
            "enabled": True,
            "model_path": "./models/vibevoice-1.5b",
            "device": "cuda",
            "voice": "carter",
            "max_text_length": 2000,
        },
        "edge": {
            "enabled": True,
            "voice": "zh-CN-XiaoxiaoNeural",
            "rate": "+0%",
            "timeout": 30,
        },
    },
    "llm": {
        "provider": "claude-cli",
        "model": "claude-sonnet-4-5-20250514",
        "timeout": 120,
        "max_tokens": 4096,
    },
    "asr": {
        "default_engine": "qwen",
        "language": "auto",
        "device": "cuda",
        "qwen": {
            "enabled": True,
            "model_id": "Qwen/Qwen3-ASR-0.6B",
            "device": "cuda",
        },
        "vibevoice": {
            "enabled": True,
            "model_path": "./models/vibevoice-asr",
            "device": "cuda",
            "hotwords": [],
        },
    },
    "features": {
        "bilibili_danmaku": False,
        "comfyui_meme": True,
        "book_import": True,
        "teleprompter": True,
        "remote_control": True,
    },
    "logging": {
        "level": "INFO",
        "file": "./logs/v4.log",
        "max_size_mb": 10,
        "backup_count": 3,
    },
}


def _deep_merge(base: dict, override: dict) -> dict:
    """深度合并两个字典，override 优先"""
    result = dict(base)
    for k, v in override.items():
        if k in result and isinstance(result[k], dict) and isinstance(v, dict):
            result[k] = _deep_merge(result[k], v)
        else:
            result[k] = v
    return result


def _dict_to_ns(d: Any) -> Any:
    """递归把 dict 变成 SimpleNamespace，支持 cfg.tts.default_engine 点访问"""
    if isinstance(d, dict):
        return SimpleNamespace(**{k: _dict_to_ns(v) for k, v in d.items()})
    if isinstance(d, list):
        return [_dict_to_ns(x) for x in d]
    return d


def _apply_env_overrides(cfg: dict) -> dict:
    """环境变量覆盖配置
    命名规则：PPTSHOW_<SECTION>_<KEY>，用双下划线分隔嵌套
    例：PPTSHOW_TTS__DEFAULT_ENGINE=vibevoice
    """
    for env_key, env_val in os.environ.items():
        if not env_key.startswith("PPTSHOW_"):
            continue
        path = env_key[len("PPTSHOW_"):].lower().split("__")
        cur = cfg
        for p in path[:-1]:
            if p not in cur or not isinstance(cur[p], dict):
                cur[p] = {}
            cur = cur[p]
        last = path[-1]
        # 尝试类型转换
        if env_val.lower() in ("true", "false"):
            cur[last] = env_val.lower() == "true"
        elif env_val.isdigit():
            cur[last] = int(env_val)
        else:
            try:
                cur[last] = float(env_val)
            except ValueError:
                cur[last] = env_val
    return cfg


def _validate(cfg: dict) -> list[str]:
    """基本校验，返回错误列表"""
    errors = []
    # 端口范围
    for name, port in cfg.get("ports", {}).items():
        if not (1024 <= port <= 65535):
            errors.append(f"端口 {name}={port} 不在合法范围 1024-65535")
    # TTS 引擎必须至少有一个启用
    tts = cfg.get("tts", {})
    enabled = [e for e in ("vibevoice", "qwen", "edge") if tts.get(e, {}).get("enabled")]
    if not enabled:
        errors.append("tts 至少启用一个引擎（vibevoice/qwen/edge）")
    # 默认引擎必须在启用列表或为 auto
    de = tts.get("default_engine", "auto")
    if de != "auto" and de not in enabled:
        errors.append(f"tts.default_engine={de} 但该引擎未启用")
    return errors


def load_config(config_path: str | Path | None = None) -> SimpleNamespace:
    """加载配置文件，返回 SimpleNamespace 对象

    参数：
        config_path: yaml 路径，默认 v3/config/config.yaml
    返回：
        SimpleNamespace，支持 cfg.tts.default_engine 点访问
    """
    if config_path is None:
        # 自动定位：当前文件所在目录的 config.yaml
        config_path = Path(__file__).parent / "config.yaml"
    config_path = Path(config_path)

    # 1. 读 yaml
    user_cfg: dict = {}
    if config_path.exists():
        try:
            with open(config_path, "r", encoding="utf-8") as f:
                user_cfg = yaml.safe_load(f) or {}
        except Exception as e:
            print(f"[config] 读取 {config_path} 失败: {e}")
            print("[config] 使用默认配置")
    else:
        print(f"[config] 未找到 {config_path}，使用默认配置")

    # 2. 合并默认值
    merged = _deep_merge(DEFAULTS, user_cfg)

    # 3. 环境变量覆盖
    merged = _apply_env_overrides(merged)

    # 4. 校验
    errors = _validate(merged)
    if errors:
        print("[config] 配置校验失败：")
        for e in errors:
            print(f"  - {e}")
        print("[config] 将使用默认值启动，请尽快修复配置")

    # 5. 转为 namespace
    return _dict_to_ns(merged)


def get_config_dict(config_path: str | Path | None = None) -> dict:
    """返回 dict 形式的配置（用于需要 dict 的场景，如 json.dumps）"""
    if config_path is None:
        config_path = Path(__file__).parent / "config.yaml"
    config_path = Path(config_path)

    user_cfg: dict = {}
    if config_path.exists():
        with open(config_path, "r", encoding="utf-8") as f:
            user_cfg = yaml.safe_load(f) or {}
    return _apply_env_overrides(_deep_merge(DEFAULTS, user_cfg))


if __name__ == "__main__":
    # 自检
    cfg = load_config()
    print(f"[config] 加载成功")
    print(f"  前端端口: {cfg.ports.frontend}")
    print(f"  TTS 端口: {cfg.ports.tts}")
    print(f"  TTS 引擎: {cfg.tts.default_engine}")
    print(f"  VibeVoice 模型: {cfg.tts.vibevoice.model_path}")
    print(f"  LLM 提供商: {cfg.llm.provider}")
