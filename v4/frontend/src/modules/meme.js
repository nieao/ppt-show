/**
 * 梗图系统模块 (T8)
 * 梗图模式切换、预生成、快速生成、完整生成、Gallery、Slideshow
 */
import { state, on, emit, getState, setState, API } from '../store.js';

// ===== 工具函数 =====
function sleep(ms) { return new Promise(r => setTimeout(r, ms)); }

function escapeHTML(str) {
  const div = document.createElement('div');
  div.textContent = str;
  return div.innerHTML;
}

/**
 * 梗图模式切换（批量预生成 / 实时生成）
 */
export function setMemeMode(mode) {
  setState('memeMode', mode);
  localStorage.setItem('memeMode', mode);
  document.querySelectorAll('#tbmMemeMode .tbm-mode-btn').forEach(btn => {
    btn.classList.toggle('active', btn.dataset.meme === mode);
  });
  console.log(`[梗图] 模式切换: ${mode}`);

  const comfyuiAvailable = getState('comfyuiAvailable');
  const outlineItems = getState('outlineItems');

  if (mode === 'batch' && comfyuiAvailable && outlineItems.length > 0) {
    // 切到批量模式，立即开始预生成还没生成的
    pregenAllMemes();
  } else if (mode === 'realtime' && comfyuiAvailable && outlineItems.length > 0) {
    // 切到实时模式，保证第一张图存在
    pregenFirstMeme();
  }
}

/**
 * 构建梗图 prompt
 */
function _buildMemePrompt(title) {
  const mainTitle = title.indexOf(' — ') > 0 ? title.substring(0, title.indexOf(' — ')) : title;
  return `abstract concept of "${mainTitle}", white chalk sketch on pure black background, hand-drawn minimalist line art, no text no words no letters no characters no numbers no symbols, single simple object or metaphor, bold white strokes only`;
}

/**
 * 切换大纲时提前生成梗图（快速模式）
 */
export function pregenMemeForTitle() {
  const outlineItems = getState('outlineItems');
  const outlineIndex = getState('outlineIndex');
  const comfyuiAvailable = getState('comfyuiAvailable');
  const memeItems = getState('memeItems');

  const title = outlineItems[outlineIndex];
  if (!title || !comfyuiAvailable) return;
  if (memeItems.some(m => m.title === title && m.status !== 'error')) return;
  triggerMemeQuick(_buildMemePrompt(title), title);
}

/**
 * 只预生成第一张（实时模式启动时调用）
 */
function pregenFirstMeme() {
  const comfyuiAvailable = getState('comfyuiAvailable');
  const outlineItems = getState('outlineItems');
  const memeItems = getState('memeItems');

  if (!comfyuiAvailable || outlineItems.length === 0) return;
  const title = outlineItems[0];
  if (memeItems.some(m => m.title === title && m.status !== 'error')) return;
  triggerMemeQuick(_buildMemePrompt(title), title);
}

/**
 * 启动时批量预生成所有大纲的抽象手绘图
 */
async function pregenAllMemes() {
  const memeMode = getState('memeMode');
  if (memeMode !== 'batch') return; // 实时模式不批量

  const pregenRunning = getState('pregenRunning');
  const comfyuiAvailable = getState('comfyuiAvailable');
  const outlineItems = getState('outlineItems');
  const memeItems = getState('memeItems');

  if (pregenRunning || !comfyuiAvailable || outlineItems.length === 0) return;
  setState('pregenRunning', true);

  // 收集所有还没生成过的标题
  const pending = [];
  for (const title of outlineItems) {
    if (memeItems.some(m => m.title === title && m.status !== 'error')) continue;
    pending.push(title);
  }
  if (pending.length === 0) { setState('pregenRunning', false); return; }

  console.log(`[预生成] 批量提交 ${pending.length} 张图到 ComfyUI 队列`);

  // 并行提交所有任务到 ComfyUI 队列，然后并行轮询
  const tasks = pending.map(title => _pregenOne(_buildMemePrompt(title), title));

  await Promise.allSettled(tasks);
  setState('pregenRunning', false);
  console.log(`[预生成] 全部完成`);
}

/**
 * 单个预生成任务（提交 + 轮询）
 */
async function _pregenOne(prompt, title) {
  const memeItems = getState('memeItems');
  // 去重检查
  if (memeItems.some(m => m.title === title && m.status !== 'error')) return;

  const memeIdx = memeItems.length;
  const item = { quote: '', prompt, imageUrl: '', transcript: '', title, cardIdx: -1, status: 'generating' };
  memeItems.push(item);
  console.log(`[预生成] #${memeIdx} 提交: ${title}`);

  try {
    const imgRes = await fetch(API.GEN_IMAGE, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ prompt, engine: getState('imageEngine') || 'comfyui' }),
    });
    const imgData = await imgRes.json();
    if (imgData.error) { item.status = 'error'; return; }

    const promptId = imgData.prompt_id;
    item.status = 'polling';

    // 轮询等待完成
    for (let i = 0; i < 180; i++) {
      await sleep(1500);
      try {
        const statusRes = await fetch(`${API.GEN_IMAGE_STATUS}/${promptId}`);
        const statusData = await statusRes.json();
        if (statusData.status === 'done') {
          item.imageUrl = statusData.image_url;
          item.status = 'done';
          // 如果当前页面正好是这个标题，立即显示
          const outlineItems = getState('outlineItems');
          const outlineIndex = getState('outlineIndex');
          if (outlineItems[outlineIndex] === title) {
            showMemeThumbnail(memeIdx);
          }
          console.log(`[预生成] #${memeIdx} 完成: ${title}`);
          return;
        } else if (statusData.status === 'error') {
          item.status = 'error';
          return;
        }
      } catch { /* 继续轮询 */ }
    }
    item.status = 'error';
    console.warn(`[预生成] #${memeIdx} 超时: ${title}`);
  } catch (e) {
    console.error(`[预生成] #${memeIdx} 异常:`, e);
    item.status = 'error';
  }
}

/**
 * 快速梗图生成（跳过金句提取，直接提交 ComfyUI）
 */
export async function triggerMemeQuick(prompt, title) {
  const comfyuiAvailable = getState('comfyuiAvailable');
  if (!comfyuiAvailable) return;

  const memeItems = getState('memeItems');
  const memeIdx = memeItems.length;
  const item = { quote: '', prompt, imageUrl: '', transcript: '', title, cardIdx: -1, status: 'generating' };
  memeItems.push(item);
  console.log(`[梗图-快速] #${memeIdx} 直接生成: ${title}`);

  try {
    const imgRes = await fetch(API.GEN_IMAGE, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ prompt, engine: getState('imageEngine') || 'comfyui' }),
    });
    const imgData = await imgRes.json();
    if (imgData.error) { item.status = 'error'; return; }
    const promptId = imgData.prompt_id;
    item.status = 'polling';

    for (let i = 0; i < 120; i++) {
      await sleep(1000);
      try {
        const statusRes = await fetch(`${API.GEN_IMAGE_STATUS}/${promptId}`);
        const statusData = await statusRes.json();
        if (statusData.status === 'done') {
          item.imageUrl = statusData.image_url;
          item.status = 'done';
          showMemeThumbnail(memeIdx);
          console.log(`[梗图-快速] 完成: ${item.imageUrl}`);
          return;
        } else if (statusData.status === 'error') {
          item.status = 'error';
          return;
        }
      } catch {}
    }
  } catch (e) {
    console.error('[梗图-快速] 异常:', e);
    item.status = 'error';
  }
}

/**
 * 完整梗图生成（提取金句 + ComfyUI 生成）
 */
export async function triggerMemeGeneration(transcript, content, title, cardIdx) {
  const comfyuiAvailable = getState('comfyuiAvailable');
  if (!comfyuiAvailable) {
    console.log('[梗图] ComfyUI 不可用，跳过');
    return;
  }

  const memeMode = getState('memeMode');
  // 批量模式下不走实时生成（已经预生成了）
  if (memeMode === 'batch') {
    console.log('[梗图] 批量模式，跳过实时生成');
    return;
  }
  if (!transcript || transcript.length < 4) return;

  const memeItems = getState('memeItems');
  // 如果该标题已有预生成或进行中的图片，跳过重复生成
  if (memeItems.some(m => m.title === title && m.status !== 'error')) {
    console.log(`[梗图] ${title} 已有图片，跳过`);
    return;
  }

  const memeIdx = memeItems.length;
  const item = { quote: '', prompt: '', imageUrl: '', transcript, title, cardIdx, status: 'extracting' };
  memeItems.push(item);

  console.log(`[梗图] #${memeIdx} 开始: ${title}`);

  // 第1步：提取金句 + 图片描述
  try {
    const res = await fetch(`${API.LLM_BASE}/golden_quote`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ transcript, content, title }),
    });
    const data = await res.json();
    if (data.error) { updateMemeStatus(memeIdx, '金句提取失败'); return; }

    item.quote = data.quote || '';
    item.prompt = data.prompt || '';
    item.status = 'generating';
    updateMemeStatus(memeIdx, '生成梗图中...');
    console.log(`[梗图] 金句: ${item.quote}`);

    // 第2步：调用 ComfyUI 生成图片
    const imgRes = await fetch(API.GEN_IMAGE, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ prompt: item.prompt, engine: getState('imageEngine') || 'comfyui' }),
    });
    const imgData = await imgRes.json();
    if (imgData.error) { updateMemeStatus(memeIdx, `生成失败: ${imgData.error}`); return; }

    const promptId = imgData.prompt_id;

    // 第3步：轮询等待图片完成
    item.status = 'polling';
    for (let i = 0; i < 120; i++) {
      await sleep(1000);
      try {
        const statusRes = await fetch(`${API.GEN_IMAGE_STATUS}/${promptId}`);
        const statusData = await statusRes.json();
        if (statusData.status === 'done') {
          item.imageUrl = statusData.image_url;
          item.status = 'done';
          showMemeThumbnail(memeIdx);
          console.log(`[梗图] 完成: ${item.imageUrl}`);
          return;
        } else if (statusData.status === 'error') {
          updateMemeStatus(memeIdx, '生成失败');
          return;
        }
        // pending, 继续轮询
        updateMemeStatus(memeIdx, `生成中... ${i+1}s`);
      } catch { /* 继续轮询 */ }
    }
    updateMemeStatus(memeIdx, '生成超时');
  } catch (e) {
    console.error('[梗图] 异常:', e);
    updateMemeStatus(memeIdx, '异常');
  }
}

/**
 * 更新梗图状态文本
 */
export function updateMemeStatus(idx, text) {
  const el = document.getElementById(`meme-status-${idx}`);
  if (el) el.textContent = text;
}

/**
 * 显示梗图缩略图到左侧区域
 */
export function showMemeThumbnail(idx) {
  const memeItems = getState('memeItems');
  const item = memeItems[idx];
  if (!item || !item.imageUrl) { console.warn('[梗图] 无效:', idx, item); return; }

  const el = document.getElementById('leftMeme');
  if (!el) { console.warn('[梗图] leftMeme 元素不存在'); return; }

  console.log('[梗图] 显示图片:', item.imageUrl);
  const img = new Image();
  img.style.opacity = '0';
  img.onload = function() {
    console.log('[梗图] 图片加载成功，显示');
    img.style.opacity = '1';
  };
  img.onerror = function() {
    console.error('[梗图] 图片加载失败:', item.imageUrl);
    img.style.opacity = '1';
    img.style.border = '2px solid red';
  };
  img.src = item.imageUrl;
  el.innerHTML = '';
  el.appendChild(img);
}

/**
 * 根据当前大纲更新左侧梗图
 */
export function updateLeftMemeForOutline() {
  const outlineItems = getState('outlineItems');
  const outlineIndex = getState('outlineIndex');
  const memeItems = getState('memeItems');

  const title = outlineItems[outlineIndex] || '';
  const match = [...memeItems].reverse().find(m => m.title === title && m.status === 'done');
  if (match) {
    showMemeThumbnail(memeItems.indexOf(match));
  }
  // 当前页没有梗图时保留上一张（不清空）
}

/**
 * 打开梗图墙 Gallery
 */
export function openGallery() {
  const memeItems = getState('memeItems');
  const grid = document.getElementById('galleryGrid');
  if (!grid) return;

  const done = memeItems.filter(m => m.status === 'done');
  if (done.length === 0) {
    grid.innerHTML = '<div style="grid-column:1/-1;text-align:center;color:var(--gray-500);font-size:0.9rem;padding:80px 0">暂无梗图，开始演讲后自动生成</div>';
  } else {
    grid.innerHTML = done.map((item, i) => {
      const realIdx = memeItems.indexOf(item);
      const displayQuote = item.quote || '';
      return `<div class="gallery-card" data-meme-idx="${realIdx}" style="transition-delay:${i*0.08}s">
        <img src="${item.imageUrl}" alt="" />
        <div class="gallery-card-info">
          <div class="gallery-card-quote">${escapeHTML(displayQuote)}</div>
          <div class="gallery-card-num">${String(i+1).padStart(2,'0')} / ${item.title || 'UNTITLED'}</div>
        </div>
      </div>`;
    }).join('');

    // 绑定点击事件（替代 inline onclick）
    grid.querySelectorAll('.gallery-card').forEach(card => {
      card.addEventListener('click', () => {
        const idx = parseInt(card.dataset.memeIdx, 10);
        openSlideshow(idx);
      });
    });

    // 逐个入场动画
    setTimeout(() => {
      document.querySelectorAll('.gallery-card').forEach(c => c.classList.add('reveal'));
    }, 50);
  }
  document.getElementById('galleryOverlay')?.classList.add('open');
}

/**
 * 关闭梗图墙
 */
export function closeGallery() {
  document.getElementById('galleryOverlay')?.classList.remove('open');
}

/**
 * 打开幻灯片播放
 */
export function openSlideshow(memeIdx) {
  setState('ssCurrentIdx', memeIdx);
  renderSlide();
  document.getElementById('slideshowModal')?.classList.add('open');
  closeGallery();
}

/**
 * 关闭幻灯片
 */
export function closeSlideshow() {
  document.getElementById('slideshowModal')?.classList.remove('open');
}

/**
 * 幻灯片导航
 */
export function ssNav(dir) {
  const memeItems = getState('memeItems');
  const ssCurrentIdx = getState('ssCurrentIdx');
  // 只在有图片的 item 之间导航
  const doneIndices = memeItems.map((m, i) => m.status === 'done' ? i : -1).filter(i => i >= 0);
  if (doneIndices.length === 0) return;
  const curPos = doneIndices.indexOf(ssCurrentIdx);
  let newPos = curPos + dir;
  if (newPos < 0) newPos = doneIndices.length - 1;
  if (newPos >= doneIndices.length) newPos = 0;
  setState('ssCurrentIdx', doneIndices[newPos]);
  renderSlide();
}

/**
 * 渲染当前幻灯片
 */
export function renderSlide() {
  const memeItems = getState('memeItems');
  const ssCurrentIdx = getState('ssCurrentIdx');
  const item = memeItems[ssCurrentIdx];
  if (!item) return;
  const doneIndices = memeItems.map((m, i) => m.status === 'done' ? i : -1).filter(i => i >= 0);
  const pos = doneIndices.indexOf(ssCurrentIdx) + 1;

  const ssImage = document.getElementById('ssImage');
  const ssQuote = document.getElementById('ssQuote');
  const ssTranscript = document.getElementById('ssTranscript');
  const ssCounter = document.getElementById('ssCounter');

  if (ssImage) ssImage.src = item.imageUrl;
  if (ssQuote) ssQuote.textContent = item.quote;
  if (ssTranscript) ssTranscript.textContent = item.transcript;
  if (ssCounter) ssCounter.textContent = `${pos} / ${doneIndices.length}`;
}

/**
 * 初始化梗图模块
 */
export function init() {
  console.log('[meme] 模块初始化');

  // 默认假设 ComfyUI 可用，失败时由请求端处理（避免 pregenFirstMeme 直接 return）
  setState('comfyuiAvailable', true, true);

  // 键盘控制幻灯片
  document.addEventListener('keydown', (e) => {
    const modal = document.getElementById('slideshowModal');
    if (!modal || !modal.classList.contains('open')) return;
    if (e.key === 'Escape') closeSlideshow();
    if (e.key === 'ArrowLeft') ssNav(-1);
    if (e.key === 'ArrowRight') ssNav(1);
  });

  // ESC 关闭画廊
  document.addEventListener('keydown', (e) => {
    const overlay = document.getElementById('galleryOverlay');
    if (overlay && overlay.classList.contains('open') && e.key === 'Escape') {
      closeGallery();
    }
  });

  // 恢复梗图模式按钮状态
  const memeMode = getState('memeMode');
  if (memeMode !== 'batch') {
    document.querySelectorAll('#tbmMemeMode .tbm-mode-btn').forEach(btn => {
      btn.classList.toggle('active', btn.dataset.meme === memeMode);
    });
  }

  // 监听大纲变更事件，触发梗图预生成和更新
  on('outline:changed', ({ index }) => {
    updateLeftMemeForOutline();
    pregenMemeForTitle();
  });

  // playback / topic-expand / book 等模块触发的梗图事件
  on('meme:genFirst', () => pregenFirstMeme());
  on('meme:pregenStandby', () => pregenFirstMeme());
  on('meme:pregenForTitle', () => pregenMemeForTitle());
  on('meme:openGallery', () => openGallery());
  on('meme:closeGallery', () => closeGallery());
  on('meme:update', () => updateLeftMemeForOutline());

  // 页面加载后根据梗图模式自动预生成
  setTimeout(() => {
    const mode = getState('memeMode');
    if (mode === 'batch') pregenAllMemes();
    else pregenFirstMeme();
  }, 2000);
}
