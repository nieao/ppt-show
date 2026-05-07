/**
 * 话题一键展开模块 (T11)
 * 职责：SSE 调后端 /expand_topic 展开话题，按模式填充到 UI
 *       支持提纲模式（只填大纲）和 Demo 模式（调 PlaybackEngine 播放）
 */
import { state, on, emit, getState, setState, API,
  CHAT_DEMO_TONE_SEQUENCE } from '../store.js';
import { PlaybackEngine, playback } from './playback.js';

// ===== 工具函数 =====
function sleep(ms) { return new Promise(r => setTimeout(r, ms)); }

// ===== 模块状态 =====
let _topicExpanding = false;

// ===== 话题一键展开 =====
// opts: { topic?: string 覆盖输入框, mode?: string 强制模式, onProgress?: (msg) => void, onChunk?: (totalText, charCount) => void }
export async function expandTopic(fillMode, opts = {}) {
  let topic = opts.topic;
  if (!topic) {
    const input = document.getElementById('topicInput');
    topic = input ? input.value.trim() : '';
    if (!topic) { input?.focus(); return; }
  }
  if (_topicExpanding) return;

  _topicExpanding = true;
  const progress = document.getElementById('topicProgress');
  const progressText = document.getElementById('topicProgressText');
  const outlineBtn = document.getElementById('topicOutlineBtn');
  const demoBtn = document.getElementById('topicDemoBtn');
  if (outlineBtn) outlineBtn.disabled = true;
  if (demoBtn) demoBtn.disabled = true;
  if (progress) progress.style.display = '';
  const setMsg = (m) => {
    if (progressText) progressText.textContent = m;
    opts.onProgress?.(m);
  };
  setMsg('正在连接 AI...');

  const mode = opts.mode || getState('systemMode');
  if (opts.mode && getState('systemMode') !== opts.mode) {
    emit('toolbar:setSystemMode', opts.mode);
    await sleep(300);
  }

  try {
    const llmProvider = getState('llmProvider') || 'claude-cli';
    const res = await fetch(`/expand_topic`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ topic, mode, provider: llmProvider }),
    });

    const reader = res.body.getReader();
    const dec = new TextDecoder();
    let fullText = '';
    let lastReportTs = 0;
    setMsg('AI 正在生成中...');

    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      fullText += dec.decode(value);
      // 流式回调（最多每 80ms 一次，避免渲染抖动）
      const now = Date.now();
      if (opts.onChunk && now - lastReportTs > 80) {
        opts.onChunk(fullText, fullText.length);
        lastReportTs = now;
      }
    }
    opts.onChunk?.(fullText, fullText.length);

    // 解析 SSE 数据
    let result = null;
    for (const line of fullText.split('\n')) {
      if (!line.startsWith('data: ')) continue;
      try {
        const d = JSON.parse(line.slice(6));
        if (d.error) throw new Error(d.error);
        if (d.result) result = d.result;
      } catch (e) {
        if (e.message && !e.message.includes('JSON')) throw e;
      }
    }

    if (!result) throw new Error('未收到有效结果');

    setMsg('内容生成完成，正在填充...');
    await sleep(300);

    if (mode === 'speech') {
      await _fillSpeechContent(result, fillMode);
    } else if (mode === 'teacher') {
      await _fillTeacherContent(result, fillMode);
    } else if (mode === 'chat') {
      await _fillChatContent(result, fillMode);
    }

    setMsg(fillMode === 'demo' ? '演示播放中...' : '提纲已填充，开始录音即可');
    opts.onComplete?.(result);
    if (progress) setTimeout(() => { progress.style.display = 'none'; }, 3000);

  } catch (e) {
    console.error('[话题展开] 失败:', e);
    setMsg(`失败: ${e.message}`);
    opts.onError?.(e);
    if (progress) setTimeout(() => { progress.style.display = 'none'; }, 5000);
  } finally {
    _topicExpanding = false;
    if (outlineBtn) outlineBtn.disabled = false;
    if (demoBtn) demoBtn.disabled = false;
  }
}

// ===== 演讲模式填充 =====
async function _fillSpeechContent(data, fillMode) {
  // data: { outline: [...], knowledge: "...", transcripts: [[...], ...] }
  if (getState('systemMode') !== 'speech') emit('toolbar:setSystemMode', 'speech');
  await sleep(300);

  // 填充提纲
  setState('outlineItems', data.outline || []);
  setState('outlineIndex', 0);
  emit('outline:render');

  // 填充知识库
  if (data.knowledge) {
    document.getElementById('knowledgeArea').value = data.knowledge;
  }

  // 同步热词
  emit('drawer:syncHW');

  if (fillMode === 'demo' && data.transcripts) {
    // Demo 模式：通过 PlaybackEngine 状态机播放
    emit('drawer:close');
    await sleep(500);
    emit('meme:genFirst');
    await sleep(1000);

    const outlineItems = getState('outlineItems');
    const tones = ['easy', 'meme', 'pro', 'roast', 'easy', 'meme'];
    const sections = PlaybackEngine.buildSections({
      outline: outlineItems,
      transcripts: data.transcripts,
      tones: tones.slice(0, outlineItems.length),
      mode: 'speech',
    });

    await playback.start(sections, { mode: 'speech' });
  } else {
    // 提纲模式：只填充，关闭抽屉
    emit('drawer:close');
  }
}

// ===== 教师模式填充 =====
async function _fillTeacherContent(data, fillMode) {
  if (getState('systemMode') !== 'teacher') emit('toolbar:setSystemMode', 'teacher');
  await sleep(300);

  setState('outlineItems', data.outline || []);
  setState('outlineIndex', 0);
  emit('outline:render');

  if (data.knowledge) {
    document.getElementById('knowledgeArea').value = data.knowledge;
  }

  emit('topology:generate');
  await sleep(500);

  if (fillMode === 'demo' && data.transcripts) {
    // Demo 模式：通过 PlaybackEngine 状态机播放
    emit('drawer:close');
    await sleep(500);
    emit('meme:genFirst');
    await sleep(1000);

    const outlineItems = getState('outlineItems');
    const tones = data.tones || ['teach_example', 'teach_quote', 'teach_script'];
    const levels = data.levels || [];
    const sections = PlaybackEngine.buildSections({
      outline: outlineItems,
      transcripts: data.transcripts,
      tones: tones,
      levels: levels,
      mode: 'teacher',
    });

    await playback.start(sections, { mode: 'teacher' });
  } else {
    emit('drawer:close');
  }
}

// ===== 聊天模式填充 =====
async function _fillChatContent(data, fillMode) {
  if (getState('systemMode') !== 'chat') emit('toolbar:setSystemMode', 'chat');
  await sleep(300);

  // 更新左侧标题
  document.getElementById('outlineNum').textContent = '';
  document.getElementById('outlineTitle').textContent = data.title || '话题讨论';

  if (fillMode === 'demo' && data.dialogue) {
    // Demo 模式：通过 PlaybackEngine 状态机播放
    emit('drawer:close');
    await sleep(500);

    const area = document.getElementById('aiArea');
    area.innerHTML = '';
    setState('chatInsightCount', 0);
    document.getElementById('tLines').innerHTML = '';

    const toneSeq = data.tones || CHAT_DEMO_TONE_SEQUENCE;
    const sections = PlaybackEngine.buildChatSections({
      title: data.title || '话题讨论',
      dialogue: data.dialogue,
      tones: toneSeq,
    });

    await playback.start(sections, { mode: 'chat' });
  } else {
    // 提纲模式：聊天模式只填标题，等用户真人录音
    emit('drawer:close');
  }
}

// ===== 模块初始化 =====
export function init() {
  console.log('[topic-expand] 模块初始化');

  // 绑定抽屉中的展开按钮
  const outlineBtn = document.getElementById('topicOutlineBtn');
  const demoBtn = document.getElementById('topicDemoBtn');

  if (outlineBtn) {
    outlineBtn.addEventListener('click', () => expandTopic('outline'));
  }
  if (demoBtn) {
    demoBtn.addEventListener('click', () => expandTopic('demo'));
  }

  // 监听外部触发的展开事件
  on('topic:expand', ({ fillMode }) => {
    expandTopic(fillMode || 'outline');
  });
}
