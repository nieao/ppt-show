/**
 * 知识点讲解模块
 * 职责：顶部「讲解」按钮 → 浮窗输入 → 调 expand_topic → 流式 log + 进度图表 + 自动播放入库
 */
import { expandTopic } from './topic-expand.js';
import { saveLesson } from './lecture-library.js';

let _busy = false;
let _logState = null;   // { stages: [...], expectedSections: 5 }

function $(id) { return document.getElementById(id); }
function nowHHMMSS() {
  const d = new Date();
  return `${String(d.getHours()).padStart(2,'0')}:${String(d.getMinutes()).padStart(2,'0')}:${String(d.getSeconds()).padStart(2,'0')}`;
}

function open() {
  const overlay = $('lectureOverlay');
  if (!overlay) return;
  overlay.classList.add('open');
  setTimeout(() => $('lectureInput')?.focus(), 80);
}

function close() {
  const overlay = $('lectureOverlay');
  if (!overlay) return;
  overlay.classList.remove('open');
  const progress = $('lectureProgress');
  if (progress) progress.style.display = 'none';
  // 重置 log
  _logState = null;
}

// ===== 解码 / 增量提取 =====
function _unescape(s) {
  try {
    return JSON.parse('"' + s.replace(/\\"/g, '\\"').replace(/\n/g, '\\n') + '"');
  } catch {
    return s.replace(/\\u([0-9a-fA-F]{4})/g, (_, h) => String.fromCharCode(parseInt(h, 16)));
  }
}

function _extractPreview(rawText) {
  const idx = rawText.indexOf('data: ');
  if (idx < 0) return null;
  const body = rawText.slice(idx + 6).trim();
  const out = {};

  const outlineMatch = body.match(/"outline"\s*:\s*\[([^\]]*)/);
  if (outlineMatch) {
    const items = outlineMatch[1].match(/"((?:[^"\\]|\\.)+)"/g);
    if (items) out.outline = items.map(s => _unescape(s.slice(1, -1)));
    out.outlineClosed = body.indexOf(']', body.indexOf('"outline"')) > 0;
  }

  const knowledgeMatch = body.match(/"knowledge"\s*:\s*"((?:[^"\\]|\\.)*)/);
  if (knowledgeMatch) out.knowledge = _unescape(knowledgeMatch[1]);
  // knowledge 字段是否完整收尾
  if (knowledgeMatch) {
    const kIdx = body.indexOf('"knowledge"');
    const after = body.slice(kIdx + 12);
    out.knowledgeClosed = /"\s*,\s*"transcripts"|"\s*}/.test(after);
  }

  const txIdx = body.indexOf('"transcripts"');
  if (txIdx > 0) {
    // 用括号深度匹配，准确截取 transcripts 字段值范围
    const startBracket = body.indexOf('[', txIdx);
    let endBracket = -1;
    if (startBracket > 0) {
      let depth = 0, inStr = false, esc = false;
      for (let i = startBracket; i < body.length; i++) {
        const ch = body[i];
        if (esc) { esc = false; continue; }
        if (inStr) {
          if (ch === '\\') esc = true;
          else if (ch === '"') inStr = false;
          continue;
        }
        if (ch === '"') inStr = true;
        else if (ch === '[') depth++;
        else if (ch === ']') {
          depth--;
          if (depth === 0) { endBracket = i; break; }
        }
      }
    }
    const sub = endBracket > 0 ? body.slice(startBracket, endBracket + 1) : body.slice(txIdx);
    out.transcriptsClosed = endBracket > 0;
    // 句子数 = 字符串字面量数
    const sentences = sub.match(/"(?:[^"\\]|\\.)+"/g);
    out.transcriptsCount = sentences ? sentences.length : 0;
    // 段数 = 内层 [ 数（排除最外层）
    const innerOpens = (sub.match(/\[/g) || []).length;
    out.transcriptsSections = Math.max(0, innerOpens - 1);
  }

  return out;
}

// ===== Log 与进度渲染 =====
function _initLog() {
  _logState = {
    stages: {
      connect:    { id: 'connect',    label: '连接 AI',         status: 'doing', time: nowHHMMSS() },
      outline:    { id: 'outline',    label: '生成大纲',         status: 'wait' },
      knowledge:  { id: 'knowledge',  label: '生成知识体系',     status: 'wait' },
      transcripts:{ id: 'transcripts',label: '生成讲稿',         status: 'wait' },
      finalize:   { id: 'finalize',   label: '完善内容',         status: 'wait' },
    },
    order: ['connect', 'outline', 'knowledge', 'transcripts', 'finalize'],
    expectedSections: 5,
    sentencesEstimate: 40,
    lastSentenceCount: 0,
  };
  _renderLog();
}

function _setStage(id, status, extraText) {
  if (!_logState) return;
  const s = _logState.stages[id];
  if (!s) return;
  if (s.status === 'done' && status === 'doing') return;  // done 不回退
  s.status = status;
  if (status === 'doing' && !s.time) s.time = nowHHMMSS();
  if (status === 'done') s.timeDone = nowHHMMSS();
  if (extraText) s.extra = extraText;
  _renderLog();
}

function _renderLog() {
  if (!_logState) return;
  const logEl = $('lectureLog');
  if (!logEl) return;

  const iconMap = { wait: '·', doing: '⏳', done: '✓', error: '✗' };
  logEl.innerHTML = _logState.order.map(id => {
    const s = _logState.stages[id];
    if (s.status === 'wait') return '';
    const cls = s.status === 'done' ? 'done' : (s.status === 'doing' ? 'doing' : (s.status === 'error' ? 'error' : ''));
    const time = s.status === 'done' ? (s.timeDone || s.time) : s.time;
    const text = s.extra ? `${s.label} · ${s.extra}` : s.label;
    return `<div class="lecture-log-item ${cls}">
      <span class="lecture-log-time">${time || ''}</span>
      <span class="lecture-log-icon">${iconMap[s.status]}</span>
      <span class="lecture-log-text">${text}</span>
    </div>`;
  }).filter(Boolean).join('');
  logEl.scrollTop = logEl.scrollHeight;
}

function _renderTopBar(stageLabel, percent, charCount) {
  const sl = $('lectureStageLabel');
  const sm = $('lectureStageMeta');
  const fill = $('lectureBarFill');
  if (sl) sl.textContent = stageLabel;
  if (sl) sl.classList.toggle('done', percent >= 100);
  if (sm) sm.textContent = `${charCount} 字 · ${Math.round(percent)}%`;
  if (fill) fill.style.width = `${Math.min(100, percent)}%`;
}

function _renderDots(currentSections, totalSections) {
  const wrap = $('lectureDots');
  if (!wrap) return;
  const total = totalSections || _logState?.expectedSections || 5;
  let html = '';
  for (let i = 0; i < total; i++) {
    let cls = '';
    if (i < currentSections) cls = 'done';
    else if (i === currentSections) cls = 'active';
    html += `<div class="lecture-dot ${cls}"></div>`;
  }
  wrap.innerHTML = html;
}

function _renderPreview(preview) {
  const el = $('lectureProgressText');
  if (!el || !preview) return;
  let html = '';
  if (preview.outline?.length) {
    html += `<div style="color:var(--warm);letter-spacing:0.2em;font-size:0.65rem;margin-bottom:6px">大纲</div>`;
    preview.outline.forEach((t, i) => {
      html += `<div style="margin:3px 0;color:rgba(250,250,250,0.7)"><span style="color:var(--warm);margin-right:6px">${String(i+1).padStart(2,'0')}</span>${t}</div>`;
    });
  }
  el.innerHTML = html;
}

// 根据 preview 推断阶段并更新 log/进度/圆点
function _updateProgress(preview, charCount) {
  if (!_logState) return;

  // 第一次有 chunk 进来，标记 connect 完成
  if (charCount > 0 && _logState.stages.connect.status === 'doing') {
    _setStage('connect', 'done', `首字 ${charCount} 字节`);
  }

  // 阶段推断
  let stageLabel = '正在生成';
  let progress = 0;

  if (preview?.outline?.length) {
    if (_logState.stages.outline.status === 'wait') {
      _setStage('outline', 'doing');
    }
    if (preview.outlineClosed) {
      _setStage('outline', 'done', `${preview.outline.length} 段`);
      _logState.expectedSections = preview.outline.length;
    }
    stageLabel = '生成大纲';
    progress = 15;
    _renderPreview(preview);
  }

  if (preview?.knowledge) {
    if (_logState.stages.knowledge.status === 'wait') {
      _setStage('knowledge', 'doing');
    }
    if (preview.knowledgeClosed) {
      _setStage('knowledge', 'done', `${preview.knowledge.length} 字`);
    }
    stageLabel = '生成知识体系';
    progress = 30;
  }

  if (preview?.transcriptsCount > 0) {
    if (_logState.stages.transcripts.status === 'wait') {
      _setStage('transcripts', 'doing');
    }
    const sec = preview.transcriptsSections || 0;
    const sentences = preview.transcriptsCount;
    if (sentences > _logState.lastSentenceCount + 5 || sec > _logState.lastSectionCount) {
      _logState.lastSentenceCount = sentences;
      _logState.lastSectionCount = sec;
      _setStage('transcripts', 'doing', `${sec}/${_logState.expectedSections} 段 · ${sentences} 句`);
    }
    if (preview.transcriptsClosed) {
      _setStage('transcripts', 'done', `${_logState.expectedSections} 段 · ${sentences} 句`);
      _setStage('finalize', 'doing');
    }
    stageLabel = `生成讲稿 ${sec}/${_logState.expectedSections} 段`;
    // 30% (knowledge done) + 60% (transcripts) = 30 + (sec/total)*60
    progress = 30 + Math.min(60, (sentences / _logState.sentencesEstimate) * 60);
    _renderDots(sec, _logState.expectedSections);
  }

  _renderTopBar(stageLabel, progress, charCount);
}

// ===== 主流程 =====
async function startLecture() {
  if (_busy) return;
  const input = $('lectureInput');
  const topic = (input?.value || '').trim();
  if (!topic) { input?.focus(); return; }

  _busy = true;
  const goBtn = $('lectureGo');
  const cancelBtn = $('lectureCancel');
  if (goBtn) { goBtn.disabled = true; goBtn.textContent = '生成中...'; }
  if (cancelBtn) cancelBtn.disabled = true;

  // 初始化日志
  $('lectureProgress').style.display = '';
  _initLog();
  _renderTopBar('正在连接 AI', 5, 0);
  _renderDots(0, 5);

  await expandTopic('demo', {
    topic,
    mode: 'teacher',
    onProgress: (msg) => {
      // 后端 fetch 已发出，等待第一个 chunk
      if (msg.includes('连接')) _renderTopBar('正在连接 AI', 5, 0);
    },
    onChunk: (fullText, chars) => {
      const preview = _extractPreview(fullText);
      _updateProgress(preview, chars);
    },
    onComplete: (result) => {
      // 标记终态
      _setStage('finalize', 'done', '已入库');
      _renderTopBar('生成完成', 100, _logState?.lastChars || 0);
      _renderDots(_logState?.expectedSections || 5, _logState?.expectedSections || 5);

      try {
        const saved = saveLesson({
          topic,
          outline: result?.outline || [],
          knowledge: result?.knowledge || '',
          transcripts: result?.transcripts || [],
          tones: result?.tones || [],
          levels: result?.levels || [],
          systemMode: 'teacher',
        });
        if (saved) console.log('[lecture] 已入库:', saved.id, saved.title);
      } catch (e) {
        console.warn('[lecture] 入库失败:', e);
      }
      setTimeout(close, 1200);
    },
    onError: (e) => {
      _setStage(_logState?.stages.transcripts.status === 'doing' ? 'transcripts' :
        (_logState?.stages.knowledge.status === 'doing' ? 'knowledge' :
        (_logState?.stages.outline.status === 'doing' ? 'outline' : 'connect')), 'error', e.message);
      _renderTopBar('生成失败', 0, 0);
      if (goBtn) { goBtn.disabled = false; goBtn.textContent = '重试'; }
      if (cancelBtn) cancelBtn.disabled = false;
    },
  });

  _busy = false;
  if (goBtn) { goBtn.disabled = false; goBtn.textContent = '开始讲解'; }
  if (cancelBtn) cancelBtn.disabled = false;
}

export function init() {
  console.log('[lecture] 模块初始化');

  $('lectureBtn')?.addEventListener('click', open);
  $('lectureCancel')?.addEventListener('click', close);
  $('lectureGo')?.addEventListener('click', startLecture);
  $('lectureInput')?.addEventListener('keydown', (e) => {
    if (e.key === 'Enter') startLecture();
    if (e.key === 'Escape') close();
  });

  document.querySelectorAll('.lecture-preset').forEach(el => {
    el.addEventListener('click', () => {
      const input = $('lectureInput');
      if (input) {
        input.value = el.dataset.topic || '';
        input.focus();
      }
    });
  });

  $('lectureOverlay')?.addEventListener('click', (e) => {
    if (e.target.id === 'lectureOverlay' && !_busy) close();
  });
}
