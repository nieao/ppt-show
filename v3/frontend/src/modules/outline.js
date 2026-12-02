/**
 * 大纲管理模块 (T5)
 * 负责大纲渲染、翻页、编辑、删除、自动朗读等功能
 */
import { state, on, emit, getState, setState, API } from '../store.js';

// ===== 演讲稿缓存（独立于 standbyCache） =====
const _speechCache = {};
let _speechGenerating = new Set();

/**
 * 渲染大纲（序号+标题+缩略列表）
 */
export function renderOutline() {
  const num = document.getElementById('outlineNum');
  const titleEl = document.getElementById('outlineTitle');
  const info = document.getElementById('pageInfo');
  const toc = document.getElementById('outlineToc');

  const outlineItems = getState('outlineItems');
  let outlineIndex = getState('outlineIndex');

  if (outlineItems.length === 0) {
    num.textContent = '00';
    titleEl.textContent = '开始演讲后自动生成标题';
    info.textContent = '0 / 0';
    toc.innerHTML = '<div class="toc-label">OUTLINE</div>';
    return;
  }

  const idx = Math.max(0, Math.min(outlineIndex, outlineItems.length - 1));
  setState('outlineIndex', idx);
  num.textContent = String(idx + 1).padStart(2, '0');

  // 支持 "主标题 — 副标题" 格式
  const rawTitle = outlineItems[idx];
  const dashIdx = rawTitle.indexOf(' — ');
  if (dashIdx > 0) {
    const main = rawTitle.substring(0, dashIdx);
    const sub = rawTitle.substring(dashIdx + 3);
    titleEl.innerHTML = `${main}<br><span style="font-size:0.85rem;color:rgba(250,250,250,0.35);font-weight:300;letter-spacing:0.06em;display:block;margin-top:8px">${sub}</span>`;
  } else {
    titleEl.textContent = rawTitle;
  }
  info.textContent = `${idx + 1} / ${outlineItems.length}`;

  const autoTitles = getState('autoTitles');
  toc.innerHTML = '<div class="toc-label">OUTLINE</div>' +
    outlineItems.map((t, i) => {
      const tocTitle = t.indexOf(' — ') > 0 ? t.substring(0, t.indexOf(' — ')) : t;
      return `<div class="toc-item ${i === idx ? 'active' : ''}" data-idx="${i}">
        <span class="toc-dot"></span>${tocTitle}${autoTitles.has(t) ? '<span class="auto-tag">AUTO</span>' : ''}
      </div>`;
    }).join('');

  // 为 toc-item 绑定点击事件（替代 inline onclick）
  toc.querySelectorAll('.toc-item').forEach(item => {
    item.addEventListener('click', () => {
      const i = parseInt(item.dataset.idx, 10);
      goOutline(i);
    });
  });
}

/**
 * 跳转到指定大纲
 */
export function goOutline(i) {
  setState('outlineIndex', i);
  renderOutline();
  emit('outline:changed', { index: i });
  autoSpeakSlide(i);
}

/**
 * 上一页
 */
export function prevOutline() {
  const outlineIndex = getState('outlineIndex');
  if (outlineIndex > 0) {
    const newIdx = outlineIndex - 1;
    setState('outlineIndex', newIdx);
    renderOutline();
    emit('outline:changed', { index: newIdx });
    autoSpeakSlide(newIdx);
  }
}

/**
 * 下一页
 */
export function nextOutline() {
  const outlineIndex = getState('outlineIndex');
  const outlineItems = getState('outlineItems');
  if (outlineIndex < outlineItems.length - 1) {
    const newIdx = outlineIndex + 1;
    setState('outlineIndex', newIdx);
    renderOutline();
    emit('outline:changed', { index: newIdx });
    autoSpeakSlide(newIdx);
  }
}

/**
 * 翻页后自动朗读当前页内容
 */
export function autoSpeakSlide(idx) {
  // Demo 播放中由 PlaybackEngine 统一控制朗读，避免与 AI 生成内容冲突
  if (getState('demoRunning')) return;
  const ttsEnabled = getState('ttsEnabled');
  if (!ttsEnabled) { console.log('[autoSpeak] TTS未开启'); return; }

  const outlineItems = getState('outlineItems');
  const title = outlineItems[idx];
  if (!title) { console.log('[autoSpeak] 无标题, idx=', idx); return; }
  console.log(`[autoSpeak] 页${idx}: "${title}"`);

  // 优先级1：远控提纲的 speech 字段
  const outline = window._remoteOutline;
  if (outline && outline.sections && outline.sections[idx]) {
    const sec = outline.sections[idx];
    if (sec.speech) {
      console.log('[autoSpeak] 使用 speech:', sec.speech.substring(0, 30));
      emit('tts:speak', sec.speech);
      return;
    }
    if (sec.bullets && sec.bullets.length > 0) {
      const txt = sec.bullets.join('。');
      console.log('[autoSpeak] 使用 bullets:', txt.substring(0, 30));
      emit('tts:speak', txt);
      return;
    }
  }

  // 优先级2：演讲稿缓存
  if (_speechCache[title]) {
    console.log('[autoSpeak] 使用演讲稿缓存');
    emit('tts:speak', _speechCache[title]);
    return;
  }

  // 优先级3：AI 内容历史（只用长于40字的内容）
  const titleContents = getState('titleContents');
  if (titleContents[title] && titleContents[title].length > 0) {
    const lastContent = titleContents[title][titleContents[title].length - 1];
    if (lastContent.length > 40) {
      console.log('[autoSpeak] 使用 titleContents');
      emit('tts:speak', lastContent);
      return;
    }
  }

  // 优先级4：用 LLM 即时生成一段演讲稿再朗读
  console.log('[autoSpeak] 生成演讲稿...');
  _generateAndSpeak(title, idx);
}

/**
 * 生成演讲稿并朗读
 */
async function _generateAndSpeak(title, idx) {
  // 如果已有缓存，直接用
  if (_speechCache[title]) {
    emit('tts:speak', _speechCache[title]);
    return;
  }
  // 防止重复生成
  if (_speechGenerating.has(title)) {
    emit('tts:speak', title);
    return;
  }
  _speechGenerating.add(title);

  try {
    const knowledge = document.getElementById('knowledge')?.value || '';
    const res = await fetch(API.LLM, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        title: title,
        transcript: `你正在做一场直播演讲，当前主题是"${title}"。请生成一段80-150字的演讲话术，口语化，像主播对着观众聊天说话，自然过渡，有开场有收尾。不要用任何格式符号。`,
        knowledge: knowledge,
        tone: 'roast',
        provider: getState('currentProvider'),
        level: getState('currentLevel'),
        system_mode: getState('systemMode'),
      }),
    });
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
          if (d.text) fullText += d.text;
          if (d.done) break;
        } catch(e) {}
      }
    }
    fullText = fullText.trim();
    if (fullText && fullText.length > 10) {
      _speechCache[title] = fullText;
      emit('tts:speak', fullText);
    } else {
      emit('tts:speak', title);
    }
  } catch(e) {
    console.error('[autoSpeak] 生成失败:', e);
    emit('tts:speak', title);
  } finally {
    _speechGenerating.delete(title);
  }
}

/**
 * 编辑大纲项（抽屉内）
 */
export function editOutlineItem(i) {
  const li = document.querySelector(`.ol-i[data-idx="${i}"]`);
  if (!li) return;
  const outlineItems = getState('outlineItems');
  const autoTitles = getState('autoTitles');
  const titleTranscripts = getState('titleTranscripts');
  const titleContents = getState('titleContents');
  const standbyCache = getState('standbyCache');
  const oldText = outlineItems[i];
  li.innerHTML = `<input class="ol-edit-input" value="${oldText}" />`;
  const input = li.querySelector('input');
  input.focus(); input.select();

  function commit() {
    const newText = input.value.trim();
    if (newText && newText !== oldText) {
      // 更新关联数据
      if (titleTranscripts[oldText]) { titleTranscripts[newText] = titleTranscripts[oldText]; delete titleTranscripts[oldText]; }
      if (titleContents[oldText]) { titleContents[newText] = titleContents[oldText]; delete titleContents[oldText]; }
      if (standbyCache[oldText]) { standbyCache[newText] = standbyCache[oldText]; delete standbyCache[oldText]; }
      autoTitles.delete(oldText);
      outlineItems[i] = newText;
    }
    renderOutline();
    emit('drawer:render');
  }
  input.addEventListener('blur', commit);
  input.addEventListener('keydown', (e) => {
    if (e.key === 'Enter') { e.preventDefault(); input.blur(); }
    if (e.key === 'Escape') { input.value = oldText; input.blur(); }
  });
}

/**
 * 删除大纲项
 */
export function deleteOutlineItem(i) {
  const outlineItems = getState('outlineItems');
  const autoTitles = getState('autoTitles');
  const titleTranscripts = getState('titleTranscripts');
  const titleContents = getState('titleContents');
  const standbyCache = getState('standbyCache');
  let outlineIndex = getState('outlineIndex');

  const t = outlineItems[i];
  delete titleTranscripts[t]; delete titleContents[t]; delete standbyCache[t];
  autoTitles.delete(t);
  outlineItems.splice(i, 1);

  if (outlineIndex >= outlineItems.length) outlineIndex = outlineItems.length - 1;
  if (outlineIndex < 0) outlineIndex = -1;
  setState('outlineIndex', outlineIndex);

  renderOutline();
  emit('drawer:render');
}

/**
 * 初始化大纲模块
 */
export function init() {
  console.log('[outline] 模块初始化');

  // 双击左侧大标题进入编辑模式
  const titleEl = document.getElementById('outlineTitle');
  if (titleEl) {
    titleEl.addEventListener('dblclick', () => {
      const outlineItems = getState('outlineItems');
      const outlineIndex = getState('outlineIndex');
      if (outlineItems.length === 0) return;
      const curText = outlineItems[outlineIndex];
      const input = document.createElement('input');
      input.type = 'text';
      input.className = 'outline-title-input';
      input.value = curText;
      titleEl.style.display = 'none';
      titleEl.parentNode.insertBefore(input, titleEl.nextSibling);
      input.focus();
      input.select();

      function commit() {
        const newText = input.value.trim();
        if (newText && newText !== curText) {
          const titleTranscripts = getState('titleTranscripts');
          const titleContents = getState('titleContents');
          const standbyCache = getState('standbyCache');
          const autoTitles = getState('autoTitles');
          if (titleTranscripts[curText]) { titleTranscripts[newText] = titleTranscripts[curText]; delete titleTranscripts[curText]; }
          if (titleContents[curText]) { titleContents[newText] = titleContents[curText]; delete titleContents[curText]; }
          if (standbyCache[curText]) { standbyCache[newText] = standbyCache[curText]; delete standbyCache[curText]; }
          autoTitles.delete(curText);
          outlineItems[outlineIndex] = newText;
        }
        input.remove();
        titleEl.style.display = '';
        renderOutline();
      }
      input.addEventListener('blur', commit);
      input.addEventListener('keydown', (e) => {
        if (e.key === 'Enter') { e.preventDefault(); input.blur(); }
        if (e.key === 'Escape') { input.value = curText; input.blur(); }
      });
    });
  }

  // 键盘翻页
  document.addEventListener('keydown', (e) => {
    if (e.target.tagName === 'INPUT' || e.target.tagName === 'TEXTAREA') return;
    // 幻灯片模态框打开时不拦截
    const modal = document.getElementById('slideshowModal');
    if (modal && modal.classList.contains('open')) return;

    if (['ArrowLeft', 'ArrowUp', 'ArrowRight', 'ArrowDown'].includes(e.key)) {
      e.preventDefault();
    }
    if (e.key === 'ArrowLeft' || e.key === 'ArrowUp') prevOutline();
    if (e.key === 'ArrowRight' || e.key === 'ArrowDown') nextOutline();
  });

  // 初始渲染
  renderOutline();

  // 监听外部事件（playback、topic-expand 等驱动大纲切换）
  on('outline:render', () => renderOutline());
  on('outline:goto', (data) => {
    const idx = typeof data === 'number' ? data : (data?.index ?? 0);
    goOutline(idx);
  });
  on('outline:prev', () => prevOutline());
  on('outline:next', () => nextOutline());

  // 用户点击「朗读：开」按钮 → 立刻朗读当前页
  on('tts:enabled', ({ index }) => {
    const idx = typeof index === 'number' ? index : (getState('outlineIndex') >= 0 ? getState('outlineIndex') : 0);
    console.log(`[outline] 收到 tts:enabled，朗读第 ${idx} 页`);
    autoSpeakSlide(idx);
  });
}
