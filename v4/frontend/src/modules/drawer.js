/**
 * 设置抽屉 + 方案管理 + 导出 + 提词器同步模块 (T16)
 * 职责：抽屉开关、热词管理、方案保存/加载、MD/HTML 导出、提词器
 */
import { state, on, emit, getState, setState, API, EXPORT_FILTER_WORDS } from '../store.js';

// ===== 抽屉开关 =====
export function openDrawer() {
  document.getElementById('dov').classList.add('open');
  document.getElementById('drw').classList.add('open');
  renderDrw();
}

export function closeDrawer() {
  document.getElementById('dov').classList.remove('open');
  document.getElementById('drw').classList.remove('open');
}

// ===== 渲染抽屉内容 =====
export function renderDrw() {
  const curProj = getState('curProj');
  const projects = getState('projects');
  const outlineItems = getState('outlineItems');
  const outlineIndex = getState('outlineIndex');
  const autoTitles = getState('autoTitles');

  document.getElementById('projLabel').textContent = curProj;

  const ol = document.getElementById('olList');
  ol.innerHTML = outlineItems.map((t, i) =>
    `<li class="ol-i ${i === outlineIndex ? 'act' : ''}" data-idx="${i}">
      <span class="ol-d"></span>
      <span class="ol-t" data-action="goOutline" data-idx="${i}">${t}${autoTitles.has(t) ? '<span class="auto-tag">AUTO</span>' : ''}</span>
      <span class="ol-actions">
        <button class="ol-ab" data-action="editOutline" data-idx="${i}" title="编辑">&#9998;</button>
        <button class="ol-ab del" data-action="deleteOutline" data-idx="${i}" title="删除">&times;</button>
      </span>
    </li>`
  ).join('');

  // 绑定大纲项事件（事件委托）
  ol.querySelectorAll('[data-action="goOutline"]').forEach(el => {
    el.addEventListener('click', () => {
      const idx = parseInt(el.dataset.idx);
      emit('outline:goto', idx);
      renderDrw();
    });
  });
  ol.querySelectorAll('[data-action="editOutline"]').forEach(el => {
    el.addEventListener('click', (e) => {
      e.stopPropagation();
      editOutlineItem(parseInt(el.dataset.idx));
    });
  });
  ol.querySelectorAll('[data-action="deleteOutline"]').forEach(el => {
    el.addEventListener('click', (e) => {
      e.stopPropagation();
      deleteOutlineItem(parseInt(el.dataset.idx));
    });
  });

  const tags = document.getElementById('hwTags');
  tags.innerHTML = (projects[curProj] || []).map((w, i) =>
    `<span class="hw">${w}<span class="x" data-hw-idx="${i}">&times;</span></span>`
  ).join('');

  // 绑定热词删除按钮
  tags.querySelectorAll('[data-hw-idx]').forEach(el => {
    el.addEventListener('click', () => rmHW(parseInt(el.dataset.hwIdx)));
  });
}

// ===== 大纲项编辑 =====
function editOutlineItem(i) {
  const li = document.querySelector(`.ol-i[data-idx="${i}"]`);
  if (!li) return;
  const outlineItems = getState('outlineItems');
  const oldText = outlineItems[i];
  li.innerHTML = `<input class="ol-edit-input" value="${oldText}" />`;
  const input = li.querySelector('input');
  input.focus(); input.select();

  function commit() {
    const newText = input.value.trim();
    if (newText && newText !== oldText) {
      const titleTranscripts = getState('titleTranscripts');
      const titleContents = getState('titleContents');
      const standbyCache = getState('standbyCache');
      const autoTitles = getState('autoTitles');

      if (titleTranscripts[oldText]) { titleTranscripts[newText] = titleTranscripts[oldText]; delete titleTranscripts[oldText]; }
      if (titleContents[oldText]) { titleContents[newText] = titleContents[oldText]; delete titleContents[oldText]; }
      if (standbyCache[oldText]) { standbyCache[newText] = standbyCache[oldText]; delete standbyCache[oldText]; }
      autoTitles.delete(oldText);
      outlineItems[i] = newText;
    }
    emit('outline:render');
    renderDrw();
  }
  input.addEventListener('blur', commit);
  input.addEventListener('keydown', (e) => {
    if (e.key === 'Enter') { e.preventDefault(); input.blur(); }
    if (e.key === 'Escape') { input.value = oldText; input.blur(); }
  });
}

// ===== 大纲项删除 =====
function deleteOutlineItem(i) {
  const outlineItems = getState('outlineItems');
  const titleTranscripts = getState('titleTranscripts');
  const titleContents = getState('titleContents');
  const standbyCache = getState('standbyCache');
  const autoTitles = getState('autoTitles');

  const t = outlineItems[i];
  delete titleTranscripts[t]; delete titleContents[t]; delete standbyCache[t];
  autoTitles.delete(t);
  outlineItems.splice(i, 1);

  let outlineIndex = getState('outlineIndex');
  if (outlineIndex >= outlineItems.length) outlineIndex = outlineItems.length - 1;
  if (outlineIndex < 0) outlineIndex = -1;
  setState('outlineIndex', outlineIndex);

  emit('outline:render');
  renderDrw();
}

// ===== 热词管理 =====
export function addProject() {
  const inp = document.getElementById('newProjInput');
  const n = inp.value.trim();
  if (!n) return;
  const projects = getState('projects');
  if (projects[n]) return;
  projects[n] = [];
  setState('curProj', n);
  inp.value = '';
  savePJ(); renderDrw();
}

export function addHW() {
  const inp = document.getElementById('hwInput');
  const v = inp.value.trim();
  if (!v) return;
  const projects = getState('projects');
  const curProj = getState('curProj');
  if (!projects[curProj]) projects[curProj] = [];
  projects[curProj].push(v); inp.value = '';
  savePJ(); renderDrw();
}

export function rmHW(i) {
  const projects = getState('projects');
  const curProj = getState('curProj');
  projects[curProj].splice(i, 1);
  savePJ(); renderDrw();
}

export function savePJ() {
  const projects = getState('projects');
  const curProj = getState('curProj');
  localStorage.setItem('asr_projects', JSON.stringify(projects));
  localStorage.setItem('asr_cur_proj', curProj);
  syncHW();
}

export async function syncHW() {
  const projects = getState('projects');
  const curProj = getState('curProj');
  const m = {};
  (projects[curProj] || []).forEach(w => {
    if (w.includes('=')) { const [a, b] = w.split('='); m[a.trim()] = b.trim(); }
    else m[w] = w;
  });
  try {
    await fetch(`${API.HOTWORDS}`, { method: 'DELETE' });
    if (Object.keys(m).length) await fetch(`${API.HOTWORDS}`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(m) });
  } catch {}
}

// ===== 方案管理 =====
export function getSchemas() { return JSON.parse(localStorage.getItem('ppt_schemas') || '{}'); }
export function saveSchemas(s) { localStorage.setItem('ppt_schemas', JSON.stringify(s)); }

export function saveSchema() {
  const name = document.getElementById('schemaName').value.trim();
  if (!name) return;
  const schemas = getSchemas();
  schemas[name] = {
    outlineItems: [...getState('outlineItems')],
    autoTitles: [...getState('autoTitles')],
    hotwords: { ...getState('projects') },
    curProj: getState('curProj'),
    knowledge: document.getElementById('knowledgeArea').value,
    titleTranscripts: { ...getState('titleTranscripts') },
    titleContents: { ...getState('titleContents') },
    systemMode: getState('systemMode'),
    level: getState('currentLevel'),
    savedAt: new Date().toISOString(),
  };
  saveSchemas(schemas);
  document.getElementById('schemaName').value = '';
  renderSchemaList();
  console.log(`[方案] 已保存: ${name}`);
}

export function loadSchema(name) {
  const schemas = getSchemas();
  const s = schemas[name];
  if (!s) return;
  setState('outlineItems', s.outlineItems || []);
  setState('autoTitles', new Set(s.autoTitles || []));
  if (s.hotwords) { Object.assign(getState('projects'), s.hotwords); }
  if (s.curProj) setState('curProj', s.curProj);
  if (s.knowledge) document.getElementById('knowledgeArea').value = s.knowledge;
  if (s.titleTranscripts) Object.assign(getState('titleTranscripts'), s.titleTranscripts);
  if (s.titleContents) Object.assign(getState('titleContents'), s.titleContents);
  if (s.systemMode) emit('toolbar:setSystemMode', s.systemMode);
  if (s.level) emit('toolbar:setLevel', s.level);
  const outlineItems = getState('outlineItems');
  setState('outlineIndex', outlineItems.length > 0 ? 0 : -1);
  savePJ(); emit('outline:render'); renderDrw(); renderSchemaList();
  console.log(`[方案] 已加载: ${name}`);
}

export function deleteSchema(name) {
  const schemas = getSchemas();
  delete schemas[name];
  saveSchemas(schemas);
  renderSchemaList();
}

export function renderSchemaList() {
  const el = document.getElementById('schemaList');
  if (!el) return;
  const schemas = getSchemas();
  const keys = Object.keys(schemas);
  if (keys.length === 0) { el.innerHTML = ''; return; }
  el.innerHTML = keys.map(name => {
    const s = schemas[name];
    const date = s.savedAt ? new Date(s.savedAt).toLocaleString('zh-CN') : '';
    return `<div class="dr" style="margin-bottom:4px">
      <span style="font-size:0.82rem;color:var(--dark);flex:1">${name} <span style="font-size:0.68rem;color:var(--gray-500)">${date}</span></span>
      <button class="ol-ab" data-action="loadSchema" data-name="${name}" title="加载">&#8631;</button>
      <button class="ol-ab del" data-action="deleteSchema" data-name="${name}" title="删除">&times;</button>
    </div>`;
  }).join('');

  // 绑定方案操作按钮
  el.querySelectorAll('[data-action="loadSchema"]').forEach(btn => {
    btn.addEventListener('click', () => loadSchema(btn.dataset.name));
  });
  el.querySelectorAll('[data-action="deleteSchema"]').forEach(btn => {
    btn.addEventListener('click', () => deleteSchema(btn.dataset.name));
  });
}

// ===== 导出功能 =====

// 敏感词过滤
export function filterExportText(text) {
  if (!text) return text;
  let result = text;
  EXPORT_FILTER_WORDS.forEach(pat => { result = result.replace(pat, ''); });
  return result.replace(/\n{3,}/g, '\n\n').trim();
}

// 工具函数
export function escapeHTML(str) {
  const div = document.createElement('div');
  div.textContent = str;
  return div.innerHTML;
}

export function formatDateForFile() {
  const d = new Date();
  return `${d.getFullYear()}${String(d.getMonth() + 1).padStart(2, '0')}${String(d.getDate()).padStart(2, '0')}_${String(d.getHours()).padStart(2, '0')}${String(d.getMinutes()).padStart(2, '0')}`;
}

export function downloadFile(filename, content, mimeType) {
  const blob = new Blob([content], { type: mimeType });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url; a.download = filename;
  document.body.appendChild(a); a.click();
  document.body.removeChild(a);
  URL.revokeObjectURL(url);
  console.log(`[导出] ${filename}`);
}

// 导出 Markdown 文档
export function exportMD() {
  const outlineItems = getState('outlineItems');
  const titleTranscripts = getState('titleTranscripts');
  const titleContents = getState('titleContents');

  let md = `# 演讲记录\n\n`;
  md += `> 导出时间：${new Date().toLocaleString('zh-CN')}\n\n`;
  md += `---\n\n`;

  if (outlineItems.length === 0) {
    md += `*暂无大纲内容*\n`;
  } else {
    outlineItems.forEach((title, i) => {
      md += `## ${String(i + 1).padStart(2, '0')}. ${title}\n\n`;

      // 演讲转写
      const transcripts = titleTranscripts[title] || [];
      if (transcripts.length > 0) {
        md += `### 演讲内容\n\n`;
        transcripts.forEach(t => { md += `${filterExportText(t)}\n\n`; });
      }

      // AI 生成内容
      const contents = titleContents[title] || [];
      if (contents.length > 0) {
        md += `### AI 补充\n\n`;
        contents.forEach(c => {
          const filtered = filterExportText(c);
          if (filtered.trim()) md += `${filtered}\n\n`;
        });
      }

      md += `---\n\n`;
    });
  }

  // 也收集页面上实际显示的 AI 卡片内容
  const cards = document.querySelectorAll('.ai-card');
  if (cards.length > 0 && outlineItems.length === 0) {
    md += `## AI 生成内容\n\n`;
    cards.forEach(card => {
      const label = card.querySelector('.ai-card-label')?.textContent || '';
      const body = card.querySelector('.ai-card-body')?.textContent || '';
      if (body.trim()) {
        md += `### ${label}\n\n${body}\n\n---\n\n`;
      }
    });
  }

  downloadFile(`演讲记录_${formatDateForFile()}.md`, md, 'text/markdown;charset=utf-8');
}

// 导出 HTML 文档（建筑极简风格）
export function exportHTML() {
  const outlineItems = getState('outlineItems');
  const titleTranscripts = getState('titleTranscripts');
  const titleContents = getState('titleContents');
  const now = new Date().toLocaleString('zh-CN');
  let sections = '';

  if (outlineItems.length > 0) {
    outlineItems.forEach((title, i) => {
      const transcripts = titleTranscripts[title] || [];
      const contents = titleContents[title] || [];

      let transcriptHTML = '';
      if (transcripts.length > 0) {
        transcriptHTML = `<div class="section-sub">
          <div class="sub-label">TRANSCRIPT / 演讲转写</div>
          ${transcripts.map(t => `<p class="transcript-text">${escapeHTML(filterExportText(t))}</p>`).join('')}
        </div>`;
      }

      let contentHTML = '';
      if (contents.length > 0) {
        const validContents = contents.map(c => filterExportText(c)).filter(c => c.trim());
        if (validContents.length > 0) {
          contentHTML = `<div class="section-sub">
            <div class="sub-label">AI INSIGHT / AI 补充</div>
            ${validContents.map(c => `<div class="ai-text">${escapeHTML(c)}</div>`).join('')}
          </div>`;
        }
      }

      sections += `
        <section class="doc-section">
          <div class="section-num">${String(i + 1).padStart(2, '0')}</div>
          <h2 class="section-title">${escapeHTML(title)}</h2>
          ${transcriptHTML}
          ${contentHTML}
        </section>`;
    });
  }

  // 页面上的 AI 卡片作为补充
  const cards = document.querySelectorAll('.ai-card');
  if (cards.length > 0 && outlineItems.length === 0) {
    cards.forEach((card, i) => {
      const label = card.querySelector('.ai-card-label')?.textContent || '';
      const body = card.querySelector('.ai-card-body')?.textContent || '';
      if (body.trim()) {
        sections += `
          <section class="doc-section">
            <div class="section-num">${String(i + 1).padStart(2, '0')}</div>
            <h2 class="section-title">${escapeHTML(label)}</h2>
            <div class="section-sub">
              <div class="ai-text">${escapeHTML(body)}</div>
            </div>
          </section>`;
      }
    });
  }

  const html = `<!DOCTYPE html>
<html lang="zh">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>演讲记录</title>
<style>
  @import url('https://fonts.googleapis.com/css2?family=Noto+Serif+SC:wght@400;700&family=Noto+Sans+SC:wght@300;400;500;700&display=swap');
  :root {
    --black: #1a1a1a; --dark: #2d2d2d; --gray-700: #555; --gray-500: #888;
    --gray-300: #bbb; --gray-100: #e8e8e8; --white: #fafafa;
    --warm: #c8a882; --warm-light: #e8d5c0; --warm-bg: #f5f0eb;
  }
  * { margin: 0; padding: 0; box-sizing: border-box; }
  body {
    font-family: "Noto Sans SC", "Microsoft YaHei", system-ui, sans-serif;
    background: var(--white); color: var(--dark);
    line-height: 1.8; max-width: 900px; margin: 0 auto; padding: 80px 48px;
  }
  .doc-header {
    text-align: center; margin-bottom: 80px; padding-bottom: 48px;
    border-bottom: 1px solid var(--gray-100); position: relative;
  }
  .doc-header::before {
    content: ''; position: absolute; top: -40px; left: 50%;
    transform: translateX(-50%); width: 60px; height: 3px; background: var(--warm);
  }
  .doc-title {
    font-family: "Noto Serif SC", Georgia, serif;
    font-size: 2.4rem; font-weight: 400; letter-spacing: 0.06em;
    color: var(--black); margin-bottom: 16px;
  }
  .doc-meta {
    font-size: 0.78rem; color: var(--gray-500); letter-spacing: 0.1em;
  }
  .doc-section {
    margin-bottom: 64px; padding-bottom: 48px;
    border-bottom: 1px solid var(--gray-100); position: relative;
  }
  .doc-section::before {
    content: ''; position: absolute; top: 0; left: 0;
    width: 32px; height: 2px; background: var(--warm);
  }
  .section-num {
    font-family: "Noto Serif SC", Georgia, serif;
    font-size: 3rem; font-weight: 700; color: var(--warm);
    opacity: 0.2; line-height: 1; margin-bottom: 8px;
  }
  .section-title {
    font-family: "Noto Serif SC", Georgia, serif;
    font-size: 1.6rem; font-weight: 400; color: var(--black);
    letter-spacing: 0.04em; margin-bottom: 24px;
  }
  .section-sub { margin-bottom: 24px; }
  .sub-label {
    font-size: 0.62rem; letter-spacing: 0.35em; color: var(--warm);
    text-transform: uppercase; margin-bottom: 12px;
  }
  .transcript-text {
    font-size: 0.95rem; color: var(--gray-700); line-height: 1.9;
    margin-bottom: 8px; padding-left: 16px;
    border-left: 2px solid var(--warm-light);
  }
  .ai-text {
    font-family: "Noto Serif SC", Georgia, serif;
    font-size: 1.1rem; color: var(--dark); line-height: 2;
    margin-bottom: 12px; white-space: pre-wrap;
  }
  .doc-footer {
    text-align: center; padding-top: 32px; margin-top: 48px;
    border-top: 1px solid var(--gray-100);
    font-size: 0.72rem; color: var(--gray-300); letter-spacing: 0.15em;
  }
  @media print {
    body { padding: 40px 32px; }
    .doc-section { page-break-inside: avoid; }
  }
</style>
</head>
<body>
  <header class="doc-header">
    <h1 class="doc-title">演讲记录</h1>
    <div class="doc-meta">${now}</div>
  </header>
  ${sections}
  <footer class="doc-footer">
    AI 演讲辅助系统 — 自动生成
  </footer>
</body>
</html>`;

  downloadFile(`演讲记录_${formatDateForFile()}.html`, html, 'text/html;charset=utf-8');
}

// ===== 提词器同步 =====
export function openTeleprompter() {
  // 在新窗口打开提词器，显示访问地址
  const host = location.hostname || 'localhost';
  const port = location.port || '5273';
  const url = `http://${host}:${port}/teleprompter`;
  window.open(url, 'teleprompter', 'width=480,height=800');
  // 同时同步当前状态到后端
  syncTeleprompter();
}

export function syncTeleprompter() {
  // 将当前状态推送到后端，供提词器拉取
  const data = {
    outline: getState('outlineItems'),
    current_index: getState('outlineIndex'),
    knowledge: document.getElementById('knowledgeArea').value || '',
    system_mode: getState('systemMode'),
    level: getState('currentLevel'),
    tone: getState('currentTone'),
    transcripts: getState('recentTranscripts').slice(-8),
    ai_content: getState('lastAIContent') || '',
    speaking: getState('ttsSpeaking') || false,
  };
  fetch(`${API.TELEPROMPTER_SYNC}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(data),
  }).catch(() => {});
}

// ===== 模块初始化 =====
export function init() {
  console.log('[drawer] 模块初始化');

  // 绑定抽屉开关按钮
  const dov = document.getElementById('dov');
  if (dov) dov.addEventListener('click', closeDrawer);

  // 顶部工具栏「演讲/教学/聊天设置」按钮 → 打开抽屉
  const drawerBtn = document.getElementById('drawerBtn');
  if (drawerBtn) drawerBtn.addEventListener('click', openDrawer);

  // LLM provider 下拉
  const llmSel = document.getElementById('llmProviderSelect');
  if (llmSel) {
    llmSel.value = getState('llmProvider') || 'claude-cli';
    llmSel.addEventListener('change', () => {
      setState('llmProvider', llmSel.value);
      localStorage.setItem('llmProvider', llmSel.value);
      console.log('[模型] LLM 切换:', llmSel.value);
    });
  }
  // 图片引擎下拉
  const imgSel = document.getElementById('imageEngineSelect');
  if (imgSel) {
    imgSel.value = getState('imageEngine') || 'comfyui';
    imgSel.addEventListener('change', () => {
      setState('imageEngine', imgSel.value);
      localStorage.setItem('imageEngine', imgSel.value);
      console.log('[模型] 图片引擎切换:', imgSel.value);
    });
  }

  // 绑定大纲输入框回车添加
  const olInput = document.getElementById('olInput');
  if (olInput) {
    olInput.addEventListener('keydown', (e) => {
      if (e.key === 'Enter' && e.target.value.trim()) {
        const outlineItems = getState('outlineItems');
        outlineItems.push(e.target.value.trim());
        if (getState('outlineIndex') < 0) setState('outlineIndex', 0);
        e.target.value = '';
        emit('outline:render');
        renderDrw();
        emit('outline:pregenStandby');
      }
    });
  }

  // 绑定热词输入框回车
  const hwInput = document.getElementById('hwInput');
  if (hwInput) {
    hwInput.addEventListener('keydown', (e) => { if (e.key === 'Enter') addHW(); });
  }

  // 渲染初始方案列表
  renderSchemaList();

  // 监听事件
  on('drawer:open', openDrawer);
  on('drawer:close', closeDrawer);
  on('drawer:render', renderDrw);
  on('drawer:syncHW', syncHW);
  on('drawer:savePJ', savePJ);

  // 翻页时同步提词器
  on('outline:changed', syncTeleprompter);
  // 模式切换时同步提词器
  on('toolbar:modeChanged', syncTeleprompter);
}
