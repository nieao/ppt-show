/**
 * TTS 语音合成模块 (T9)
 * 职责：文本转语音播放、音频解锁、句子拆分入队、预加载缓存
 */
import { state, on, emit, getState, setState, API } from '../store.js';

// ===== 模块内部状态 =====
// 预加载缓存：text → Promise<Blob>
const _ttsBlobCache = new Map();

// ===== 音频上下文解锁（解决浏览器 autoplay 限制）=====
function _unlockAudio() {
  if (getState('audioUnlocked')) return;
  try {
    const ctx = new (window.AudioContext || window.webkitAudioContext)();
    const buf = ctx.createBuffer(1, 1, 22050);
    const src = ctx.createBufferSource();
    src.buffer = buf;
    src.connect(ctx.destination);
    src.start(0);
    setState('audioUnlocked', true);
    setState('audioCtxTTS', ctx);
    console.log('[TTS] 音频已解锁');
  } catch (e) {
    console.warn('[TTS] 音频解锁失败（headless/无音频设备）:', e.message);
  }
}

// ===== 开关 TTS =====
export function toggleTTS() {
  // 用户点击时立即解锁音频
  _unlockAudio();

  const enabled = !getState('ttsEnabled');
  setState('ttsEnabled', enabled);
  const btn = document.getElementById('ttsBtn');
  if (btn) btn.textContent = enabled ? '朗读：开' : '朗读：关';
  console.log(`[TTS] ${enabled ? '开启' : '关闭'}`);

  if (enabled) {
    // 开启朗读时，通知外部可以读当前页
    const idx = getState('outlineIndex');
    emit('tts:enabled', { index: idx >= 0 ? idx : 0 });
  } else {
    // 关闭时清空队列、停止当前播放
    setState('ttsQueue', []);
    setState('ttsSpeaking', false);
    _ttsBlobCache.clear();
    const audio = getState('currentAudio');
    if (audio) {
      try { audio.pause(); } catch (e) {}
      setState('currentAudio', null);
    }
  }
}

// ===== 发送 TTS 请求并播放 =====
export async function speakText(text) {
  if (!getState('ttsEnabled') || !text || text.length < 2) return;

  const queue = getState('ttsQueue');
  // 按句号/问号/感叹号/分号拆分成短句，逐句入队
  const sentences = text
    .replace(/([。！？；\n])/g, '$1|SPLIT|')
    .split('|SPLIT|')
    .map(s => s.trim())
    .filter(s => s.length >= 2);

  if (sentences.length === 0) {
    queue.push(text.substring(0, 200));
  } else {
    // 相邻短句合并，每段不超过 80 字（TTS 效果最佳区间）
    let buf = '';
    for (const s of sentences) {
      if (buf.length + s.length > 80) {
        if (buf) queue.push(buf);
        buf = s;
      } else {
        buf += s;
      }
    }
    if (buf) queue.push(buf);
  }

  setState('ttsQueue', queue, true); // 静默更新，不触发事件
  _prefetchQueue(); // 入队时立即开始预加载
  if (!getState('ttsSpeaking')) processQueue();
}

// ===== 缓存管理 =====
function _ensureBlobCached(text) {
  // 确保某句话的音频已在请求/缓存中
  if (_ttsBlobCache.has(text)) return _ttsBlobCache.get(text);
  const p = fetch(API.TTS, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    // 固定 edge 引擎，防止 auto 路由在中英混排句子时切换引擎导致声音变化
    body: JSON.stringify({ text, engine: 'edge', voice: 'zh-CN-XiaoxiaoNeural' }),
  }).then(r => r.ok ? r.blob() : null).catch(() => null);
  _ttsBlobCache.set(text, p);
  // 缓存最多保留20条
  if (_ttsBlobCache.size > 20) {
    const firstKey = _ttsBlobCache.keys().next().value;
    _ttsBlobCache.delete(firstKey);
  }
  return p;
}

// ===== 预取队列 =====
function _prefetchQueue() {
  // 预加载队列前3句
  const queue = getState('ttsQueue');
  for (let i = 0; i < Math.min(3, queue.length); i++) {
    _ensureBlobCached(queue[i]);
  }
}

// ===== 处理播放队列 =====
export async function processQueue() {
  const queue = getState('ttsQueue');
  if (queue.length === 0) {
    setState('ttsSpeaking', false);
    // 队列空了 → 通知外部（自动翻页等）
    if (getState('ttsEnabled') && getState('autoSpeakMode')) {
      const idx = getState('outlineIndex');
      const items = getState('outlineItems');
      if (idx < items.length - 1) {
        setTimeout(() => {
          if (getState('ttsEnabled') && getState('autoSpeakMode')) {
            emit('tts:queueEmpty'); // 由 outline 模块监听，执行翻页
          }
        }, 500);
      }
    }
    return;
  }

  setState('ttsSpeaking', true);
  const text = queue.shift();
  setState('ttsQueue', queue, true);

  // 立即预加载队列里后续几句
  _prefetchQueue();

  try {
    console.log(`[TTS] 播放: ${text.substring(0, 30)}...`);
    // 通知外部：开始播放这一行（recorder 监听此事件显示同步字幕）
    emit('tts:line-start', { text });

    // 从缓存获取音频（可能已经预加载好了）
    const blob = await _ensureBlobCached(text);
    if (!blob) { console.error('[TTS] 音频获取失败'); processQueue(); return; }

    const url = URL.createObjectURL(blob);
    const audio = new Audio(url);
    setState('currentAudio', audio);

    audio.onended = () => {
      URL.revokeObjectURL(url);
      setState('currentAudio', null);
      processQueue();
    };
    audio.onerror = () => {
      URL.revokeObjectURL(url);
      setState('currentAudio', null);
      processQueue();
    };

    audio.play().catch(e => {
      console.error('[TTS] 播放被阻止:', e);
      setState('currentAudio', null);
      processQueue();
    });
  } catch (e) {
    console.error('[TTS] 异常:', e);
    processQueue();
  }
}

// ===== 模块初始化 =====
export function init() {
  // 绑定 TTS 按钮
  const ttsBtn = document.getElementById('ttsBtn');
  if (ttsBtn) {
    // 同步按钮文字到当前状态（默认开）
    ttsBtn.textContent = getState('ttsEnabled') ? '朗读：开' : '朗读：关';
    ttsBtn.addEventListener('click', toggleTTS);
  }

  // 注册音频解锁（首次用户交互时触发）
  const unlockEvents = ['click', 'touchstart', 'keydown'];
  const unlockOnce = () => {
    _unlockAudio();
    unlockEvents.forEach(ev => document.removeEventListener(ev, unlockOnce));
  };
  unlockEvents.forEach(ev => document.addEventListener(ev, unlockOnce, { once: true }));

  // 监听外部事件：朗读文本（兼容 string 或 {text}）
  on('tts:speak', (data) => {
    const text = typeof data === 'string' ? data : (data?.text || '');
    if (text) speakText(text);
  });
  on('tts:speakText', (data) => {
    const text = typeof data === 'string' ? data : (data?.text || '');
    if (text) speakText(text);
  });

  // 监听外部事件：中断播放
  on('tts:interrupt', () => {
    setState('ttsQueue', []);
    setState('ttsSpeaking', false);
    const audio = getState('currentAudio');
    if (audio) {
      try { audio.pause(); } catch (e) {}
      setState('currentAudio', null);
    }
  });

  console.log('[tts] 模块初始化完成');
}
