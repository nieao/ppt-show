/**
 * 桥接管家核心交互（双阶段，注意力分级）
 *  阶段 1: 输入老板原话 → /bridge/expand → 3-5 张方向选择题（一句话定位）
 *  阶段 2: 选定方向 → /bridge/refine → 5-8 张详细任务卡
 *  阶段 3 (可选): 任务卡 → /bridge/match → 员工定制版
 */
import { ttsBtnHTML, delegateTTS, speak, stopAll, ttsAuto } from './voice.js';

function escapeHTML(s) {
  return String(s == null ? '' : s).replace(/[&<>"']/g, c => (
    { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]
  ));
}

function loadingHTML(text = '桥接中') {
  return `<div class="loading">${escapeHTML(text)}<span class="dots"><span></span><span></span><span></span></span></div>`;
}

let _state = {
  bossText: '',
  brief: '',
  intent: '',
  directions: [],
  selectedDir: null,
  cards: [],
};

async function expandTask() {
  const input = document.getElementById('bossInput');
  const text = (input?.value || '').trim();
  if (!text) { input?.focus(); return; }
  if (text.length < 3) { alert('稍微多说几个字'); return; }

  stopAll();
  _state.bossText = text;
  const briefArea = document.getElementById('briefArea');
  const cardsArea = document.getElementById('cardsArea');
  const btn = document.getElementById('expandBtn');

  briefArea.innerHTML = '';
  cardsArea.innerHTML = loadingHTML('找方向中（30 秒 - 2 分钟，Claude 思考时间因指令复杂度而异）');
  if (btn) { btn.disabled = true; btn.textContent = '思考中…'; }

  try {
    const res = await fetch('/bridge/expand', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ text }),
    });
    const data = await res.json();
    if (!res.ok || data.error) {
      cardsArea.innerHTML = `<div class="empty">出错: ${escapeHTML(data.error || res.statusText)}</div>`;
      return;
    }
    _state.brief = data.brief || '';
    _state.intent = data.intent || '';
    _state.directions = Array.isArray(data.directions) ? data.directions : [];
    _state.selectedDir = null;
    _state.cards = [];
    renderStage1();
  } catch (e) {
    cardsArea.innerHTML = `<div class="empty">异常: ${escapeHTML(e.message)}</div>`;
  } finally {
    if (btn) { btn.disabled = false; btn.textContent = '展开任务'; }
  }
}

// 阶段 1: 渲染方向选择题
function renderStage1() {
  const briefArea = document.getElementById('briefArea');
  const cardsArea = document.getElementById('cardsArea');
  if (_state.brief || _state.intent) {
    briefArea.innerHTML = `
      <div class="brief">
        <div class="label">BRIEF · 阶段 1 · 选方向</div>
        <div class="text">${escapeHTML(_state.brief)}</div>
        ${_state.intent ? `<div class="intent">${escapeHTML(_state.intent)}</div>` : ''}
      </div>
    `;
  }
  const dirs = _state.directions;
  if (!dirs.length) {
    cardsArea.innerHTML = '<div class="empty">没有得到任何方向（Claude 可能误读了指令，试着多说几个字）</div>';
    return;
  }
  cardsArea.innerHTML = dirs.map((d, i) => renderDirectionCard(d, i)).join('');
  cardsArea.querySelectorAll('.dir-item .pick-btn').forEach(btn => {
    btn.addEventListener('click', () => pickDirection(parseInt(btn.dataset.idx, 10)));
  });

  const cntEl = document.querySelector('.title-row .meta b');
  if (cntEl) cntEl.textContent = String(dirs.length) + ' 方向';

  // 自动朗读：把 brief + 第一个方向念一下
  if (ttsAuto()) {
    const first = dirs[0] || {};
    const msg = [
      _state.brief || '已生成方向',
      `共 ${dirs.length} 个方向`,
      first.title ? '第一个：' + first.title : '',
      first.one_liner || '',
    ].filter(Boolean).join('。');
    speak(msg);
  }
}

function renderDirectionCard(d, i) {
  const num = d.id || ('D' + (i + 1));
  const ttsText = [
    d.title,
    d.one_liner,
    d.fits_when ? '适合' + d.fits_when : '',
    d.tradeoff ? '不适合' + d.tradeoff : '',
  ].filter(Boolean).join('。');
  return `
    <div class="card-item dir-item" data-idx="${i}">
      <div class="meta">
        <span class="num">${escapeHTML(num)}</span>
        ${d.tag ? `<span>${escapeHTML(d.tag)}</span>` : ''}
        ${d.est_total_hour != null ? `<span>${d.est_total_hour} 小时</span>` : ''}
        ${d.format ? `<span>${escapeHTML(String(d.format).slice(0, 30))}</span>` : ''}
      </div>
      <div class="ttl">
        <span>${escapeHTML(d.title || '')}</span>
        ${ttsBtnHTML(ttsText, '朗读这个方向')}
      </div>
      ${d.one_liner ? `<div class="hint" style="font-size:0.92rem;color:var(--text);font-weight:500">${escapeHTML(d.one_liner)}</div>` : ''}
      ${d.fits_when ? `<div class="hint">✓ 适合：${escapeHTML(d.fits_when)}</div>` : ''}
      ${d.tradeoff ? `<div class="gotcha">不适合：${escapeHTML(d.tradeoff)}</div>` : ''}
      ${d.deliverable ? `<div class="hint" style="font-size:0.78rem;font-style:italic">交付：${escapeHTML(d.deliverable)}</div>` : ''}
      <button class="match-btn pick-btn" data-idx="${i}">选这个方向 → 展开任务卡</button>
    </div>
  `;
}

// 阶段 2: 选定方向 → 调 refine 展详细任务卡
async function pickDirection(idx) {
  const dir = _state.directions[idx];
  if (!dir) return;
  _state.selectedDir = dir;

  const briefArea = document.getElementById('briefArea');
  const cardsArea = document.getElementById('cardsArea');
  cardsArea.innerHTML = loadingHTML('展开任务卡中（30 秒 - 2 分钟）');

  briefArea.innerHTML = `
    <div class="brief">
      <div class="label">BRIEF · 阶段 2 · 已选 ${escapeHTML(dir.id || '')} ${escapeHTML(dir.title || '')}</div>
      <div class="text">${escapeHTML(_state.brief)}</div>
      ${dir.one_liner ? `<div class="intent">${escapeHTML(dir.one_liner)}</div>` : ''}
      <button id="backToStage1" style="margin-top:10px;padding:6px 14px;background:transparent;border:1px dashed var(--accent);color:var(--accent);cursor:pointer;font-size:0.75rem;letter-spacing:0.1em;font-family:var(--font-mono)">← 换个方向</button>
    </div>
  `;
  document.getElementById('backToStage1')?.addEventListener('click', renderStage1);

  try {
    const res = await fetch('/bridge/refine', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        direction: dir,
        boss_text: _state.bossText,
        intent: _state.intent,
      }),
    });
    const data = await res.json();
    if (!res.ok || data.error) {
      cardsArea.innerHTML = `<div class="empty">出错: ${escapeHTML(data.error || res.statusText)}</div>`;
      return;
    }
    const cards = Array.isArray(data.cards) ? data.cards : [];
    _state.cards = cards;
    if (!cards.length) {
      cardsArea.innerHTML = '<div class="empty">没有展开任务卡</div>';
      return;
    }
    cardsArea.innerHTML = cards.map((c, i) => renderCard(c, i)).join('');
    bindMatchButtons();
    const cntEl = document.querySelector('.title-row .meta b');
    if (cntEl) cntEl.textContent = String(cards.length) + ' 卡';
    if (ttsAuto()) {
      speak(`已展开 ${cards.length} 张任务卡。第一张：${cards[0]?.title || ''}`);
    }
  } catch (e) {
    cardsArea.innerHTML = `<div class="empty">异常: ${escapeHTML(e.message)}</div>`;
  }
}

function renderCard(c, i) {
  const num = String(i + 1).padStart(2, '0');
  const must = (c.must || []).map(m =>
    `<label><input type="checkbox"> ${escapeHTML(m)}</label>`
  ).join('');
  const ttsText = [
    c.title,
    (c.must || []).length ? '要点：' + (c.must || []).join('；') : '',
    c.hint ? '提示：' + c.hint : '',
    c.gotcha ? '注意：' + c.gotcha : '',
  ].filter(Boolean).join('。');
  return `
    <div class="card-item" data-idx="${i}">
      <div class="meta">
        <span class="num">${num}</span>
        <span>${escapeHTML(c.owner_hint || '综合')}</span>
        <span>${c.eta_hour != null ? c.eta_hour + ' 小时' : '?'}</span>
      </div>
      <div class="ttl">
        <span>${escapeHTML(c.title || '')}</span>
        ${ttsBtnHTML(ttsText, '朗读这张卡')}
      </div>
      ${must ? `<div class="must">${must}</div>` : ''}
      ${c.hint ? `<div class="hint">${escapeHTML(c.hint)}</div>` : ''}
      ${c.gotcha ? `<div class="gotcha">${escapeHTML(c.gotcha)}</div>` : ''}
      <button class="match-btn" data-idx="${i}">为这张卡找人</button>
      <div class="match-result" data-idx="${i}" style="display:none"></div>
    </div>
  `;
}

function bindMatchButtons() {
  document.querySelectorAll('.match-btn:not(.pick-btn)').forEach(btn => {
    btn.addEventListener('click', () => matchCard(parseInt(btn.dataset.idx, 10)));
  });
}

async function matchCard(idx) {
  const card = _state.cards[idx];
  if (!card) return;
  const result = document.querySelector(`.match-result[data-idx="${idx}"]`);
  const btn = document.querySelector(`.match-btn[data-idx="${idx}"]`);
  if (!result) return;

  result.style.display = 'block';
  result.innerHTML = loadingHTML('匹配中');
  if (btn) btn.disabled = true;

  try {
    const res = await fetch('/bridge/match', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ card }),
    });
    const data = await res.json();
    if (!res.ok || data.error) {
      result.innerHTML = `<div class="empty">出错: ${escapeHTML(data.error || res.statusText)}</div>`;
      return;
    }
    const ranked = Array.isArray(data.ranked) ? data.ranked : [];
    if (!ranked.length) {
      result.innerHTML = '<div class="empty">没有合适的成员</div>';
      return;
    }
    result.innerHTML = ranked.map(r => {
      const sayText = [
        '推荐给' + (r.name || '?'),
        r.why ? '理由：' + r.why : '',
        r.custom_brief ? '给 ta 的话：' + r.custom_brief : '',
      ].filter(Boolean).join('。');
      return `
      <div class="ranked-item">
        <div class="name">
          <span>${escapeHTML(r.name || '?')}<span class="score">${r.score != null ? r.score + '/100' : ''}</span></span>
          ${ttsBtnHTML(sayText, '朗读推荐')}
        </div>
        <div class="why"><b>选 ta：</b>${escapeHTML(r.why || '')}</div>
        <div class="custom">${escapeHTML(r.custom_brief || '')}</div>
      </div>
    `;
    }).join('');
  } catch (e) {
    result.innerHTML = `<div class="empty">异常: ${escapeHTML(e.message)}</div>`;
  } finally {
    if (btn) btn.disabled = false;
  }
}

export function initBridge() {
  const btn = document.getElementById('expandBtn');
  if (btn) btn.addEventListener('click', expandTask);

  const inp = document.getElementById('bossInput');
  if (inp) {
    inp.addEventListener('keydown', (e) => {
      if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) {
        e.preventDefault();
        expandTask();
      }
    });
  }

  // 用一次委托接管所有 🔊 按钮（动态渲染的卡片也覆盖）
  delegateTTS(document.getElementById('cardsArea'));
  delegateTTS(document.getElementById('briefArea'));
}
