"""
把 diarization 时间轴 + STT 转写文本合并为 [说话人] 文本
用法:
  python merge_with_stt.py <audio.wav> <transcript.json>

transcript.json 期望格式（Whisper / Deepgram 都能转出来）：
[
  {"start": 0.0, "end": 3.5, "text": "给客户做个感谢页"},
  {"start": 3.5, "end": 5.0, "text": "哪个客户？"},
  ...
]

输出:
  audio.merged.txt — 人类可读
  audio.merged.json — 结构化（可喂给 /bridge/expand）
"""
import json
import sys
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
except Exception:
    pass


def overlap_ratio(seg_a: dict, seg_b: dict) -> float:
    """两段时间区间的重合比（相对 seg_a 时长）"""
    a_dur = seg_a["end"] - seg_a["start"]
    if a_dur <= 0:
        return 0.0
    overlap = max(0, min(seg_a["end"], seg_b["end"]) - max(seg_a["start"], seg_b["start"]))
    return overlap / a_dur


def assign_speaker(stt_seg: dict, dia_segs: list[dict]) -> str:
    """STT 的一段文字，按时间重合最多的 diarization 段贴 speaker 标签"""
    best = max(dia_segs, key=lambda d: overlap_ratio(stt_seg, d), default=None)
    if best and overlap_ratio(stt_seg, best) > 0.1:
        return best["speaker"]
    return "UNKNOWN"


def fmt_ts(s: float) -> str:
    m, sec = divmod(int(s), 60)
    return f"{m:02d}:{sec:02d}"


def merge(stt: list[dict], dia: list[dict]) -> list[dict]:
    """合并 STT + diarization，相邻同说话人发言归并成块"""
    merged = []
    for seg in stt:
        spk = assign_speaker(seg, dia)
        if merged and merged[-1]["speaker"] == spk:
            merged[-1]["end"] = seg["end"]
            merged[-1]["text"] += " " + seg["text"].strip()
        else:
            merged.append({
                "start": seg["start"],
                "end": seg["end"],
                "speaker": spk,
                "text": seg["text"].strip(),
            })
    return merged


def detect_boss(merged: list[dict]) -> str:
    """启发式：发言总时长最长的人 = 老板（最简单的版本，可换更复杂的）"""
    totals: dict[str, float] = {}
    for s in merged:
        totals[s["speaker"]] = totals.get(s["speaker"], 0) + (s["end"] - s["start"])
    if not totals:
        return ""
    return max(totals.items(), key=lambda x: x[1])[0]


def main():
    if len(sys.argv) < 3:
        print("用法: python merge_with_stt.py <audio.wav> <transcript.json>", file=sys.stderr)
        sys.exit(1)

    audio_path = Path(sys.argv[1])
    stt_path = Path(sys.argv[2])

    dia_path = audio_path.with_suffix(".diarization.json")
    if not dia_path.exists():
        print(f"[!] 找不到 {dia_path} —— 先跑 diarize_pyannote.py 或 diarize_mock.py", file=sys.stderr)
        sys.exit(1)
    if not stt_path.exists():
        print(f"[!] STT 转写不存在: {stt_path}", file=sys.stderr)
        sys.exit(1)

    dia = json.loads(dia_path.read_text(encoding="utf-8"))
    stt = json.loads(stt_path.read_text(encoding="utf-8"))

    merged = merge(stt, dia)
    boss_id = detect_boss(merged)

    print()
    print("=" * 60)
    print(f"  推断的「老板」 = {boss_id}（说话最多者）")
    print("=" * 60)
    for s in merged:
        role = "老板" if s["speaker"] == boss_id else f"员工·{s['speaker']}"
        print(f"[{role}] {fmt_ts(s['start'])} {s['text']}")

    # 喂给 /bridge/expand 的 payload
    boss_text = " ".join(s["text"] for s in merged if s["speaker"] == boss_id)
    context = "\n".join(
        f"[{s['speaker']}] {s['text']}"
        for s in merged if s["speaker"] != boss_id
    )

    payload = {
        "boss_id": boss_id,
        "merged": merged,
        "ready_for_bridge_expand": {
            "text": boss_text,
            "context": context,
        },
    }
    out_path = audio_path.with_suffix(".merged.json")
    out_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"\n[✓] 合并结果已保存: {out_path}")
    print(f"\n   text 字段（{len(boss_text)} 字）可直接 POST 到 /bridge/expand")


if __name__ == "__main__":
    main()
