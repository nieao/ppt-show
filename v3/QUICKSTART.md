# 🚀 PPT Show V3 — 三步上手

面向**零经验**用户。照做就能跑起来。

---

## 第一步：装好基础软件（只做一次）

你的电脑需要有这三个：

| 软件 | 下载地址 | 最低版本 |
|---|---|---|
| **Python** | https://www.python.org/downloads/ | 3.10+ |
| **Node.js** | https://nodejs.org/ | 18+ |
| **Git** | https://git-scm.com/downloads | 任意 |

**重要**：装 Python 时一定要勾选 **"Add Python to PATH"** 这个选项！

验证装好了：打开"命令提示符"（Win+R 输入 `cmd`），依次输入：

```
python --version
node --version
git --version
```

每行都应该看到版本号，不能有 "不是内部命令" 这种报错。

---

## 第二步：下载模型（只做一次，约 2GB）

进入 `v3/` 目录，**双击 `download_models.bat`**。

脚本会自动下载：
- VibeVoice-Realtime-0.5B 模型（约 2 GB）
- 25 个语音音色文件（约 50 MB）
- VibeVoice Python 包（从 GitHub）

首次下载需要几分钟到十几分钟，取决于网速。下载完成后窗口会显示：

```
All downloads complete!
You can now run start.bat
```

> **网不好？** 这一步可以跳过。`start.bat` 里 VibeVoice 失败会自动降级到 edge-tts（微软云端免费），也能正常用，只是英文 TTS 质量稍差一些。

---

## 第三步：启动！

**双击 `start.bat`**。

脚本会依次检查 10 项环境：

```
[1/10] Checking Python...     ✅
[2/10] Checking Node.js...    ✅
[3/10] Checking config...     ✅
[4/10] Checking ports...      ✅
[5/10] Checking Python deps...✅
[6/10] Checking VibeVoice...  ✅
[7/10] Checking model files...✅
[8/10] Checking frontend...   ✅
[9/10] Starting backend...    ✅
[10/10] Starting frontend...  ✅
```

全绿之后，浏览器会**自动打开** http://localhost:5173。

---

## 🎯 现在你能做什么

- **演讲模式** — 左上角选"演讲"，点录音按钮，对着麦克风讲话，AI 实时给你金句和梗图
- **教师模式** — 选"教师"，输入课题，点"一键生成"自动生成带知识拓扑图的课件
- **聊天模式** — 选"聊天"，输入对话，AI 补充洞察
- **改配置** — 打开 `config/config.yaml`，按注释改（比如切换默认 TTS 引擎），重启生效

---

## 🛑 怎么关闭

双击 `stop.bat`，会停掉所有四个服务。或者直接关掉弹出的四个黑色命令窗口也行。

---

## ❌ 常见问题

### 1. `start.bat` 一闪而过，看不到报错

右键 `start.bat` → "编辑"，在最上面看看有没有特殊字符导致语法错误。或者打开 cmd 手动 `cd` 到 v3 目录，输入 `start.bat` 运行，就能看到完整输出。

### 2. 端口被占用

脚本会自动杀掉占用进程。如果反复失败，重启电脑或手动改 `config/config.yaml` 里的 `ports` 段。

### 3. VibeVoice 加载失败

通常是 `flash_attention_2` 没装，脚本会**自动回退到 SDPA**，功能正常但速度稍慢。可以忽略。

如果是 `ModuleNotFoundError: vibevoice`，手动装：
```
pip install git+https://github.com/microsoft/VibeVoice.git
```

### 4. 中文 TTS 听起来奇怪

**这是 VibeVoice 官方限制**——它主要支持英文，中文是实验性的。V3 的默认配置已经让中文自动走 edge-tts（微软云端，免费+稳定）。

如果你想用阿里 Qwen3-TTS 的中文音色（7 种真人级），需要先解决 transformers 版本问题：
```
pip install transformers==4.57.3
```
（但这会让 VibeVoice 无法加载，二选一）

### 5. 完全跑不起来

看 `docs/TROUBLESHOOTING.md` 的详细排查流程。
