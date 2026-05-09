# diarization · 说话人分离实验

> 验证：在 v4-bridge 桥接管家场景下，能否分清"老板 vs 员工"
> 不污染主线 — 独立子目录、独立依赖、独立运行

## 目标

输入一段多人对话录音，输出：

```
[老板]   00:00 - 00:08  给客户做个感谢页
[员工A]  00:08 - 00:11  哪个客户？
[老板]   00:11 - 00:18  上周签的 ABC 公司，CEO 刚发了朋友圈
[老板]   00:18 - 00:24  顺便把数据图表也带上
```

→ 抽出"老板说的话"喂给 `/bridge/expand`，员工的话作为 context。

## 三条路线对比

| 路线 | 模型 | 安装代价 | 中文 | 实时 | 成本 |
|---|---|---|---|---|---|
| **A. pyannote.audio** | 开源、本地 | torch + 1GB 模型 | ✓ | 准实时 | 0 |
| **B. Deepgram API** | 云端 | 一行 pip | ✓ | 实时 | $0.0043/分钟 |
| **C. mock** | 无 | 0 | — | — | 0 |

本目录默认实现 A（本地 pyannote）+ C（mock 测格式），B 留 stub。

## 快速跑（路线 C：mock，零依赖）

```bash
cd experiments/diarization
python diarize_mock.py sample.wav
```

输出格式跟真实 pyannote 一致，方便先调通下游 pipeline。

## 真跑（路线 A：pyannote）

### 一次性准备

1. 装依赖（约 800MB torch + torchaudio）：
   ```bash
   pip install -r requirements.txt
   ```

2. 拿 HuggingFace token：
   - 注册 https://huggingface.co/
   - 接受模型条款：https://huggingface.co/pyannote/speaker-diarization-3.1
   - 接受声明：https://huggingface.co/pyannote/segmentation-3.0
   - 拿 token：https://huggingface.co/settings/tokens（read 权限即可）

3. 设环境变量：
   ```powershell
   $env:HF_TOKEN = "hf_xxxx"
   ```

### 跑

```bash
python diarize_pyannote.py path/to/recording.wav
```

首次运行会下载 ~1GB 模型缓存到 `~/.cache/huggingface/`，之后离线可用。

### 接到 STT 拼成 [speaker] 文本

```bash
python merge_with_stt.py recording.wav transcript.json
# transcript.json: Whisper / Deepgram 输出的带时间戳的转写
```

输出：
```
[SPEAKER_00] 00:00 给客户做个感谢页
[SPEAKER_01] 00:08 哪个客户？
[SPEAKER_00] 00:11 上周签的 ABC 公司...
```

## 期望验收

- [ ] 2 人对话样本，准确率 > 90%
- [ ] 分得出 "提问 vs 答复" 的角色
- [ ] 时间戳误差 < 0.5s
- [ ] 与 Whisper 转写文本对齐后语义连贯

## 已知坑（待踩）

- pyannote v3.1 对中文男声相近时会粘合（两人都是中年男性会判成一人）
- 录音里有背景音乐 / 多麦混响时精度暴跌
- 短于 1 秒的发言会被丢
- HF token 必须本人接受 license，组织共享 token 不行

## 接入 v4-bridge 主线的路径（如果验证通过）

1. `bp_bridge.py` 加路由 `/bridge/upload_audio` 接录音
2. 跑 diarization → 用最长发言者标为 "boss"，其他标为 "context"
3. boss 文本进 `/bridge/expand`，context 作为额外上下文
4. 前端加录音按钮（getUserMedia → wav）
