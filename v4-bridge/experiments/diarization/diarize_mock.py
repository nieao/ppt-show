"""
路线 C：mock — 不依赖 torch / pyannote / API
按音频时长伪造一个 "2 人轮替" 的时间轴，输出格式与 pyannote 完全一致
用途：先调通下游 STT 拼接 / 前端展示，再装真模型
用法: python diarize_mock.py <audio.wav>
"""
import json
import sys
import wave
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
except Exception:
    pass


def get_duration(path: Path) -> float:
    """读 wav 时长（秒），失败时假设 60s"""
    try:
        with wave.open(str(path), "rb") as wf:
            return wf.getnframes() / wf.getframerate()
    except Exception as e:
        print(f"[!] 读不出 wav 时长（{e}），fallback 到 60s", file=sys.stderr)
        return 60.0


def fake_diarize(duration: float) -> list[dict]:
    """伪造 2 人对话：每 5-12s 切一次，节奏不规则更像真的"""
    import random
    random.seed(42)  # 固定种子，结果可重复

    segments = []
    cursor = 0.0
    speaker_idx = 0
    while cursor < duration:
        seg_len = random.uniform(5, 12)
        end = min(cursor + seg_len, duration)
        if end - cursor > 0.5:
            segments.append({
                "start": round(cursor, 2),
                "end": round(end, 2),
                "speaker": f"SPEAKER_0{speaker_idx}",
            })
        cursor = end
        speaker_idx = 1 - speaker_idx  # 0/1 轮替

    return segments


def fmt_ts(s: float) -> str:
    m, sec = divmod(int(s), 60)
    return f"{m:02d}:{sec:02d}"


def main():
    if len(sys.argv) < 2:
        print("用法: python diarize_mock.py <audio.wav>", file=sys.stderr)
        sys.exit(1)

    audio_path = Path(sys.argv[1])
    if not audio_path.exists():
        print(f"[!] 文件不存在: {audio_path}", file=sys.stderr)
        sys.exit(1)

    duration = get_duration(audio_path)
    print(f"[*] 音频时长: {duration:.1f}s（mock 模式，不调真模型）")

    segments = fake_diarize(duration)

    print()
    print(f"{'时间':<14} {'说话人':<14} {'时长':<8}")
    print("-" * 40)
    for s in segments:
        dur = s["end"] - s["start"]
        ts = f"{fmt_ts(s['start'])}-{fmt_ts(s['end'])}"
        print(f"{ts:<14} {s['speaker']:<14} {dur:.1f}s")

    out_path = audio_path.with_suffix(".diarization.json")
    out_path.write_text(
        json.dumps(segments, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"\n[mock] 时间轴已保存: {out_path}")
    print("[mock] 真跑用 diarize_pyannote.py（需 HF_TOKEN）")


if __name__ == "__main__":
    main()
