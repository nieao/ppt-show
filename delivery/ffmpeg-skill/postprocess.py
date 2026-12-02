"""Opt-in postprocessing for a finished, source-reviewed MP4."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

VERSION = "4.39.0"
TARGET = -14.0
PEAK = -1.0
TOLERANCE = 0.5
PICTURE = ("width", "height", "rotation", "sample_aspect_ratio", "display_aspect")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def save(path, data):
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, encoding="utf-8",
                                     delete=False) as stream:
        json.dump(data, stream, ensure_ascii=False, indent=2)
        temporary = Path(stream.name)
    temporary.replace(path)


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def confined(root, relative):
    path = root / relative
    require(path.resolve() == path, f"运行目录内的路径重定向：{path}")
    return path


def verify_sources(root, result):
    for item in result["sources"]:
        item["source_recheck_sha256"] = digest(Path(item["source"]))
        item["copy_recheck_sha256"] = digest(confined(root, item["copy"]))
        require(item["sha256"] == item["source_recheck_sha256"] == item["copy_recheck_sha256"],
                f"源件或副本已变化：{item['source']}")


class Run:
    def __init__(self, base, args):
        base.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        self.root = Path(tempfile.mkdtemp(prefix=stamp + "-", dir=base)).resolve()
        print(self.root, flush=True)
        self.work = self.root / "work"
        self.evidence = self.root / "evidence"
        for directory in ("input", "work", "evidence", "final"):
            (self.root / directory).mkdir()
        self.result = {"schema": "t3-postprocess-v1", "state": "running", "sources": [],
                       "platform": args.platform, "caption_mode": args.captions,
                       "vertical": args.pad_vertical, "silent": args.silent, "steps": []}
        self.skill = None
        self.timeout = args.timeout

    def copy_input(self, original, name):
        source = original.resolve(strict=True)
        require(source.is_file(), f"源件须是普通文件：{source}")
        relative = f"input/{name}{source.suffix.lower()}"
        copied = self.root / relative
        sha = digest(source)
        self.result["sources"].append({"source": str(source), "copy": relative, "sha256": sha})
        shutil.copyfile(source, copied)
        require(digest(copied) == sha, f"复制期间源件变化：{source}")
        return copied

    def command(self, stage, arguments):
        options = [os.fspath(arg) for arg in arguments]
        log = {"argv": options}
        self.result["steps"].append(stage)
        try:
            process = subprocess.run(options, cwd=self.work, capture_output=True,
                                     encoding="utf-8", errors="replace", timeout=self.timeout,
                                     env={**os.environ, "PYTHONUTF8": "1",
                                          "NO_COLOR": "1", "AV_LOG_FORCE_NOCOLOR": "1"})
        except (OSError, subprocess.TimeoutExpired, KeyboardInterrupt) as exc:
            save(self.evidence / f"{stage}.execution.json", {**log, "error": type(exc).__name__})
            raise
        (self.evidence / f"{stage}.stderr.log").write_text(process.stderr, encoding="utf-8")
        (self.evidence / f"{stage}.stdout.log").write_text(process.stdout, encoding="utf-8")
        save(self.evidence / f"{stage}.execution.json", {**log, "exit_code": process.returncode})
        return process

    def tool(self, stage, tool, *args, allow_failure=False):
        process = self.command(stage, [sys.executable, "-B", self.skill / f"{tool}.py",
                                       *args, "--json", "--timeout", str(max(1, self.timeout - 2))])
        doc = json.loads(process.stdout)
        save(self.evidence / f"{stage}.json", doc)
        if not allow_failure:
            require(process.returncode == 0 and doc.get("status") != "failed",
                    f"{stage} 失败，见 {stage}.json")
        return doc, process.returncode

    def edit(self, stage, tool, source, output, *args, video_copy=False):
        options = (source, *args, "-o", output)
        plan, _ = self.tool(stage + "-plan", tool, *options, "--dry-run")
        require(plan.get("dry_run") and plan.get("commands") and not output.exists(),
                f"{stage} 预检异常。")
        if video_copy:
            require(any(re.search(r"(?:^|\s)-(?:c|codec):v\s+copy(?:\s|$)", command)
                        and "measured_I=" in command for command in plan["commands"]),
                    "响度校正计划未显示视频流复制。")
        result, _ = self.tool(stage, tool, *options)
        require(output.is_file(), f"{stage} 缺少输出。")
        failed = [step for step in result.get("verification", []) if step.get("ok") is False]
        # Loudness is independently remeasured for each attempt before it can be used.
        require(result.get("verified") is not False
                or (video_copy and failed and all(step.get("step") == "loudness" for step in failed)),
                f"{stage} 输出验证失败。")


def measure(run, stage, media, probe, silent):
    if probe.get("audio"):
        values = run.tool(stage, "loudness", media, "--measure-only")[0]["measured"]
        if not values.get("silent"):
            levels = {key: float(values[field]) for key, field in
                      (("lufs", "input_i"), ("dbtp", "input_tp"), ("lra", "input_lra"))}
            require(not silent and all(map(math.isfinite, levels.values())),
                    "响度无有效值，或声明有意静音的成片实际有声。")
            return levels
        reason = "silent"
    else:
        reason = "no_audio"
        save(run.evidence / f"{stage}.json", {"applicable": False, "reason": reason})
    require(silent, "预期有声，实际缺少音轨或低于静音门限。")
    return {"applicable": False, "reason": reason}


def compliant(levels):
    return (levels.get("applicable") is False or
            (abs(levels["lufs"] - TARGET) <= TOLERANCE and levels["dbtp"] <= PEAK))


def vertical(video):
    return ((video["width"], video["height"]) == (1080, 1920)
            and video.get("rotation") in (None, 0)
            and video.get("sample_aspect_ratio") in (None, "1:1")
            and video.get("display_aspect") in (None, "9:16"))


def check_timing(before, after, extra_track):
    old, new = before["video"], after["video"]
    frame = 1 / float(old["fps"])
    require(abs(float(old["fps"]) - float(new["fps"])) <= 0.001, "帧率变化。")
    if old.get("nb_frames") is not None and new.get("nb_frames") is not None:
        require(old["nb_frames"] == new["nb_frames"], "画面帧数变化。")
    require(abs(before["duration"] - after["duration"]) <= frame + 0.0001, "容器时长变化超过一帧。")
    for kind in ("audio", "video"):
        a, b = before.get(kind), after.get(kind)
        require(bool(a) == bool(b), f"{kind} 流缺失或新增。")
        if a:
            for key in ("start_time", "duration"):
                require(a.get(key) is not None and b.get(key) is not None
                        and abs(a[key] - b[key]) <= frame + 0.0001, f"{kind} {key} 超过一帧或无法核对。")
    require(after["subtitle_streams"] == before["subtitle_streams"] + extra_track, "字幕轨数量变化。")
    return frame


def seconds(value):
    hour, minute, second = value.strip().replace(",", ".").split(":")
    require(0 <= int(minute) < 60 and 0 <= float(second) < 60, "字幕时间字段越界。")
    return int(hour) * 3600 + int(minute) * 60 + float(second)


def srt_events(path):
    events = []
    for block in re.split(r"\n[ \t]*\n", path.read_text(encoding="utf-8-sig").strip()):
        lines = block.splitlines()
        timecode = r"(\d+:\d{2}:\d{2}[,.]\d{3})"
        timing = re.fullmatch(timecode + r"\s+-->\s+" + timecode, lines[1].strip()) if len(lines) >= 3 else None
        require(timing and lines[0].strip().isdigit(), "SRT 须包含序号、时间码和正文。")
        events.append((seconds(timing[1]), seconds(timing[2]), "\n".join(lines[2:])))
    return events


def compare_cues(expected, actual, frame, allow_wrap=False):
    require(len(expected) == len(actual), "字幕条数变化。")
    worst = 0
    for index, (reference, rendered) in enumerate(zip(expected, actual), 1):
        left, right = reference[2], rendered[2]
        if allow_wrap:
            left, right = " ".join(left.split()), " ".join(right.split())
            # Chinese wrapping can introduce a line break between adjacent ideographs.
            chinese_space = r"(?<=[\u3000-\u303f\u3400-\u9fff\uff00-\uffef]) (?=[\u3000-\u303f\u3400-\u9fff\uff00-\uffef])"
            left, right = re.sub(chinese_space, "", left), re.sub(chinese_space, "", right)
        require(left == right, f"第 {index} 条字幕正文变化。")
        worst = max(worst, abs(reference[0] - rendered[0]), abs(reference[1] - rendered[1]))
    require(worst <= frame + 0.00001, f"字幕偏差 {worst:.3f}s 超过一帧。")
    return {"cue_count": len(expected), "max_boundary_error_seconds": worst, "tolerance_seconds": frame}


def ffmpeg_input(path):
    # Independent readback for complete decode, compressed video digest and actual muxed cues.
    return ["ffmpeg", "-hide_banner", "-nostdin", "-v", "error", "-xerror",
            "-protocol_whitelist", "file", "-threads", "2", "-i", path]


def independent_readback(run, stage, path, *options):
    process = run.command(stage, [*ffmpeg_input(path), *options])
    require(process.returncode == 0, f"{stage} 失败，见执行日志。")
    return process.stdout.strip()


def prepare(run, args):
    skill = args.skill_dir.resolve(strict=True)
    require(read(skill / "package.json")["version"] == VERSION, f"需要 ffmpeg-skill {VERSION}。")
    run.skill = skill / "scripts"
    source = run.copy_input(args.media, "source")
    subtitle = run.copy_input(args.subtitle, "captions") if args.subtitle else None
    timing_reference = run.copy_input(args.timing_reference, "timing-reference") if args.timing_reference else None
    original, _ = run.tool("source-probe", "probe", source)
    video = original.get("video")
    require(video and video["fps"] > 0 and original["duration"] > 0, "源片须有可读视频流。")
    baseline = measure(run, "source-loudness", source, original, args.silent)
    run.result.update(source_loudness=baseline, source_duration=original["duration"])
    if args.measure_only:
        run.result["state"] = "measured"
        return

    require(original["stream_counts"].get("video") == 1 and original["stream_counts"].get("audio", 0) <= 1,
            "试点支持单视频流、至多一条音轨。")
    require(not (subtitle and original["subtitle_streams"]), "添加字幕前请审查源片现有字幕轨。")
    media = source
    visual_edit = args.pad_vertical and not vertical(video) or args.captions == "burn"
    if visual_edit or subtitle:
        require(not video.get("variable_frame_rate_suspected"), "画面或字幕变更须提供恒定帧率母版。")
    if visual_edit:
        require(not video.get("hdr") and video.get("rotation") in (None, 0)
                and video.get("sample_aspect_ratio") in (None, "1:1"),
                "画面变更须提供 SDR、已转正的方像素母版。")
    if args.pad_vertical and not vertical(video):
        media = run.work / "padded.mp4"
        run.edit("pad", "fit", source, media, "--aspect", "9:16", "--fit", "pad",
                 "--width", "1080", "--height", "1920", "--no-hw")

    approved_cues = srt_events(subtitle) if subtitle else None
    if approved_cues is not None:
        require(all(0 <= start < end <= original["duration"] for start, end, _ in approved_cues)
                and all(a[0] <= b[0] for a, b in zip(approved_cues, approved_cues[1:])),
                "字幕越界、倒序或时间段为空。")
    if timing_reference is not None:
        save(run.evidence / "caption-source-timing.json",
             compare_cues(srt_events(timing_reference), approved_cues, 1 / float(video["fps"])))
    if args.captions == "burn":
        burned = run.work / "burned.mp4"
        generated = run.work / "burned_adjusted.srt"
        options = ["--mode", "burn", "--srt", subtitle,
                   "--min-duration", "0", "--emoji", "mono", "--no-hw"]
        if args.font:
            options.extend(["--font", args.font])
        run.edit("burn", "caption", media, burned, *options)
        media = burned

    # The MP4 source is already packaged. Preserve its codecs during audio-only work.
    current = original if media == source else run.tool("pre-loudness-probe", "probe", media)[0]
    levels = baseline if media == source else measure(run, "pre-loudness", media, current, args.silent)
    if not compliant(levels):
        for attempt, cap in enumerate(("-1.0", "-1.5"), 1):
            adjusted = run.work / f"normalized-{attempt}.mp4"
            run.edit(f"normalize-{attempt}", "loudness", media, adjusted,
                     "-I", str(TARGET), f"--tp={cap}", video_copy=True)
            tested = measure(run, f"remeasure-{attempt}", adjusted, current, args.silent)
            if compliant(tested):
                media = adjusted
                break
        else:
            raise ValueError("两遍响度校正后的候选超出试点门槛。")
        run.result["loudness_action"] = "two-pass"
    else:
        run.result["loudness_action"] = "skipped_by_measurement"

    if args.captions == "mux":
        muxed = run.work / "muxed.mp4"
        run.edit("mux", "caption", media, muxed, "--mode", "mux",
                 "--srt", f"{subtitle.as_posix()}:{args.language}")
        media = muxed

    candidate = run.work / "candidate.mp4"
    shutil.copyfile(media, candidate)
    candidate_hash = digest(candidate)
    final, _ = run.tool("candidate-probe", "probe", candidate)
    levels = measure(run, "candidate-loudness", candidate, final, args.silent)
    run.result.update(candidate_sha256=candidate_hash, candidate_loudness=levels,
                      candidate_duration=final["duration"])
    require(compliant(levels), "候选最终响度超出试点门槛。")
    require(final["video"]["codec"] == "h264" and final["video"]["pix_fmt"] == "yuv420p"
            and (not final.get("audio") or final["audio"]["codec"] == "aac"),
            "本地试点要求 H.264/yuv420p 和可选 AAC 音轨。")
    if args.pad_vertical:
        require(vertical(final["video"]), "候选须为正向 1080×1920 方像素。")
    else:
        require(all(video.get(key) == final["video"].get(key) for key in PICTURE), "显示画幅变化。")
    frame = check_timing(original, final, int(args.captions == "mux"))
    if not visual_edit and media != source:
        options = ("-map", "0:v:0", "-c:v", "copy", "-f", "hash", "-hash", "sha256", "-")
        old_hash = independent_readback(run, "source-video-stream", source, *options)
        new_hash = independent_readback(run, "candidate-video-stream", candidate, *options)
        require(old_hash.startswith("SHA256=") and old_hash == new_hash, "编码后的视频流发生变化。")
        run.result["video_stream_sha256"] = old_hash.partition("=")[2]
    if args.captions == "mux":
        tracks = final["subtitle_stream_details"]
        require(tracks[-1].get("language") == args.language, "实际软字幕语言标签不符。")
        extracted = run.work / "readback.srt"
        independent_readback(run, "subtitle-readback", candidate, "-map", "0:s:0", "-c:s", "srt", "-n", extracted)
        save(run.evidence / "caption-timing.json", compare_cues(approved_cues, srt_events(extracted), frame))
    if args.captions == "burn":
        save(run.evidence / "caption-timing.json", compare_cues(approved_cues, srt_events(generated), frame, True))

    spec = ["--platform", args.platform, "--no-loudness"]
    if args.pad_vertical and args.platform == "custom":
        spec += ["--aspect", "9:16"]
    if args.max_duration is not None:
        spec += ["--max-duration", str(args.max_duration)]
    stat = candidate.stat()
    _, status = run.tool("check", "check", candidate, *spec, "--expect-identity",
                         f"{stat.st_size}:{stat.st_mtime_ns}", allow_failure=True)
    look = ["--tiles", "3x2", "--width", "1440", "-o", run.evidence / "contact-sheet.png"]
    if args.platform != "custom":
        look += ["--safe", args.platform]
    run.tool("look", "look", candidate, *look)
    png = sorted(run.evidence.glob("contact-sheet*.png"))
    require(len(png) == 1 and png[0].stat().st_size > 0, "缺少可审看的接触表。")
    run.result["contact_sheet"] = png[0].relative_to(run.root).as_posix()
    independent_readback(run, "full-decode", candidate, "-map", "0:v:0", "-map", "0:a?", "-f", "null", "-")
    require(status == 0, "规格检查失败，见 check.json。")
    require(digest(candidate) == candidate_hash, "候选在检查期间变化。")
    run.result["state"] = "awaiting_review"


def approve(base, path, review):
    root = path.resolve(strict=True)
    require(root.parent == base, "须在指定运行根内放行。")
    result_path = confined(root, "evidence/result.json")
    result = read(result_path)
    require(result.get("schema") == "t3-postprocess-v1" and result["state"] == "awaiting_review",
            "只有通过机器检查的候选可以放行。")
    candidate = confined(root, "work/candidate.mp4")
    final = confined(root, "final/delivery.mp4")
    require(not any(final.parent.iterdir()), "final 已有文件，拒绝重复或并发覆盖。")
    require(confined(root, result["contact_sheet"]).is_file(), "缺少审片接触表。")
    verify_sources(root, result)
    with tempfile.TemporaryDirectory(prefix="approve-", dir=candidate.parent) as stage:
        copy = Path(stage) / "delivery.mp4"
        shutil.copyfile(candidate, copy)
        require(digest(copy) == result["candidate_sha256"], "候选哈希变化。")
        verify_sources(root, result)
        os.link(copy, final)
        try:
            final_hash = digest(final)
            require(final_hash == result["candidate_sha256"], "放行回读哈希不符。")
            save(result_path, {**result, "state": "passed", "review": review,
                               "final": str(final), "final_sha256": final_hash})
        except BaseException:
            final.unlink()
            raise
    print(final)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("media", type=Path, nargs="?")
    parser.add_argument("--run-root", type=Path, required=True)
    parser.add_argument("--measure-only", action="store_true")
    parser.add_argument("--pad-vertical", action="store_true")
    parser.add_argument("--silent", action="store_true", help="明确声明有意静音或无音轨。")
    parser.add_argument("--captions", choices=("none", "mux", "burn"), default="none")
    parser.add_argument("--subtitle", type=Path)
    parser.add_argument("--timing-reference", type=Path, help="可选独立定稿 SRT 时间基准。")
    parser.add_argument("--language", default="zho")
    parser.add_argument("--font")
    parser.add_argument("--platform", default="custom",
                        choices=("custom", "youtube", "shorts", "reels", "tiktok"))
    parser.add_argument("--max-duration", type=float)
    parser.add_argument("--timeout", type=int, default=1800, help="各步骤秒数上限。")
    parser.add_argument("--skill-dir", type=Path,
                        default=Path(os.environ.get("FFMPEG_SKILL_DIR") or
                                     Path.home() / ".agents/skills/ffmpeg-skill"))
    parser.add_argument("--approve", type=Path, metavar="RUN")
    parser.add_argument("--review", help="实际播放与审片结论。")
    args = parser.parse_args()
    base = args.run_root.resolve()
    if args.approve:
        if args.media or not (args.review and args.review.strip()):
            parser.error("--approve 须提供实际审片结论 --review，且不接收成片参数。")
        try:
            approve(base, args.approve, args.review.strip())
        except (OSError, ValueError, KeyError) as exc:
            print(exc, file=sys.stderr)
            return 1
        return 0
    if not args.media or args.media.suffix.lower() != ".mp4":
        parser.error("须提供已写完且审过的 MP4 母版。")
    if bool(args.subtitle) != (args.captions != "none") or (args.subtitle and args.subtitle.suffix.lower() != ".srt"):
        parser.error("mux/burn 须明确提供定稿 UTF-8 SRT。")
    if args.timing_reference and (not args.subtitle or args.timing_reference.suffix.lower() != ".srt"
                                  or args.measure_only):
        parser.error("--timing-reference 须配合字幕处理并传入 SRT。")
    if not re.fullmatch("[a-z]{3}", args.language) or args.timeout < 3:
        parser.error("--language 须为三字母标签，--timeout 须至少 3 秒。")
    if args.max_duration is not None and (not math.isfinite(args.max_duration) or args.max_duration <= 0):
        parser.error("--max-duration 须为正秒数。")
    run = Run(base, args)
    try:
        prepare(run, args)
    except (OSError, ValueError, KeyError, TypeError, subprocess.TimeoutExpired, KeyboardInterrupt) as exc:
        run.result.update(state="failed", error=str(exc) or type(exc).__name__)
    try:
        verify_sources(run.root, run.result)
    except (OSError, ValueError) as exc:
        run.result["source_integrity_error"] = str(exc)
        run.result.setdefault("error", str(exc))
        run.result["state"] = "failed"
    if run.result["state"] == "failed":
        print(run.result["error"], file=sys.stderr)
    save(run.evidence / "result.json", run.result)
    print(run.result["state"])
    return int(run.result["state"] == "failed")


if __name__ == "__main__":
    sys.exit(main())
