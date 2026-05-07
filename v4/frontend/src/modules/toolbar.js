/**
 * 工具栏模块 (T12)
 * 职责：模式切换（演讲/教师/聊天）、AI 风格切换、服务商切换、
 *       工具栏菜单交互、右栏放大/还原、难度级别滑条
 */
import { state, on, emit, getState, setState, API,
  TONE_ICONS, TONE_ICONS_OFF, MODE_TONE_MAP,
  TEACHER_MODES, SPEECH_MODES, CHAT_MODES } from '../store.js';

// ===== 设置 AI 语气风格 =====
export function setTone(tone) {
  setState('currentTone', tone);
  document.querySelectorAll('.tone-btn').forEach(btn => {
    const t = btn.dataset.tone;
    if (t === tone) {
      btn.classList.add('active');
      btn.textContent = TONE_ICONS[t];
    } else {
      btn.classList.remove('active');
      btn.textContent = TONE_ICONS_OFF[t];
    }
  });
  console.log(`[风格] 切换: ${tone}`);
}

// ===== 切换云端/本地服务 =====
function setProvider(prov) {
  setState('currentProvider', prov);
  document.querySelectorAll('#tbmProvider .tbm-mode-btn').forEach(btn => {
    btn.classList.toggle('active', btn.dataset.prov === prov);
  });
  console.log(`[服务] 切换: ${prov}`);
}

function toggleProvider() {
  const cur = getState('currentProvider');
  setProvider(cur === 'cloud' ? 'local' : 'cloud');
}

// ===== AI 模式切换 =====
export function setMode(mode) {
  setState('currentMode', mode);
  // 动态查找当前模式列表
  const sysMode = getState('systemMode');
  const modes = sysMode === 'teacher' ? TEACHER_MODES
    : (sysMode === 'chat' ? CHAT_MODES : SPEECH_MODES);
  const found = modes ? modes.find(m => m.mode === mode) : null;
  const tone = found ? found.tone : (MODE_TONE_MAP[mode] || 'easy');
  setState('currentTone', tone);

  document.querySelectorAll('.mode-dot').forEach(dot => {
    dot.classList.toggle('active', dot.dataset.mode === mode);
  });
  console.log(`[模式] 切换: ${mode} (tone: ${tone})`);
}

// ===== 更新工具栏模式显示 =====
function updateTbmMode() {
  // 已在 setSystemMode 中同步，此处仅用于 onclick 链式调用
}

// ===== 工具栏菜单开关 =====
function toggleToolbarMenu() {
  const icon = document.getElementById('toolbarIcon');
  const menu = document.getElementById('toolbarMenu');
  icon.classList.toggle('open');
  menu.classList.toggle('open');
}

// ===== V4 高级模式开关（解锁动态思维导图 / 节点点击下钻 / 参考内容 150 字） =====
export function setAdvancedMode(enabled) {
  setState('advancedMode', enabled);
  localStorage.setItem('v4_advanced_mode', String(enabled));
  const btn = document.getElementById('advancedBtn');
  if (btn) {
    btn.textContent = `高级模式：${enabled ? '开' : '关'}`;
    if (enabled) {
      btn.style.background = 'var(--warm)';
      btn.style.color = '#fff';
      btn.style.borderColor = 'var(--warm)';
    } else {
      btn.style.background = '';
      btn.style.color = '';
      btn.style.borderColor = '';
    }
  }
  console.log(`[高级模式] ${enabled ? '开启' : '关闭'}`);
}

function toggleAdvancedMode() {
  setAdvancedMode(!getState('advancedMode'));
}

// ===== 右栏放大/还原 =====
function toggleRightExpand(e) {
  // 如果点击的是拓扑节点，不触发
  if (e && e.target.closest('.topo-node')) return;
  const expanded = !getState('rightExpanded');
  setState('rightExpanded', expanded);
  document.querySelector('.slide').classList.toggle('right-expanded', expanded);
  const btn = document.getElementById('expandBtn');
  if (btn) btn.textContent = expanded ? '还原右栏' : '放大右栏';
  const hint = document.getElementById('topoExpandHint');
  if (hint) hint.textContent = expanded ? '⇔' : '⇔';
}

// ===== 系统模式切换（演讲/教师/聊天/管家）=====
export function setSystemMode(mode) {
  setState('systemMode', mode);

  // 更新设置抽屉按钮
  document.querySelectorAll('.mode-switch-btn').forEach(btn => {
    btn.classList.toggle('active', btn.dataset.smode === mode);
  });
  // 更新一级菜单模式按钮
  document.querySelectorAll('.tbm-mode-btn').forEach(btn => {
    btn.classList.toggle('active', btn.dataset.smode === mode);
  });

  // V4 管家模式：完全独立的全屏 layout，跳过演讲/教师/聊天的 DOM 联动逻辑
  if (mode === 'steward') {
    // 隐藏可能干扰的 UI（难度滑条 / 拓扑图）
    const levelSlider = document.getElementById('levelSlider');
    if (levelSlider) levelSlider.classList.remove('visible');
    console.log('[系统] 模式切换: steward (管家)');
    return;  // steward.js 会监听 state:systemMode 自行显示 stewardLayout
  }

  // 切换四色点
  const dotsContainer = document.querySelector('.mode-dots');
  const modes = mode === 'teacher' ? TEACHER_MODES
    : (mode === 'chat' ? CHAT_MODES : SPEECH_MODES);
  if (dotsContainer) {
    dotsContainer.innerHTML = modes.map((m, i) =>
      `<button class="mode-dot ${i === 0 ? 'active' : ''}" data-mode="${m.mode}" data-label="${m.label}" style="--dot-color:${m.color}" onclick="window.__toolbar_setMode('${m.mode}')"></button>`
    ).join('');
  }

  // 重置当前 tone
  setState('currentMode', modes[0].mode);
  setState('currentTone', modes[0].tone);

  // 显示/隐藏难度滑条
  const levelSlider = document.getElementById('levelSlider');
  if (levelSlider) levelSlider.classList.toggle('visible', mode === 'teacher');

  // 显示/隐藏拓扑图
  const topoArea = document.getElementById('topoArea');
  if (topoArea) topoArea.classList.toggle('visible', mode === 'teacher');

  // 显示/隐藏书籍导入区块（仅教师模式）
  const bookSection = document.getElementById('bookImportSection');
  if (bookSection) bookSection.style.display = mode === 'teacher' ? '' : 'none';

  // 聊天模式切换 body class
  const slide = document.querySelector('.slide');
  if (slide) slide.classList.toggle('chat-mode', mode === 'chat');

  // 更新标题
  const modeLabels = { speech: '演讲设置', teacher: '教学设置', chat: '聊天设置' };
  const titleEl = document.querySelector('.drw-h .drw-l');
  if (titleEl) titleEl.textContent = modeLabels[mode] || '设置';

  // 更新菜单中的设置按钮文字
  const settingsBtn = document.querySelector('.tbm-actions button:last-child');
  if (settingsBtn) settingsBtn.textContent = modeLabels[mode] || '设置';

  // 更新空提示
  const emptyLabels = {
    speech: '等待演讲开始',
    teacher: '等待教学开始',
    chat: '开始聊天，AI 将实时提供洞察',
  };
  const empty = document.getElementById('aiEmpty');
  if (empty) empty.textContent = emptyLabels[mode] || '等待开始';

  // 聊天模式：更新左栏标题
  if (mode === 'chat') {
    const numEl = document.getElementById('outlineNum');
    const titleElO = document.getElementById('outlineTitle');
    if (numEl) numEl.textContent = '';
    if (titleElO) titleElO.textContent = '聊天洞察';
    // 清空 AI 区域
    const area = document.getElementById('aiArea');
    if (area) {
      area.innerHTML = '<div class="ai-empty" id="aiEmpty">' + (emptyLabels[mode]) + '</div>';
    }
  } else {
    const items = getState('outlineItems');
    const outlineIndex = getState('outlineIndex');
    if (items.length > 0) {
      // 恢复大纲标题
      const idx = Math.max(0, outlineIndex);
      const numEl = document.getElementById('outlineNum');
      const titleElO = document.getElementById('outlineTitle');
      if (numEl) numEl.textContent = String(idx + 1).padStart(2, '0');
      if (titleElO) titleElO.textContent = items[idx] || '准备开始';
    }
  }

  // 教师模式自动生成拓扑图
  if (mode === 'teacher' && getState('outlineItems').length > 0) {
    emit('topology:generate');
  }

  console.log(`[系统] 模式切换: ${mode}`);
}

// ===== 难度级别滑条交互 =====
function _initLevelSlider() {
  const track = document.getElementById('levelTrack');
  const thumb = document.getElementById('levelThumb');
  const fill = document.getElementById('levelFill');
  if (!track) return;

  // 在 track 上添加 7 个刻度点
  for (let i = 1; i <= 7; i++) {
    const tick = document.createElement('div');
    tick.className = 'level-tick' + (i <= 4 ? ' active' : '');
    tick.dataset.level = i;
    const pct = ((i - 1) / 6) * 100;
    tick.style.bottom = pct + '%';
    track.appendChild(tick);
  }

  // 设置级别函数
  function setLevel(level) {
    level = Math.max(1, Math.min(7, Math.round(level)));
    setState('currentLevel', level);
    const pct = ((level - 1) / 6) * 100;
    thumb.style.bottom = pct + '%';
    fill.style.height = pct + '%';
    // 更新刻度高亮
    track.querySelectorAll('.level-tick').forEach(t => {
      t.classList.toggle('active', parseInt(t.dataset.level) <= level);
    });
    console.log(`[级别] 调整: ${level}`);
  }

  // 暴露为全局函数，供演示和外部调用
  window.setLevel = setLevel;

  let dragging = false;

  function getLevel(e) {
    const rect = track.getBoundingClientRect();
    const clientY = e.touches ? e.touches[0].clientY : e.clientY;
    const ratio = 1 - (clientY - rect.top) / rect.height;
    return Math.round(ratio * 6) + 1;
  }

  thumb.addEventListener('mousedown', (e) => { dragging = true; e.preventDefault(); });
  thumb.addEventListener('touchstart', (e) => { dragging = true; e.preventDefault(); }, { passive: false });

  document.addEventListener('mousemove', (e) => { if (dragging) setLevel(getLevel(e)); });
  document.addEventListener('touchmove', (e) => { if (dragging) setLevel(getLevel(e)); }, { passive: false });
  document.addEventListener('mouseup', () => { dragging = false; });
  document.addEventListener('touchend', () => { dragging = false; });

  track.addEventListener('click', (e) => { setLevel(getLevel(e)); });
}

// ===== 模块初始化 =====
export function init() {
  // 暴露 setMode 到全局，供 onclick 内联调用
  window.__toolbar_setMode = setMode;

  // 绑定工具栏菜单按钮
  const toolbarIcon = document.getElementById('toolbarIcon');
  if (toolbarIcon) {
    toolbarIcon.addEventListener('click', toggleToolbarMenu);
  }

  // 点击其他地方关闭菜单
  document.addEventListener('click', (e) => {
    const toolbar = document.querySelector('.toolbar');
    if (toolbar && !toolbar.contains(e.target)) {
      const icon = document.getElementById('toolbarIcon');
      const menu = document.getElementById('toolbarMenu');
      if (icon) icon.classList.remove('open');
      if (menu) menu.classList.remove('open');
    }
  });

  // 绑定右栏放大按钮
  const expandBtn = document.getElementById('expandBtn');
  if (expandBtn) {
    expandBtn.addEventListener('click', toggleRightExpand);
  }

  // 绑定 V4 高级模式开关 + 恢复持久化状态
  const advancedBtn = document.getElementById('advancedBtn');
  if (advancedBtn) {
    advancedBtn.addEventListener('click', toggleAdvancedMode);
    // 恢复 UI 显示与已加载的 advancedMode 一致
    setAdvancedMode(getState('advancedMode'));
  }

  // 绑定系统模式切换按钮（设置抽屉内）
  document.querySelectorAll('.mode-switch-btn').forEach(btn => {
    btn.addEventListener('click', () => {
      const mode = btn.dataset.smode;
      if (mode) setSystemMode(mode);
    });
  });

  // 绑定一级菜单模式按钮
  document.querySelectorAll('.tbm-mode-btn[data-smode]').forEach(btn => {
    btn.addEventListener('click', () => {
      const mode = btn.dataset.smode;
      if (mode) setSystemMode(mode);
    });
  });

  // 绑定服务商切换按钮
  document.querySelectorAll('#tbmProvider .tbm-mode-btn').forEach(btn => {
    btn.addEventListener('click', () => {
      const prov = btn.dataset.prov;
      if (prov) setProvider(prov);
    });
  });

  // 绑定风格按钮
  document.querySelectorAll('.tone-btn').forEach(btn => {
    btn.addEventListener('click', () => {
      const tone = btn.dataset.tone;
      if (tone) setTone(tone);
    });
  });

  // 初始化难度滑条
  _initLevelSlider();

  // 监听外部事件
  on('toolbar:setSystemMode', (data) => setSystemMode(typeof data === 'string' ? data : data?.mode));
  on('toolbar:setTone', (data) => setTone(typeof data === 'string' ? data : data?.tone));
  on('toolbar:setMode', (data) => setMode(typeof data === 'string' ? data : data?.mode));

  console.log('[toolbar] 模块初始化完成');
}
