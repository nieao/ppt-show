# T-3 成片后处理

使用 Python 3.11+ 和本机 ffmpeg-skill 4.39.0。传入录制已结束、已做源片审看且获准处理的 MP4。默认保持显示画幅，按本地试点规格检查 H.264/yuv420p 与可选 AAC 音轨。指定上传平台时，以 `check.json` 的规则和显式 `--max-duration` 为准。

```powershell
python .\delivery\ffmpeg-skill\postprocess.py "讲解母版.mp4" --run-root "E:\T3\postprocess" --measure-only
python .\delivery\ffmpeg-skill\postprocess.py "讲解母版.mp4" --run-root "E:\T3\postprocess" --captions mux --subtitle "定稿字幕.srt"
python .\delivery\ffmpeg-skill\postprocess.py --run-root "E:\T3\postprocess" --approve "E:\T3\postprocess\实际运行目录" --review "全长已播放，字幕、首尾与画面已审看"
```

- `--pad-vertical` 仅在需要时等比留边至 1080×1920。画面处理接受已转正的恒定帧率、方像素 SDR 母版。
- `--captions burn` 可选 `--font`，`--captions mux` 可选 `--language`（默认 `zho`）。字幕使用 UTF-8 定稿 SRT，源片有画内字幕时避免重复添加。可用 `--timing-reference` 传入独立定稿 SRT 校验输入字幕时基。
- 有声先测，成片须为 −14 ±0.5 LUFS、≤−1 dBTP。仅在确认源片有意静音时用 `--silent`。机器检查包括候选重测、时长与画幅、字幕回读及全长解码。审看 `evidence/contact-sheet.png`、实际播放与字幕后再放行，并解释相关 WARN。
- 每次分配独立 `input/work/evidence/final`。测量、失败与待审运行的 `final/` 为空。成功放行核对源件、副本、候选与最终文件的 SHA-256，使用同卷独占写入（建议 NTFS）。运行数据放在仓库之外。
