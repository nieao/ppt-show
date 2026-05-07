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
 * AI 内容生成（带上下文窗口 + 流式渲染到 aiArea）
 */
const TONE_LABEL = {
  easy: '金句', meme: '举例', pro: '解释', roast: '汇总',
  teach_example: '范例', teach_quote: '金句', teach_script: '讲稿', teach_quiz: '测验',
  chat_data: '数据', chat_expand: '延展', chat_counter: '反驳', chat_action: '行动',
};

function _createAiCard(tone) {
  const area = document.getElementById('aiArea');
  if (!area) return null;
  // 清掉空状态
  const empty = area.querySelector('.ai-empty');
  if (empty) empty.remove();
  const label = TONE_LABEL[tone] || 'AI';
  const card = document.createElement('div');
  card.className = 'ai-card';
  card.innerHTML = `
    <div class="ai-card-label">${label}</div>
    <div class="ai-card-body"></div>
    <div class="ai-card-meta"></div>
  `;
  area.appendChild(card);
  // 保留最近 3 张
  const cards = area.querySelectorAll('.ai-card');
  if (cards.length > 3) cards[0].remove();
  return card;
}

export async function genAI(transcript, contextText) {
  const outlineItems = getState('outlineItems') || [];
  const outlineIndex = getState('outlineIndex') || 0;
  const title = outlineItems[outlineIndex] || '';
  const tone = getState('currentTone') || 'easy';
  const level = getState('currentLevel') || 4;
  const systemMode = getState('systemMode') || 'speech';
  const knowledge = document.getElementById('knowledgeArea')?.value || '';
  const llmProvider = getState('llmProvider') || 'claude-cli';

  const card = _createAiCard(tone);
  if (!card) return;
  const body = card.querySelector('.ai-card-body');
  const meta = card.querySelector('.ai-card-meta');

  try {
    const res = await fetch('/generate', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        title, transcript, knowledge, tone, provider: llmProvider, level,
        system_mode: systemMode,
      }),
    });
    if (!res.ok) {
      body.textContent = `生成失败 (${res.status})`;
      return;
    }
    const reader = res.body.getReader();
    const dec = new TextDecoder();
    let fullText = '';
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      for (const line of dec.decode(value).split('\n')) {
        if (!line.startsWith('data: ')) continue;
        try {
          const d = JSON.parse(line.slice(6));
          if (d.text) {
            fullText += d.text;
            body.textContent = fullText;
          }
          if (d.error) body.textContent = `错误: ${d.error}`;
        } catch {}
      }
    }
    if (meta) meta.textContent = `${fullText.length} 字 · ${TONE_LABEL[tone] || tone}`;

    // 记录到 titleContents
    const titleContents = getState('titleContents') || {};
    if (!titleContents[title]) titleContents[title] = [];
    titleContents[title].push(fullText);
  } catch (e) {
    console.error('[AI 生成] 失败:', e);
    if (body) body.textContent = `生成失败: ${e.message}`;
  }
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
 * V4 聊天模式洞察卡片
 * v3 路径里 ai:generateChatInsight 事件无监听 → 卡片空跑（隐藏 bug）。
 * V4 默认仍保持 v3 行为不变；只有开启「高级模式」时此 listener 才会激活，
 * 走 /gen_chat_insight 路由 + max_chars=150 收紧字数。
 */
export async function genChatInsight(transcript, contextText) {
  const tone = getState('currentTone') || 'chat_data';
  const provider = getState('currentProvider') || 'cloud';
  const advanced = getState('advancedMode');

  const card = _createAiCard(tone);
  if (!card) return;
  const body = card.querySelector('.ai-card-body');
  const meta = card.querySelector('.ai-card-meta');

  const payload = {
    transcript,
    context: contextText || '',
    tone,
    provider,
  };
  if (advanced) payload.max_chars = 150;

  try {
    const res = await fetch('/gen_chat_insight', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    if (!res.ok) { body.textContent = `生成失败 (${res.status})`; return; }
    const reader = res.body.getReader();
    const dec = new TextDecoder();
    let fullText = '';
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      for (const line of dec.decode(value).split('\n')) {
        if (!line.startsWith('data: ')) continue;
        try {
          const d = JSON.parse(line.slice(6));
          if (d.text) {
            fullText += d.text;
            body.textContent = fullText;
          }
          if (d.error) body.textContent = `错误: ${d.error}`;
        } catch {}
      }
    }
    if (meta) {
      const limit = advanced ? '· 150 字内' : '';
      meta.textContent = `${fullText.length} 字 · ${TONE_LABEL[tone] || tone} ${limit}`;
    }
    setState('chatInsightCount', (getState('chatInsightCount') || 0) + 1, true);
  } catch (e) {
    console.error('[聊天洞察] 失败:', e);
    if (body) body.textContent = `生成失败: ${e.message}`;
  }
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

  // 监听 playback 驱动的 AI 生成（每段批次触发）
  on('ai:generate', ({ transcript, contextText }) => {
    genAI(transcript, contextText);
  });

  // V4 高级模式：聊天洞察卡片
  // 关闭高级模式时此 listener 不做事 → 行为对齐 v3（卡片不出现）
  on('ai:generateChatInsight', ({ transcript, contextText }) => {
    if (!getState('advancedMode')) return;
    genChatInsight(transcript, contextText);
  });
}
