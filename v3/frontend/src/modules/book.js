/**
 * 书籍导入模块 (T15)
 * 职责：上传书籍文件解析、选择章节、生成教学内容
 *       支持提纲模式和自学 Demo 模式
 */
import { state, on, emit, getState, setState, API } from '../store.js';
import { PlaybackEngine, playback } from './playback.js';

// ===== 工具函数 =====
function sleep(ms) { return new Promise(r => setTimeout(r, ms)); }

// ===== 模块状态 =====
let _bookId = null;
let _bookChapters = [];

// ===== 上传书籍 =====
export async function uploadBook(input) {
  const file = input.files[0];
  if (!file) return;

  const progress = document.getElementById('bookProgress');
  const progressText = document.getElementById('bookProgressText');
  const chaptersDiv = document.getElementById('bookChapters');
  const hint = document.getElementById('bookFileHint');

  progress.style.display = '';
  chaptersDiv.style.display = 'none';
  progressText.textContent = `正在解析 ${file.name}...`;
  hint.textContent = file.name;

  const formData = new FormData();
  formData.append('file', file);

  try {
    const res = await fetch(`${API.LLM_BASE}/api/book/upload`, {
      method: 'POST',
      body: formData,
    });
    const data = await res.json();
    if (data.error) throw new Error(data.error);

    _bookId = data.book_id;
    _bookChapters = data.chapters || [];

    // 显示章节列表
    document.getElementById('bookTitle').textContent = data.title;
    document.getElementById('bookMeta').textContent = `${data.char_count} 字 / ${data.chapter_count} 章`;

    const listEl = document.getElementById('bookChapterList');
    listEl.innerHTML = _bookChapters.map((ch, i) => `
      <label class="ol-i" style="cursor:pointer">
        <input type="checkbox" checked data-idx="${i}" style="accent-color:var(--warm)" />
        <span class="ol-d"></span>
        <span class="ol-t">${ch.title}</span>
        <span style="margin-left:auto;font-size:0.68rem;color:var(--gray-500)">${ch.char_count}字</span>
      </label>
    `).join('');

    progress.style.display = 'none';
    chaptersDiv.style.display = '';
    progressText.textContent = '解析完成';

  } catch (e) {
    progressText.textContent = `解析失败: ${e.message}`;
    setTimeout(() => { progress.style.display = 'none'; }, 5000);
  }

  // 清空 input 以便重复选择同一文件
  input.value = '';
}

// ===== 生成教学内容 =====
export async function generateBookLesson(fillMode) {
  if (!_bookId) return;

  // 获取选中的章节
  const checkboxes = document.querySelectorAll('#bookChapterList input[type=checkbox]:checked');
  const indices = Array.from(checkboxes).map(cb => parseInt(cb.dataset.idx));
  if (indices.length === 0) {
    document.getElementById('bookProgressText').textContent = '请至少选择一个章节';
    document.getElementById('bookProgress').style.display = '';
    setTimeout(() => { document.getElementById('bookProgress').style.display = 'none'; }, 3000);
    return;
  }

  const progress = document.getElementById('bookProgress');
  const progressText = document.getElementById('bookProgressText');
  const genBtn = document.getElementById('bookGenBtn');
  const demoBtn = document.getElementById('bookDemoBtn');
  genBtn.disabled = demoBtn.disabled = true;
  progress.style.display = '';
  progressText.textContent = `正在生成教学内容（${indices.length} 章）...`;

  const currentLevel = getState('currentLevel');

  try {
    const res = await fetch(`${API.LLM_BASE}/api/book/generate`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        book_id: _bookId,
        chapters: indices,
        level: currentLevel,
        max_chapters: 10,
      }),
    });

    const reader = res.body.getReader();
    const dec = new TextDecoder();
    let fullText = '';
    let result = null;

    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      fullText += dec.decode(value);

      // 实时解析进度
      for (const line of fullText.split('\n')) {
        if (!line.startsWith('data: ')) continue;
        try {
          const d = JSON.parse(line.slice(6));
          if (d.progress === 'chapter') {
            progressText.textContent = `正在生成第 ${d.index + 1} 章: ${d.title}`;
          } else if (d.progress === 'done') {
            progressText.textContent = `第 ${d.index + 1} 章完成: ${d.title}`;
          } else if (d.progress === 'complete' && d.result) {
            result = d.result;
          }
        } catch {}
      }
      // 只保留最后未处理的部分
      const lastNewline = fullText.lastIndexOf('\n');
      if (lastNewline > 0) fullText = fullText.substring(lastNewline + 1);
    }

    if (!result) throw new Error('未收到生成结果');

    progressText.textContent = '生成完成，正在填充...';

    // 切换到教师模式
    if (getState('systemMode') !== 'teacher') emit('toolbar:setSystemMode', 'teacher');
    await sleep(300);

    // 填充提纲
    setState('outlineItems', result.outline || []);
    setState('outlineIndex', 0);
    emit('outline:render');

    // 填充知识库
    if (result.knowledge) {
      document.getElementById('knowledgeArea').value = result.knowledge;
    }

    // 生成拓扑图
    emit('topology:generate');

    if (fillMode === 'demo' && result.transcripts) {
      // 自学模式：用 PlaybackEngine 自动播放
      emit('drawer:close');
      await sleep(500);
      emit('meme:genFirst');
      await sleep(1000);

      const sections = PlaybackEngine.buildSections({
        outline: result.outline,
        transcripts: result.transcripts,
        tones: result.tones || [],
        levels: result.levels || [],
        mode: 'teacher',
      });

      await playback.start(sections, { mode: 'teacher' });
    } else {
      // 提纲模式：只填充
      emit('drawer:close');
    }

    progressText.textContent = fillMode === 'demo' ? '自学播放中...' : '提纲已填充，开始教学';
    setTimeout(() => { progress.style.display = 'none'; }, 3000);

  } catch (e) {
    console.error('[书籍] 生成失败:', e);
    progressText.textContent = `失败: ${e.message}`;
    setTimeout(() => { progress.style.display = 'none'; }, 5000);
  } finally {
    genBtn.disabled = demoBtn.disabled = false;
  }
}

// ===== 模块初始化 =====
export function init() {
  console.log('[book] 模块初始化');

  // 绑定文件上传 input
  const bookFileInput = document.getElementById('bookFileInput');
  if (bookFileInput) {
    bookFileInput.addEventListener('change', (e) => uploadBook(e.target));
  }

  // 绑定生成按钮
  const genBtn = document.getElementById('bookGenBtn');
  const demoBtn = document.getElementById('bookDemoBtn');
  if (genBtn) genBtn.addEventListener('click', () => generateBookLesson('outline'));
  if (demoBtn) demoBtn.addEventListener('click', () => generateBookLesson('demo'));

  // 监听外部事件
  on('book:upload', ({ input }) => uploadBook(input));
  on('book:generate', ({ fillMode }) => generateBookLesson(fillMode || 'outline'));
}
