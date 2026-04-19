# 常见问题排查

按症状查找对应解决方案。

## 启动问题

### 症状：`start.bat` 一闪而过
**原因**：BAT 语法错误或中文乱码。
**解决**：
1. 用 cmd 手动运行：`cd v3 && start.bat`
2. 看清错误信息
3. 检查文件是否被编辑器改成了 UTF-8 with BOM（BAT 需要 ANSI 或纯 ASCII）

### 症状：`Python not found in PATH`
**原因**：Python 未安装或未加入 PATH。
**解决**：
1. 去 https://www.python.org/downloads/ 下载 3.10+
2. 安装时**勾选 "Add Python to PATH"**
3. 重启 cmd 再试

### 症状：`Node.js not found in PATH`
**原因**：Node.js 未安装。
**解决**：去 https://nodejs.org/ 下载 18+ LTS 版本。

### 症状：端口被占用（5173/8097/8098/8099）
**原因**：上次没关干净。
**解决**：
1. 双击 `stop.bat`
2. 或手动：`netstat -ano | findstr :5173` 找到 PID 后 `taskkill /F /PID <PID>`
3. 实在不行改 `config/config.yaml` 的 `ports` 段

---

## 依赖问题

### 症状：`ModuleNotFoundError: No module named 'yaml'`
**解决**：
```bash
pip install pyyaml
```

### 症状：`ModuleNotFoundError: No module named 'flask'`
**解决**：
```bash
pip install flask flask-cors
```

### 症状：`ModuleNotFoundError: No module named 'vibevoice'`
**解决**：VibeVoice 不在 pypi（旧版本才在），必须从 GitHub 装：
```bash
pip install git+https://github.com/microsoft/VibeVoice.git
```

### 症状：`ModuleNotFoundError: No module named 'vibevoice.modular.modeling_vibevoice_streaming_inference'`
**原因**：装的是 pypi 上的老版本 vibevoice。
**解决**：
```bash
pip uninstall vibevoice -y
pip install git+https://github.com/microsoft/VibeVoice.git
```

### 症状：`ModuleNotFoundError: No module named 'edge_tts'`
**解决**：
```bash
pip install edge-tts
```

---

## TTS 问题

### 症状：VibeVoice 加载 `Some weights were not initialized`
**原因**：github 源码和 HF 权重的 acoustic_tokenizer 结构不完全对齐。
**影响**：只是警告，实测不影响实际推理输出。可以忽略。

### 症状：VibeVoice `flash_attention_2 failed`
**原因**：没装 flash_attn 包（RTX 50 系列编译不易）。
**解决**：V3 会自动回退到 `sdpa`，速度稍慢但可用。如需最佳速度：
```bash
pip install flash-attn --no-build-isolation
```

### 症状：Qwen3-TTS `cannot import name 'auto_docstring' from 'transformers.utils'`
**原因**：Qwen3-TTS 需要 transformers 4.57+，但 VibeVoice 只兼容 4.51.3。
**取舍**：
- 用 VibeVoice → Qwen 不可用
- 用 Qwen → VibeVoice 不可用（装 transformers 4.57.3 即可）
V3 默认保留 VibeVoice + edge-tts 组合。

### 症状：中文 TTS 听起来像外国人说中文
**原因**：默认配置下，如果 `default_engine=vibevoice` 且用户强制走 VibeVoice，它确实会这样（官方承认中文实验性）。
**解决**：改 `config/config.yaml`：
```yaml
tts:
  default_engine: auto  # 或 edge
  auto_route:
    chinese: edge  # 或 qwen（如果已装 transformers 4.57）
```

### 症状：edge-tts 超时
**原因**：网络问题或微软服务限流。
**解决**：检查网络、重试、或临时用 VibeVoice（英文）。

---

## GPU 问题

### 症状：`CUDA out of memory`
**原因**：VibeVoice + Qwen3-TTS + ComfyUI 同时占 GPU。
**解决**：
1. 只启用一个本地 TTS 引擎：`config.yaml` 里把 `qwen.enabled: false`
2. 或者关闭 ComfyUI
3. 或者升级到更大显存的 GPU

### 症状：`torch.cuda.is_available() == False` 但我有 GPU
**原因**：装的是 CPU 版 torch。
**解决**：
```bash
pip uninstall torch torchvision torchaudio -y
pip install torch torchvision torchaudio --index-url https://download.pytorch.org/whl/cu128
```

---

## 前端问题

### 症状：浏览器打开显示 "无法访问此网站"
**排查**：
1. Vite 窗口有没有报错？
2. 端口是不是 5173？`config/config.yaml` 里改过吗？
3. `cd v3/frontend && npx vite --host` 手动启动看看

### 症状：前端 console 报 CORS 错误
**原因**：后端 CORS 配置问题或前端域名不在白名单。
**解决**：V3 默认 `CORS(app)` 允许所有，如果仍报错，检查是否启动了两套不同版本的 v3 后端。

### 症状：录音按钮点了没反应
**原因**：浏览器未授予麦克风权限。
**解决**：地址栏左侧锁图标 → 麦克风 → 允许。必须是 https 或 localhost 才能用 MediaRecorder。

---

## 模型下载问题

### 症状：`download_models.bat` 下载超慢
**原因**：HuggingFace 国内访问慢。
**解决**：
- 用镜像：`set HF_ENDPOINT=https://hf-mirror.com` 再跑
- 或者手动从镜像 git clone：`git clone https://hf-mirror.com/microsoft/VibeVoice-Realtime-0.5B`

### 症状：voice presets git clone 失败
**原因**：GitHub 访问问题。
**解决**：
- 设置 git proxy：`git config --global http.proxy http://127.0.0.1:7890`
- 或者手动下载 https://github.com/microsoft/VibeVoice/tree/main/demo/voices/streaming_model 到 `v3/models/voices/`

---

## 最后一招

把 `v3/.plan/V3_REFACTOR.md` 的"风险与降级"表发给作者或 GitHub Issue。附上：
1. `start.bat` 完整输出
2. `python -c "import torch; print(torch.__version__, torch.cuda.is_available())"`
3. `pip list | findstr -i "flask vibevoice edge qwen torch transformers"`
