/**
 * 录音 + ASR 模块 (T6)
 * AudioWorklet + VAD 录音系统、WAV 编码、ASR 发送、转写累积
 * 借鉴 RealtimeSTT: RMS VAD + 前置缓冲 + 更短静默阈值
 * 借鉴百聆: AudioWorklet 直出 WAV，跳过 ffmpeg
 * 借鉴 Pipecat: 转写累积触发 LLM
 */
import { state, on, emit, getState, setState, API, VAD, ACCUM } from '../store.js';

// ===== 模块内部状态 =====
let aStream = null;
let aCtx = null;
let workletNode = null;
let analyserNode = null;
let isSpeaking = false;
let silenceStart = 0;
let speechStart = 0;
let preBuffer = [];       // 前置环形缓冲（0.5s）
let speechBuffer = [];    // 当前语音段 PCM
let nativeSampleRate = 48000;

// 转写累积缓冲（借鉴 Pipecat 的 Frame 累积机制）
let transcriptAccum = [];
let lastTranscriptTime = 0;
let lastLLMTriggerTime = 0;
let accumTimer = null;
let recentTranscripts = [];

// 录音状态
let recording = false;
let startTime = 0;
let timerInterval = null;

// ===== DOM 元素引用 =====
let rBtn, rStat, rTime;

/**
 * 开始录音
 */
async function startRec() {
  try {
    aStream = await navigator.mediaDevices.getUserMedia({
      audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true }
    });
    recording = true;
    setState('recording', true);
    startTime = Date.now();
    setState('startTime', startTime);
    isSpeaking = false;

    // 创建 AudioContext（尝试 16kHz，失败则用默认采样率）
    try {
      aCtx = new AudioContext({ sampleRate: 16000 });
    } catch {
      aCtx = new AudioContext();
    }
    nativeSampleRate = aCtx.sampleRate;
    console.log(`[音频] 采样率: ${nativeSampleRate}Hz`);

    const src = aCtx.createMediaStreamSource(aStream);

    // Analyser 用于 UI 音量显示
    analyserNode = aCtx.createAnalyser();
    analyserNode.fftSize = 512;
    analyserNode.smoothingTimeConstant = 0.3;
    src.connect(analyserNode);

    // AudioWorklet 捕获原始 PCM（借鉴百聆的 PCM 直出方案）
    await aCtx.audioWorklet.addModule('/pcm_processor.js');
    workletNode = new AudioWorkletNode(aCtx, 'pcm-processor');
    src.connect(workletNode);

    workletNode.port.onmessage = (e) => {
      if (!recording) return;
      const pcm = e.data.pcm;

      // 前置环形缓冲（借鉴 RealtimeSTT 的 pre_recording_buffer）
      preBuffer.push(new Float32Array(pcm));
      const maxPreChunks = Math.ceil(VAD.PRE_BUFFER_DURATION * nativeSampleRate / 128);
      while (preBuffer.length > maxPreChunks) preBuffer.shift();

      // RMS 能量 VAD（比 FFT 音量更可靠）
      const rms = Math.sqrt(pcm.reduce((s, v) => s + v * v, 0) / pcm.length);
      const now = Date.now();

      if (rms >= VAD.RMS_THRESHOLD) {
        if (!isSpeaking) {
          // 语音开始：把前置缓冲加进来（不丢句首）
          isSpeaking = true; speechStart = now;
          speechBuffer = [...preBuffer]; // 包含前 0.5s
          if (rStat) rStat.textContent = '录音中...';
        } else {
          speechBuffer.push(new Float32Array(pcm));
        }
        silenceStart = 0;
      } else if (isSpeaking) {
        speechBuffer.push(new Float32Array(pcm)); // 静默部分也录进去
        if (!silenceStart) silenceStart = now;
        else if (now - silenceStart >= VAD.SILENCE_MS) cutSegment();
      }

      // 最大时长保护
      if (isSpeaking && now - speechStart >= VAD.MAX_SPEECH_MS) cutSegment();
    };

    if (rBtn) rBtn.classList.add('recording');
    if (rStat) rStat.textContent = '等待说话...';
    if (rTime) rTime.style.visibility = 'visible';

    timerInterval = setInterval(() => {
      const s = Math.floor((Date.now() - startTime) / 1000);
      if (rTime) rTime.textContent = `${String(Math.floor(s/60)).padStart(2,'0')}:${String(s%60).padStart(2,'0')}`;
    }, 200);

    const tLines = document.getElementById('tLines');
    if (tLines) tLines.innerHTML = '';
    transcriptAccum = [];
    recentTranscripts = [];
  } catch (err) {
    if (rStat) rStat.textContent = '麦克风被拒绝';
    console.error(err);
  }
}

/**
 * 切割语音段
 */
function cutSegment() {
  if (!isSpeaking) return;
  isSpeaking = false; silenceStart = 0;
  if (rStat) rStat.textContent = '等待说话...';

  const dur = Date.now() - speechStart;
  if (dur < VAD.MIN_SPEECH_MS || speechBuffer.length === 0) {
    speechBuffer = [];
    return;
  }

  // 合并 PCM 块并编码为 WAV（跳过 ffmpeg，借鉴百聆方案）
  const totalSamples = speechBuffer.reduce((s, b) => s + b.length, 0);
  const merged = new Float32Array(totalSamples);
  let offset = 0;
  for (const chunk of speechBuffer) {
    merged.set(chunk, offset);
    offset += chunk.length;
  }
  speechBuffer = [];

  // 降采样到 16kHz（如果需要）
  const pcm16k = nativeSampleRate === 16000 ? merged : downsample(merged, nativeSampleRate, 16000);

  // 编码 WAV 并发送
  const wavBlob = encodeWAV(pcm16k, 16000);
  sendASR(wavBlob);
}

/**
 * 降采样（线性插值）
 */
function downsample(buffer, fromRate, toRate) {
  if (fromRate === toRate) return buffer;
  const ratio = fromRate / toRate;
  const newLen = Math.round(buffer.length / ratio);
  const result = new Float32Array(newLen);
  for (let i = 0; i < newLen; i++) {
    const idx = i * ratio;
    const lo = Math.floor(idx);
    const hi = Math.min(lo + 1, buffer.length - 1);
    const frac = idx - lo;
    result[i] = buffer[lo] * (1 - frac) + buffer[hi] * frac;
  }
  return result;
}

/**
 * Float32 PCM → WAV Blob（16-bit）
 */
function encodeWAV(samples, sampleRate) {
  const numSamples = samples.length;
  const buffer = new ArrayBuffer(44 + numSamples * 2);
  const view = new DataView(buffer);
  // RIFF header
  writeStr(view, 0, 'RIFF');
  view.setUint32(4, 36 + numSamples * 2, true);
  writeStr(view, 8, 'WAVE');
  // fmt chunk
  writeStr(view, 12, 'fmt ');
  view.setUint32(16, 16, true);
  view.setUint16(20, 1, true);     // PCM
  view.setUint16(22, 1, true);     // mono
  view.setUint32(24, sampleRate, true);
  view.setUint32(28, sampleRate * 2, true);
  view.setUint16(32, 2, true);     // block align
  view.setUint16(34, 16, true);    // bits per sample
  // data chunk
  writeStr(view, 36, 'data');
  view.setUint32(40, numSamples * 2, true);
  for (let i = 0; i < numSamples; i++) {
    const s = Math.max(-1, Math.min(1, samples[i]));
    view.setInt16(44 + i * 2, s < 0 ? s * 0x8000 : s * 0x7FFF, true);
  }
  return new Blob([buffer], { type: 'audio/wav' });
}

function writeStr(view, offset, str) {
  for (let i = 0; i < str.length; i++) view.setUint8(offset + i, str.charCodeAt(i));
}

/**
 * 停止录音
 */
function stopRec() {
  recording = false;
  setState('recording', false);
  // 如果正在说话，先切最后一段
  if (isSpeaking) cutSegment();
  // 触发剩余累积的转写
  flushAccum();
  endRec();
}

/**
 * 结束录音，清理资源
 */
function endRec() {
  isSpeaking = false;
  if (workletNode) { workletNode.disconnect(); workletNode = null; }
  if (aStream) { aStream.getTracks().forEach(t => t.stop()); aStream = null; }
  if (aCtx) { aCtx.close(); aCtx = null; }
  clearInterval(timerInterval);
  if (accumTimer) { clearTimeout(accumTimer); accumTimer = null; }
  if (rBtn) rBtn.classList.remove('recording');
  if (rStat) rStat.textContent = '就绪';
  if (rTime) rTime.style.visibility = 'hidden';
  preBuffer = []; speechBuffer = [];
}

/**
 * 发送 WAV 到 ASR 服务
 */
async function sendASR(wavBlob) {
  try {
    const res = await fetch(API.TRANSCRIBE, {
      method: 'POST',
      headers: { 'Content-Type': 'audio/wav' },
      body: wavBlob,
    });
    const data = await res.json();

    // Silero VAD 在服务端二次验证（借鉴 RealtimeSTT 双层 VAD）
    if (data.vad === false) {
      console.log(`[VAD] 服务端判定非语音: ${data.reason || 'no_speech'}`);
      return;
    }

    if (data.text && data.text.trim()) {
      addTLine(data.text);
      // 转写累积（借鉴 Pipecat 的句子级缓冲）
      accumulateTranscript(data.text);
    }
  } catch (e) { console.error('[ASR] 请求失败:', e); }
}

/**
 * 转写累积触发 LLM（借鉴 Pipecat Frame 缓冲策略）
 */
function accumulateTranscript(text) {
  transcriptAccum.push(text);
  lastTranscriptTime = Date.now();

  recentTranscripts.push(text);
  // 聊天模式保留更多上下文（滚动窗口）
  const systemMode = getState('systemMode');
  const maxRecent = systemMode === 'chat' ? 16 : 8;
  if (recentTranscripts.length > maxRecent) recentTranscripts.shift();

  // 聊天模式每 4 句触发，其他模式每 6 句
  const flushThreshold = systemMode === 'chat' ? 4 : 6;
  if (transcriptAccum.length >= flushThreshold) {
    flushAccum();
  } else {
    // 空闲超时兜底
    if (accumTimer) clearTimeout(accumTimer);
    accumTimer = setTimeout(() => {
      if (transcriptAccum.length > 0) flushAccum();
    }, ACCUM.IDLE_MS);
  }
}

/**
 * 刷新累积缓冲，触发 AI 生成
 */
function flushAccum() {
  if (transcriptAccum.length === 0) return;
  if (accumTimer) { clearTimeout(accumTimer); accumTimer = null; }

  // 合并累积文本 + 上下文窗口
  const currentText = transcriptAccum.join('');
  const contextText = recentTranscripts.slice(0, -transcriptAccum.length).join(' ');
  transcriptAccum = [];
  lastLLMTriggerTime = Date.now();

  console.log(`[累积] 触发 LLM: ${currentText.length} 字 (上下文: ${contextText.length} 字)`);
  emit('transcript:ready', { transcript: currentText, contextText });
}

/**
 * 添加转写行到 UI
 */
export function addTLine(text) {
  const box = document.getElementById('tLines');
  if (!box) return;
  // 首次添加真实内容时清掉初始 placeholder（"等待录音..." 等淡灰提示）
  const placeholders = box.querySelectorAll('.t-line[style*="opacity:0.3"], .t-line[style*="opacity: 0.3"]');
  placeholders.forEach(p => p.remove());

  const line = document.createElement('div');
  line.className = 't-line';
  line.textContent = text;
  box.appendChild(line);
  // 只保留最近 5 条，旧的自动移除（渐隐效果靠 CSS nth-last-child）
  const lines = box.querySelectorAll('.t-line');
  if (lines.length > 5) lines[0].remove();
}

/**
 * 聊天模式专用：对话气泡展示
 */
export function addChatBubble(speaker, text) {
  const box = document.getElementById('tLines');
  if (!box) return;
  const bubble = document.createElement('div');
  bubble.className = `chat-bubble speaker-${speaker.toLowerCase()}`;
  bubble.innerHTML = `<div class="bubble-name">${speaker === 'A' ? '甲' : '乙'}</div>${text}`;
  box.appendChild(bubble);
  // 保留更多条（CSS 控制渐隐）
  const bubbles = box.querySelectorAll('.chat-bubble');
  if (bubbles.length > 10) bubbles[0].remove();
}

/**
 * ASR 开关切换
 */
export function toggleASR() {
  const asrEnabled = !getState('asrEnabled');
  setState('asrEnabled', asrEnabled);

  const btn = document.getElementById('asrBtn');
  if (btn) btn.textContent = asrEnabled ? '识别：开' : '识别：关';
  console.log(`[ASR] ${asrEnabled ? '开启' : '关闭'}`);

  if (!asrEnabled && recording) {
    // 关闭 ASR 时停止录音
    stopRec();
  }

  // 更新录音按钮外观
  if (rBtn) {
    rBtn.style.opacity = asrEnabled ? '1' : '0.25';
    rBtn.style.pointerEvents = asrEnabled ? 'auto' : 'none';
  }
  if (rStat) rStat.textContent = asrEnabled ? '就绪' : '识别已关';
}

/**
 * 初始化录音模块
 */
export function init() {
  console.log('[recorder] 模块初始化');

  // 获取 DOM 引用
  rBtn = document.getElementById('recordBtn');
  rStat = document.getElementById('recStatus');
  rTime = document.getElementById('recTime');

  // 绑定录音按钮
  if (rBtn) {
    rBtn.addEventListener('click', () => {
      if (!getState('asrEnabled')) return; // ASR 未开启，忽略点击
      if (!recording) startRec(); else stopRec();
    });
    // 默认 ASR 关，录音按钮暗化
    rBtn.style.opacity = '0.25';
    rBtn.style.pointerEvents = 'none';
  }

  // 绑定「识别」开关按钮（之前漏绑，导致按钮点了无反应）
  const asrBtn = document.getElementById('asrBtn');
  if (asrBtn) {
    asrBtn.addEventListener('click', toggleASR);
  }

  // 监听外部添加字幕（兼容 string 或 {text}）
  on('recorder:addTLine', (data) => {
    const text = typeof data === 'string' ? data : (data?.text || '');
    if (text) addTLine(text);
  });
  on('recorder:addChatBubble', (data) => {
    if (data?.speaker && data?.text) addChatBubble(data.speaker, data.text);
  });
  // TTS 开始播某行时同步显示字幕，保证音画对齐
  on('tts:line-start', (data) => {
    const text = typeof data === 'string' ? data : (data?.text || '');
    if (text) addTLine(text);
  });
}
