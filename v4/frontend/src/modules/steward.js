/**
 * V4 主动 Agent 管家 — 项目卡片 + 消息流 + SSE 长连接
 *
 * 触发方式: systemMode=steward 时显示独立 layout
 * 数据源: /steward/projects (GET/POST/DELETE) + /steward/events (SSE) + /steward/poke (POST)
 */
import { state, on, emit, getState, setState } from '../store.js';

let _eventSource = null;
let _reconnectTimer = null;

// ===== 工具 =====
function escapeHTML(s) {
  return String(s == null ? '' : s).replace(/[&<>"']/g, c => (
    { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]
  ));
}

// ===== 项目 CRUD =====
export async function loadProjects() {
  try {
    const res = await fetch('/steward/projects');
    if (!res.ok) throw new Error('HTTP ' + res.status);
    const json = await res.json();
    setState('stewardProjects', json.projects || [], true);
    renderProjects();
  } catch (e) {
    console.error('[管家] 加载项目失败:', e);
  }
}

function renderProjects() {
  const list = document.getElementById('stewardProjectsList');
  if (!list) return;
  const projects = getState('stewardProjects') || [];
  if (!projects.length) {
    list.innerHTML = '<div class="steward-empty">还没有项目，点下面「新增」加一个</div>';
    return;
  }
  list.innerHTML = projects.map((p, i) => {
    const num = String(i + 1).padStart(2, '0');
    return `
      <div class="steward-project-card" data-pid="${p.id}">
        <div class="card-num">${num}</div>
        <div class="card-body">
          <div class="card-name">${escapeHTML(p.name)}</div>
          ${p.description ? `<div class="card-desc">${escapeHTML(p.description)}</div>` : ''}
          ${p.path ? `<div class="card-path">${escapeHTML(p.path)}</div>` : ''}
        </div>
        <button class="card-del" data-del="${p.id}" title="删除">×</button>
      </div>
    `;
  }).join('');
  list.querySelectorAll('[data-del]').forEach(btn => {
    btn.addEventListener('click', (e) => {
      e.stopPropagation();
      delProject(btn.dataset.del);
    });
  });
}

async function addProject() {
  // 简易 prompt 流程，后续可换成 drawer 内的表单
  const name = (window.prompt('项目名称') || '').trim();
  if (!name) return;
  const path = (window.prompt('项目路径（可选）') || '').trim();
  const description = (window.prompt('一句话描述（可选）') || '').trim();
  try {
    const res = await fetch('/steward/projects', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ name, path, description }),
    });
    if (!res.ok) throw new Error('HTTP ' + res.status);
    await loadProjects();
  } catch (e) {
    console.error('[管家] 新增项目失败:', e);
    alert('新增失败: ' + e.message);
  }
}

async function delProject(pid) {
  if (!window.confirm('删除这个项目？')) return;
  try {
    await fetch('/steward/projects/' + encodeURIComponent(pid), { method: 'DELETE' });
    await loadProjects();
  } catch (e) {
    console.error('[管家] 删除失败:', e);
  }
}

// ===== 卡片高亮（Agent 提到某项目时） =====
function highlightProjectCard(pid) {
  const card = document.querySelector('.steward-project-card[data-pid="' + pid + '"]');
  if (!card) return;
  card.classList.add('highlighted');
  card.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
  setTimeout(() => card.classList.remove('highlighted'), 3500);
}

// ===== 消息流 =====
function appendFeedItem(event) {
  const list = document.getElementById('stewardFeedList');
  if (!list) return;
  const empty = list.querySelector('.steward-empty');
  if (empty) empty.remove();

  const item = document.createElement('div');
  item.className = 'steward-feed-item kind-' + (event.kind || 'info');
  let ts = '';
  try { ts = new Date(event.ts || Date.now()).toLocaleTimeString('zh-CN', { hour12: false }); } catch {}
  const mentionsLine = (event.mentions || []).length
    ? '<div class="feed-mentions">提及：' + event.mentions.map(m => escapeHTML(m.name || '')).join('、') + '</div>'
    : '';
  item.innerHTML = `
    <div class="feed-meta">
      <span class="feed-ts">${ts}</span>
      <span class="feed-kind">${escapeHTML(event.kind || 'info')}</span>
    </div>
    <div class="feed-text">${escapeHTML(event.text || '')}</div>
    ${mentionsLine}
  `;
  list.appendChild(item);
  list.scrollTop = list.scrollHeight;

  // mention 联动: 高亮对应项目卡片
  for (const m of (event.mentions || [])) {
    if (m && m.id) highlightProjectCard(m.id);
  }

  // 主动消息可选 TTS 朗读 (Agent 主动消息才读, user 自己说的不读)
  if (event.kind !== 'user' && event.kind !== 'echo' && getState('ttsEnabled') && event.text) {
    emit('tts:speak', event.text);
  }
}

// ===== SSE 长连接 =====
function connectSSE() {
  if (_eventSource) return;
  try {
    _eventSource = new EventSource('/steward/events');
  } catch (e) {
    console.error('[管家] SSE 连接失败:', e);
    return;
  }
  _eventSource.onmessage = (msg) => {
    try {
      const ev = JSON.parse(msg.data);
      if (ev && ev.type === 'message') appendFeedItem(ev);
    } catch (e) {
      console.warn('[管家] SSE 解析失败:', e);
    }
  };
  _eventSource.addEventListener('ready', () => {
    console.log('[管家] SSE 已就绪');
  });
  _eventSource.onerror = () => {
    console.warn('[管家] SSE 断开，5 秒后重连');
    if (_eventSource) { _eventSource.close(); _eventSource = null; }
    if (_reconnectTimer) clearTimeout(_reconnectTimer);
    _reconnectTimer = setTimeout(() => {
      _reconnectTimer = null;
      // 仅当仍处于管家模式才重连
      if (getState('systemMode') === 'steward') connectSSE();
    }, 5000);
  };
}

function disconnectSSE() {
  if (_eventSource) { _eventSource.close(); _eventSource = null; }
  if (_reconnectTimer) { clearTimeout(_reconnectTimer); _reconnectTimer = null; }
}

// ===== 用户输入 → poke =====
async function sendMessage(text) {
  text = (text || '').trim();
  if (!text) return;
  // 本地立刻显示用户气泡
  appendFeedItem({
    type: 'message',
    ts: new Date().toISOString(),
    kind: 'user',
    text,
    mentions: [],
  });
  // 显示"管家正在输入..."占位
  const list = document.getElementById('stewardFeedList');
  let typingEl = null;
  if (list) {
    typingEl = document.createElement('div');
    typingEl.className = 'steward-feed-item kind-typing';
    typingEl.innerHTML = `
      <div class="feed-meta"><span class="feed-ts">…</span><span class="feed-kind">typing</span></div>
      <div class="feed-text"><span class="typing-dots"><span></span><span></span><span></span></span></div>
    `;
    list.appendChild(typingEl);
    list.scrollTop = list.scrollHeight;
  }

  // 调后端 /steward/chat (真接 Claude CLI)
  try {
    const res = await fetch('/steward/chat', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ text, provider: 'claude-cli' }),
    });
    if (!res.ok) {
      const j = await res.json().catch(() => ({}));
      console.warn('[管家] /steward/chat 非 200:', res.status, j);
    }
    // 实际回复通过 SSE 推回，这里不需要做 appendFeedItem
  } catch (e) {
    console.error('[管家] 发送失败:', e);
  } finally {
    if (typingEl && typingEl.parentNode) typingEl.parentNode.removeChild(typingEl);
  }
}

// ===== 显示控制 =====
function _syncStewardVisibility() {
  const mode = getState('systemMode');
  const layout = document.getElementById('stewardLayout');
  if (!layout) return;
  if (mode === 'steward') {
    layout.style.display = 'flex';
    loadProjects();
    connectSSE();
  } else {
    layout.style.display = 'none';
    disconnectSSE();
  }
}

// ===== 模块初始化 =====
export function init() {
  if (!getState('stewardProjects')) setState('stewardProjects', [], true);

  on('state:systemMode', _syncStewardVisibility);

  // DOM 应该已就绪（main.js 顺序），但用 setTimeout 兜底
  setTimeout(() => {
    const addBtn = document.getElementById('stewardAddProjBtn');
    if (addBtn) addBtn.addEventListener('click', addProject);

    const sendBtn = document.getElementById('stewardSendBtn');
    const inp = document.getElementById('stewardInput');
    if (sendBtn && inp) {
      sendBtn.addEventListener('click', () => {
        const t = inp.value;
        inp.value = '';
        sendMessage(t);
      });
      inp.addEventListener('keydown', (e) => {
        if (e.key === 'Enter' && !e.shiftKey) {
          e.preventDefault();
          sendBtn.click();
        }
      });
    }

    _syncStewardVisibility();  // 初始同步
  }, 0);

  console.log('[steward] 模块初始化完成');
}
