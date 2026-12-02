# T-3 合成语音转写对照

只处理获准的合成 PCM16 WAV 与配套参考 JSON。参考字段为 `text`、`duration`、`sample_rate` 和 `segments`，每段使用 `speaker/start/end/text`。使用不继承系统包的专用 CPU venv、已审阅的 `vibevoice_worker.py` 和本机模型权重。

```powershell
python .\delivery\asr-compare\compare.py "synthetic.wav" "reference.json" --synthetic --run-root "E:\T3\asr" --python "E:\T3\vibevoice-cpu\Scripts\python.exe" --worker "E:\claude code\主持人V2\backend\vibevoice_worker.py" --model "E:\models\VibeVoice-ASR-HF"
```

PPT-show 通过显式路径调用主持人 V2 的 worker。

- 直接启动 worker 子进程，隐藏 CUDA，离线加载本机权重。环境探针保存实际包路径、版本、模型清单和可用物理内存。CPU float32 不满足内存预检时，记录 `skipped`（退出码 2）。成功返回 0，输入或运行失败返回 1。
- Qwen 默认记为跳过，可用 `--qwen-skip-reason` 记录原因。仅在已确认 :8099 生产端独占空闲、显存安全以及调用后可复核 PID 时，才加 `--qwen-8099-idle-confirmed`。该选项只对 0.3–15 秒合成样本请求 PPT-show 的既有接口，沿用线上 VAD 和热词配置。
- `evidence/result.json` 保存源 SHA-256、结果、CER、耗时口径及适用的说话人与边界指标。CER 做 NFKC、大小写折叠并移除标点和空白，保留繁简及中文/阿拉伯数字差异。生产字幕与归档路径不参与，`final/` 始终为空。
