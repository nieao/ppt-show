/**
 * AI 生成模块 (T7)
 * 备选内容预生成、AI 内容生成、自动标题生成、打字机效果
 */
import { state, on, emit, getState, setState, API, SC, FALLBACK_TIMEOUT } from '../store.js';

/**
 * 备选内容预生成（当前页）
 */
export async function pregenStandby() {
  const outlineItems = getState('outlineItems');
  const outlineIndex = getState('outlineIndex');
  const standbyCache = getState('standbyCache');
  const standbyGenerating = getState('standbyGenerating');

  const title = outlineItems[outlineIndex];
  if (!title || standbyCache[title] || standbyGenerating.has(title)) return;

  const knowledgeEl = document.getElementById('knowledgeArea');
  const knowledge = knowledgeEl ? knowledgeEl.value : '';
  if (!knowledge.trim()) return;

  standbyGenerating.add(title);
  console.log(`[备选] 预生成: ${title}`);

  try {
    const res = await fetch(API.LLM, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        title,
        transcript: `请围绕"${title}"这个主题，基于知识库内容生成演讲补充要点`,
        knowledge,
      }),
    });
    const reader = res.body.getReader();
    const dec = new TextDecoder();
    let text = '';
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      for (const line of dec.decode(value).split('\n')) {
        if (!line.startsWith('data: ')) continue;
        try {
          const d = JSON.parse(line.slice(6));
          if (d.text) text += d.text;
        } catch {}
      }
    }
    if (text.trim()) {
      standbyCache[title] = text.trim();
      console.log(`[备选] 完成: ${title} (${text.length}字)`);
    }
  } catch (e) {
    console.error(`[备选] 失败: ${title}`, e);
  }
  standbyGenerating.delete(title);
  pregenNext();
}

/**
 * 预生成下一段备选内容
 */
function pregenNext() {
  const outlineIndex = getState('outlineIndex');
  const outlineItems = getState('outlineItems');
  const standbyCache = getState('standbyCache');
  const standbyGenerating = getState('standbyGenerating');

  const nextIdx = outlineIndex + 1;
  if (nextIdx < outlineItems.length) {
    const nextTitle = outlineItems[nextIdx];
    if (!standbyCache[nextTitle] && !standbyGenerating.has(nextTitle)) {
      const knowledgeEl = document.getElementById('knowledgeArea');
      const knowledge = knowledgeEl ? knowledgeEl.value : '';
      if (knowledge.trim()) {
        setTimeout(() => {
          if (!standbyCache[nextTitle]) {
            const savedIdx = getState('outlineIndex');
            setState('outlineIndex', nextIdx, true); // 静默，不触发事件
            pregenStandby();
            setState('outlineIndex', savedIdx, true);
          }
        }, 2000);
      }
    }
  }
}

/**
 * 显示备选内容（打字机效果）
 */
export function showStandby(body, meta, text, label) {
  const chars = [...text];
  let i = 0;
  const area = document.getElementById('aiArea');
  function tick() {
    if (i >= chars.length) { meta.textContent = `备选 / ${chars.length} 字`; return; }
    const batch = Math.min(3, chars.length - i);
    for (let j = 0; j < batch; j++) mcA(body, chars[i++]);
    if (area) area.scrollTop = area.scrollHeight;
    setTimeout(tick, 30);
  }
  tick();
}

/**
 * AI 内容生成（带上下文窗口 + 超时降级）
 * 注意：此函数为占位初始实现，具体逻辑在系统模式切换时重新定义
 */
export async function genAI(transcript, contextText) {
  // 通过事件触发，由具体的系统模式处理器实现
  emit('ai:generate', { transcript, contextText });
}

/**
 * 后台调用 /summarize 自动生成标题
 */
export async function autoGenerateTitle(transcript, content, cardIdx) {
  const outlineItems = getState('outlineItems');
  const autoTitles = getState('autoTitles');
  const titleTranscripts = getState('titleTranscripts');
  const titleContents = getState('titleContents');

  try {
    console.log('[标题] 自动生成中...');
    const res = await fetch(API.SUMMARIZE, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        transcript,
        content,
        existing_titles: outlineItems,
      }),
    });
    const data = await res.json();
    if (data.title) {
      const title = data.title;
      console.log(`[标题] 自动生成: ${title}`);
      autoTitles.add(title);
      outlineItems.push(title);

      let outlineIndex = getState('outlineIndex');
      if (outlineIndex < 0) {
        setState('outlineIndex', 0);
      } else {
        setState('outlineIndex', outlineItems.length - 1);
      }

      // 记录内容到新标题下
      titleTranscripts[title] = [transcript];
      titleContents[title] = [content];

      emit('outline:render');
      // 更新卡片标签
      const labelEl = document.querySelector(`#ab${cardIdx}`)?.previousElementSibling;
      if (labelEl) labelEl.textContent = `${String(cardIdx).padStart(2,'0')} / ${title}`;
    }
  } catch (e) { console.error('[标题] 自动生成失败:', e); }
}

// ===== 打字机效果内部状态 =====
let _lastWasBr = false;
let _mcCount = 0;

/**
 * 打字机效果：逐字渐显
 */
export function mcA(el, ch) {
  // 先处理换行和空格
  if (ch === '\n') {
    if (_lastWasBr) return;
    _lastWasBr = true;
    el.appendChild(document.createElement('br'));
    return;
  }
  _lastWasBr = false;
  if (ch === ' ') { el.appendChild(document.createTextNode(' ')); return; }

  // 过滤符号和 emoji
  const code = ch.codePointAt(0);
  const isCJK = code >= 0x4E00 && code <= 0x9FFF;
  const isCJKPunct = (code >= 0x3000 && code <= 0x303F) || (code >= 0xFF00 && code <= 0xFFEF);
  const isASCII = code >= 0x21 && code <= 0x7E;
  if (!(isCJK || isCJKPunct || isASCII)) return;
  if ('`~!@$%^&*#>|\\[]{}=+'.includes(ch)) return;

  const s = document.createElement('span');
  s.className = 'mc s0';
  s.textContent = ch;
  el.appendChild(s);

  // 每个字依次延迟，从下往上缓慢渐显
  const delay = (_mcCount++) * 40;
  setTimeout(() => { s.className = 'mc s2'; }, delay + 50);
}

/**
 * 重置打字机计数器（新卡片时调用）
 */
export function resetMcCount() {
  _mcCount = 0;
  _lastWasBr = false;
}

/**
 * 初始化 AI 生成模块
 */
export function init() {
  console.log('[ai-generator] 模块初始化');

  // 监听转写完成事件，触发 AI 生成
  on('transcript:ready', ({ transcript, contextText }) => {
    genAI(transcript, contextText);
  });
}
