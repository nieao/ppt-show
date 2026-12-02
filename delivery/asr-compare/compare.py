"""Compare one approved synthetic WAV with the isolated VibeVoice worker."""
import argparse
import ctypes
from datetime import datetime, timezone
import hashlib
import http.client
from itertools import permutations
import json
import math
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
import time
import unicodedata
import wave

DEFAULT_WORKER = None
GIB = 1024 ** 3
PACKAGE_NAMES = ("torch", "transformers", "numpy", "scipy", "soundfile", "safetensors")
PROBE = """
import importlib, importlib.metadata, json, sys
names = ("torch", "transformers", "numpy", "scipy", "soundfile", "safetensors")
packages = {}
for name in names:
    module = importlib.import_module(name)
    packages[name] = {"path": module.__file__, "version": importlib.metadata.version(name)}
from transformers import AutoProcessor, VibeVoiceAsrForConditionalGeneration
import torch
print(json.dumps({"prefix": sys.prefix, "base_prefix": sys.base_prefix,
                  "executable": sys.executable, "sys_path": sys.path, "packages": packages,
                  "torch_cuda_build": torch.version.cuda, "cuda_available": torch.cuda.is_available()}))
"""


def require(condition, message):
    if not condition:
        raise ValueError(message)


def save(path, document):
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                     delete=False) as stream:
        json.dump(document, stream, ensure_ascii=False, indent=2, allow_nan=False)
        temporary = Path(stream.name)
    temporary.replace(path)


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def clean(value):
    # NFKC and case folding; retain script, Chinese/Arabic digit distinctions and symbols.
    text = unicodedata.normalize("NFKC", value).casefold()
    return "".join(char for char in text
                   if not char.isspace() and not unicodedata.category(char).startswith("P"))


def cer(reference, actual):
    reference, actual = clean(reference), clean(actual)
    row = list(range(len(actual) + 1))
    for index, left in enumerate(reference, 1):
        next_row = [index]
        for column, right in enumerate(actual, 1):
            next_row.append(min(row[column] + 1, next_row[-1] + 1,
                                row[column - 1] + (left != right)))
        row = next_row
    return {"edits": row[-1], "reference_chars": len(reference),
            "cer": row[-1] / len(reference) if reference else None,
            "normalized_reference": reference, "normalized_hypothesis": actual}


def validate_segments(rows, duration, expected=False):
    require(isinstance(rows, list), "缺少合法时间段列表。")
    sk, ek, speaker = ("start", "end", "speaker") if expected else ("audio_start", "audio_end", "speaker_id")
    previous = 0.0
    for rev in rows:
        start, end = float(rev[sk]), float(rev[ek])
        require(math.isfinite(start) and math.isfinite(end) and previous <= start < end <= duration + 0.0005,
                "时间戳无效、倒序或超出音频。")
        require(isinstance(rev["text"], str) and bool(rev["text"].strip())
                and type(rev[speaker]) in (int, str), "缺少正文或说话人标签。")
        previous = start


def score_speakers(expected, actual):
    def overlap(left, right):
        return max(0, min(left["end"], right["audio_end"]) - max(left["start"], right["audio_start"]))

    truth_ids = list(dict.fromkeys(t["speaker"] for t in expected))
    actual_ids = list(dict.fromkeys(a["speaker_id"] for a in actual))
    if not truth_ids or not actual_ids or max(len(truth_ids), len(actual_ids)) > 8:
        return {"state": "not_scored", "expected_speakers": len(truth_ids), "actual_speakers": len(actual_ids)}
    weights = {(target, found): sum(overlap(t, a) for t in expected for a in actual
                                   if t["speaker"] == target and a["speaker_id"] == found)
               for target in truth_ids for found in actual_ids}
    if len(actual_ids) <= len(truth_ids):
        pairs = (list(zip(option, actual_ids)) for option in permutations(truth_ids, len(actual_ids)))
    else:
        pairs = (list(zip(truth_ids, option)) for option in permutations(actual_ids, len(truth_ids)))
    mapping = max(pairs, key=lambda option: sum(weights[pair] for pair in option))
    mapped = dict(mapping)
    annotated = sum(t["end"] - t["start"] for t in expected)
    # Each truth interval votes once even if inference emits several overlapping intervals.
    attribution = 0
    errors = []
    for t in expected:
        matches = [a for a in actual if t["speaker"] in mapped
                   and a["speaker_id"] == mapped[t["speaker"]] and overlap(t, a) > 0]
        ends_at = t["start"]
        for a in matches:
            attribution += max(0, min(t["end"], a["audio_end"]) - max(ends_at, a["audio_start"]))
            ends_at = max(ends_at, min(t["end"], a["audio_end"]))
        if matches:
            errors.extend((abs(t["start"] - matches[0]["audio_start"]),
                           abs(t["end"] - max(a["audio_end"] for a in matches))))
    errors.sort()
    return {"expected_speakers": len(truth_ids), "actual_speakers": len(actual_ids),
            "speaker_mapping": mapping, "attribution_fraction": attribution / annotated,
            "scored_boundaries": len(errors),
            "boundary_median_seconds": ((errors[(len(errors)-1)//2] + errors[len(errors)//2]) / 2
                                        if errors else None),
            "boundary_p95_seconds": errors[math.ceil(len(errors) * 0.95) - 1] if errors else None}


def memory_status():
    if os.name == "nt":
        class Status(ctypes.Structure):
            _fields_ = [("length", ctypes.c_ulong), ("load", ctypes.c_ulong)] + [
                (name, ctypes.c_ulonglong) for name in ("total", "available", "total_page",
                                                       "available_page", "total_virtual",
                                                       "available_virtual", "extended_virtual")]
        data = Status()
        data.length = ctypes.sizeof(data)
        if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(data)):
            raise ctypes.WinError()
        return data.available
    return os.sysconf("SC_AVPHYS_PAGES") * os.sysconf("SC_PAGE_SIZE")


def model_inventory(root):
    index = root / "model.safetensors.index.json"
    model_config = root / "config.json"
    require(model_config.is_file(), "本机模型目录缺少 config.json。")
    weights = json.loads(index.read_text(encoding="utf-8"))["weight_map"]
    size_bytes = 0
    checkpoints = {}
    float_types = {"F16": 2, "BF16": 2, "F32": 4, "F64": 8, "F8_E4M3": 1, "F8_E5M2": 1}
    for filename in sorted(set(weights.values())):
        path = root / filename
        require(path.resolve().parent == root and path.suffix == ".safetensors", "分片路径异常。")
        size = path.stat().st_size
        with path.open("rb") as stream:
            header_size = struct.unpack("<Q", stream.read(8))[0]
            require(0 < header_size <= min(100_000_000, size - 8), "模型分片头无效。")
            header = stream.read(header_size)
        data = json.loads(header)
        tensors = {name: item for name, item in data.items() if name != "__metadata__"}
        require(set(tensors) == {name for name, shard in weights.items() if shard == filename},
                f"分片与权重索引不符：{filename}")
        for tensor in tensors.values():
            start, end = tensor["data_offsets"]
            require(0 <= start <= end <= size - 8 - header_size, "权重分片数据缺失。")
            width = float_types.get(tensor["dtype"])
            size_bytes += (end - start) // width * 4 if width else end - start
        checkpoints[filename] = {"bytes": size, "header_sha256": hashlib.sha256(header).hexdigest()}
    revision_path = root / ".cache/huggingface/download/config.json.metadata"
    revision = revision_path.read_text(encoding="utf-8").splitlines()[0] if revision_path.is_file() else None
    return {"path": str(root), "config_sha256": digest(model_config), "index_sha256": digest(index),
            "local_config_cache_revision": revision, "shards": checkpoints,
            "estimated_float32_weight_bytes": size_bytes,
            "cpu_min_available_bytes": size_bytes + max(4 * GIB, size_bytes // 6)}


def child(root, environment, name, timeout, *arguments):
    started = time.perf_counter()
    try:
        process = subprocess.run(list(map(os.fspath, arguments)), cwd=root / "work", env=environment,
                                 capture_output=True, encoding="utf-8", errors="replace", timeout=timeout)
    except subprocess.TimeoutExpired as exc:
        (root / "evidence" / (name + ".stderr.log")).write_bytes(exc.stderr or b"")
        save(root / "evidence" / (name + "-execution.json"),
             {"state": "timeout", "seconds": time.perf_counter() - started})
        raise
    elapsed = time.perf_counter() - started
    for kind in ("stdout", "stderr"):
        (root / "evidence" / f"{name}.{kind}.log").write_text(getattr(process, kind), encoding="utf-8")
    save(root / "evidence" / (name + "-execution.json"),
         {"exit_code": process.returncode, "seconds": elapsed, "argv": list(map(os.fspath, arguments))})
    require(process.returncode == 0, f"{name} 执行失败，见隔离日志。")
    return process.stdout, elapsed


def qwen_request(method, path, body=None, timeout=10):
    with_connection = http.client.HTTPConnection("127.0.0.1", 8099, timeout=timeout)
    try:
        headers = {"Content-Type": "audio/wav"} if body is not None else {}
        with_connection.request(method, path, body=body, headers=headers)
        response = with_connection.getresponse()
        require(response.status == 200, f":8099 HTTP {response.status}")
        raw = response.read(524289)
        require(len(raw) <= 524288, ":8099 响应超出试点上限。")
        return json.loads(raw)
    finally:
        with_connection.close()


def compare_qwen(audio, duration, result, reference):
    require(0.3 <= duration <= 15, "在线基线只允许 0.3 至 15 秒合成 WAV。")
    pre = qwen_request("GET", "/health")
    result["qwen"] = {"state": "running", "health_before": pre, "device": "production configuration"}
    require(pre.get("status") == "ok" and pre.get("model_loaded") and pre.get("vad_loaded"),
            ":8099 健康检查失败。")
    try:
        start = time.perf_counter()
        response = qwen_request("POST", "/transcribe_wav", audio.read_bytes(), 30)
        elapsed = time.perf_counter() - start
        require(isinstance(response.get("text"), str), "Qwen 缺少转写正文。")
        result["qwen"].update(state="completed", request_seconds=elapsed,
                              request_rtf=elapsed / duration, worker_time_ms=response.get("time_ms"),
                              vad=response.get("vad"), transcript=response["text"],
                              score=cer(reference, response["text"]),
                              speaker_timing="not_available")
    finally:
        post = qwen_request("GET", "/health")
        result["qwen"]["health_after"] = post
        require(post.get("status") == "ok" and post.get("model_loaded") and post.get("vad_loaded"),
                ":8099 请求后健康检查失败。")


def compare(args, root, result):
    source = root / "input" / "synthetic.wav"
    truth = root / "input" / "reference.json"
    for original, copied in ((args.wav, source), (args.reference, truth)):
        original = original.resolve(strict=True)
        require(original.is_file(), f"无有效源件：{original}")
        sha = digest(original)
        result["sources"].append({"source": str(original), "copy": str(copied), "sha256": sha})
        shutil.copyfile(original, copied)
        require(digest(copied) == sha, "复制期间源件变化。")
    try:
        decoder = wave.open(str(source), "rb")
    except (EOFError, wave.Error) as exc:
        raise ValueError("无法读取有效 PCM WAV。") from exc
    with decoder as wav:
        frames, rate = wav.getnframes(), wav.getframerate()
        require(frames > 0 and 8000 <= rate <= 48000 and wav.getnchannels() in (1, 2)
                and wav.getsampwidth() == 2, "支持非空 8–48 kHz、单/双声道 PCM16 WAV。")
        duration = frames / rate
        require(duration <= 60, "短样本试点最多 60 秒。")
        require(len(wav.readframes(frames)) == frames * wav.getnchannels() * 2, "WAV 数据截断。")
    reference = json.loads(truth.read_text(encoding="utf-8-sig"))
    require(isinstance(reference["text"], str), "缺少参考逐字稿。")
    require(abs(float(reference["duration"]) - duration) <= 0.01
            and int(reference["sample_rate"]) == rate, "真值时长或采样率与 WAV 不符。")
    expected = reference["segments"]
    validate_segments(expected, duration, expected=True)
    require(clean(reference["text"]) == clean("".join(row["text"] for row in expected)),
            "参考逐字稿与分段文本不符。")
    result.update(duration=duration, sample_rate=rate,
                  cer_policy="NFKC + casefold, remove Unicode punctuation and whitespace")
    if args.qwen_8099_idle_confirmed:
        compare_qwen(source, duration, result, reference["text"])

    python = args.python.resolve(strict=True)
    worker = args.worker.resolve(strict=True)
    venv = python.parent.parent
    config = (venv / "pyvenv.cfg").read_text(encoding="utf-8").lower()
    require(any(line.replace(" ", "") == "include-system-site-packages=false"
                for line in config.splitlines()), "VibeVoice 需要不继承系统包的专用 venv。")
    require(worker.name == "vibevoice_worker.py" and worker.is_file(), "须明确指定已审阅的 worker。")
    model = args.model.resolve(strict=True)
    env = {**os.environ, "PYTHONUTF8": "1", "CUDA_VISIBLE_DEVICES": "-1",
           "HF_HUB_OFFLINE": "1", "TRANSFORMERS_OFFLINE": "1",
           "VIBEVOICE_MODEL_PATH": str(model), "OMP_NUM_THREADS": "4", "MKL_NUM_THREADS": "4"}
    result["vibevoice"].update(worker=str(worker), worker_sha256=digest(worker), requested_device="cpu",
                               dtype="float32", model=model_inventory(model))
    output, _ = child(root, env, "python-probe", 90, python, "-I", "-B", "-X", "utf8", "-c", PROBE)
    probe = json.loads(output)
    result["vibevoice"]["environment"] = probe
    require(Path(probe["prefix"]).resolve() == venv and not probe["cuda_available"]
            and all(Path(probe["packages"][name]["path"]).resolve().is_relative_to(venv)
                    for name in PACKAGE_NAMES), "包来源或 CPU 隔离核验失败。")
    outside_site = [source for source in probe["sys_path"]
                    if "site-packages" in Path(source).parts and not Path(source).resolve().is_relative_to(venv)]
    require(not outside_site, "解释器仍能解析共享 site-packages。")

    available = memory_status()
    required = result["vibevoice"]["model"]["cpu_min_available_bytes"]
    result["vibevoice"].update(available_physical_bytes=available, required_physical_bytes=required)
    if available < required:
        result["vibevoice"].update(state="skipped", reason="insufficient_available_ram_for_cpu_float32")
        result["state"] = "skipped"
        return

    raw = root / "work" / "worker.json"
    _, elapsed = child(root, env, "vibevoice-worker", args.timeout,
                       python, "-I", "-B", "-X", "utf8", worker, source, raw)
    report = json.loads(raw.read_text(encoding="utf-8"))
    require(report.get("device") == "cpu" and Path(report["model"]).resolve() == model
            and abs(float(report["duration"]) - duration) <= 0.001, "实际推理设备、模型或时长不符。")
    rows = report["segments"]
    validate_segments(rows, duration)
    require(bool(rows) == bool(clean(reference["text"])), "有声空转写，或静音出现文本。")
    hypothesis = "".join(row["text"] for row in rows)
    result["vibevoice"].update(state="completed", end_to_end_seconds=elapsed, end_to_end_rtf=elapsed/duration,
                               inference=report, score=cer(reference["text"], hypothesis),
                               speakers=score_speakers(expected, rows))
    if result["qwen"]["state"] == "completed":
        a = result["vibevoice"]["score"]["cer"]
        b = result["qwen"]["score"]["cer"]
        result["cer_delta_vibevoice_minus_qwen"] = a - b if a is not None and b is not None else None
    result["state"] = "completed"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("wav", type=Path)
    parser.add_argument("reference", type=Path)
    parser.add_argument("--synthetic", action="store_true", required=True, help="确认 WAV 和真值均为合成。")
    parser.add_argument("--run-root", type=Path, required=True)
    parser.add_argument("--python", type=Path, required=True, help="专用 CPU venv 的 Python。")
    parser.add_argument("--worker", type=Path, default=DEFAULT_WORKER, required=DEFAULT_WORKER is None)
    parser.add_argument("--model", type=Path, required=True, help="已经下载的本地 safetensors 模型目录。")
    parser.add_argument("--timeout", type=int, default=600)
    parser.add_argument("--qwen-8099-idle-confirmed", action="store_true",
                        help="仅在已确认生产独占空闲窗口且显存安全时启用。")
    parser.add_argument("--qwen-skip-reason", default="未确认 :8099 可安全独占调用")
    args = parser.parse_args()
    if args.timeout <= 0 or args.wav.suffix.lower() != ".wav" or args.reference.suffix.lower() != ".json":
        parser.error("需要 WAV、真值 JSON 和正数超时。")
    base = args.run_root.resolve()
    base.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    root = Path(tempfile.mkdtemp(prefix=stamp + "-", dir=base)).resolve()
    print(root, flush=True)
    for folder in ("input", "work", "evidence", "final"):
        (root / folder).mkdir()
    result = {"state": "running", "sources": [], "synthetic_confirmed": True,
              "vibevoice": {"state": "not_run"},
              "qwen": {"state": "skipped", "reason": args.qwen_skip_reason}}
    try:
        compare(args, root, result)
    except (OSError, ValueError, TypeError, KeyError, struct.error, wave.Error, http.client.HTTPException,
            subprocess.TimeoutExpired, KeyboardInterrupt) as exc:
        result.update(state="failed", error=str(exc) or type(exc).__name__)
    try:
        for item in result["sources"]:
            item["source_recheck_sha256"] = digest(Path(item["source"]))
            item["copy_recheck_sha256"] = digest(Path(item["copy"]))
            require(item["sha256"] == item["source_recheck_sha256"] == item["copy_recheck_sha256"],
                    "源件或副本已变化。")
    except (OSError, ValueError) as exc:
        result.update(state="failed", error=str(exc))
    save(root / "evidence" / "result.json", result)
    print(result["state"], flush=True)
    if result["state"] == "failed":
        print(result["error"], file=sys.stderr)
    return {"completed": 0, "failed": 1, "skipped": 2}[result["state"]]


if __name__ == "__main__":
    sys.exit(main())
