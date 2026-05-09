"""
路线 A：pyannote.audio 本地说话人分离
输入: .wav (建议 16kHz mono, 单麦或多麦混音)
输出: stdout 时间轴 + 同名 .diarization.json
用法: python diarize_pyannote.py <audio.wav>
"""
import json
import os
import sys
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
except Exception:
    pass


def diarize(audio_path: Path, hf_token: str | None = None) -> list[dict]:
    """跑 pyannote 3.1，返回 [{start, end, speaker}, ...]"""
    try:
        from pyannote.audio import Pipeline
    except ImportError:
        print("[!] 没装 pyannote.audio。先 pip install -r requirements.txt", file=sys.stderr)
        sys.exit(2)

    token = hf_token or os.environ.get("HF_TOKEN")
    if not token:
        print("[!] 缺 HF_TOKEN。读 README 拿 HuggingFace token 后:", file=sys.stderr)
        print("    $env:HF_TOKEN = 'hf_xxxx'  (PowerShell)", file=sys.stderr)
        print("    export HF_TOKEN=hf_xxxx     (bash)", file=sys.stderr)
        sys.exit(2)

    print(f"[*] 加载 pyannote/speaker-diarization-3.1 ...")
    pipeline = Pipeline.from_pretrained(
        "pyannote/speaker-diarization-3.1",
        use_auth_token=token,
    )

    # GPU 加速 (有 CUDA 时)
    try:
        import torch
        if torch.cuda.is_available():
            pipeline.to(torch.device("cuda"))
            print(f"[*] GPU 加速: {torch.cuda.get_device_name(0)}")
        else:
            print(f"[*] CPU 模式（CUDA 不可用，3 分钟音频约耗时 30s）")
    except Exception:
        pass

    print(f"[*] 分析: {audio_path}")
    diarization = pipeline(str(audio_path))

    segments = []
    for turn, _, speaker in diarization.itertracks(yield_label=True):
        segments.append({
            "start": round(turn.start, 2),
            "end": round(turn.end, 2),
            "speaker": speaker,
        })
    return segments


def fmt_ts(s: float) -> str:
    m, sec = divmod(int(s), 60)
    return f"{m:02d}:{sec:02d}"


def print_timeline(segments: list[dict]) -> None:
    """打印好看的时间轴"""
    print()
    print(f"{'时间':<14} {'说话人':<14} {'时长':<8}")
    print("-" * 40)
    for s in segments:
        dur = s["end"] - s["start"]
        ts = f"{fmt_ts(s['start'])}-{fmt_ts(s['end'])}"
        print(f"{ts:<14} {s['speaker']:<14} {dur:.1f}s")

    speakers = set(s["speaker"] for s in segments)
    total = sum(s["end"] - s["start"] for s in segments)
    print("-" * 40)
    print(f"识别出 {len(speakers)} 个说话人 / {len(segments)} 段 / 总计 {total:.1f}s")


def main():
    if len(sys.argv) < 2:
        print("用法: python diarize_pyannote.py <audio.wav>", file=sys.stderr)
        sys.exit(1)

    audio_path = Path(sys.argv[1])
    if not audio_path.exists():
        print(f"[!] 文件不存在: {audio_path}", file=sys.stderr)
        sys.exit(1)

    segments = diarize(audio_path)
    print_timeline(segments)

    out_path = audio_path.with_suffix(".diarization.json")
    out_path.write_text(
        json.dumps(segments, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"\n[✓] 时间轴已保存: {out_path}")


if __name__ == "__main__":
    main()
